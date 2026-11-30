"""The console's process: `python -m autobot_server.console`, on `GAMEON1` only.

It reads the server's settings, refuses any host but `[server] hostname`
with the server's own one line (IC-1), reads the server's token to call the
server on loopback (IC-4), and binds `127.0.0.1` on `[server] console_port`.
The address is a constant of this module and not a setting, so that a typo
in the file cannot put the console on the LAN (IC-2). When the port is
taken it stops with one line naming the port.

It writes one timestamped line a request to its output: method, path,
status and seconds, and nothing of a body (IC-19). The make targets send
that output to `run/console.log`.

It is a separate process from the server and the server never depends on
it: the console stopped, crashed or never started changes nothing the
server does (IC-5).
"""

from __future__ import annotations

import contextlib
import signal
import socket
import sys
import threading
from datetime import datetime
from types import FrameType

from autobot_server.auth import TokenError, read_token, token_path
from autobot_server.config import (
    ServerConfigError,
    ServerSettings,
    checkout_root,
    config_path,
    load_settings,
)
from autobot_server.console import evaluation, playground, screens, voices
from autobot_server.console.app import ConsoleApp
from autobot_server.console.evaluation import Evaluation, Runner
from autobot_server.console.playground import Playground
from autobot_server.console.server_link import LinkError, Renewer, ServerLink
from autobot_server.console.store import ProfileStore
from autobot_server.console.voices import Voices
from autobot_server.hostcheck import WrongHostError, require_server_host
from autobot_server.http import serve
from autobot_server.ollama import Ollama

# Loopback, and nothing else: never a setting (IC-2).
BIND_ADDRESS = "127.0.0.1"

EXIT_OK = 0
# Worth another try: the port is taken.
EXIT_TRANSIENT = 1
# Another start would fail the same way: the host, the token, the file.
EXIT_PERMANENT = 2

READY_MESSAGE = "serving"


def log(message: str) -> None:
    """One timestamped line on stdout, which is the console's log."""
    stamp = datetime.now().astimezone().isoformat(timespec="seconds")
    print(f"{stamp} console: {message}", flush=True)


def build(settings: ServerSettings, token: str) -> tuple[ConsoleApp, ServerLink]:
    """The console's app and its link to the server, from the server's settings."""
    link = ServerLink(settings, token)
    store = ProfileStore(
        config_path(),
        cache_type=lambda: screens.cache_type(screens.run_command),
        models_root=checkout_root(),
    )
    console = screens.Console(
        store=store,
        link=link,
        # The model and context are not used to look at the runtime.
        ollama=Ollama(settings.runtime_url, settings.llm_model, settings.llm_context),
        address=f"http://{BIND_ADDRESS}:{settings.console_port}/",
    )
    get, post = screens.routes(console)
    trials = Playground(
        console=console,
        link=link,
        # A candidate is tried against Ollama directly, with its own model
        # and context (IC-16).
        runtime_for=lambda profile: Ollama(
            settings.runtime_url, profile.model, profile.context
        ),
    )
    measuring = Evaluation(console=console, link=link, runner=Runner())
    # Mother's voice: listed, heard, checked and chosen (MV-19).
    speaking = Voices(console=console, link=link, models_root=checkout_root())
    for more_get, more_post in (
        playground.routes(trials),
        evaluation.routes(measuring),
        voices.routes(speaking),
    ):
        get.update(more_get)
        post.update(more_post)
    return ConsoleApp(settings.console_port, get=get, post=post, log=log), link


def main() -> int:
    stop = threading.Event()

    def on_signal(signum: int, frame: FrameType | None) -> None:
        stop.set()

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    try:
        settings = load_settings()
        require_server_host(socket.gethostname(), settings.hostname)
        token = read_token(token_path())
    except (ServerConfigError, TokenError, WrongHostError) as error:
        print(error, file=sys.stderr, flush=True)
        return EXIT_PERMANENT
    app, link = build(settings, token)
    try:
        server = serve(app, settings.console_port, BIND_ADDRESS)
    except OSError as error:
        print(
            f"cannot bind port {settings.console_port}: {error.strerror}",
            file=sys.stderr,
            flush=True,
        )
        return EXIT_TRANSIENT
    renewer = Renewer(link, log=log)
    renewer.start()
    serving = threading.Thread(target=server.serve_forever, name="http", daemon=True)
    serving.start()
    log(f"{READY_MESSAGE} on http://{BIND_ADDRESS}:{settings.console_port}/")
    stop.wait()
    renewer.stop()
    if link.held:
        # A hold this console took ends with it; it would lapse by itself too.
        with contextlib.suppress(LinkError):
            link.release()
    server.shutdown()
    server.server_close()
    log("stopped")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
