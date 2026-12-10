"""The deck's port: HTTPS on the house LAN and loopback, and nothing else (DK-4, DK-37).

`serve` builds one standard library `ThreadingHTTPServer` on `[deck] port`
for each LAN address of the NUC and for `127.0.0.1`, each bound by its own
address and never to `0.0.0.0` (plan choice 5), so that the deck is never on
an interface nobody named. Every one of them speaks TLS with the house's own
certificate, `server.crt` and `server.key` under `secrets/deck/` (DK-38).
When either file is missing nothing is bound and `CertificateMissing` says
how to make them. No plain HTTP port is opened.

This module holds the sockets and nothing else: no route, no check and no
log line of its own. The handler reads a request, hands it to
`DeckApp.handle` and writes back what it answers. When the answer is the
WebSocket upgrade's `101`, the handler builds a `WebSocketConnection` on the
request's socket, starts it, hands it on with the admitted device, and lets
go of the socket without closing it.

The certificate's files are named to the TLS library and never opened here:
the key is a credential (`AGENTS.md`).

`lan_addresses` finds the NUC's LAN addresses from `ip -json addr show`,
parsed as JSON, as the neighbour table is (plan choice 4).
"""

from __future__ import annotations

import contextlib
import ipaddress
import json
import socket
import ssl
import subprocess
import threading
from collections.abc import Callable, Sequence
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from autobot.config import Config, DeviceConfig, resolve_repo_path
from autobot.daemon.web import DeckApp, Response
from autobot.daemon.websocket import WebSocketConnection

# Where `make deck-cert` puts the certificate and its key (DK-38).
CERT_DIR = Path("secrets/deck")
CERT_FILE = "server.crt"
KEY_FILE = "server.key"
NO_CERTIFICATE = "no deck certificate: run 'make deck-cert' first"

LOOPBACK = "127.0.0.1"
# Never bound: every interface at once, a WAN side among them (DK-37).
EVERY_ADDRESS = ("", "0.0.0.0", "::")

# The read of the machine's addresses, as JSON.
IP_ADDR = ("ip", "-json", "addr", "show")
# How long `ip` may take, in seconds.
IP_TIMEOUT = 2.0
# Interfaces that are not the house LAN though their addresses are of scope
# global: the bridges and pairs that containers and virtual machines make.
VIRTUAL_INTERFACES = ("docker", "br-", "veth", "virbr")

# The largest request body read, in bytes. No route of the deck takes one.
MAX_BODY = 64 * 1024
# How long a connection may take over its TLS handshake and over each
# request, and how long it may idle between two, in seconds.
REQUEST_SECONDS = 30.0

# Runs a command and gives its standard output; `OSError` or a non-zero exit raise.
type Run = Callable[[Sequence[str]], str]
# What an opened socket of the deck is handed to: the daemon's sessions.
type OnSocket = Callable[[WebSocketConnection, DeviceConfig], None]


class CertificateMissing(Exception):
    """The deck has no certificate to serve with. The message is one line."""

    def __init__(self) -> None:
        super().__init__(NO_CERTIFICATE)


def _run(argv: Sequence[str]) -> str:
    done = subprocess.run(
        list(argv), capture_output=True, text=True, timeout=IP_TIMEOUT, check=True
    )
    return done.stdout


def parse_addresses(output: str) -> list[str]:
    """The LAN addresses in `ip -json addr show`'s output, in its order.

    They are the IPv4 addresses of scope global, on interfaces that are not
    a container's or a virtual machine's. Loopback and `0.0.0.0` are never
    among them. Output that is not the JSON list `ip` writes raises
    `ValueError`.
    """
    interfaces = json.loads(output) if output.strip() else []
    if not isinstance(interfaces, list):
        # A `ValueError`, as output that is not JSON at all is.
        raise ValueError("ip -json addr did not answer a list")  # noqa: TRY004
    found: list[str] = []
    for interface in interfaces:
        if not isinstance(interface, dict):
            continue
        name = interface.get("ifname")
        if isinstance(name, str) and name.startswith(VIRTUAL_INTERFACES):
            continue
        entries = interface.get("addr_info")
        for entry in entries if isinstance(entries, list) else []:
            if not isinstance(entry, dict):
                continue
            if entry.get("family") != "inet" or entry.get("scope") != "global":
                continue
            local = entry.get("local")
            if not isinstance(local, str):
                continue
            try:
                address = ipaddress.IPv4Address(local)
            except ValueError:
                continue
            if address.is_loopback or address.is_unspecified:
                continue
            if str(address) not in found:
                found.append(str(address))
    return found


def lan_addresses(run: Run = _run) -> list[str]:
    """The NUC's LAN addresses: what the deck binds and what its certificate names.

    A failed `ip` raises (`OSError`, `subprocess.SubprocessError` or
    `ValueError`): the deck is not bound, and no certificate made, on a guess.
    """
    return parse_addresses(run(IP_ADDR))


class _Server(ThreadingHTTPServer):
    """One bound address of the deck, holding the app every request is handed to."""

    daemon_threads = True

    def __init__(
        self,
        address: str,
        port: int,
        app: DeckApp,
        on_socket: OnSocket,
        context: ssl.SSLContext,
    ):
        self.app = app
        self.on_socket = on_socket
        # The sockets handed on to a `WebSocketConnection`: not this server's to close.
        self._handed_on: set[int] = set()
        self._lock = threading.Lock()
        super().__init__((address, port), _Handler)
        # The handshake is made on the request's own thread (`_Handler.setup`),
        # so that a slow device never keeps the others from connecting.
        self.socket = context.wrap_socket(
            self.socket, server_side=True, do_handshake_on_connect=False
        )

    def hand_on(self, request: socket.socket) -> None:
        """Keep `request` open when its handler returns."""
        with self._lock:
            self._handed_on.add(id(request))

    def shutdown_request(self, request: Any) -> None:
        with self._lock:
            kept = id(request) in self._handed_on
            self._handed_on.discard(id(request))
        if not kept:
            super().shutdown_request(request)

    def handle_error(self, request: Any, client_address: Any) -> None:
        """Silent: a connection that fails, as one that does not trust the
        certificate does, is not a fault of the daemon's, and nothing of a
        request is written anywhere but the app's one line (DK-36)."""


class _Handler(BaseHTTPRequestHandler):
    """One request: read it, hand it to the app, write the answer."""

    server: _Server
    # A browser takes a `101` only from HTTP/1.1.
    protocol_version = "HTTP/1.1"
    timeout = REQUEST_SECONDS

    def setup(self) -> None:
        super().setup()
        if isinstance(self.connection, ssl.SSLSocket):
            self.connection.do_handshake()

    def do_GET(self) -> None:
        self._serve("GET")

    def do_HEAD(self) -> None:
        self._serve("HEAD")

    def do_POST(self) -> None:
        self._serve("POST")

    def do_PUT(self) -> None:
        self._serve("PUT")

    def do_PATCH(self) -> None:
        self._serve("PATCH")

    def do_DELETE(self) -> None:
        self._serve("DELETE")

    def do_OPTIONS(self) -> None:
        self._serve("OPTIONS")

    def log_message(self, format: str, *args: Any) -> None:
        """Silent: the app writes the one log line of each request."""

    def _serve(self, method: str) -> None:
        app = self.server.app
        # The address the request came from: the device gate looks it up (DK-8).
        peer = str(self.client_address[0])
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BODY:
            # The body is not read, so the connection cannot be used again.
            self.close_connection = True
            if length < 0:
                refused = app.refuse(method, self.path, 400, "bad Content-Length", peer)
            else:
                refused = app.refuse(
                    method,
                    self.path,
                    413,
                    f"the request body is over {MAX_BODY} bytes",
                    peer,
                )
            self._send(method, refused)
            return
        body = self.rfile.read(length) if length else b""
        headers = {name: value for name, value in self.headers.items()}
        response = app.handle(method, self.path, headers, body, peer)
        if response.status == 101 and response.device is not None:
            self._upgrade(response, response.device)
            return
        self._send(method, response)

    def _send(self, method: str, response: Response) -> None:
        if response.stream is not None:
            self._send_stream(method, response)
            return
        try:
            self.send_response(response.status)
            for name, value in response.headers:
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(response.body)))
            self.end_headers()
            if method != "HEAD":
                self.wfile.write(response.body)
        except OSError:
            # The device hung up.
            self.close_connection = True

    def _send_stream(self, method: str, response: Response) -> None:
        """Write a body as it is produced, each chunk flushed, until the device hangs up."""
        stream = response.stream
        assert stream is not None
        # It has no length, so the connection ends with it.
        self.close_connection = True
        try:
            self.send_response(response.status)
            for name, value in response.headers:
                self.send_header(name, value)
            self.send_header("Connection", "close")
            self.end_headers()
            if method == "HEAD":
                return
            self.wfile.flush()
            for chunk in stream:
                self.wfile.write(chunk)
                self.wfile.flush()
        except OSError:
            # The device hung up.
            pass
        finally:
            close = getattr(stream, "close", None)
            if callable(close):
                close()

    def _upgrade(self, response: Response, device: DeviceConfig) -> None:
        """Answer the handshake, then hand the socket to a `WebSocketConnection`."""
        # Whatever follows, this handler reads no further request.
        self.close_connection = True
        try:
            self.send_response(response.status)
            for name, value in response.headers:
                self.send_header(name, value)
            self.end_headers()
            self.wfile.flush()
        except OSError:
            return
        self.server.hand_on(self.connection)
        connection = WebSocketConnection(self.connection)
        connection.start()
        try:
            self.server.on_socket(connection, device)
        except Exception:
            connection.close(1011)
            raise

    def send_response(self, code: int, message: str | None = None) -> None:
        """The status line alone: no `Server` and no `Date` header says what runs here."""
        self.log_request(code)
        self.send_response_only(code, message)


class DeckServer:
    """The deck's bound addresses, each served on a thread of its own."""

    def __init__(self, servers: Sequence[_Server]):
        self._servers = tuple(servers)
        # What it bound: each LAN address and 127.0.0.1.
        self.addresses: tuple[str, ...] = tuple(
            str(server.server_address[0]) for server in self._servers
        )
        self._threads: list[threading.Thread] = []

    def start(self) -> None:
        """Serve: one thread per bound address."""
        if self._threads:
            return
        for server, address in zip(self._servers, self.addresses, strict=True):
            thread = threading.Thread(
                target=server.serve_forever, name=f"deck-{address}", daemon=True
            )
            thread.start()
            self._threads.append(thread)

    def shutdown(self) -> None:
        """Stop serving and let go of the port. Open WebSockets are their holder's to close."""
        for server in self._servers:
            if self._threads:
                server.shutdown()
            server.server_close()
        for thread in self._threads:
            thread.join()
        self._threads.clear()


def bind_addresses(addresses: Sequence[str]) -> tuple[str, ...]:
    """What the deck binds: each of `addresses`, then loopback, each once.

    `0.0.0.0` is every interface, a WAN side among them, and raises
    `ValueError` (DK-37).
    """
    for address in addresses:
        if address.strip() in EVERY_ADDRESS:
            raise ValueError("the deck binds the LAN address and loopback only")
    return tuple(dict.fromkeys((*(item.strip() for item in addresses), LOOPBACK)))


def serve(
    app: DeckApp,
    config: Config,
    addresses: Sequence[str],
    on_socket: OnSocket,
    *,
    cert_dir: Path = CERT_DIR,
) -> DeckServer:
    """The deck bound on `[deck] port`, over TLS; `start()` serves it.

    `CertificateMissing` when the certificate or its key is not there, before
    anything is bound.
    """
    directory = resolve_repo_path(cert_dir)
    certificate, key = directory / CERT_FILE, directory / KEY_FILE
    if not certificate.is_file() or not key.is_file():
        raise CertificateMissing
    bound = bind_addresses(addresses)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(certfile=str(certificate), keyfile=str(key))
    servers: list[_Server] = []
    try:
        for address in bound:
            servers.append(_Server(address, config.deck.port, app, on_socket, context))
    except OSError:
        for server in servers:
            with contextlib.suppress(OSError):
                server.server_close()
        raise
    return DeckServer(servers)
