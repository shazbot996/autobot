"""The console's sessions: a cookie for the page, and a token for every change (IC-3).

The first `GET` of the page starts a session. Its id goes to the browser as
an `HttpOnly`, `SameSite=Strict` cookie, which a script cannot read and
another site's request does not carry. Its token is embedded in the page,
and every request that changes anything must send it back in a header:
another site can make the browser send a request to `127.0.0.1`, but it
cannot read the page to learn the token.

Sessions are a dictionary in the console's memory. They end when the console
stops, and nothing of them is written anywhere.
"""

from __future__ import annotations

import hmac
import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass

# The bytes of randomness in a session's id and in its token.
TOKEN_BYTES = 32


@dataclass(frozen=True)
class Session:
    """One page's session: the cookie's value, and the token its changes carry."""

    id: str
    token: str


class Sessions:
    """The sessions the console has started since it started itself."""

    def __init__(self, random: Callable[[], str] | None = None):
        self._random = random or (lambda: secrets.token_urlsafe(TOKEN_BYTES))
        self._lock = threading.Lock()
        self._sessions: dict[str, Session] = {}

    def start(self) -> Session:
        """A new session, with an id and a token no one could guess."""
        session = Session(id=self._random(), token=self._random())
        with self._lock:
            self._sessions[session.id] = session
        return session

    def get(self, cookie: str) -> Session | None:
        """The session whose cookie is `cookie`; None when there is none."""
        with self._lock:
            return self._sessions.get(cookie) if cookie else None

    def check(self, cookie: str, header_token: str) -> bool:
        """Whether `cookie` names a session and `header_token` is its token."""
        session = self.get(cookie)
        if session is None or not header_token:
            return False
        return hmac.compare_digest(header_token.encode(), session.token.encode())
