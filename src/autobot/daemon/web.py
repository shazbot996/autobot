"""The deck's dispatch: one pure function of the request (DK-12, DK-37). No socket.

`DeckApp.handle(method, path, headers, body, peer)` answers a request without
a socket, as the console's dispatch does on the inference server, so that the
tests drive the whole deck with no browser, no port and no network. It
checks, in this order:

1. **Host.** A request whose `Host` is not `<name>:<port>`, for a name of
   `[deck] hostnames`, a LAN address of the NUC, `127.0.0.1` or `localhost`,
   is `403`. This defeats DNS rebinding: another site's name pointed at the
   NUC still sends its own name as the host.
2. **Origin**, for a WebSocket upgrade and for every method but `GET`. It
   must be `https://<one of those>`, else `403`: another page open in the
   same browser cannot open the deck's socket. A method other than `GET`
   that passes is then `405`, because the deck changes nothing (DK-12).
3. **The device gate** (DK-8). A device that is not on the list gets `403`
   and the one refusal page, which names the MAC it was seen as.
4. **The routes**, all of them `GET`: the page, its files, a session's
   scratch images for the device that owns the session (DK-31), the
   WebSocket upgrade, and `/status` for the NUC itself.

The upgrade is answered as a `Response` of status `101` with the handshake
headers and the admitted device; `autobot.daemon.tls` then hands the socket
to `autobot.daemon.websocket`. Nothing here holds a socket.

Every response carries `Content-Security-Policy: default-src 'self'`. No
response carries a CORS header or a cookie: the deck has no login and no
session of its own in the browser (DK-12).

Each request leaves one log line: method, path, status and seconds. Nothing
of a query, a header or a body is logged (DK-36).
"""

from __future__ import annotations

import base64
import binascii
import json
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlsplit

from autobot.config import Config, DeviceConfig
from autobot.daemon.devices import Admitted, Refused, refusal_page
from autobot.daemon.websocket import accept_key

# Everything from the deck itself, and nothing from outside (DK-22, DK-37).
CSP = ("Content-Security-Policy", "default-src 'self'")
# Where the page's files are: the `static` directory of `autobot.deck`.
STATIC_DIR = Path(__file__).parent.parent / "deck" / "static"
INDEX = "index.html"
# The directory of the served fonts, inside the static directory.
FONTS = "fonts"

HTML_TYPE = "text/html; charset=utf-8"
TEXT_TYPE = "text/plain; charset=utf-8"
JSON_TYPE = "application/json; charset=utf-8"
# The page's files, by their suffix. A file of any other kind is not served:
# the fonts' licences lie beside them and stay on the NUC.
STATIC_TYPES = {
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": HTML_TYPE,
    ".woff2": "font/woff2",
}
# What an agent may show from its session's scratch directory (DK-31).
IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
}
NO_STORE = ("Cache-Control", "no-store")

# Where the listener's frame shape goes in the page: the worklet makes frames
# of exactly this many samples at this rate (DK-13).
SAMPLE_RATE_PLACEHOLDER = "{{sample_rate}}"
FRAME_SAMPLES_PLACEHOLDER = "{{frame_samples}}"

# The hosts the deck always answers to: the NUC itself, by address and by name.
LOCAL_HOSTS = ("127.0.0.1", "localhost")
# The peers that are the NUC itself: only they are answered `/status`.
LOOPBACK_PEERS = ("127.0.0.1", "::1", "::ffff:127.0.0.1")
# The only WebSocket version there is (RFC 6455).
WEBSOCKET_VERSION = "13"

REFUSED_HOST = "the deck answers its own names only"
REFUSED_ORIGIN = "the deck's socket opens from the deck's own page only"
REFUSED_METHOD = "the deck answers GET only"


class Gate(Protocol):
    """What the app needs of the device gate: `autobot.daemon.devices.DeviceGate`."""

    def check(self, peer_address: str, user_agent: str = "") -> Admitted | Refused:
        """Whether the device at `peer_address` may open the deck."""
        ...


@dataclass(frozen=True)
class Response:
    """What a request is answered: a status, the headers and the body."""

    status: int
    headers: tuple[tuple[str, str], ...] = ()
    body: bytes = b""
    # Set on a 101: the device the gate admitted, for the handler to hand the socket on with.
    device: DeviceConfig | None = None


def text_response(
    status: int, message: str, headers: tuple[tuple[str, str], ...] = ()
) -> Response:
    """A response whose body is one line of plain text."""
    body = (message + "\n").encode("utf-8")
    return Response(status, (("Content-Type", TEXT_TYPE), *headers), body)


def _not_found(path: str) -> Response:
    return text_response(404, f"no page at {path}")


def _plain_name(name: str) -> bool:
    """Whether `name` is one file's name and nothing else: no directory, no dot file."""
    return bool(name) and "/" not in name and "\\" not in name and name[0] != "."


class DeckApp:
    """The deck's routes and its checks."""

    def __init__(
        self,
        *,
        config: Config,
        gate: Gate,
        addresses: Sequence[str],
        static: Path = STATIC_DIR,
        status: Callable[[], Mapping[str, Any]] = dict,
        scratch: Callable[[str, str], Path | None] = lambda session, name: None,
        log: Callable[[str], None] = print,
        clock: Callable[[], float] = time.monotonic,
    ):
        port = config.deck.port
        names = (*config.deck.hostnames, *addresses, *LOCAL_HOSTS)
        # The certificate's names on the deck's port, and the NUC itself.
        self._hosts = tuple(dict.fromkeys(f"{name.lower()}:{port}" for name in names))
        self._origins = tuple(f"https://{host}" for host in self._hosts)
        self._audio = config.audio
        self._gate = gate
        self._static = static
        self._status = status
        self._scratch = scratch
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

        `body` is taken and never read: no route of the deck takes one.
        """
        started = self._clock()
        endpoint = urlsplit(path).path or "/"
        lowered = {name.lower(): value for name, value in headers.items()}
        try:
            response = self._dispatch(method, endpoint, lowered, peer)
        except Exception:  # noqa: BLE001
            # What failed is the daemon's to say, not the page's.
            response = text_response(500, "the deck failed")
        response = replace(response, headers=(*response.headers, CSP))
        self._log_request(method, endpoint, response.status, self._clock() - started)
        return response

    def refuse(
        self, method: str, path: str, status: int, message: str, peer: str = ""
    ) -> Response:
        """The response to a request that was not read to its end, and its log line."""
        response = text_response(status, message, (CSP,))
        self._log_request(method, urlsplit(path).path or "/", status, 0.0)
        return response

    def _log_request(
        self, method: str, endpoint: str, status: int, seconds: float
    ) -> None:
        self._log(f"{method} {endpoint} {status} {seconds:.3f}")

    def _dispatch(
        self, method: str, path: str, headers: Mapping[str, str], peer: str
    ) -> Response:
        if headers.get("host", "").strip().lower() not in self._hosts:
            return text_response(403, REFUSED_HOST)
        upgrade = "websocket" in headers.get("upgrade", "").lower()
        origin = headers.get("origin", "").strip().lower()
        # What could start something must come from the deck's own page.
        if (upgrade or method != "GET") and origin not in self._origins:
            return text_response(403, REFUSED_ORIGIN)
        if method != "GET":
            return text_response(405, REFUSED_METHOD, (("Allow", "GET"),))
        admitted = self._gate.check(peer, headers.get("user-agent", ""))
        if isinstance(admitted, Refused):
            body = refusal_page(admitted.mac).encode("utf-8")
            return Response(403, (("Content-Type", HTML_TYPE), NO_STORE), body)
        if path == "/":
            return self._page()
        if path == "/ws":
            return self._upgrade(upgrade, headers, admitted)
        if path == "/status":
            return self._status_answer(path, peer)
        if path.startswith("/static/"):
            return self._file(path)
        if path.startswith("/s/"):
            return self._image(path, admitted)
        return _not_found(path)

    def _page(self) -> Response:
        """The page, told the listener's frame shape."""
        try:
            page = (self._static / INDEX).read_text(encoding="utf-8")
        except OSError:
            return text_response(500, "the deck's page is missing from the package")
        body = page.replace(
            SAMPLE_RATE_PLACEHOLDER, str(self._audio.sample_rate)
        ).replace(FRAME_SAMPLES_PLACEHOLDER, str(self._audio.frame_samples))
        return Response(
            200, (("Content-Type", HTML_TYPE), NO_STORE), body.encode("utf-8")
        )

    def _file(self, path: str) -> Response:
        """One of the page's files: a regular file of the static directory or its fonts."""
        name = path.removeprefix("/static/")
        directory = self._static
        if name.startswith(f"{FONTS}/"):
            name = name.removeprefix(f"{FONTS}/")
            directory = self._static / FONTS
        content_type = STATIC_TYPES.get(Path(name).suffix.lower())
        if content_type is None or not _plain_name(name):
            return _not_found(path)
        return self._serve(directory / name, content_type, path)

    def _image(self, path: str, admitted: Admitted) -> Response:
        """A scratch image of a session, for the device that owns the session (DK-31)."""
        session, _, name = path.removeprefix("/s/").partition("/")
        content_type = IMAGE_TYPES.get(Path(name).suffix.lower())
        if session != admitted.key or content_type is None or not _plain_name(name):
            return _not_found(path)
        found = self._scratch(session, name)
        if found is None:
            return _not_found(path)
        return self._serve(found, content_type, path)

    def _serve(self, file: Path, content_type: str, path: str) -> Response:
        if file.is_symlink() or not file.is_file():
            return _not_found(path)
        try:
            body = file.read_bytes()
        except OSError:
            return _not_found(path)
        return Response(200, (("Content-Type", content_type), NO_STORE), body)

    def _upgrade(
        self, upgrade: bool, headers: Mapping[str, str], admitted: Admitted
    ) -> Response:
        """The WebSocket handshake's answer (RFC 6455 section 4.2.2)."""
        if not upgrade:
            return text_response(400, "this path answers a WebSocket upgrade only")
        key = headers.get("sec-websocket-key", "").strip()
        if headers.get("sec-websocket-version", "").strip() != WEBSOCKET_VERSION:
            return text_response(
                400,
                "the deck speaks WebSocket version 13 only",
                (("Sec-WebSocket-Version", WEBSOCKET_VERSION),),
            )
        if not _is_nonce(key):
            return text_response(400, "the upgrade carries no Sec-WebSocket-Key")
        return Response(
            101,
            (
                ("Upgrade", "websocket"),
                ("Connection", "Upgrade"),
                ("Sec-WebSocket-Accept", accept_key(key)),
            ),
            device=admitted.device,
        )

    def _status_answer(self, path: str, peer: str) -> Response:
        """The sessions open and the devices connected, for the NUC itself only."""
        if peer not in LOOPBACK_PEERS:
            return _not_found(path)
        body = json.dumps(dict(self._status()), ensure_ascii=False).encode("utf-8")
        return Response(200, (("Content-Type", JSON_TYPE), NO_STORE), body)


def _is_nonce(key: str) -> bool:
    """Whether `key` is what a browser sends: sixteen bytes in base64."""
    try:
        return len(base64.b64decode(key, validate=True)) == 16
    except (binascii.Error, ValueError):
        return False
