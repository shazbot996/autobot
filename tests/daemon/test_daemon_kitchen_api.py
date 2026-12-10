"""The kitchen API's door and its reads (KW-3 to KW-5, KW-9): `DeckApp.handle`, no port."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from daemon_fakes import (
    JSON_HEADERS,
    KITCHEN_ORIGIN,
    STRANGER_PEER,
    KitchenBench,
)

from kitchen.kitchen_fakes import MONDAY

WEEK = MONDAY.isoformat()
TUESDAY = "2026-12-08"


@pytest.fixture
def bench(tmp_path: Path) -> KitchenBench:
    return KitchenBench(tmp_path)


def body_of(answer: object) -> dict[str, object]:
    data = json.loads(getattr(answer, "body", b"{}"))
    assert isinstance(data, dict)
    return data


# --- the amendment to the dispatch (KW-3, KW-4) -------------------------------------


def test_a_post_needs_the_decks_own_origin_then_the_gate(bench: KitchenBench) -> None:
    body = json.dumps({"start_date": WEEK}).encode()
    typed = {"Content-Type": "application/json"}
    assert bench.request("POST", "/kitchen/api/weeks", typed, body).status == 403
    elsewhere = {**typed, "Origin": "https://example.com"}
    assert bench.request("POST", "/kitchen/api/weeks", elsewhere, body).status == 403
    # With the origin, a device that is not on the list gets the refusal page.
    refused = bench.request(
        "POST", "/kitchen/api/weeks", JSON_HEADERS, body, STRANGER_PEER
    )
    assert refused.status == 403 and b"approved" in refused.body
    assert dict(refused.headers)["Content-Type"].startswith("text/html")
    assert bench.raw.list_weeks() == ()
    assert bench.request("POST", "/kitchen/api/weeks", JSON_HEADERS, body).status == 200
    assert bench.raw.list_weeks() == (MONDAY,)


def test_every_other_method_and_every_other_path_stays_405(bench: KitchenBench) -> None:
    origin = {"Origin": KITCHEN_ORIGIN}
    for method in ("PUT", "PATCH", "DELETE", "OPTIONS"):
        answer = bench.request(method, "/kitchen/api/weeks", origin)
        assert answer.status == 405, method
    for path in ("/status", "/", "/kitchen/", "/kitchen/events", "/kitchen/apix"):
        answer = bench.request("POST", path, JSON_HEADERS, b"{}")
        assert answer.status == 405, path
        assert b"POST on /kitchen/api/" in answer.body
    assert bench.request("POST", "/status", {}, b"{}").status == 403


def test_a_body_that_is_not_a_json_object_is_refused(bench: KitchenBench) -> None:
    def post(body: bytes, **headers: str) -> tuple[int, str]:
        answer = bench.request(
            "POST", "/kitchen/api/weeks", {**JSON_HEADERS, **headers}, body
        )
        return answer.status, str(body_of(answer).get("error", ""))

    assert post(b"{}", **{"Content-Type": "text/plain"})[0] == 415
    assert post(b"{}", **{"Content-Type": "application/json; charset=utf-8"})[0] == 400
    status, line = post(b'{"start_date": "' + b"x" * 65 * 1024 + b'"}')
    assert status == 400 and "over 65536 bytes" in line
    assert post(b"not json") == (400, "the request body is not JSON")
    assert post(b"[1, 2]") == (400, "the request body is not a JSON object")
    assert post(b"{}", **{"X-Kitchen-Surface": "phone"}) == (
        400,
        "X-Kitchen-Surface is web or display",
    )
    assert bench.journal()[-1].name == "import_seed"


def test_every_answer_is_json_that_is_never_kept(bench: KitchenBench) -> None:
    answer = bench.request("GET", "/kitchen/api/household")
    headers = dict(answer.headers)
    assert headers["Content-Type"] == "application/json; charset=utf-8"
    assert headers["Cache-Control"] == "no-store"
    assert headers["Content-Security-Policy"] == "default-src 'self'"
    assert "Set-Cookie" not in headers and "Access-Control-Allow-Origin" not in headers


def test_a_daemon_without_a_kitchen_answers_404(tmp_path: Path) -> None:
    bench = KitchenBench(tmp_path)
    bench.app._kitchen = None
    assert bench.request("GET", "/kitchen/api/household").status == 404
    assert bench.request("GET", "/kitchen/events").status == 404


def test_each_request_leaves_one_line_without_its_query(bench: KitchenBench) -> None:
    bench.request("GET", "/kitchen/api/recipes?name=Chicken+tacos")
    assert bench.logged[-1].startswith("GET /kitchen/api/recipes 200 ")


# --- the reads (KW-5) ---------------------------------------------------------------


def test_the_collections_come_with_their_versions(bench: KitchenBench) -> None:
    status, household = bench.get("household")
    assert status == 200 and household["version"] == 1
    assert household["household"]["owner"] == "Marta"
    for name, key in (
        ("people", "people"),
        ("ingredients", "ingredients"),
        ("recipes", "recipes"),
        ("pantry", "pantry"),
    ):
        status, answered = bench.get(name)
        assert status == 200 and answered["version"] == 1, name
        assert isinstance(answered[key], list) and answered[key], name


def test_people_say_whether_a_device_is_theirs_and_nothing_of_it(
    tmp_path: Path,
) -> None:
    bench = KitchenBench(tmp_path)
    # The fixture's devices are Sam's and Alex's: nobody of this household.
    people = bench.get("people")[1]["people"]
    assert {person["display_name"]: person["has_device"] for person in people} == {
        "Marta": False,
        "Tobias": False,
        "Ines": False,
    }
    from daemon_fakes import make_config

    bench.api.reload(
        make_config('\n[[devices]]\nmac = "02:00:00:00:00:01"\nperson = "marta"\n')
    )
    answered = bench.get("people")[1]
    assert [p["has_device"] for p in answered["people"]] == [True, False, False]
    text = json.dumps(answered)
    assert "02:00" not in text and "020000000001" not in text and "label" not in text


def test_one_recipe_by_name_and_scaled_by_servings(bench: KitchenBench) -> None:
    status, answered = bench.get("recipes?name=chicken%20tacos")
    assert status == 200 and answered["recipe"]["name"] == "Chicken tacos"
    assert answered["recipe"]["ingredients"][0]["qty"] == 1.5
    assert "servings" not in answered["recipe"]
    status, scaled = bench.get("recipes?name=Chicken+tacos&servings=8")
    assert scaled["recipe"]["servings"] == 8
    assert scaled["recipe"]["ingredients"][0]["qty"] == 3.0
    assert bench.get("recipes?name=Nothing")[0] == 404
    assert bench.get("recipes?servings=0")[0] == 400
    assert bench.get("recipes?servings=many")[0] == 400
    # Reading scaled changes nothing.
    assert bench.get("recipes")[1]["version"] == 1


def test_the_pantry_carries_each_items_status_and_age(bench: KitchenBench) -> None:
    pantry = bench.get("pantry")[1]["pantry"]
    cumin = next(item for item in pantry if item["ingredient"] == "cumin")
    assert cumin["status"]["tracked"] is True
    assert cumin["status"]["level"] == "half"
    assert cumin["status"]["age_days"] == 7
    assert {"person", "source", "at"} <= set(cumin["status"])


def test_the_weeks_and_the_week_that_holds_today(bench: KitchenBench) -> None:
    status, weeks = bench.get("weeks")
    assert (status, weeks) == (
        200,
        {"weeks": [], "current": WEEK, "next": "2026-12-14"},
    )
    status, missing = bench.get("weeks/current")
    assert status == 404
    assert missing == {
        "error": f"there is no week starting {WEEK}",
        "start_date": WEEK,
    }
    assert bench.post("weeks", {"start_date": WEEK})[0] == 200
    assert bench.get("weeks")[1]["weeks"] == [{"start_date": WEEK, "status": "draft"}]

    status, view = bench.get("weeks/current")
    assert status == 200 and view["start_date"] == WEEK == view["week"]["start_date"]
    assert (view["version"], view["previous"], view["next"]) == (
        1,
        "2026-11-30",
        "2026-12-14",
    )
    # 18:00 UTC is noon on Tuesday in Chicago, where the household lives.
    assert (view["today"], view["local_time"]) == (TUESDAY, "12:00")
    assert view["people"] == ["Marta", "Tobias", "Ines"]
    assert list(view["attendance"]) == [slot["date"] for slot in view["week"]["slots"]]
    assert view["attendance"][WEEK] == ["Marta", "Tobias"]
    assert set(view["shopping_list"]) == {"delivery", "produce"}
    assert view["ratings"] == []
    assert bench.get(f"weeks/{WEEK}")[1] == view


def test_the_weeks_ratings_are_the_ones_of_that_week(bench: KitchenBench) -> None:
    bench.post("weeks", {"start_date": WEEK})
    bench.post("recipes/Chicken%20tacos/rating", {"week": WEEK, "thumbs": "up"})
    bench.post(
        "recipes/Chicken%20tacos/rating", {"week": "2026-11-30", "thumbs": "down"}
    )
    (rating,) = bench.get("weeks/current")[1]["ratings"]
    assert (rating["recipe"], rating["thumbs"], rating["week"]) == (
        "Chicken tacos",
        "up",
        WEEK,
    )


def test_the_shopping_list_is_the_views(bench: KitchenBench) -> None:
    bench.post("weeks", {"start_date": WEEK})
    bench.post(
        f"weeks/{WEEK}/slot",
        {"date": TUESDAY, "kind": "cook", "recipe": "Lemon salmon with rice"},
    )
    bench.post(f"weeks/{WEEK}/extra", {"text": "parchment paper"})
    listed = bench.get("weeks/current")[1]["shopping_list"]
    lines = [*listed["delivery"], *listed["produce"]]
    assert {"name", "category", "is_produce", "quantities", "reasons"} <= set(lines[0])
    assert "parchment paper" in [line["name"] for line in listed["delivery"]]
    assert all(line["is_produce"] for line in listed["produce"])
    assert any("recipe" in line["reasons"] for line in lines)


def test_the_newest_journal_line_is_its_text_its_person_and_its_source(
    bench: KitchenBench,
) -> None:
    bench.post("weeks", {"start_date": WEEK})
    bench.post(f"weeks/{WEEK}/slot", {"date": TUESDAY, "kind": "eat_out"})
    status, newest = bench.get("journal/newest")
    assert status == 200
    assert newest == {"text": f"{TUESDAY}: eat out", "person": "Sam", "source": "web"}
    bench.post("pantry/observe", {"ingredient": "cumin", "level": "1/4"})
    newest = bench.get("journal/newest")[1]
    assert set(newest) == {"text", "person", "source"}
    assert newest["text"] == "cumin: a quarter"
    text = json.dumps(newest)
    assert "aa:bb" not in text and "aabbcc" not in text and "/" not in newest["text"]


def test_an_empty_journal_has_no_newest_line(tmp_path: Path) -> None:
    bench = KitchenBench(tmp_path)
    bench.raw.journal.clear()
    assert bench.get("journal/newest") == (200, {})


def test_bad_dates_unknown_paths_and_alternatives_of_no_week(
    bench: KitchenBench,
) -> None:
    assert bench.get("nothing") == (
        404,
        {"error": "no kitchen endpoint at /nothing"},
    )
    assert bench.get("weeks/someday")[0] == 400
    assert bench.get(f"weeks/{WEEK}/alternatives/tuesday")[0] == 400
    assert bench.get(f"weeks/{WEEK}/alternatives/{TUESDAY}?n=9")[0] == 400
    assert bench.get(f"weeks/{WEEK}/alternatives/{TUESDAY}?n=6")[0] == 400
    # A week that was never made has no candidates to give.
    assert bench.get(f"weeks/{WEEK}/alternatives/{TUESDAY}")[0] == 404
    # A path that only writes says so.
    answer = bench.request("GET", "/kitchen/api/undo")
    assert answer.status == 405 and dict(answer.headers)["Allow"] == "POST"


def test_the_gate_stands_before_every_kitchen_route(bench: KitchenBench) -> None:
    for path in (
        "/kitchen/",
        "/kitchen/display",
        "/kitchen/static/kitchen.css",
        "/kitchen/api/people",
        "/kitchen/api/journal/newest",
    ):
        refused = bench.request("GET", path, peer=STRANGER_PEER)
        assert refused.status == 403 and b"Marta" not in refused.body, path
    wrong_host = bench.app.handle(
        "GET",
        "/kitchen/api/people",
        {"Host": "evil.example:8443"},
        b"",
        "192.168.86.31",
    )
    assert wrong_host.status == 403


def test_the_alternatives_are_the_skills_candidates(bench: KitchenBench) -> None:
    assert bench.post("weeks", {"start_date": WEEK})[0] == 200
    status, answered = bench.get(f"weeks/{WEEK}/alternatives/{TUESDAY}?n=2")
    assert status == 200
    assert (answered["date"], answered["reason"]) == (TUESDAY, "")
    # Sam and Alex eat; nothing tagged for either is offered (KA-6).
    assert len(answered["alternatives"]) == 2
    assert set(answered["alternatives"][0]) == {
        "name",
        "cuisine_tags",
        "effort",
        "source",
        "rating",
        "notes",
    }
    assert (
        len(bench.get(f"weeks/{WEEK}/alternatives/{TUESDAY}")[1]["alternatives"]) == 3
    )
