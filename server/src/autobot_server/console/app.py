"""The console's dispatch: one pure function of the request (IC-3, IC-23).

`ConsoleApp.handle(method, path, headers, body)` answers a request without a
socket, as the server's `App.handle` does, so that the tests drive the whole
console with no browser and no network. It checks, in this order:

1. **Host.** A request whose `Host` is not `127.0.0.1:<port>` or
   `localhost:<port>` is `403`. This defeats DNS rebinding: another site's
   name pointed at loopback still sends its own name as the host.
2. **Origin and session**, for every method but `GET`. The `Origin` must be
   one of those two, and the request must carry the session's cookie and its
   token in `X-Console-Token`; otherwise `403`. Another site can make the
   browser send a request here, but it cannot set that header or read the
   page to learn the token.
3. **The route table.** `GET` and `POST` have a table each. Nothing in the
   `GET` table writes, so a `GET` changes nothing, by construction.

`GET /` serves the page. It starts a session when the request carries no
cookie of one, sets the cookie `HttpOnly` and `SameSite=Strict`, and embeds
the session's token in the page. Every response carries
`Content-Security-Policy: default-src 'self'`, the page loads nothing from
outside the console, and no CORS header is ever sent.

Each request leaves one log line: method, path, status and seconds. Nothing
of a body, a query, a prompt or an answer is logged (IC-19).
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from autobot_server.app import JSON_TYPE, Response, error_response
from autobot_server.config import ServerConfigError
from autobot_server.console.server_link import LinkError
from autobot_server.console.sessions import Sessions
from autobot_server.console.store import StoreError
from autobot_server.job import NotReady, one_line

COOKIE = "console"
TOKEN_HEADER = "x-console-token"
# Everything from the console itself, and nothing from outside (IC-3). The
# page plays a WAV it was answered, from a blob in its memory, which is what
# `media-src blob:` allows (MV-20, plan choice 11).
CSP = ("Content-Security-Policy", "default-src 'self'; media-src 'self' blob:")
# Where the page's files are, inside the package.
STATIC_DIR = Path(__file__).parent / "static"
INDEX = "index.html"
# The page's files, by the path they are served at, with their types.
STATIC_FILES = {
    "/static/console.js": ("console.js", "text/javascript; charset=utf-8"),
    "/static/console.css": ("console.css", "text/css; charset=utf-8"),
    # The display type, served by the console itself: nothing is loaded
    # from outside (IC-3, IC-21, MO-18). Its SIL OFL licence is beside it.
    "/static/michroma.woff2": ("michroma.woff2", "font/woff2"),
}
HTML_TYPE = "text/html; charset=utf-8"
# Where the session's token goes in the page.
TOKEN_PLACEHOLDER = "{{console_token}}"
# The hosts the console answers to: loopback, by address and by name.
LOCAL_HOSTS = ("127.0.0.1", "localhost")

REFUSED_HOST = "the console answers 127.0.0.1 only"
REFUSED_ORIGIN = "a change must come from the console's own page"
REFUSED_SESSION = "a change must carry the page's session token"


class BadRequest(Exception):
    """A request the console cannot act on. The message is one line."""


class Conflict(Exception):
    """A request that cannot be made now, as while another runs. The message is one line."""


@dataclass(frozen=True)
class Call:
    """One request, as a route sees it: its path, its query and its body."""

    path: str
    query: Mapping[str, str] = field(default_factory=dict)
    body: bytes = b""

    def json(self) -> dict[str, Any]:
        """The body as a JSON object; `BadRequest` when it is not one."""
        try:
            data = json.loads(self.body.decode("utf-8")) if self.body else {}
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise BadRequest("the request body is not valid JSON") from None
        if not isinstance(data, dict):
            raise BadRequest("the request body must be a JSON object")
        return data

    def text(self, key: str) -> str:
        """The string `key` of the body's object; `BadRequest` when it is not there."""
        value = self.json().get(key)
        if not isinstance(value, str) or not value.strip():
            raise BadRequest(f"the request must name {key}")
        return value.strip()


# A route: the call in, the response out.
type Route = Callable[[Call], Response]


def json_answer(data: Mapping[str, Any], status: int = 200) -> Response:
    """A response whose body is `data` as JSON."""
    body = json.dumps(data, ensure_ascii=False).encode("utf-8")
    return Response(status, (("Content-Type", JSON_TYPE),), body)


class ConsoleApp:
    """The console's routes, its sessions and its checks."""

    def __init__(
        self,
        port: int,
        *,
        get: Mapping[str, Route] | None = None,
        post: Mapping[str, Route] | None = None,
        sessions: Sessions | None = None,
        static: Path = STATIC_DIR,
        log: Callable[[str], None] = print,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._hosts = tuple(f"{host}:{port}" for host in LOCAL_HOSTS)
        self._origins = tuple(f"http://{host}" for host in self._hosts)
        # The routes that read, and the routes that change something.
        self._get = dict(get or {})
        self._post = dict(post or {})
        self._sessions = sessions or Sessions()
        self._static = static
        self._log = log
        self._clock = clock

    def handle(
        self,
        method: str,
        path: str,
        headers: Mapping[str, str],
        body: bytes,
        peer: str = "",
    ) -> Response:
        """The response to one request, and its log line.

        `peer` is taken so that the server's HTTP handler can serve this
        app; the console's own checks are on the request's headers.
        """
        started = self._clock()
        split = urlsplit(path)
        endpoint = split.path or "/"
        lowered = {name.lower(): value for name, value in headers.items()}
        call = Call(endpoint, dict(parse_qsl(split.query)), body)
        response = self._dispatch(method, call, lowered)
        response = Response(response.status, (*response.headers, CSP), response.body)
        self._log_request(method, endpoint, response.status, self._clock() - started)
        return response

    def refuse(
        self,
        method: str,
        path: str,
        size: int,
        status: int,
        message: str,
        peer: str = "",
    ) -> Response:
        """The response to a request whose body was not read, and its log line."""
        response = error_response(status, message, (CSP,))
        self._log_request(method, urlsplit(path).path or "/", status, 0.0)
        return response

    def _log_request(
        self, method: str, endpoint: str, status: int, seconds: float
    ) -> None:
        self._log(f"{method} {endpoint} {status} {seconds:.3f}")

    def _dispatch(
        self, method: str, call: Call, headers: Mapping[str, str]
    ) -> Response:
        if headers.get("host", "").strip().lower() not in self._hosts:
            return error_response(403, REFUSED_HOST)
        cookie = _cookie(headers.get("cookie", ""))
        if method == "GET":
            if call.path == "/":
                return self._page(cookie)
            if call.path in STATIC_FILES:
                return self._file(*STATIC_FILES[call.path])
            route = self._get.get(call.path)
            if route is None:
                known = call.path in self._post
                return (
                    error_response(
                        405, "this path answers POST only", (("Allow", "POST"),)
                    )
                    if known
                    else error_response(404, f"no page at {call.path}")
                )
            return self._run(route, call)
        # Anything but a GET may change something: it must come from the
        # console's own page, in a session the page was served in.
        if headers.get("origin", "").strip().lower() not in self._origins:
            return error_response(403, REFUSED_ORIGIN)
        if not self._sessions.check(cookie, headers.get(TOKEN_HEADER, "").strip()):
            return error_response(403, REFUSED_SESSION)
        if method != "POST":
            return error_response(405, "the console answers GET and POST only")
        route = self._post.get(call.path)
        if route is None:
            known = call.path in self._get or call.path == "/"
            return (
                error_response(405, "this path answers GET only", (("Allow", "GET"),))
                if known
                else error_response(404, f"no page at {call.path}")
            )
        return self._run(route, call)

    def _run(self, route: Route, call: Call) -> Response:
        try:
            return route(call)
        except (BadRequest, StoreError, ServerConfigError) as refused:
            return error_response(400, str(refused))
        except Conflict as busy:
            return error_response(409, str(busy))
        except (LinkError, NotReady) as away:
            # The server or Ollama did not answer: the console itself is fine.
            return error_response(502, str(away))
        except Exception as error:  # noqa: BLE001
            return error_response(500, f"the console failed: {one_line(error)}")

    def _page(self, cookie: str) -> Response:
        """The page, in the request's session, or in a new one."""
        session = self._sessions.get(cookie)
        headers: list[tuple[str, str]] = [
            ("Content-Type", HTML_TYPE),
            ("Cache-Control", "no-store"),
        ]
        if session is None:
            session = self._sessions.start()
            headers.append(
                (
                    "Set-Cookie",
                    f"{COOKIE}={session.id}; HttpOnly; SameSite=Strict; Path=/",
                )
            )
        try:
            page = (self._static / INDEX).read_text(encoding="utf-8")
        except OSError:
            return error_response(500, "the console's page is missing from the package")
        body = page.replace(TOKEN_PLACEHOLDER, session.token).encode("utf-8")
        return Response(200, tuple(headers), body)

    def _file(self, name: str, content_type: str) -> Response:
        try:
            body = (self._static / name).read_bytes()
        except OSError:
            return error_response(404, f"no file {name}")
        return Response(
            200, (("Content-Type", content_type), ("Cache-Control", "no-store")), body
        )


def _cookie(header: str) -> str:
    """The console's cookie in a `Cookie` header; empty when it has none."""
    jar: SimpleCookie = SimpleCookie()
    try:
        jar.load(header)
    except CookieError:
        return ""
    morsel = jar.get(COOKIE)
    return morsel.value if morsel is not None else ""
