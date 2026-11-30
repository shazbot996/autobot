"""`autobot_server.console.app`: the console's dispatch, its checks and its link (IC-2 to IC-5, IC-19)."""

from __future__ import annotations

import ast
import io
import json
import urllib.error
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from autobot_server.app import Response
from autobot_server.config import ServerSettings
from autobot_server.console import __main__ as console_main
from autobot_server.console.app import (
    STATIC_DIR,
    BadRequest,
    Call,
    ConsoleApp,
    json_answer,
)
from autobot_server.console.server_link import LinkError, Renewer, ServerLink
from autobot_server.console.sessions import Sessions
from autobot_server.console.store import StoreError
from autobot_server.contract import contract_dir
from autobot_server.job import NotReady
from tests.server_fakes import TOKEN, FakeClock, FakeReply, FakeServerLink

PORT = 8301
HOST = {"Host": f"127.0.0.1:{PORT}"}
ORIGIN = f"http://127.0.0.1:{PORT}"
CONSOLE_DIR = Path("server/src/autobot_server/console")

# Everything from the console itself; a WAV it was answered plays from a blob.
CSP_VALUE = "default-src 'self'; media-src 'self' blob:"


def body_of(response: Response) -> dict[str, Any]:
    assert isinstance(response.body, bytes)
    data = json.loads(response.body)
    assert isinstance(data, dict)
    return data


def header(response: Response, name: str) -> str:
    return dict(response.headers).get(name, "")


class Page:
    """The console's app on fakes, with a route that reads and one that changes."""

    def __init__(self) -> None:
        self.log: list[str] = []
        self.changed: list[dict[str, Any]] = []
        self.sessions = Sessions()
        self.error: Exception | None = None
        self.app = ConsoleApp(
            PORT,
            get={"/api/thing": self._read},
            post={"/api/thing": self._change},
            sessions=self.sessions,
            log=self.log.append,
            clock=FakeClock(),
        )

    def _read(self, call: Call) -> Response:
        if self.error is not None:
            raise self.error
        return json_answer({"changed": len(self.changed), "query": dict(call.query)})

    def _change(self, call: Call) -> Response:
        self.changed.append(call.json())
        return json_answer({"changed": len(self.changed)})

    def get(
        self, path: str = "/", headers: Mapping[str, str] | None = None
    ) -> Response:
        return self.app.handle("GET", path, {**HOST, **(headers or {})}, b"")

    def open(self) -> dict[str, str]:
        """Open the page; the headers a change from it carries."""
        response = self.get()
        cookie = header(response, "Set-Cookie").split(";")[0]
        session = self.sessions.get(cookie.split("=", 1)[1])
        assert session is not None
        return {
            **HOST,
            "Origin": ORIGIN,
            "Cookie": cookie,
            "X-Console-Token": session.token,
        }

    def post(self, headers: Mapping[str, str], body: object = None) -> Response:
        raw = json.dumps(body if body is not None else {"a": 1}).encode("utf-8")
        return self.app.handle("POST", "/api/thing", headers, raw)


# --- the page ---------------------------------------------------------------------------


def test_the_page_is_served_in_a_new_session_with_the_csp() -> None:
    page = Page()
    response = page.get()
    assert response.status == 200
    assert header(response, "Content-Type") == "text/html; charset=utf-8"
    assert header(response, "Content-Security-Policy") == CSP_VALUE
    cookie = header(response, "Set-Cookie")
    assert cookie.startswith("console=")
    assert cookie.endswith("; HttpOnly; SameSite=Strict; Path=/")
    assert isinstance(response.body, bytes)
    html = response.body.decode("utf-8")
    session = page.sessions.get(cookie.split(";")[0].split("=", 1)[1])
    assert session is not None
    # The session's token is in the page, and its cookie is not.
    assert f'<meta name="console-token" content="{session.token}">' in html
    assert session.id not in html and "{{console_token}}" not in html
    # The log holds the request, and nothing of any body.
    assert page.log == ["GET / 200 0.000"]


def test_a_page_opened_again_keeps_its_session() -> None:
    page = Page()
    headers = page.open()
    again = page.get(headers={"Cookie": headers["Cookie"]})
    assert again.status == 200 and header(again, "Set-Cookie") == ""
    assert isinstance(again.body, bytes)
    assert headers["X-Console-Token"] in again.body.decode("utf-8")
    # A cookie the console never gave starts a new session.
    stranger = page.get(headers={"Cookie": "console=made-up"})
    assert header(stranger, "Set-Cookie").startswith("console=")
    assert "made-up" not in header(stranger, "Set-Cookie")


def test_localhost_is_the_console_too() -> None:
    page = Page()
    assert page.app.handle("GET", "/", {"Host": f"localhost:{PORT}"}, b"").status == 200
    headers = {
        **page.open(),
        "Host": f"localhost:{PORT}",
        "Origin": f"http://localhost:{PORT}",
    }
    assert page.post(headers).status == 200


@pytest.mark.parametrize(
    "host",
    [
        "gameon1:8301",
        "192.168.86.53:8301",
        "127.0.0.1",
        "127.0.0.1:8300",
        "evil.example",
        "",
    ],
)
def test_another_host_is_refused(host: str) -> None:
    page = Page()
    response = page.app.handle("GET", "/", {"Host": host}, b"")
    assert response.status == 403
    assert body_of(response) == {"error": "the console answers 127.0.0.1 only"}
    assert header(response, "Set-Cookie") == ""
    assert page.app.handle("GET", "/api/thing", {"Host": host}, b"").status == 403
    assert page.log[0] == "GET / 403 0.000"


def test_the_pages_files_are_served_and_nothing_else_of_the_disk() -> None:
    page = Page()
    script = page.get("/static/console.js")
    assert script.status == 200
    assert header(script, "Content-Type") == "text/javascript; charset=utf-8"
    assert script.body == (STATIC_DIR / "console.js").read_bytes()
    assert page.get("/static/console.css").status == 200
    for path in ("/static/../app.py", "/static/index.html", "/static/", "/app.py"):
        assert page.get(path).status == 404


def test_the_page_loads_nothing_from_outside_the_console() -> None:
    for name in ("index.html", "console.js", "console.css"):
        text = (STATIC_DIR / name).read_text(encoding="utf-8")
        assert "http://" not in text and "https://" not in text and "//cdn" not in text
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    # No inline script or style: the policy would refuse them.
    assert "<script src=" in html and "<script>" not in html
    assert "<style" not in html and "style=" not in html
    script = (STATIC_DIR / "console.js").read_text(encoding="utf-8")
    assert "innerHTML" not in script and "eval(" not in script


# --- a change ---------------------------------------------------------------------------


def test_a_change_from_the_page_is_made() -> None:
    page = Page()
    response = page.post(page.open(), {"name": "x"})
    assert response.status == 200
    assert page.changed == [{"name": "x"}]
    assert header(response, "Content-Security-Policy") == CSP_VALUE
    assert page.log[-1] == "POST /api/thing 200 0.000"
    # Nothing of the body is in the log.
    assert not any("name" in line for line in page.log)


def test_a_change_without_the_sessions_token_is_refused() -> None:
    page = Page()
    headers = page.open()
    without = {key: value for key, value in headers.items() if key != "X-Console-Token"}
    response = page.post(without)
    assert response.status == 403
    assert body_of(response) == {
        "error": "a change must carry the page's session token"
    }
    assert page.post({**headers, "X-Console-Token": "wrong"}).status == 403
    # The token of one session does not serve another.
    other = page.open()
    assert page.post({**headers, "Cookie": other["Cookie"]}).status == 403
    # Nor does a token with no cookie at all.
    assert page.post({k: v for k, v in headers.items() if k != "Cookie"}).status == 403
    assert page.changed == []


@pytest.mark.parametrize(
    "origin", ["http://evil.example", "http://127.0.0.1:8300", "null", ""]
)
def test_a_change_from_another_origin_is_refused(origin: str) -> None:
    page = Page()
    response = page.post({**page.open(), "Origin": origin})
    assert response.status == 403
    assert body_of(response) == {
        "error": "a change must come from the console's own page"
    }
    assert page.changed == []


def test_a_change_with_no_origin_at_all_is_refused() -> None:
    page = Page()
    headers = {key: value for key, value in page.open().items() if key != "Origin"}
    assert page.post(headers).status == 403 and page.changed == []


def test_a_get_changes_nothing_and_no_cors_header_is_ever_sent() -> None:
    page = Page()
    headers = page.open()
    read = page.get("/api/thing?action=install")
    assert body_of(read) == {"changed": 0, "query": {"action": "install"}}
    assert page.changed == []
    # The log has the path, without its query.
    assert page.log[-1] == "GET /api/thing 200 0.000"
    responses = [
        read,
        page.get(),
        page.post(headers),
        page.post({**headers, "Origin": "http://evil.example"}),
    ]
    for response in responses:
        assert not any(
            name.lower().startswith("access-control") for name, _ in response.headers
        )
        assert header(response, "Content-Security-Policy") == CSP_VALUE


def test_paths_and_methods_the_console_does_not_have() -> None:
    page = Page()
    headers = page.open()
    assert page.get("/api/nothing").status == 404
    assert page.app.handle("POST", "/api/nothing", headers, b"{}").status == 404
    assert page.app.handle("POST", "/", headers, b"{}").status == 405
    assert page.app.handle("DELETE", "/api/thing", headers, b"").status == 405
    # A method that could change something is checked like a change first.
    assert page.app.handle("DELETE", "/api/thing", HOST, b"").status == 403
    only_post = ConsoleApp(
        PORT, post={"/api/act": lambda call: json_answer({})}, log=lambda line: None
    )
    assert only_post.handle("GET", "/api/act", HOST, b"").status == 405


def test_a_refusal_or_a_failure_of_a_route_is_one_line() -> None:
    page = Page()
    for error, status, line in (
        (BadRequest("the request must name tag"), 400, "the request must name tag"),
        (
            StoreError("the profile x is refused: beam size 0 is below 1"),
            400,
            "the profile x is refused: beam size 0 is below 1",
        ),
        (
            LinkError("the server at http://127.0.0.1:8300 is not answering: refused"),
            502,
            "the server at http://127.0.0.1:8300 is not answering: refused",
        ),
        (
            NotReady("the runtime at http://127.0.0.1:11434 is not answering: refused"),
            502,
            "the runtime at http://127.0.0.1:11434 is not answering: refused",
        ),
        (RuntimeError("boom\nand a traceback"), 500, "the console failed: boom"),
    ):
        page.error = error
        response = page.get("/api/thing")
        assert (response.status, body_of(response)) == (status, {"error": line})
    assert page.post(page.open(), body=[1]).status == 400
    bad = page.app.handle("POST", "/api/thing", page.open(), b"not json")
    assert body_of(bad) == {"error": "the request body is not valid JSON"}


def test_a_refused_body_is_logged_without_being_read() -> None:
    page = Page()
    response = page.app.refuse("POST", "/api/thing?x=1", 99_000_000, 413, "too large")
    assert response.status == 413
    assert page.log == ["POST /api/thing 413 0.000"]


def test_a_call_reads_its_body() -> None:
    call = Call("/api/x", {}, b'{"tag": " qwen3:8b ", "n": 3}')
    assert call.text("tag") == "qwen3:8b"
    for key in ("n", "missing"):
        with pytest.raises(BadRequest, match=f"the request must name {key}"):
            call.text(key)
    assert Call("/api/x").json() == {}


# --- sessions ---------------------------------------------------------------------------


def test_sessions_are_random_and_checked_whole() -> None:
    sessions = Sessions()
    first, second = sessions.start(), sessions.start()
    assert len({first.id, first.token, second.id, second.token}) == 4
    assert len(first.token) >= 40
    assert sessions.check(first.id, first.token)
    assert not sessions.check(first.id, second.token)
    assert not sessions.check(first.id, "")
    assert not sessions.check("", first.token)
    assert not sessions.check("nobody", first.token)
    assert sessions.get("") is None


# --- the link to the server (IC-4, IC-5) ---------------------------------------------------


class FakeLinkHttp:
    """The server on loopback: canned JSON by path, and every request kept."""

    def __init__(self, answers: Mapping[str, Any] | None = None):
        self.answers = dict(answers or {})
        self.requests: list[tuple[str, str, Any, dict[str, str]]] = []
        self.replies: list[FakeReply] = []
        self.error: Exception | None = None

    def __call__(
        self,
        method: str,
        url: str,
        body: bytes | None,
        headers: Mapping[str, str],
        timeout: float,
    ) -> FakeReply:
        self.requests.append(
            (method, url, json.loads(body) if body else None, dict(headers))
        )
        if self.error is not None:
            raise self.error
        path = "/" + url.split("://", 1)[1].split("/", 1)[1]
        reply = FakeReply([json.dumps(self.answers[path]).encode("utf-8")])
        self.replies.append(reply)
        return reply


def example(name: str) -> Any:
    return json.loads((contract_dir() / name).read_text(encoding="utf-8"))


def test_the_link_calls_the_server_on_loopback_with_the_token() -> None:
    held = {"held": True, "held_until_seconds": 600.0, "reloaded": []}
    http = FakeLinkHttp(
        {
            "/health": example("health.json"),
            "/admin/hold": held,
            "/admin/release": {**held, "held": False},
            "/admin/reload": {**held, "held": False, "reloaded": ["route", "chat"]},
            "/v1/route": example("route-response.json"),
        }
    )
    link = ServerLink(ServerSettings(), TOKEN, opener=http)
    assert link.health().jobs.route.model == "qwen3:8b"
    assert not link.held
    assert link.hold() == held and link.held
    assert link.release()["held"] is False and not link.held
    assert link.reload()["reloaded"] == ["route", "chat"]
    assert link.route(example("route-request.json")) == example("route-response.json")
    assert [(method, url) for method, url, _, _ in http.requests] == [
        ("GET", "http://127.0.0.1:8300/health"),
        ("POST", "http://127.0.0.1:8300/admin/hold"),
        ("POST", "http://127.0.0.1:8300/admin/release"),
        ("POST", "http://127.0.0.1:8300/admin/reload"),
        ("POST", "http://127.0.0.1:8300/v1/route"),
    ]
    assert all(
        headers["Authorization"] == f"Bearer {TOKEN}"
        for _, _, _, headers in http.requests
    )
    assert all(reply.closed for reply in http.replies)


def test_a_streamed_chat_is_handed_back_open() -> None:
    http = FakeLinkHttp({"/v1/chat": {"text": "hello"}})
    link = ServerLink(ServerSettings(), TOKEN, opener=http)
    reply = link.chat_stream({**example("chat-request.json"), "stream": True})
    assert http.requests[0][2]["stream"] is True
    assert not http.replies[0].closed
    reply.close()
    assert http.replies[0].closed


def test_a_server_that_is_away_or_refuses_is_one_line_without_the_token() -> None:
    http = FakeLinkHttp()
    link = ServerLink(ServerSettings(), TOKEN, opener=http)
    http.error = urllib.error.URLError("Connection refused")
    with pytest.raises(LinkError) as away:
        link.health()
    assert str(away.value) == (
        "the server at http://127.0.0.1:8300 is not answering: Connection refused"
    )
    http.error = urllib.error.HTTPError(
        "http://127.0.0.1:8300/admin/hold",
        403,
        "Forbidden",
        None,  # type: ignore[arg-type]
        io.BytesIO(b'{"error": "the admin path answers a loopback caller only"}'),
    )
    with pytest.raises(LinkError) as refused:
        link.hold()
    assert str(refused.value) == (
        "the server answered /admin/hold with 403: "
        "the admin path answers a loopback caller only"
    )
    assert not link.held
    assert TOKEN not in str(away.value) + str(refused.value)
    http.error = None
    http.answers["/health"] = {"not": "health"}
    with pytest.raises(LinkError, match="is not the contract's"):
        link.health()


def test_a_hold_is_renewed_only_while_one_is_held() -> None:
    link = FakeServerLink()
    lines: list[str] = []
    renewer = Renewer(link, log=lines.append)
    assert renewer.tick() is False and link.holds == 0
    link.hold()
    assert renewer.tick() is True and link.holds == 2
    # A renewal the server does not answer is logged, and the lease lapses by itself.
    link.error = LinkError(
        "the server at http://127.0.0.1:8300 is not answering: refused"
    )
    assert renewer.tick() is True
    assert lines == [
        "the hold was not renewed: the server at http://127.0.0.1:8300 is not answering: refused"
    ]
    link.error = None
    link.release()
    assert renewer.tick() is False and link.holds == 2


# --- the process (IC-1, IC-2, IC-5, IC-7) ---------------------------------------------------


def test_the_bind_address_is_loopback_and_not_a_setting() -> None:
    assert console_main.BIND_ADDRESS == "127.0.0.1"
    source = (CONSOLE_DIR / "__main__.py").read_text(encoding="utf-8")
    assert "0.0.0.0" not in source
    assert "serve(app, settings.console_port, BIND_ADDRESS)" in source


def test_the_console_refuses_off_the_server_host(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("socket.gethostname", lambda: "branch")
    monkeypatch.setattr("signal.signal", lambda *args: None)
    assert console_main.main() == console_main.EXIT_PERMANENT
    assert capsys.readouterr().err.strip() == (
        "the inference server runs on GAMEON1 only; this host is branch"
    )


def test_the_console_is_built_from_the_servers_settings() -> None:
    app, link = console_main.build(ServerSettings(llm_model="qwen3:8b"), TOKEN)
    assert not link.held
    assert app.handle("GET", "/", HOST, b"").status == 200
    assert (
        app.handle("GET", "/api/profiles", {"Host": "gameon1:8301"}, b"").status == 403
    )


def _imports(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def test_the_console_never_imports_the_nucs_package_and_the_server_never_imports_it() -> (
    None
):
    files = sorted(CONSOLE_DIR.glob("*.py"))
    assert len(files) >= 9
    for path in files:
        for name in _imports(path):
            assert name != "autobot" and not name.startswith("autobot."), (path, name)
    # The server never depends on the console (IC-5).
    for path in sorted(CONSOLE_DIR.parent.glob("*.py")):
        assert not any("console" in name for name in _imports(path)), path


# --- Mother's look: the font the console serves itself (MO-17, MO-18) ---------------


def test_michroma_is_served_by_the_console_with_the_csp() -> None:
    page = Page()
    response = page.get("/static/michroma.woff2")
    assert response.status == 200
    assert header(response, "Content-Type") == "font/woff2"
    assert header(response, "Content-Security-Policy") == CSP_VALUE
    assert isinstance(response.body, bytes)
    # A WOFF2 file, the one in the package.
    assert response.body[:4] == b"wOF2"
    assert response.body == (STATIC_DIR / "michroma.woff2").read_bytes()
    assert page.log[-1] == "GET /static/michroma.woff2 200 0.000"
    # Its SIL Open Font License is committed beside it.
    licence = (STATIC_DIR / "michroma-OFL.txt").read_text(encoding="utf-8")
    assert "SIL OPEN FONT LICENSE Version 1.1" in licence
    assert "Michroma" in licence
    # The licence is in the package, and is not a page of the console.
    assert page.get("/static/michroma-OFL.txt").status == 404


def test_the_stylesheet_has_the_grid_the_tier_colours_and_mothers_panel() -> None:
    css = (STATIC_DIR / "console.css").read_text(encoding="utf-8")
    # The font comes from the console, with a system sans-serif behind it.
    assert 'src: url("/static/michroma.woff2") format("woff2");' in css
    assert '--display: "Michroma", system-ui, sans-serif;' in css
    # The tier colours of the publication.
    for colour in ("--tier1: #e8501c;", "--tier2: #0f9d6b;", "--tier3: #1f5fd6;"):
        assert colour in css
    # The fine grid, and the CRT panel with its scan lines.
    assert "background-size: 24px 24px;" in css
    assert ".crt {" in css and "repeating-linear-gradient(" in css
    # Nothing is loaded from outside: no address but the console's own.
    assert "http://" not in css and "https://" not in css and "@import" not in css


def test_the_script_draws_the_crt_only_where_an_answer_says_so() -> None:
    script = (STATIC_DIR / "console.js").read_text(encoding="utf-8")
    # The class is never written into the script: it comes from an answer's `panel`.
    assert '"crt"' not in script and "'crt'" not in script
    assert "data.core.panel" in script and "data.chat.panel" in script
    assert "job.panel" in script
    assert "core agent" not in script


# --- the page plays what it is answered, and loads nothing from outside (IC-3, MV-20) ---


def test_the_csp_lets_the_page_play_a_blob_and_nothing_from_outside() -> None:
    page = Page()
    policy = header(page.get("/"), "Content-Security-Policy")
    assert policy == "default-src 'self'; media-src 'self' blob:"
    directives = dict(part.strip().split(" ", 1) for part in policy.split(";"))
    assert directives == {"default-src": "'self'", "media-src": "'self' blob:"}
    # No directive names another host, a wildcard, or anything unsafe.
    assert "http" not in policy and "*" not in policy and "unsafe" not in policy


def test_the_voices_screen_is_in_the_nav_and_draws_her_panel_from_the_answer() -> None:
    script = (STATIC_DIR / "console.js").read_text(encoding="utf-8")
    assert '["voices", "Mother: voice"]' in script and "voices: drawVoices" in script
    assert "installed.panel" in script and "candidate.panel" in script
    # Audio is played from a blob the page was answered, and let go after.
    assert "URL.createObjectURL(await response.blob())" in script
    assert "URL.revokeObjectURL(url)" in script
    # The check's two clips are named by id only: the page is told no side.
    assert (
        "side"
        not in script.split("function drawVoices")[1].split("\n// The screen named")[0]
    )
    assert '"crt"' not in script
