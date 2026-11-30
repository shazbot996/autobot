"""The deck's dispatch, its checks and its port (DK-4, DK-12, DK-37): no port is opened."""

from __future__ import annotations

import json
import tomllib
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from autobot.config import Config, DeviceConfig, parse_config
from autobot.daemon import tls
from autobot.daemon.devices import Admitted, DeviceGate, Refused
from autobot.daemon.tls import (
    IP_ADDR,
    CertificateMissing,
    bind_addresses,
    lan_addresses,
    parse_addresses,
    serve,
)
from autobot.daemon.web import STATIC_DIR, DeckApp, Response
from autobot.daemon.websocket import WebSocketConnection, accept_key

PORT = 8443
LAN = "192.168.86.20"
TABLET = "192.168.86.31"
STRANGER = "192.168.86.99"
TABLET_MAC = "aa:bb:cc:dd:ee:ff"
STRANGER_MAC = "de:ad:be:ef:00:01"
HOST = {"Host": f"branch.local:{PORT}"}
ORIGIN = f"https://branch.local:{PORT}"
CSP_VALUE = "default-src 'self'"
# The key of RFC 6455's own example, and its answer.
NONCE = "dGhlIHNhbXBsZSBub25jZQ=="
ACCEPT = "s3pPLMBiTxaQ9kYGzzhZRbK+xOo="

CONFIG = f"""
[audio]
input_device = "pipewire"
output_device = "pipewire"

[[wake_phrases]]
phrase = "autobot"
kind = "text_match"
target = "ack"

[[devices]]
mac = "{TABLET_MAC}"
label = "the tablet"
person = "Sam"
"""

PAGE = (
    "<!doctype html>\n<body data-rate={{sample_rate}} data-frame={{frame_samples}}>\n"
)
PNG = b"\x89PNG\r\n\x1a\n-not-really"


def config() -> Config:
    return parse_config(tomllib.loads(CONFIG))


TABLET_DEVICE = config().devices[0]
SESSION = TABLET_DEVICE.key


class FakeGate:
    """A gate that admits the tablet and the NUC's own addresses, and refuses every other."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, str]] = []

    def check(self, peer_address: str, user_agent: str = "") -> Admitted | Refused:
        self.asked.append((peer_address, user_agent))
        if peer_address in (TABLET, LAN, "127.0.0.1"):
            return Admitted(TABLET_DEVICE)
        return Refused("deadbeef0001")


class FakeNeighbours:
    """An address-to-MAC table a test fills in."""

    def __init__(self, **table: str) -> None:
        self.table = table

    def mac_of(self, address: str) -> str | None:
        return self.table.get(address)


class FakeClock:
    """A clock that moves a quarter of a second each time it is read."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        self.now += 0.25
        return self.now


def static_dir(root: Path) -> Path:
    """A tiny static directory: the tests never depend on the real page."""
    static = root / "static"
    (static / "fonts").mkdir(parents=True)
    (static / "index.html").write_text(PAGE, encoding="utf-8")
    (static / "deck.js").write_text("'use strict';\n", encoding="utf-8")
    (static / "deck.css").write_text("body { margin: 0 }\n", encoding="utf-8")
    (static / "notes.txt").write_text("not served\n", encoding="utf-8")
    (static / "fonts" / "michroma.woff2").write_bytes(b"wOF2-font")
    (static / "fonts" / "x.txt").write_text("a licence\n", encoding="utf-8")
    # What a traversal would reach for, beside the static directory.
    (root / "web.py").write_text("secret = 1\n", encoding="utf-8")
    return static


class Deck:
    """The deck's app on fakes, with a scratch directory and a status."""

    def __init__(self, root: Path, gate: Any = None) -> None:
        self.log: list[str] = []
        self.gate = gate if gate is not None else FakeGate()
        self.scratch_dir = root / "scratch"
        self.scratch_dir.mkdir(parents=True)
        (self.scratch_dir / "sky.png").write_bytes(PNG)
        (self.scratch_dir / "notes.txt").write_text("no image\n", encoding="utf-8")
        self.scratch_asked: list[tuple[str, str]] = []
        self.app = DeckApp(
            config=config(),
            gate=self.gate,
            addresses=[LAN],
            static=static_dir(root),
            status=lambda: {"sessions": ["room"], "devices": [SESSION]},
            scratch=self._scratch,
            log=self.log.append,
            clock=FakeClock(),
        )
        self.answers: list[Response] = []

    def _scratch(self, session: str, name: str) -> Path | None:
        self.scratch_asked.append((session, name))
        if name == "nowhere.png":
            return None
        return self.scratch_dir / name

    def request(
        self,
        method: str,
        path: str,
        headers: Mapping[str, str] | None = None,
        peer: str = TABLET,
    ) -> Response:
        answer = self.app.handle(method, path, {**HOST, **(headers or {})}, b"", peer)
        self.answers.append(answer)
        return answer

    def get(
        self,
        path: str = "/",
        headers: Mapping[str, str] | None = None,
        peer: str = TABLET,
    ) -> Response:
        return self.request("GET", path, headers, peer)

    def upgrade(
        self, headers: Mapping[str, str] | None = None, peer: str = TABLET
    ) -> Response:
        asked = {
            "Upgrade": "websocket",
            "Connection": "Upgrade",
            "Origin": ORIGIN,
            "Sec-WebSocket-Key": NONCE,
            "Sec-WebSocket-Version": "13",
        }
        asked.update(headers or {})
        return self.get("/ws", asked, peer)


@pytest.fixture
def deck(tmp_path: Path) -> Deck:
    return Deck(tmp_path)


def header(response: Response, name: str) -> str:
    return dict(response.headers).get(name, "")


# --- Host and Origin (DK-37) ----------------------------------------------------


def test_a_wrong_host_is_403_before_the_gate_is_asked(deck: Deck) -> None:
    for host in ("evil.example:8443", "branch.local", "branch.local:8444", ""):
        answer = deck.app.handle("GET", "/", {"Host": host}, b"", TABLET)
        assert answer.status == 403
        assert header(answer, "Content-Security-Policy") == CSP_VALUE
    assert deck.app.handle("GET", "/", {}, b"", TABLET).status == 403
    assert deck.gate.asked == []


def test_every_name_of_the_deck_on_its_port_is_a_host(deck: Deck) -> None:
    for name in ("branch.local", "BRANCH.LAN", LAN, "127.0.0.1", "localhost"):
        answer = deck.app.handle("GET", "/", {"host": f"{name}:{PORT}"}, b"", TABLET)
        assert answer.status == 200, name


def test_an_upgrade_with_a_wrong_origin_is_403(deck: Deck) -> None:
    for origin in (
        "https://evil.example",
        f"http://branch.local:{PORT}",
        "https://branch.local",
        "",
    ):
        assert deck.upgrade({"Origin": origin}).status == 403
    assert deck.gate.asked == []
    assert deck.upgrade({"Origin": f"https://{LAN}:{PORT}"}).status == 101


def test_a_post_to_any_path_is_405_and_403_without_the_origin(deck: Deck) -> None:
    for path in ("/", "/ws", "/status", "/static/deck.js", "/nowhere"):
        refused = deck.request("POST", path)
        assert refused.status == 403
        answer = deck.request("POST", path, {"Origin": ORIGIN})
        assert answer.status == 405
        assert header(answer, "Allow") == "GET"
    for method in ("PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"):
        assert deck.request(method, "/", {"Origin": ORIGIN}).status == 405


# --- the device gate (DK-8) -----------------------------------------------------


def test_the_page_from_a_listed_device_is_200_with_the_csp_and_no_cookie(
    deck: Deck,
) -> None:
    answer = deck.get("/", {"User-Agent": "Chrome on a tablet"})
    assert answer.status == 200
    assert header(answer, "Content-Type") == "text/html; charset=utf-8"
    assert header(answer, "Content-Security-Policy") == CSP_VALUE
    assert header(answer, "Cache-Control") == "no-store"
    assert "Set-Cookie" not in dict(answer.headers)
    assert answer.device is None
    assert deck.gate.asked == [(TABLET, "Chrome on a tablet")]


def test_the_page_is_told_the_listeners_frame_shape(deck: Deck) -> None:
    # 80 ms at 16 kHz is 1,280 samples.
    page = deck.get("/").body.decode("utf-8")
    assert "data-rate=16000" in page
    assert "data-frame=1280" in page
    assert "{{" not in page


def test_an_unlisted_device_gets_the_refusal_page_naming_its_mac(deck: Deck) -> None:
    for path in ("/", "/static/deck.js", "/status", f"/s/{SESSION}/sky.png"):
        answer = deck.get(path, peer=STRANGER)
        assert answer.status == 403
        assert header(answer, "Content-Type") == "text/html; charset=utf-8"
        assert header(answer, "Content-Security-Policy") == CSP_VALUE
        page = answer.body.decode("utf-8")
        assert "This device is not approved" in page
        assert STRANGER_MAC in page
    assert deck.upgrade(peer=STRANGER).status == 403


def test_the_real_gate_admits_by_the_neighbour_table(tmp_path: Path) -> None:
    neighbours = FakeNeighbours(
        **{TABLET: "aabbccddeeff", STRANGER: "deadbeef0001"},
    )
    gate = DeviceGate(config(), neighbours, clock=lambda: 100.0)
    deck = Deck(tmp_path, gate)
    assert deck.get("/").status == 200
    refused = deck.get("/", {"User-Agent": "A phone"}, peer=STRANGER)
    assert refused.status == 403
    assert STRANGER_MAC in refused.body.decode("utf-8")
    nobody = deck.get("/", peer="192.168.86.200")
    assert "unknown" in nobody.body.decode("utf-8")
    assert [(seen.mac, seen.agent) for seen in gate.seen] == [
        ("unknown", ""),
        ("deadbeef0001", "A phone"),
    ]
    upgraded = deck.upgrade()
    assert upgraded.status == 101
    assert upgraded.device == DeviceConfig(
        mac=TABLET_MAC, label="the tablet", person="Sam"
    )


# --- the page's files -----------------------------------------------------------


def test_the_static_files_are_served_with_their_types(deck: Deck) -> None:
    for path, content_type, body in (
        ("/static/deck.js", "text/javascript; charset=utf-8", b"'use strict';\n"),
        ("/static/deck.css", "text/css; charset=utf-8", b"body { margin: 0 }\n"),
        ("/static/index.html", "text/html; charset=utf-8", PAGE.encode()),
        ("/static/fonts/michroma.woff2", "font/woff2", b"wOF2-font"),
    ):
        answer = deck.get(path)
        assert answer.status == 200, path
        assert header(answer, "Content-Type") == content_type
        assert answer.body == body
        assert header(answer, "Content-Security-Policy") == CSP_VALUE


def test_nothing_but_the_pages_files_is_served(deck: Deck) -> None:
    for path in (
        "/static/../web.py",
        "/static/fonts/../../web.py",
        "/static/fonts/../deck.js",
        "/static/%2e%2e/web.py",
        "/static//etc/passwd.js",
        "/static/fonts/x.txt",
        "/static/notes.txt",
        "/static/fonts",
        "/static/fonts/",
        "/static/",
        "/static/missing.js",
        "/static/fonts/fonts/michroma.woff2",
        "/static/.js",
        "/static\\deck.js",
        "/nowhere",
        "/index.html",
    ):
        answer = deck.get(path)
        assert answer.status == 404, path
        assert b"secret" not in answer.body


def test_a_link_out_of_the_static_directory_is_not_followed(tmp_path: Path) -> None:
    deck = Deck(tmp_path)
    (tmp_path / "static" / "leak.js").symlink_to(tmp_path / "web.py")
    assert deck.get("/static/leak.js").status == 404


def test_the_default_static_directory_is_the_decks_own() -> None:
    assert STATIC_DIR.name == "static"
    assert STATIC_DIR.parent.name == "deck"
    assert STATIC_DIR.parent.parent.name == "autobot"


# --- a session's scratch images (DK-31) -----------------------------------------


def test_a_scratch_image_is_served_to_the_device_that_owns_the_session(
    deck: Deck,
) -> None:
    answer = deck.get(f"/s/{SESSION}/sky.png")
    assert answer.status == 200
    assert header(answer, "Content-Type") == "image/png"
    assert answer.body == PNG
    assert deck.scratch_asked == [(SESSION, "sky.png")]


def test_a_scratch_image_of_another_session_is_404(deck: Deck) -> None:
    for session in ("room", "112233445566", ""):
        assert deck.get(f"/s/{session}/sky.png").status == 404
    assert deck.scratch_asked == []


def test_a_scratch_path_that_is_no_image_is_404(deck: Deck) -> None:
    for name in (
        "nowhere.png",
        "missing.png",
        "notes.txt",
        "../sky.png",
        "deep/sky.png",
        ".png",
        "",
    ):
        assert deck.get(f"/s/{SESSION}/{name}").status == 404, name
    assert deck.get(f"/s/{SESSION}").status == 404
    # Only a plain image name ever reaches the scratch directory.
    assert deck.scratch_asked == [(SESSION, "nowhere.png"), (SESSION, "missing.png")]


def test_each_image_type_is_served_as_itself(deck: Deck) -> None:
    for name, content_type in (
        ("a.jpg", "image/jpeg"),
        ("a.jpeg", "image/jpeg"),
        ("a.gif", "image/gif"),
        ("a.webp", "image/webp"),
        ("a.svg", "image/svg+xml"),
        ("A.PNG", "image/png"),
    ):
        (deck.scratch_dir / name).write_bytes(b"image")
        answer = deck.get(f"/s/{SESSION}/{name}")
        assert answer.status == 200, name
        assert header(answer, "Content-Type") == content_type


# --- the WebSocket upgrade (DK-15) ----------------------------------------------


def test_the_upgrade_is_answered_101_with_the_handshake_and_the_device(
    deck: Deck,
) -> None:
    answer = deck.upgrade()
    assert answer.status == 101
    assert header(answer, "Upgrade") == "websocket"
    assert header(answer, "Connection") == "Upgrade"
    assert header(answer, "Sec-WebSocket-Accept") == ACCEPT == accept_key(NONCE)
    assert header(answer, "Content-Security-Policy") == CSP_VALUE
    assert answer.body == b""
    assert answer.device == TABLET_DEVICE


def test_a_bad_upgrade_is_400(deck: Deck) -> None:
    for headers in (
        {"Sec-WebSocket-Key": ""},
        {"Sec-WebSocket-Key": "not base64!"},
        {"Sec-WebSocket-Key": "c2hvcnQ="},
        {"Sec-WebSocket-Version": "8"},
        {"Sec-WebSocket-Version": ""},
    ):
        answer = deck.upgrade(headers)
        assert answer.status == 400, headers
        assert answer.device is None
    # The socket's path without an upgrade opens nothing.
    assert deck.get("/ws").status == 400


# --- the status, for the NUC itself ---------------------------------------------


def test_the_status_is_json_on_loopback_and_404_from_the_lan(deck: Deck) -> None:
    assert deck.get("/status").status == 404
    assert deck.get("/status", peer=LAN).status == 404
    for peer in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
        gate = DeviceGate(config(), FakeNeighbours())
        local = Deck(deck.scratch_dir / peer.replace(":", "_"), gate)
        answer = local.get("/status", {"Host": f"127.0.0.1:{PORT}"}, peer=peer)
        assert answer.status == 200, peer
        assert header(answer, "Content-Type") == "application/json; charset=utf-8"
        assert json.loads(answer.body) == {"sessions": ["room"], "devices": [SESSION]}


def test_a_status_that_fails_is_500_and_says_nothing_of_why(tmp_path: Path) -> None:
    def broken() -> Mapping[str, Any]:
        raise RuntimeError("the secret reason")

    log: list[str] = []
    app = DeckApp(
        config=config(),
        gate=FakeGate(),
        addresses=[LAN],
        static=static_dir(tmp_path),
        status=broken,
        log=log.append,
    )
    answer = app.handle("GET", "/status", HOST, b"", "127.0.0.1")
    assert answer.status == 500
    assert b"secret" not in answer.body
    assert header(answer, "Content-Security-Policy") == CSP_VALUE
    assert len(log) == 1 and log[0].startswith("GET /status 500 ")


# --- every response, and the log (DK-12, DK-36) ---------------------------------


def test_no_response_ever_carries_a_cookie_or_a_cors_header(deck: Deck) -> None:
    deck.get("/")
    deck.get("/", peer=STRANGER)
    deck.get("/static/deck.js")
    deck.get("/static/fonts/michroma.woff2")
    deck.get(f"/s/{SESSION}/sky.png")
    deck.get("/status", peer="127.0.0.1")
    deck.get("/status")
    deck.get("/nowhere")
    deck.get("/ws")
    deck.upgrade()
    deck.upgrade({"Origin": "https://evil.example"})
    deck.request("POST", "/", {"Origin": ORIGIN})
    deck.request("OPTIONS", "/", {"Origin": ORIGIN})
    deck.request("OPTIONS", "/", {"Origin": "https://evil.example"})
    deck.answers.append(deck.app.handle("GET", "/", {"Host": "evil"}, b"", TABLET))
    deck.answers.append(deck.app.refuse("POST", "/", 413, "too large", TABLET))
    assert {answer.status for answer in deck.answers} == {
        101,
        200,
        400,
        403,
        404,
        405,
        413,
    }
    for answer in deck.answers:
        names = [name.lower() for name, _ in answer.headers]
        assert "set-cookie" not in names
        assert not [name for name in names if name.startswith("access-control-")]
        assert names.count("content-security-policy") == 1
        assert header(answer, "Content-Security-Policy") == CSP_VALUE


def test_each_request_leaves_one_line_with_the_path_and_nothing_else(
    deck: Deck,
) -> None:
    deck.get(
        "/?who=sam&word=hello",
        {"User-Agent": "Chrome", "Cookie": "crumb=1", "X-Secret": "hidden"},
    )
    deck.get("/static/deck.js?v=2#top")
    deck.request("POST", "/ws?token=abc", {"Origin": ORIGIN})
    deck.app.handle("GET", "/?q=1", {"Host": "evil"}, b"a body", TABLET)
    deck.app.refuse("POST", "/big?x=1", 413, "too large", TABLET)
    assert deck.log == [
        "GET / 200 0.250",
        "GET /static/deck.js 200 0.250",
        "POST /ws 405 0.250",
        "GET / 403 0.250",
        "POST /big 413 0.000",
    ]
    logged = "\n".join(deck.log)
    for hidden in ("sam", "hello", "Chrome", "crumb", "hidden", "abc", "a body", "?"):
        assert hidden not in logged


# --- the port: the LAN addresses and the certificate (DK-37, DK-38) --------------

IP_ADDR_OUTPUT = json.dumps(
    [
        {
            "ifname": "lo",
            "addr_info": [
                {"family": "inet", "local": "127.0.0.1", "scope": "host"},
                {"family": "inet6", "local": "::1", "scope": "host"},
            ],
        },
        {
            "ifname": "eno1",
            "addr_info": [
                {"family": "inet", "local": LAN, "scope": "global"},
                {"family": "inet6", "local": "fd00::20", "scope": "global"},
                {"family": "inet6", "local": "fe80::1", "scope": "link"},
            ],
        },
        {
            "ifname": "wlp2s0",
            "addr_info": [
                {"family": "inet", "local": "192.168.86.21", "scope": "global"},
                {"family": "inet", "local": LAN, "scope": "global"},
                {"family": "inet", "local": "169.254.3.4", "scope": "link"},
                {"family": "inet", "local": "0.0.0.0", "scope": "global"},
                {"family": "inet", "local": "127.0.0.2", "scope": "global"},
                {"family": "inet", "local": "not an address", "scope": "global"},
                {"family": "inet", "scope": "global"},
                "nonsense",
            ],
        },
        {
            "ifname": "docker0",
            "addr_info": [{"family": "inet", "local": "172.17.0.1", "scope": "global"}],
        },
        {"ifname": "eno2"},
        "nonsense",
    ]
)


def test_the_lan_addresses_are_the_global_ipv4_ones() -> None:
    asked: list[Sequence[str]] = []

    def run(argv: Sequence[str]) -> str:
        asked.append(tuple(argv))
        return IP_ADDR_OUTPUT

    assert lan_addresses(run) == [LAN, "192.168.86.21"]
    assert asked == [IP_ADDR] == [("ip", "-json", "addr", "show")]


def test_output_that_is_not_ips_json_is_an_error_and_never_a_guess() -> None:
    assert parse_addresses("") == []
    assert parse_addresses("[]") == []
    with pytest.raises(ValueError):
        parse_addresses("2: eno1    inet 192.168.86.20/24")
    with pytest.raises(ValueError):
        parse_addresses('{"ifname": "eno1"}')


def test_the_bind_is_each_lan_address_and_loopback_never_every_interface() -> None:
    assert bind_addresses([LAN]) == (LAN, "127.0.0.1")
    assert bind_addresses([]) == ("127.0.0.1",)
    assert bind_addresses([LAN, "127.0.0.1", LAN]) == (LAN, "127.0.0.1")
    for everything in ("0.0.0.0", "", "::"):
        with pytest.raises(ValueError):
            bind_addresses([LAN, everything])


def test_no_certificate_refuses_before_anything_is_bound(
    deck: Deck, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_server(*args: object, **kwargs: object) -> None:
        raise AssertionError("a port was about to be opened")

    monkeypatch.setattr(tls, "_Server", no_server)
    handed: list[tuple[WebSocketConnection, DeviceConfig]] = []

    def on_socket(connection: WebSocketConnection, device: DeviceConfig) -> None:
        handed.append((connection, device))

    cert_dir = tmp_path / "cert"
    cert_dir.mkdir()
    with pytest.raises(CertificateMissing) as missing:
        serve(deck.app, config(), [LAN], on_socket, cert_dir=cert_dir)
    assert str(missing.value) == "no deck certificate: run 'make deck-cert' first"
    # One of the two files is not enough.
    (cert_dir / "server.crt").write_text("", encoding="utf-8")
    with pytest.raises(CertificateMissing):
        serve(deck.app, config(), [LAN], on_socket, cert_dir=cert_dir)
    assert handed == []
