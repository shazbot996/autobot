"""`autobot.agents.lists_gcs`: the lists in Cloud Storage, and the bucket gate (TK-9).

`GcsListStore` runs here against the fake Google Cloud of
`tests/gcp/gcp_fakes.py`, and the host allow-list against the real
`RestGoogleCloud` over a fake session. Nothing connects anywhere and no key
is read.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest

from agents.lists_fakes import NOW, WallClock
from autobot.agents.lists_gcs import GcsListStore, connected
from autobot.agents.lists_store import ListError, NoSuchList
from autobot.agents.tools.registry import ToolContext
from autobot.config import Config, parse_config
from autobot.gcp import needs
from autobot.gcp.client import GcpError, GoogleCloud, RestGoogleCloud
from gcp.gcp_fakes import FakeGoogleCloud
from kitchen.kitchen_fakes import seeded

BUCKET = "autobot-lists"
PREFIX = "lists/"
CAMPING = (BUCKET, "lists/camping.json")
# The fixed clock's moment, as the store writes it: in this machine's zone.
MOMENT = NOW.astimezone().isoformat(timespec="seconds")
# What no line a list operation fails with may hold (TK-6).
NEVER_SHOWN = ("http", "://", "/storage/v1", "ifGenerationMatch", "ya29.", "token")


def config(**extra: Any) -> Config:
    return parse_config(
        {
            "audio": {"input_device": "pipewire", "output_device": "pipewire"},
            "wake_phrases": [
                {"phrase": "autobot", "kind": "text_match", "target": "ack"}
            ],
            **extra,
        }
    )


@pytest.fixture
def cloud() -> FakeGoogleCloud:
    return FakeGoogleCloud(buckets={BUCKET})


@pytest.fixture
def store(cloud: FakeGoogleCloud) -> GcsListStore:
    return GcsListStore(cloud, BUCKET, PREFIX, WallClock())


def held(cloud: FakeGoogleCloud, key: tuple[str, str] = CAMPING) -> dict[str, Any]:
    """A list's object in the fake, as the JSON object it is."""
    body: dict[str, Any] = json.loads(cloud.objects[key][0].decode("utf-8"))
    return body


def failed(call: Callable[[], object]) -> str:
    """Run a call that must fail; its one line, which shows no address and no token."""
    with pytest.raises(ListError) as raised:
        call()
    line = str(raised.value)
    assert line and "\n" not in line
    for shown in NEVER_SHOWN:
        assert shown not in line, line
    return line


# --- the five operations ------------------------------------------------------


def test_a_list_goes_round_through_the_five_operations(
    store: GcsListStore, cloud: FakeGoogleCloud
) -> None:
    assert store.names() == ()

    store.create("Camping")
    assert store.names() == ("Camping",)
    assert store.items("camping") == ()

    store.add("camping", "tent")
    store.add("the Camping list", "Sleeping bags")
    store.add("CAMPING", "stove")
    assert store.items("camping") == ("tent", "Sleeping bags", "stove")

    assert store.remove("camping", "sleeping bags") is True
    assert store.items("Camping") == ("tent", "stove")

    store.create("To Do")
    assert store.names() == ("Camping", "To Do")
    assert store.items("to do") == ()
    assert sorted(cloud.objects) == [CAMPING, (BUCKET, "lists/to-do.json")]


def test_a_list_is_one_object_named_by_its_prefix_and_slug(
    store: GcsListStore, cloud: FakeGoogleCloud
) -> None:
    store.create("Camping Trip")
    other = GcsListStore(cloud, BUCKET, "house/notes-", WallClock())
    other.create("Camping Trip")

    assert sorted(cloud.objects) == [
        (BUCKET, "house/notes-camping-trip.json"),
        (BUCKET, "lists/camping-trip.json"),
    ]
    # Each store lists only what is under its own prefix.
    assert store.names() == ("Camping Trip",)
    assert cloud.made("list_objects")[-1] == ("list_objects", BUCKET, PREFIX)


def test_the_object_holds_the_name_the_items_and_when_it_changed(
    cloud: FakeGoogleCloud,
) -> None:
    clock = WallClock()
    store = GcsListStore(cloud, BUCKET, PREFIX, clock)

    store.create("Camping")
    assert held(cloud) == {"name": "Camping", "items": [], "changed": MOMENT}

    store.add("camping", "tent")
    later = NOW.replace(hour=19, minute=30)
    clock.now = later
    store.add("camping", "crème fraîche")

    changed = later.astimezone().isoformat(timespec="seconds")
    assert held(cloud) == {
        "name": "Camping",
        "items": [
            {"text": "tent", "added": MOMENT},
            {"text": "crème fraîche", "added": changed},
        ],
        "changed": changed,
    }
    # The words are kept as they are, not escaped.
    assert "crème fraîche".encode() in cloud.objects[CAMPING][0]


def test_a_list_is_made_only_if_it_does_not_exist(
    store: GcsListStore, cloud: FakeGoogleCloud
) -> None:
    store.create("Camping")
    # Generation 0 is "must not exist".
    assert cloud.made("put_object") == [("put_object", *CAMPING, "0")]
    store.add("camping", "tent")
    before = dict(cloud.objects)

    for again in ("Camping", "camping", "the Camping list"):
        with pytest.raises(ListError, match="already exists") as raised:
            store.create(again)
        assert not isinstance(raised.value, NoSuchList)
        assert "camping" in str(raised.value)
        assert failed(lambda: store.create("Camping"))

    assert cloud.objects == before
    assert store.items("camping") == ("tent",)


def test_every_operation_on_a_list_that_was_never_made_is_no_such_list(
    store: GcsListStore, cloud: FakeGoogleCloud
) -> None:
    calls: tuple[Callable[[], object], ...] = (
        lambda: store.add("camping", "tent"),
        lambda: store.remove("camping", "tent"),
        lambda: store.items("camping"),
    )
    for call in calls:
        with pytest.raises(NoSuchList) as raised:
            call()
        assert str(raised.value) == "there is no camping list"
    assert failed(calls[0]) == "there is no camping list"
    # Adding to it did not make it.
    assert cloud.objects == {}
    assert cloud.made("put_object") == []


def test_a_name_that_is_no_name_is_refused_before_any_call(
    store: GcsListStore, cloud: FakeGoogleCloud
) -> None:
    for call in (
        lambda: store.create("the list"),
        lambda: store.add("", "tent"),
        lambda: store.items(" . "),
    ):
        assert failed(call) == "a list needs a name"
    assert cloud.calls == []


# --- items compared as they are spoken ----------------------------------------


def test_milk_removes_milk_however_it_is_said(
    store: GcsListStore, cloud: FakeGoogleCloud
) -> None:
    store.create("camping")
    for item in ("milk", "eggs", "the milk"):
        store.add("camping", item)

    assert store.remove("camping", "Milk") is True
    # Only the first of two equal items goes.
    assert store.items("camping") == ("eggs", "the milk")
    assert store.remove("camping", "Milk.") is True
    assert store.items("camping") == ("eggs",)


def test_removing_an_item_that_is_not_there_writes_nothing(
    store: GcsListStore, cloud: FakeGoogleCloud
) -> None:
    store.create("camping")
    store.add("camping", "eggs")
    writes = len(cloud.made("put_object"))
    before = cloud.objects[CAMPING]

    assert store.remove("camping", "milk") is False

    assert len(cloud.made("put_object")) == writes
    assert cloud.objects[CAMPING] == before
    assert store.items("camping") == ("eggs",)


# --- the generation race ------------------------------------------------------


def test_a_write_that_loses_one_race_succeeds_on_its_retry(
    store: GcsListStore, cloud: FakeGoogleCloud
) -> None:
    store.create("camping")
    store.add("camping", "tent")
    generation = cloud.objects[CAMPING][1]
    cloud.conflicts = 1

    store.add("camping", "stove")

    assert cloud.conflicts == 0
    assert store.items("camping") == ("tent", "stove")
    # The first write named the generation it had read, the retry the newer one.
    assert cloud.made("put_object")[-2:] == [
        ("put_object", *CAMPING, str(generation)),
        ("put_object", *CAMPING, str(generation + 1)),
    ]
    assert cloud.objects[CAMPING][1] == generation + 2


def test_a_removal_that_loses_one_race_succeeds_on_its_retry(
    store: GcsListStore, cloud: FakeGoogleCloud
) -> None:
    store.create("camping")
    store.add("camping", "tent")
    store.add("camping", "stove")
    cloud.conflicts = 1

    assert store.remove("camping", "Tent") is True

    assert store.items("camping") == ("stove",)


def test_a_write_that_loses_twice_fails_with_the_one_line(
    store: GcsListStore, cloud: FakeGoogleCloud
) -> None:
    store.create("Camping")
    store.add("camping", "tent")
    writes = len(cloud.made("put_object"))
    cloud.conflicts = 2

    with pytest.raises(ListError) as raised:
        store.add("the Camping list", "stove")

    assert str(raised.value) == (
        "the list 'camping' changed while it was written; try again"
    )
    assert "\n" not in str(raised.value)
    # It tried twice and no more, and the other writer's object stands.
    assert len(cloud.made("put_object")) == writes + 2
    assert cloud.conflicts == 0
    assert store.items("camping") == ("tent",)

    # The next try, with nobody else writing, goes through.
    store.add("camping", "stove")
    assert store.items("camping") == ("tent", "stove")


# --- failures are one line ----------------------------------------------------


def test_a_failure_of_the_cloud_is_a_one_line_list_error(
    store: GcsListStore, cloud: FakeGoogleCloud
) -> None:
    store.create("camping")
    denied = "storage.googleapis.com answered 403: Permission denied"
    attempts: dict[str, tuple[Callable[[], object], ...]] = {
        "list_objects": (store.names,),
        "get_object": (
            lambda: store.items("camping"),
            lambda: store.add("camping", "tent"),
            lambda: store.remove("camping", "tent"),
        ),
        "put_object": (
            lambda: store.create("to do"),
            lambda: store.add("camping", "tent"),
        ),
    }
    for method, calls in attempts.items():
        cloud.errors = {method: GcpError(denied)}
        for call in calls:
            assert failed(call) == denied
    cloud.errors = {}
    assert store.items("camping") == ()


def test_a_connection_that_is_refused_is_a_one_line_list_error(
    store: GcsListStore, cloud: FakeGoogleCloud
) -> None:
    cloud.refuse = "refused: credentials resolve to someone-else, not autobot-agent"
    for call in (
        store.names,
        lambda: store.create("camping"),
        lambda: store.add("camping", "tent"),
        lambda: store.remove("camping", "tent"),
        lambda: store.items("camping"),
    ):
        assert failed(call) == cloud.refuse
    assert cloud.objects == {}


def test_an_object_that_is_not_a_list_cannot_be_read(
    store: GcsListStore, cloud: FakeGoogleCloud
) -> None:
    for data in (b"not json", b"[]", b'{"name": "Camping"}', b'{"items": "tent"}'):
        cloud.objects[CAMPING] = (data, 7)
        for call in (
            lambda: store.items("camping"),
            lambda: store.add("camping", "tent"),
            lambda: store.remove("camping", "tent"),
        ):
            assert failed(call) == (
                "the list 'camping' cannot be read: its object is not a list"
            )
        assert cloud.objects[CAMPING] == (data, 7)


def test_names_skips_what_is_not_a_list_object_and_falls_back_to_the_slug(
    store: GcsListStore, cloud: FakeGoogleCloud
) -> None:
    store.create("Camping")
    cloud.objects[(BUCKET, "lists/readme.txt")] = (b"not a list", 90)
    cloud.objects[(BUCKET, "lists/to-do.json")] = (b'{"items": []}', 91)
    cloud.objects[(BUCKET, "other/gifts.json")] = (b'{"items": []}', 92)

    assert store.names() == ("Camping", "to-do")


def test_connected_gives_the_buckets_store_or_one_line(
    cloud: FakeGoogleCloud,
) -> None:
    made = connected(lambda: cloud, BUCKET, PREFIX, WallClock())
    assert isinstance(made, GcsListStore)
    made.create("Camping")
    assert held(cloud)["changed"] == MOMENT

    def no_key() -> GoogleCloud:
        raise GcpError(
            "refused: no key at secrets/service-account-autobot-agent.json yet"
        )

    assert failed(lambda: connected(no_key, BUCKET, PREFIX)) == (
        "refused: no key at secrets/service-account-autobot-agent.json yet"
    )


# --- the hosts, through the real client ---------------------------------------


class Response:
    def __init__(
        self,
        status: int,
        data: object,
        content: bytes = b"",
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status
        self.data = data
        self.content = content
        self.headers = headers or {}

    def json(self) -> object:
        if self.data is None:
            raise ValueError("no JSON")
        return self.data


class Session:
    """Answers each request from a list, and keeps what was asked."""

    def __init__(self, *answers: Response | Exception) -> None:
        self.answers = list(answers)
        self.requests: list[dict[str, Any]] = []

    def request(self, method: str, url: str, **kwargs: Any) -> Response:
        self.requests.append({"method": method, "url": url, **kwargs})
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def rest_store(
    *answers: Response | Exception, buckets: list[str]
) -> tuple[GcsListStore, Session]:
    session = Session(*answers)
    cloud = RestGoogleCloud(config(gcp={"buckets": buckets}).gcp, session)
    return GcsListStore(cloud, BUCKET, PREFIX, WallClock()), session


def test_the_storage_host_is_admitted_only_once_a_bucket_is_listed() -> None:
    without = needs.allowed_hosts(config().gcp)
    listed = needs.allowed_hosts(config(gcp={"buckets": [BUCKET]}).gcp)

    assert "storage.googleapis.com" not in without
    assert listed - without == {"storage.googleapis.com"}
    # The sign-in host is the one other host, and it is Google's library that
    # goes there, not a call of autobot's.
    assert needs.TOKEN_HOST == "oauth2.googleapis.com"
    for host in listed:
        assert host.endswith(".googleapis.com"), host
    for host in ("speech.googleapis.com", "texttospeech.googleapis.com", "example.com"):
        assert host not in listed


def test_without_a_listed_bucket_the_store_is_refused_and_nothing_is_sent() -> None:
    store, session = rest_store(buckets=[])

    for call in (
        store.names,
        lambda: store.create("camping"),
        lambda: store.add("camping", "tent"),
        lambda: store.remove("camping", "tent"),
        lambda: store.items("camping"),
    ):
        assert failed(call) == (
            "refused: storage.googleapis.com is not a Google Cloud API autobot uses"
        )
    assert session.requests == []


def test_a_host_that_is_not_storage_is_refused_before_any_request() -> None:
    session = Session()
    cloud = RestGoogleCloud(config(gcp={"buckets": [BUCKET]}).gcp, session)

    for url in (
        "https://example.com/storage/v1/b/autobot-lists/o",
        "https://storage.googleapis.com.example.com/storage/v1/b/autobot-lists/o",
        "https://speech.googleapis.com/v1/speech:recognize",
        "https://oauth2.googleapis.com.example.com/token",
        "http://storage.googleapis.com/storage/v1/b/autobot-lists/o",
    ):
        with pytest.raises(GcpError) as raised:
            cloud._send("GET", url)
        assert str(raised.value).startswith("refused: ")
        assert "is not a Google Cloud API autobot uses" in str(raised.value)
    assert session.requests == []


def test_with_the_bucket_listed_the_store_asks_only_the_storage_host() -> None:
    body = json.dumps({"name": "Camping", "items": []}).encode()
    store, session = rest_store(
        Response(200, {"generation": "1"}),
        Response(200, None, body, {"x-goog-generation": "1"}),
        Response(200, {"generation": "2"}),
        Response(200, {"items": [{"name": "lists/camping.json"}]}),
        Response(200, None, body, {"x-goog-generation": "2"}),
        buckets=[BUCKET],
    )

    store.create("Camping")
    store.add("camping", "tent")
    assert store.names() == ("Camping",)

    assert len(session.requests) == 5
    for request in session.requests:
        parts = urlsplit(request["url"])
        assert (parts.scheme, parts.hostname) == ("https", "storage.googleapis.com")
    # The writes are conditional: the making on 0, the add on what it read.
    writes = [request for request in session.requests if request["method"] == "POST"]
    assert [write["params"]["ifGenerationMatch"] for write in writes] == ["0", "1"]
    assert [write["params"]["name"] for write in writes] == ["lists/camping.json"] * 2
    sent = json.loads(writes[1]["data"])
    assert sent == {
        "name": "Camping",
        "items": [{"text": "tent", "added": MOMENT}],
        "changed": MOMENT,
    }


def test_no_failure_of_the_real_client_puts_an_address_or_a_token_in_the_line() -> None:
    address = (
        "https://storage.googleapis.com/upload/storage/v1/b/autobot-lists/o"
        "?uploadType=media&name=lists/camping.json&ifGenerationMatch=3"
    )
    failures: tuple[Callable[[], Response | Exception], ...] = (
        lambda: Response(403, {"error": {"message": "Permission denied"}}),
        lambda: Response(500, None),
        lambda: ConnectionError(
            "HTTPSConnectionPool(host='storage.googleapis.com', port=443): Max "
            "retries exceeded with url: /upload/storage/v1/b/autobot-lists/o"
            f"?name=lists/camping.json&access_token=ya29.secret (Caused by {address})"
        ),
    )
    attempts: tuple[Callable[[GcsListStore], object], ...] = (
        lambda store: store.names(),
        lambda store: store.create("camping"),
        lambda store: store.add("camping", "tent"),
        lambda store: store.remove("camping", "tent"),
        lambda store: store.items("camping"),
    )
    for failure in failures:
        for attempt in attempts:
            store, session = rest_store(failure(), buckets=[BUCKET])
            line = failed(partial(attempt, store))
            assert "storage.googleapis.com" in line
            assert len(session.requests) == 1


def test_a_conflict_from_the_real_client_is_a_made_list_or_the_one_line() -> None:
    lost = Response(412, {"error": {"message": "conditionNotMet"}})
    store, _ = rest_store(lost, buckets=[BUCKET])
    assert "already exists" in failed(lambda: store.create("Camping"))

    body = json.dumps({"name": "Camping", "items": []}).encode()
    read = Response(200, None, body, {"x-goog-generation": "4"})
    store, session = rest_store(read, lost, read, lost, buckets=[BUCKET])
    assert failed(lambda: store.add("camping", "tent")) == (
        "the list 'camping' changed while it was written; try again"
    )
    assert len(session.requests) == 4


# --- the bucket gate in the skill ---------------------------------------------


def gated(tmp_path: Path, **extra: Any) -> ToolContext:
    kitchen = seeded()
    return ToolContext(
        config=config(**extra),
        repo=tmp_path,
        wall_clock=WallClock(),
        kitchen=lambda: kitchen,
    )


def test_with_no_bucket_list_lists_gives_only_shopping(tmp_path: Path) -> None:
    context = gated(tmp_path)
    assert context.config.skill("lists").bucket == ""

    assert json.loads(context.lists().list_lists()) == {"lists": ["shopping"]}


def test_with_no_bucket_every_other_list_answers_the_one_line(tmp_path: Path) -> None:
    skill = gated(tmp_path).lists()

    with pytest.raises(ListError) as raised:
        skill.create_list("camping")
    assert str(raised.value) == "no lists bucket is set; only the shopping list works"
    for call in (
        lambda: skill.create_list("camping"),
        lambda: skill.add_item("camping", "tent"),
        lambda: skill.remove_item("camping", "tent"),
        lambda: skill.read_list("camping"),
    ):
        assert failed(call) == "no lists bucket is set; only the shopping list works"
    # No local store stands in for the bucket: nothing was kept anywhere.
    assert json.loads(skill.list_lists()) == {"lists": ["shopping"]}
    assert not (tmp_path / "run").exists()


def test_with_no_bucket_the_shopping_list_still_works(tmp_path: Path) -> None:
    skill = gated(tmp_path).lists()

    assert skill.add_item("shopping", "milk") == "Added milk to the shopping list."
    skill.add_item("the Shopping List", "eggs")
    assert json.loads(skill.read_list("shopping")) == {
        "list": "shopping",
        "items": ["milk", "eggs"],
    }
    assert skill.remove_item("shopping", "Milk.") == (
        "Removed Milk from the shopping list."
    )
    assert json.loads(skill.read_list("the shopping list"))["items"] == ["eggs"]
    # The shopping list never leaves the NUC, so it is not counted (TK-11).
    assert not (tmp_path / "run").exists()


def test_with_a_bucket_the_store_is_reached_only_when_a_list_is_used(
    tmp_path: Path, cloud: FakeGoogleCloud
) -> None:
    asked: list[tuple[Config, Path]] = []

    def connect(config: Config, repo: Path) -> GoogleCloud:
        asked.append((config, repo))
        return cloud

    context = gated(
        tmp_path,
        gcp={"buckets": [BUCKET]},
        skills=[{"name": "lists", "bucket": BUCKET, "prefix": "notes/"}],
    )
    context.connect = connect
    skill = context.lists()
    skill.add_item("shopping", "milk")
    assert asked == [] and cloud.calls == []

    assert skill.create_list("the Camping list") == "Made the camping list."
    skill.add_item("camping", "tent")

    # One connection, as the service account, for the whole process.
    assert asked == [(context.config, tmp_path)]
    assert held(cloud, (BUCKET, "notes/camping.json"))["name"] == "Camping"
    assert json.loads(skill.read_list("Camping")) == {
        "list": "camping",
        "items": ["tent"],
    }
    assert json.loads(skill.list_lists()) == {"lists": ["shopping", "Camping"]}


def test_with_a_bucket_and_no_way_to_connect_a_list_fails_in_one_line(
    tmp_path: Path,
) -> None:
    context = gated(
        tmp_path,
        gcp={"buckets": [BUCKET]},
        skills=[{"name": "lists", "bucket": BUCKET}],
    )
    skill = context.lists()

    assert failed(lambda: skill.create_list("camping")) == (
        "this face was given no way to reach Google Cloud"
    )
    assert skill.add_item("shopping", "milk") == "Added milk to the shopping list."
