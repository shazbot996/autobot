"""The console's calls to the server, on loopback, with the server's token (IC-4, IC-5).

The console is a separate process: it reads the server's state from `GET
/health` and changes it only through the admin path (IC-6). A voice is
heard through the admin path too, `speak`, and never through `/v1/tts`,
which is the NUC's (IC-20, MV-20). Every call goes
to `http://127.0.0.1:<the server's port>` and carries the server's bearer
token in its header. The token is read once, by the console's `__main__`,
from the server's own token file; it is held here and nowhere else: it is
never sent to the browser, never logged, and never part of an error's
message.

A hold is a lease the console must renew (IC-6). `Renewer` renews it every
five minutes for as long as this link holds one, so that a hold lasts as
long as the console wants it, and lapses by itself ten minutes after a
console that died.
"""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from typing import Any, Protocol

from autobot_server.admin import (
    HOLD_PATH,
    RELEASE_PATH,
    RELOAD_PATH,
    SPEAK_PATH,
    VOICES_PATH,
)
from autobot_server.chat import CHAT_PATH
from autobot_server.config import ServerSettings
from autobot_server.contract import ContractError, Health
from autobot_server.ollama import Reply
from autobot_server.route import ROUTE_PATH

LOOPBACK = "127.0.0.1"
HEALTH_PATH = "/health"
# How long a call of the server may take, in seconds.
TIMEOUT = 10.0
# A reload loads and warms models: the speech model alone can take a minute.
RELOAD_TIMEOUT = 180.0
# A line spoken whole: a sentence takes the engine well under this.
SPEAK_TIMEOUT = 30.0
# How long one read of a streamed chat may wait, in seconds.
STREAM_TIMEOUT = 180.0
# How often a hold is renewed, in seconds: half its ten minutes.
RENEW_SECONDS = 300.0

# Opens a request to the server: method, URL, body or none, headers, timeout.
type LinkOpener = Callable[[str, str, bytes | None, Mapping[str, str], float], Reply]


class LinkError(Exception):
    """The server did not answer, or refused. The message is one line, without the token."""


def open_link(
    method: str,
    url: str,
    body: bytes | None,
    headers: Mapping[str, str],
    timeout: float,
) -> Reply:
    """`urllib`'s opener."""
    request = urllib.request.Request(
        url, data=body, headers=dict(headers), method=method
    )
    reply: Reply = urllib.request.urlopen(request, timeout=timeout)
    return reply


class ServerLink:
    """The server on this host, as the console calls it."""

    def __init__(
        self,
        settings: ServerSettings,
        token: str,
        *,
        opener: LinkOpener = open_link,
    ):
        self._base = f"http://{LOOPBACK}:{settings.port}"
        self._token = token
        self._open = opener
        self._lock = threading.Lock()
        self._held = False

    @property
    def held(self) -> bool:
        """Whether this console took a hold it has not released."""
        with self._lock:
            return self._held

    def health(self) -> Health:
        """The server's `/health`; `LinkError` when it does not answer."""
        try:
            return Health.from_json(self._json("GET", HEALTH_PATH, None, TIMEOUT))
        except ContractError as error:
            raise LinkError(
                f"the server's /health is not the contract's: {error}"
            ) from None

    def hold(self) -> dict[str, Any]:
        """Take the hold, or renew it: `route` and `chat` report not ready (IC-6)."""
        answer = self._json("POST", HOLD_PATH, b"", TIMEOUT)
        with self._lock:
            self._held = True
        return answer

    def release(self) -> dict[str, Any]:
        """End the hold."""
        with self._lock:
            self._held = False
        return self._json("POST", RELEASE_PATH, b"", TIMEOUT)

    def reload(self) -> dict[str, Any]:
        """Have the server run the installed profile as the file now names it."""
        return self._json("POST", RELOAD_PATH, b"", RELOAD_TIMEOUT)

    def route(self, body: Mapping[str, Any]) -> dict[str, Any]:
        """One routing request, as the NUC sends it."""
        return self._json("POST", ROUTE_PATH, _encode(body), TIMEOUT)

    def chat_stream(self, body: Mapping[str, Any]) -> Reply:
        """One streamed chat request: the server's reply, open, a line at a time.

        Closing the reply is the cancel (EC-11).
        """
        return self._reply("POST", CHAT_PATH, _encode(body), STREAM_TIMEOUT)

    def voices(self) -> dict[str, Any]:
        """The engine's name and directory, the voices it offers, and the one that runs."""
        return self._json("POST", VOICES_PATH, b"", TIMEOUT)

    def speak(self, text: str, voice: str) -> bytes:
        """One line in one of the engine's voices, as a WAV file's bytes (MV-20).

        The text goes in the request's body and nowhere else: it is not
        part of any error's message.
        """
        reply = self._reply(
            "POST", SPEAK_PATH, _encode({"text": text, "voice": voice}), SPEAK_TIMEOUT
        )
        try:
            return b"".join(reply)
        except OSError as error:
            raise LinkError(
                f"the server at {self._base} stopped answering: {type(error).__name__}"
            ) from None
        finally:
            reply.close()

    def _reply(
        self, method: str, path: str, body: bytes | None, timeout: float
    ) -> Reply:
        headers = {"Authorization": f"Bearer {self._token}"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        try:
            return self._open(method, f"{self._base}{path}", body, headers, timeout)
        except urllib.error.HTTPError as error:
            raise LinkError(
                f"the server answered {path} with {error.code}: {_reason(error)}"
            ) from None
        except OSError as error:
            reason = (
                getattr(error, "reason", None) or error.strerror or type(error).__name__
            )
            raise LinkError(
                f"the server at {self._base} is not answering: {reason}"
            ) from None

    def _json(
        self, method: str, path: str, body: bytes | None, timeout: float
    ) -> dict[str, Any]:
        reply = self._reply(method, path, body, timeout)
        try:
            raw = b"".join(reply)
        except OSError as error:
            raise LinkError(
                f"the server at {self._base} stopped answering: {type(error).__name__}"
            ) from None
        finally:
            reply.close()
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise LinkError(
                f"the server answered {path} with something that is not JSON"
            ) from None
        if not isinstance(data, dict):
            raise LinkError(
                f"the server answered {path} with something that is not an object"
            )
        return data


def _encode(body: Mapping[str, Any]) -> bytes:
    return json.dumps(body, ensure_ascii=False).encode("utf-8")


def _reason(error: urllib.error.HTTPError) -> str:
    """The server's own one-line reason for an HTTP error, when it gave one."""
    try:
        data = json.loads(error.read().decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return str(error.reason)
    reason = data.get("error") if isinstance(data, dict) else None
    return str(reason).splitlines()[0] if reason else str(error.reason)


class Holder(Protocol):
    """What a `Renewer` needs of a link: whether it holds, and the renewal."""

    @property
    def held(self) -> bool: ...

    def hold(self) -> object: ...


class Renewer:
    """Renews the link's hold every five minutes, while it has one."""

    def __init__(
        self,
        link: Holder,
        *,
        seconds: float = RENEW_SECONDS,
        log: Callable[[str], None] = lambda line: None,
    ):
        self._link = link
        self._seconds = seconds
        self._log = log
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def tick(self) -> bool:
        """Renew the hold when one is held; whether a renewal was sent."""
        if not self._link.held:
            return False
        try:
            self._link.hold()
        except LinkError as error:
            # The lease then lapses by itself, which is what it is for.
            self._log(f"the hold was not renewed: {error}")
        return True

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="renew", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1.0)

    def _run(self) -> None:
        while not self._stop.wait(self._seconds):
            self.tick()
