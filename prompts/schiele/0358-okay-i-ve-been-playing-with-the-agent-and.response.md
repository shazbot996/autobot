---
run: schiele/0358
at: 2026-12-10T16:20:06.846Z
mode: direct
agent: direct:general
model: claude:claude-fable-5-1
target: null
template: direct/general
prompt-sha: 23d228fc84d5
template-sha: f7093a112dd1
commit: f64eb20+
attachments: []
read:
  - AGENTS.md
  - src/autobot/tui/screens/reflexes.py
  - src/autobot/tui/reflex_actions.py
  - src/autobot/agents/core.py
  - src/autobot/config.py
  - src/autobot/daemon/service.py
  - src/autobot/tui/face.py
outcome: success
usage:
  input: 4616220
  output: 62859
  peak: 181654
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: build
  turns: 96
  sandbox: true
  changed:
    - AGENTS.md
    - CHANGELOG.md
    - config/autobot.toml
    - docs/context/SCHEMA.md
    - src/autobot/agents/core.py
    - src/autobot/config.py
    - src/autobot/tui/face.py
    - src/autobot/tui/reflex_actions.py
    - src/autobot/tui/router.py
    - src/autobot/tui/screens/reflexes.py
    - tests/agents/test_core_modes.py
    - tests/test_config_reflexes.py
    - tests/tui/test_tui_face.py
    - tests/tui/test_tui_reflex_actions.py
    - tests/tui/test_tui_reflexes_screen.py
---

Done. Here is what I built, and two decisions you should know about.

## The voice toggle: "long question" / "short question"

Your instinct was right: `long question` already existed as the `compose` reflex, so I gave it a twin and made the pair set a **standing listening mode** rather than a one-off:

- **`autobot, long question`** (`compose`) sets the standing mode to *composing*: from then on every turn of Mother's starts composing, and if she is running she switches at once (as before).
- **`autobot, short question`** (new `quick` reflex) sets it back to *quick*. Said while she is composing, she keeps what you have gathered and the next pause takes it, so you lose nothing.
- Both work **with no session running** ("autobot, long question" at the root), where the heard tone says the setting changed and the detail shows `listening mode: composing`. They are always "ready" on the deck's skills panel.
- When composing is the standing mode, Mother enters it **silently** after each answer (header `COMPOSING (n)` and the caught tones say so); only an explicit "long question" gets the spoken "Go ahead. Say that's all when you're done."
- `[timing] listening_mode = "quick"` is what the daemon starts from. The spoken toggle holds for as long as the daemon runs; it does **not** write the config file. I chose that on purpose: a voice command writing `config/autobot.toml` from the daemon is new ground, and the screen writes the file instead. Say so if you want the reflex to persist it.

## The timing screen

The "Reflexes, timing" screen (panel 4) is now the timing studio, rather than a new board entry, since the board spec names the entries:

- **Listening mode** is the first setting after Command wait; Enter turns it quick ↔ composing and writes it.
- Every entry's hint names its mode (*Quick mode*, *Composing mode*, *Both modes*) and its shipped default; a changed value shows the default beside it, e.g. `Quick pause: 1.2 s (default 0.9 s)`.
- In a terminal taller than the minimum the panel sums the modes up above the reflex list: `Quick: pause 0.9 s, caught tone on, semantic check off.` / `Composing: "More?" after 8 s, 3 times, then she waits.` At the minimum size the eleven reflexes take the heading's row.

## Checks

`mypy` clean; `ruff check` and `ruff format --check` on `src`/`tests` clean (`make lint` fails only because the sandbox cannot read `.claude/loop.md`). `make test`: 3619 passed; the 36 failures/9 errors are the Unix-socket suites (sandbox refuses `socket()`) plus pre-existing ones on the owner's committed config and the server contract version, none from this change.

**Needs a follow-up outside this run:** spec TT-1 says "every session starts quick", which the standing mode supersedes; the spec should be revised to say every turn starts in the standing mode.

### Files changed
- `src/autobot/config.py`: `REFLEX_QUICK`, `MODE_REFLEX_ACTIONS`, `LISTENING_MODES`, `TimingConfig.listening_mode` and its loader check; `short question` in the defaults.
- `config/autobot.toml`: the `short question` reflex, `[timing] listening_mode`, comments.
- `src/autobot/agents/core.py`: turns start in `face.listening_mode`; silent composing entry; the `quick(face)` verb; detail lines.
- `src/autobot/tui/face.py`: `FaceContext.listening_mode`; mode reflexes always ready; docstring.
- `src/autobot/tui/router.py`: forwards `quick`.
- `src/autobot/tui/reflex_actions.py`: the mode reflexes set the standing mode, session or none.
- `src/autobot/tui/screens/reflexes.py`: Listening mode entry, grouping, defaults in hints and labels, mode summary lines, panel layout for eleven reflexes.
- `tests/test_config_reflexes.py`, `tests/tui/test_tui_reflexes_screen.py`, `tests/tui/test_tui_reflex_actions.py`, `tests/agents/test_core_modes.py`, `tests/tui/test_tui_face.py`: updated and new tests.
- `AGENTS.md`, `CHANGELOG.md`, `docs/context/SCHEMA.md`: the eleven reflexes, the standing mode and the screen's new shape.
