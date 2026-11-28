"""The inference server's console: a web page on `GAMEON1`, for the owner at the PC.

    python -m autobot_server.console

A second program on `GAMEON1`, beside the server and never part of it (IC-5).
It is where the owner looks at the home model and changes how it answers the
house: its profiles, its parameters, its prompts, and the models Ollama
holds. It binds `127.0.0.1` only, on `[server] console_port`, and is opened
from a browser on the PC itself (IC-2).

It is built as the server is, from the standard library, with no web
framework and no build step (IC-7). It reuses the server's own modules, so
that what it shows and tries is what the server would send, and it never
imports `autobot`: only `.venv-server` exists on this host.

- `app`: the dispatch, a pure function of the request, with the Host, Origin
  and session checks (IC-3).
- `sessions`: the page's session and its token.
- `server_link`: the calls to the server on loopback, carrying the server's
  token, which never reaches the browser (IC-4).
- `store`: the profiles written back to `config/autobot.toml` with its
  comments kept (IC-10).
- `screens`: what each screen shows, as JSON, and what it changes.
- `explain`: the settings in plain words, with their safe ranges (IC-13,
  IC-26).
- `nuc_config` and `render`: the NUC's agents and routes read from the
  checkout, and its prompts rendered as the NUC renders them (IC-15).
- `static/`: the page, its script and its style. The script draws what the
  dispatch answers and decides nothing (IC-23).

The console opens connections to loopback only: the server, and Ollama at
`[server] runtime_url`. It takes, sends and stores no audio, holds no cloud
credential, and keeps no conversation (IC-19, IC-21).
"""
