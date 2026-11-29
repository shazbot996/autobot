"""The Face screen, opened from the main menu of the real `App` on fakes."""

import curses
from pathlib import Path
from typing import Any

import pytest
from tui_fakes import (
    CONFIG_TEXT,
    ENTER,
    ESC,
    F1,
    UP,
    Harness,
    Key,
    fake_colour_theme,
    make_harness,
)

from autobot.agents.question import COUNT_WORDS, INVITE
from autobot.tui.app import FRAME_MS, MIN_HEIGHT, MIN_WIDTH
from autobot.tui.echo import FINISHED, HEARD, PLAYING_BACK, RECORD_SECONDS, SPEECH_LINE
from autobot.tui.face_ticker import DOWN_TEXT
from autobot.tui.router import LISTENING, ROUTED
from autobot.tui.runner import listener_hold_argv
from autobot.tui.screens.face import FaceScreen
from autobot.tui.tree_game import Position

# Tab opens the face from the main menu (AG-8).
FACE = 9
AT = "2026-11-27T05:40:00.000+00:00"
PROMPT = 'Say "autobot" to wake me.'
OFF_NUC = "the face's microphone and voice runs on the NUC only; this host is testbox"
# One frame of the fake clock, and the microphone audio it brings.
FRAME = 0.1
FRAME_SAMPLES = 1600
# The one rule these tests route by: "echo" runs the echo.
ECHO_ONLY = (
    CONFIG_TEXT
    + """
[[routes]]
command = "echo"
agent = "echo"
"""
)


def heard(text: str, stretch: int) -> dict[str, Any]:
    return {
        "event": "transcript",
        "phrase": "autobot",
        "kind": "text_match",
        "text": text,
        "stretch": stretch,
        "at": AT,
    }


def turn(text: str, stretch: int) -> dict[str, Any]:
    """What the listener publishes for a stretch said in its session."""
    return {
        "event": "turn",
        "stretch": stretch,
        "text": text,
        "transcriber": "local:tiny.en",
        "at": AT,
    }


def woke(stretch: int) -> list[dict[str, Any]]:
    """What the listener publishes for a stretch that woke it."""
    return [
        heard("hey autobot", stretch),
        {
            "event": "score",
            "phrase": "autobot",
            "kind": "text_match",
            "score": 1.0,
            "stretch": stretch,
            "at": AT,
        },
        {
            "event": "wake",
            "phrase": "autobot",
            "target": "ack",
            "kind": "text_match",
            "score": 1.0,
            "at": AT,
        },
    ]


def face_frames(harness: Harness) -> list[str]:
    return [frame for frame in harness.screen.frames if "═ Face " in frame]


def ticker_row(rows: int) -> int:
    """The last row inside the frame: the frame is rows 1 to rows - 3."""
    return rows - 4


def character(frame: str) -> list[str]:
    """The autobot panel of a frame, as its rows."""
    lines = frame.splitlines()
    top = next(index for index, line in enumerate(lines) if "┌─ autobot " in line)
    left = lines[top].index("┌─ autobot ")
    panel = []
    for line in lines[top + 1 :]:
        cut = line[left:]
        if cut.startswith("└"):
            break
        panel.append(cut)
    return panel


@pytest.mark.parametrize(("rows", "cols"), [(MIN_HEIGHT, MIN_WIDTH), (40, 120)])
def test_face_opens_from_the_main_menu_with_its_layout(
    tmp_path: Path, rows: int, cols: int
) -> None:
    harness = make_harness(
        tmp_path, [FACE, -1, -1, ESC, "q"], hostname="nuc", rows=rows, cols=cols
    )
    assert harness.run() == 0
    frame = face_frames(harness)[-1]
    lines = frame.splitlines()
    # The header is the first row inside the frame.
    assert lines[2].lstrip("║ ").startswith("MIC")
    assert "FACE" in lines[2]
    assert lines[2].rstrip("║ ").endswith("listener: down")
    for title in ("┌─ Summary ", "┌─ autobot ", "┌─ Map "):
        assert title in frame, title
    # The summary panel is left of the character, and above the detail panel.
    summary = next(index for index, line in enumerate(lines) if "Summary" in line)
    assert "┌─ autobot " in lines[summary]
    assert lines[summary].index("Summary") < lines[summary].index("autobot")
    detail = next(index for index, line in enumerate(lines) if "┌─ Map " in line)
    assert detail > summary
    # Before a wake the map shows the root's box, with the protagonist on it.
    below = "\n".join(lines[detail:])
    assert "│ autobot │" in below
    assert "╭─╮╭─╮" in below
    box = next(i for i, line in enumerate(lines) if "│ autobot │" in line)
    eyes = next(i for i, line in enumerate(lines) if "╭─╮╭─╮" in line)
    assert detail < eyes < box
    assert PROMPT in frame
    # Disconnected, the ticker on the last row inside the frame says so.
    assert DOWN_TEXT in lines[ticker_row(rows)]
    # On the NUC, the microphone opened and the lines were rendered once:
    # the echo's, and the question agent's invitation and count.
    assert harness.audio.opened == [3]
    assert [call[0] for call in harness.voice.calls] == [
        SPEECH_LINE,
        INVITE,
        *COUNT_WORDS,
    ]
    # Leaving closed the stream and the event stream.
    assert all(stream.closed for stream in harness.audio.streams)
    assert harness.events.closes >= 1
    assert all(
        len(row) <= cols
        for frame in harness.screen.frames
        for row in frame.splitlines()
    )


def test_a_wake_pops_on_the_ticker_and_the_eyes_react(tmp_path: Path) -> None:
    rows = MIN_HEIGHT
    harness = make_harness(
        tmp_path,
        [],
        theme="dark",
        rows=rows,
        cols=MIN_WIDTH,
        config_text=ECHO_ONLY,
    )
    clock = FakeClock()
    harness.app.services.clock = clock
    screen = harness.screen
    before: list[list[str]] = []
    after: list[list[str]] = []
    popped: list[tuple[str, int, int]] = []
    delays: list[int] = []

    def look(into: list[list[str]]) -> Key:
        return lambda: into.append(character(screen.text()))

    def ticker() -> None:
        row = ticker_row(rows)
        text = screen.text().splitlines()[row]
        at = text.index("autobot")
        hey = text.index("hey")
        popped.append((text, screen.attr_at(row, at), screen.attr_at(row, hey)))
        # The face times its frames by the ticker's next column.
        delays.append(screen.delay)

    def frame() -> None:
        clock.now += FRAME

    screen.keys = [
        FACE,
        -1,
        look(before),
        lambda: harness.events.feed(*woke(1)),
        -1,
        look(after),
        *[frame] * 14,
        ticker,
        ESC,
        "q",
    ]
    assert harness.run() == 0
    theme = fake_colour_theme("dark")
    text, wake_attr, plain_attr = popped[0]
    assert "hey autobot" in text
    assert wake_attr == theme.wake
    assert plain_attr == theme.normal != theme.wake
    assert 1 <= delays[0] < FRAME_MS
    assert before[0] != after[0]
    assert screen.saw("listener: connected")
    # The wake only wakes autobot: it listens for a command, and no echo runs.
    assert screen.saw(LISTENING.format(commands='"echo"'))
    assert not screen.saw(HEARD)


def test_a_disconnected_stream_puts_the_down_sentence_on_the_ticker(
    tmp_path: Path,
) -> None:
    rows = MIN_HEIGHT
    harness = make_harness(tmp_path, [], rows=rows, cols=MIN_WIDTH)
    clock = FakeClock()
    harness.app.services.clock = clock
    shown: list[str] = []

    def look() -> None:
        shown.append(harness.screen.text().splitlines()[ticker_row(rows)])

    def frame() -> None:
        clock.now += FRAME

    harness.screen.keys = [
        FACE,
        lambda: harness.events.feed(heard("good morning", 1)),
        *[frame] * 14,
        look,
        harness.events.drop,
        -1,
        look,
        ESC,
        "q",
    ]
    assert harness.run() == 0
    assert "good morning" in shown[0] and DOWN_TEXT not in shown[0]
    assert DOWN_TEXT in shown[1] and "good morning" not in shown[1]


def test_off_the_nuc_the_face_opens_with_its_audio_idle(tmp_path: Path) -> None:
    harness = make_harness(tmp_path, [FACE, -1, ESC, "q"], hostname="testbox")
    assert harness.run() == 0
    screen = harness.screen
    assert screen.saw("═ Face ")
    # The face is a view of the daemon's session: it opens the same on any
    # machine, and refuses nothing, because it opens nothing (DK-34).
    assert not screen.saw(OFF_NUC)
    assert screen.saw("OFF")
    assert screen.saw(PROMPT)
    # Nothing was opened and nothing was rendered.
    assert harness.audio.streams == []
    assert harness.voice.calls == []


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def test_an_agents_view_scrolls_with_the_monitors_keys(tmp_path: Path) -> None:
    harness = make_harness(tmp_path, [], rows=MIN_HEIGHT, cols=MIN_WIDTH)
    clock = FakeClock()
    harness.app.services.clock = clock

    def fill() -> None:
        view = harness.app.views[-1]
        assert isinstance(view, FaceScreen)
        # An agent's running view is shown, as it is while the agent runs.
        view._level = Position("agents", "time", "running")
        # Its answer's linger is not over: the session's screen is not home.
        view.model.at_home = False
        for number in range(1, 31):
            view.model.detail.append(f"detail line {number}")

    def later() -> None:
        clock.now += 1.0

    harness.screen.keys = [
        FACE,
        fill,
        later,
        -1,
        UP,
        UP,
        -1,
        curses.KEY_END,
        -1,
        ESC,
        "q",
    ]
    assert harness.run() == 0
    screen = harness.screen
    frames = face_frames(harness)
    # The panel is the agent's, titled with its name, and no map is drawn.
    assert "┌─ time " in frames[-1]
    assert "┌─ Map " not in frames[-1] and "│ autobot │" not in frames[-1]
    assert any("detail line 30" in frame for frame in frames)
    assert screen.saw("scrolled back 2 lines: End follows")
    assert "detail line 30" in frames[-1]
    assert "scrolled back" not in frames[-1]


def test_the_scroll_keys_do_nothing_on_the_map(tmp_path: Path) -> None:
    harness = make_harness(tmp_path, [FACE, -1, UP, curses.KEY_PPAGE, -1, ESC, "q"])
    assert harness.run() == 0
    view_frames = face_frames(harness)
    assert all("scrolled back" not in frame for frame in view_frames)
    assert "┌─ Map " in view_frames[-1]


def test_help_names_the_face_screens_keys(tmp_path: Path) -> None:
    harness = make_harness(tmp_path, [FACE, -1, F1, -1, ENTER, ESC, "q"], rows=40)
    assert harness.run() == 0
    assert harness.screen.saw("Up, Down       scroll an agent's view")
    assert harness.screen.saw("Tab            back to the main menu (also Esc)")


# --- the game screen ----------------------------------------------------------

TREE = (
    CONFIG_TEXT
    + """
[[routes]]
command = "weather"
agent = "weather"

[[routes]]
command = "time"
agent = "time"
"""
)
QUESTION = "Shall I look it up?"
CONFIRMING = (
    TREE
    + f"""
[[agents]]
name = "weather"
confirm_entry = true
confirm_entry_question = "{QUESTION}"
"""
)


def panel_rows(frame: str, title: str) -> list[str]:
    """The rows of the panel `title` of a frame, cut to its columns, its title row first."""
    lines = frame.splitlines()
    top = next(index for index, line in enumerate(lines) if f"┌─ {title} " in line)
    left = lines[top].index(f"┌─ {title} ")
    right = lines[top].index("┐", left) + 1
    rows = []
    for line in lines[top:]:
        rows.append(line[left:right])
        if line[left:right].startswith("└"):
            break
    return rows


def map_rows(frame: str) -> list[str]:
    """The rows of the Map panel of a frame, its title row first."""
    return panel_rows(frame, "Map")


def skills_text(frame: str) -> str:
    """What the Skills panel of a frame says, its wrapped lines joined again."""
    inside = [row[1:-1].strip() for row in panel_rows(frame, "Skills")[1:-1]]
    return " ".join(row for row in inside if row)


def skill_cell(harness: Harness, text: str) -> tuple[int, int]:
    """Where a skill's row starts on the screen: the cell of its mark."""
    lines = harness.screen.text().splitlines()
    top = next(index for index, line in enumerate(lines) if "┌─ Skills " in line)
    left = lines[top].index("┌─ Skills ")
    right = lines[top].index("┐", left)
    for row in range(top + 1, len(lines)):
        at = lines[row].find(f" {text}", left, right)
        if at >= 0:
            return row, at - 1
    raise AssertionError(f"no skill row reads {text!r}")


def green_text(harness: Harness) -> str:
    """The characters of the detail panel drawn in the theme's green, row by row."""
    screen = harness.screen
    ok = harness.app.canvas.theme.ok
    lines = screen.text().splitlines()
    top = next(index for index, line in enumerate(lines) if "┌─ Map " in line)
    return "\n".join(
        "".join(
            screen.grid[row][col] if screen.attr_at(row, col) == ok else " "
            for col in range(screen.cols)
        ).rstrip()
        for row in range(top, len(lines) - 2)
    )


@pytest.mark.parametrize(("rows", "cols"), [(MIN_HEIGHT, MIN_WIDTH), (40, 120)])
def test_the_protagonist_walks_the_tree_as_the_session_moves(
    tmp_path: Path, rows: int, cols: int
) -> None:
    harness = make_harness(
        tmp_path,
        [],
        hostname="nuc",
        rows=rows,
        cols=cols,
        config_text=CONFIRMING,
        theme="light",
    )
    clock = FakeClock()
    harness.app.services.clock = clock
    seen: dict[str, str] = {}
    green: dict[str, str] = {}

    def frame() -> None:
        clock.now += FRAME

    def look(name: str) -> Key:
        def note() -> None:
            seen[name] = harness.screen.text()
            green[name] = green_text(harness)

        return note

    harness.screen.keys = [
        FACE,
        -1,
        look("idle"),
        lambda: harness.events.feed(*woke(1)),
        *[frame] * 8,
        look("agents"),
        lambda: harness.events.feed(turn("weather", 2)),
        *[frame] * 8,
        look("weather"),
        ESC,
        "q",
    ]
    assert harness.run() == 0
    # Before a wake: the root's box, in green, with the protagonist on it.
    idle = "\n".join(map_rows(seen["idle"]))
    assert "┌─ Map " in idle and "│ autobot │" in idle and "╭─╮╭─╮" in idle
    assert "autobot" in green["idle"]
    assert "say [cancel] to go back" not in seen["idle"]
    # The skills are left of the map, and the map holds none of them (FS-16).
    for shot in (seen["idle"], seen["agents"]):
        top = next(line for line in shot.splitlines() if "┌─ Map " in line)
        assert "┌─ Skills " in top
        assert top.index("┌─ Skills ") < top.index("┌─ Map ")
        skills = panel_rows(shot, "Skills")
        # Cancel and Go back come last; in a small terminal the `Always`
        # heading above them is the first thing to go.
        bullets = [row for row in skills if "●" in row]
        assert "● cancel" in bullets[-2] and "● go back" in bullets[-1]
        mapped = "\n".join(map_rows(shot))
        for text in ("Always", "Reflexes", "stop talking", "check progress"):
            assert text not in mapped, text
    # After the wake he stands on the agents' level.
    agents = map_rows(seen["agents"])
    assert any("╭─╮╭─╮" in line for line in agents)
    assert "say [cancel] to go back" not in agents[0]
    assert "autobot" not in green["agents"]
    # After the command the weather box is green, and its question is under it.
    weather = "\n".join(map_rows(seen["weather"]))
    assert "weather" in green["weather"]
    assert "time" not in green["weather"]
    assert QUESTION in weather
    assert all(
        len(row) <= cols
        for frame in harness.screen.frames
        for row in frame.splitlines()
    )


def test_while_an_agent_runs_the_panel_is_its_view_and_no_map(tmp_path: Path) -> None:
    harness = make_harness(
        tmp_path, [], hostname="nuc", rows=40, cols=120, config_text=TREE
    )
    clock = FakeClock()
    harness.app.services.clock = clock

    def frame() -> None:
        clock.now += FRAME

    shots: list[str] = []
    harness.screen.keys = [
        FACE,
        -1,
        lambda: harness.events.feed(*woke(1)),
        -1,
        lambda: harness.events.feed(turn("what time is it", 2)),
        *[frame] * 5,
        lambda: shots.append(harness.screen.text()),
        # The answer, spoken in under 4 s, stays readable after the agent has
        # ended, for the time agent's linger of 2 s...
        *[frame] * 40,
        lambda: shots.append(harness.screen.text()),
        # ...and then the protagonist is back on the map, at the root.
        *[frame] * 30,
        lambda: shots.append(harness.screen.text()),
        ESC,
        "q",
    ]
    assert harness.run() == 0
    running, lingering, back = shots
    for shot in (running, lingering):
        assert "┌─ time " in shot and "┌─ Map " not in shot
        assert "│ autobot │" not in shot
        assert "Friday, November 27, 2026" in shot and "15:42:07" in shot
    assert "It's 3:42 in the afternoon." in running
    assert "┌─ Map " in back and "│ autobot │" in back
    # The time agent started no command and looked nothing up.
    assert harness.launch.calls == [] and harness.lookup.calls == []


def test_a_wake_ends_the_lingering_view_at_once(tmp_path: Path) -> None:
    harness = make_harness(
        tmp_path, [], hostname="nuc", rows=40, cols=120, config_text=TREE
    )
    clock = FakeClock()
    harness.app.services.clock = clock

    def frame() -> None:
        clock.now += FRAME

    shots: list[str] = []
    harness.screen.keys = [
        FACE,
        -1,
        lambda: harness.events.feed(*woke(1)),
        -1,
        lambda: harness.events.feed(turn("time", 2)),
        # The answer has been spoken, and its view lingers.
        *[frame] * 45,
        lambda: shots.append(harness.screen.text()),
        lambda: harness.events.feed(*woke(3)),
        frame,
        lambda: shots.append(harness.screen.text()),
        ESC,
        "q",
    ]
    assert harness.run() == 0
    assert "┌─ time " in shots[0]
    assert "┌─ Map " in shots[1]


def test_on_the_nuc_a_wake_and_echo_run_the_echo_on_the_screen(
    tmp_path: Path,
) -> None:
    harness = make_harness(
        tmp_path, [], hostname="nuc", rows=40, cols=120, config_text=ECHO_ONLY
    )
    clock = FakeClock()
    harness.app.services.clock = clock
    audio = harness.audio
    before = sorted(tmp_path.rglob("*"))

    def frame() -> None:
        clock.now += FRAME
        if audio.on_block is not None:
            audio.feed(3000, FRAME_SAMPLES)

    harness.screen.keys = [
        FACE,
        -1,
        lambda: harness.events.feed(*woke(1)),
        -1,
        # The command, among other words, routes to the echo.
        lambda: harness.events.feed(turn("please echo my voice", 2)),
        -1,
        -1,
        # autobot speaks now: what is heard meanwhile is not shown.
        lambda: harness.events.feed(heard("you will not see this", 3)),
        *[frame] * 200,
        ESC,
        "q",
    ]
    assert harness.run() == 0
    screen = harness.screen
    assert screen.saw('rule 1: "echo" -> echo agent, heard "please echo my voice"')
    for line in (
        ROUTED.format(agent="echo"),
        HEARD,
        SPEECH_LINE,
        PLAYING_BACK,
        FINISHED,
    ):
        assert screen.saw(line), line
    assert not screen.saw("not see this")
    spoken, recorded = (clip for clip, _ in audio.played)
    assert [call for call in harness.runner.calls] == [
        listener_hold_argv(spoken.seconds),
        listener_hold_argv(RECORD_SECONDS),
    ]
    assert recorded.seconds == RECORD_SECONDS
    assert screen.saw("recorded 5.0 s of 5.0 s")
    # The recording went to no file.
    assert sorted(tmp_path.rglob("*")) == before


# --- the control plane on the game screen (edge control plane spec EC-19) ------

# Cancel and the server's state act at once; `stop talking` asks first.
QUICK_REFLEXES = (
    TREE
    + """
[[reflexes]]
phrase = "cancel"
action = "cancel"
confirm = false

[[reflexes]]
phrase = "server status"
action = "server"
confirm = false

[[reflexes]]
phrase = "stop talking"
action = "quiet"
"""
)


def reflex(
    stretch: int, phrase: str = "cancel", action: str = "cancel", latency_ms: int = 300
) -> dict[str, Any]:
    """What the listener publishes for a stretch that was a reflex."""
    return {
        "event": "reflex",
        "stretch": stretch,
        "phrase": phrase,
        "action": action,
        "latency_ms": latency_ms,
        "at": AT,
    }


def test_the_game_screen_shows_the_reflexes_and_the_one_heard(tmp_path: Path) -> None:
    harness = make_harness(
        tmp_path, [], hostname="nuc", rows=40, cols=120, config_text=TREE
    )
    clock = FakeClock()
    harness.app.services.clock = clock
    shots: list[str] = []
    lit: list[int] = []

    def frame() -> None:
        clock.now += FRAME
        shots.append(harness.screen.text())

    def look() -> None:
        lit.append(harness.screen.attr_at(*skill_cell(harness, "cancel ?")))

    harness.screen.keys = [
        FACE,
        -1,
        lambda: shots.append(harness.screen.text()),
        look,
        lambda: harness.events.feed(reflex(1)),
        # The question is spoken, then its window of 5 s runs.
        *[frame] * 70,
        look,
        # A second cancel, heard slower than its budget.
        lambda: harness.events.feed(reflex(2, latency_ms=1300)),
        *[frame] * 3,
        ESC,
        "q",
    ]
    assert harness.run() == 0
    # The five configured reflexes, under their heading, each asking first,
    # and Cancel and Go back under `Always`, in the Skills panel and not on
    # the map.
    listed = skills_text(shots[0])
    assert listed.startswith("Reflexes ")
    for phrase in (
        "cancel",
        "check progress",
        "stop talking",
        "repeat that",
        "server status",
    ):
        assert f"● {phrase} ?" in listed, phrase
    assert listed.endswith("Always ● cancel ● go back / go home")
    # The reflex heard, lit, with its recognition time and its window
    # counting down.
    theme = harness.app.canvas.theme
    assert lit == [theme.normal, theme.accent]
    heard = 'reflex "cancel" (cancel): recognised in 0.3 s'
    assert any(heard in skills_text(shot) for shot in shots[1:])
    windows = [
        left
        for shot in shots
        for left in range(6)
        if f'"Cancel everything?" yes or no: {left} s left' in skills_text(shot)
    ]
    assert windows and windows[0] == 5 and windows[-1] < 5
    assert windows == sorted(windows, reverse=True)
    # A row over its budget is one line.
    over = "cancel: recognised after 1.3 s (budget 0.9 s)"
    assert over in skills_text(shots[-1])
    assert 'reflex "cancel" (cancel): recognised in 1.3 s' in skills_text(shots[-1])
    # The map holds none of it.
    for shot in shots:
        mapped = "\n".join(map_rows(shot))
        for text in ("cancel ?", "check progress", "recognised", "yes or no"):
            assert text not in mapped, text
    assert all(
        len(row) <= 120 for frame in harness.screen.frames for row in frame.splitlines()
    )


def test_a_barge_in_a_cancel_and_an_aside_each_leave_a_mark(tmp_path: Path) -> None:
    harness = make_harness(
        tmp_path, [], hostname="nuc", rows=40, cols=120, config_text=QUICK_REFLEXES
    )
    clock = FakeClock()
    harness.app.services.clock = clock
    shots: dict[str, str] = {}

    def frame() -> None:
        clock.now += FRAME

    def look(name: str) -> Key:
        return lambda: shots.__setitem__(name, harness.screen.text())

    harness.screen.keys = [
        FACE,
        -1,
        lambda: harness.events.feed(*woke(1)),
        -1,
        lambda: harness.events.feed(turn("time", 2)),
        *[frame] * 5,
        # The time agent speaks its answer: "stop talking" is heard over it.
        lambda: harness.events.feed(reflex(3, "stop talking", "quiet")),
        -1,
        look("barge-in"),
        # A cancel, which does not ask, takes its place and acts at once.
        lambda: harness.events.feed(reflex(4)),
        -1,
        look("cancelled"),
        *[frame] * 40,
        look("later"),
        lambda: harness.events.feed(reflex(5, "server status", "server")),
        -1,
        look("aside"),
        ESC,
        "q",
    ]
    assert harness.run() == 0
    # Barge-in: a summary line, and the mark in the edge of the agent's view.
    barge_in = shots["barge-in"]
    assert 'Heard "stop talking" over my speech.' in barge_in
    assert "┌─ time " in barge_in and "[barge-in]" in barge_in
    # A cancel: its summary line, and the map at once, with the mark over him.
    cancelled = shots["cancelled"]
    assert "Cancelled." in cancelled
    assert "[cancelled]" in "\n".join(map_rows(cancelled))
    # The mark goes after a while; an aside sets its own.
    assert "[cancelled]" not in shots["later"]
    aside = shots["aside"]
    assert "[aside]" in "\n".join(map_rows(aside))
    # Its line in the summary: the server's state, as the main screen says it.
    assert any(
        line.startswith("║ server: ") or "│ server: " in line
        for line in aside.splitlines()
    )


# --- the skills panel (FS-16) --------------------------------------------------


@pytest.mark.parametrize(("rows", "cols"), [(MIN_HEIGHT, MIN_WIDTH), (40, 120)])
def test_the_skills_panel_stays_while_an_agent_runs(
    tmp_path: Path, rows: int, cols: int
) -> None:
    harness = make_harness(
        tmp_path, [], hostname="nuc", rows=rows, cols=cols, config_text=TREE
    )
    clock = FakeClock()
    harness.app.services.clock = clock

    def frame() -> None:
        clock.now += FRAME

    shots: list[str] = []
    harness.screen.keys = [
        FACE,
        -1,
        lambda: harness.events.feed(*woke(1)),
        -1,
        lambda: harness.events.feed(turn("what time is it", 2)),
        *[frame] * 10,
        lambda: shots.append(harness.screen.text()),
        ESC,
        "q",
    ]
    assert harness.run() == 0
    (running,) = shots
    assert "┌─ Skills " in running and "┌─ time " in running
    assert "┌─ Map " not in running
    top = next(line for line in running.splitlines() if "┌─ time " in line)
    assert top.index("┌─ Skills ") < top.index("┌─ time ")
    assert "● stop talking ?" in skills_text(running)
    # The agent's panel holds its own lines and none of the skills.
    agent = "\n".join(panel_rows(running, "time"))
    for text in ("Reflexes", "Always", "stop talking", "check progress", "cancel ?"):
        assert text not in agent, text
    assert all(
        len(row) <= cols
        for frame in harness.screen.frames
        for row in frame.splitlines()
    )


def test_a_disabled_skill_is_shown_disabled(tmp_path: Path) -> None:
    harness = make_harness(
        tmp_path, [], hostname="nuc", rows=40, cols=120, config_text=TREE
    )
    drawn: list[tuple[str, int, str]] = []

    def face() -> FaceScreen:
        view = harness.app.views[-1]
        assert isinstance(view, FaceScreen)
        return view

    def look() -> None:
        row, col = skill_cell(harness, "stop talking")
        line = harness.screen.text().splitlines()[row]
        end = line.index("│", col)
        drawn.append(
            (line[col], harness.screen.attr_at(row, col + 2), line[col:end].rstrip())
        )

    harness.screen.keys = [
        FACE,
        -1,
        look,
        lambda: harness.daemon.model.context.disable_skill("reflex:quiet"),
        -1,
        look,
        lambda: harness.daemon.model.context.enable_skill("reflex:quiet"),
        -1,
        look,
        ESC,
        "q",
    ]
    assert harness.run() == 0
    theme = harness.app.canvas.theme
    assert theme.dim != theme.normal
    before, disabled, enabled = drawn
    assert before == ("●", theme.normal, "● stop talking ?")
    # Disabled: dim, with an `x` for its mark, and `off` at the row's end.
    mark, attr, text = disabled
    assert (mark, attr) == ("x", theme.dim)
    assert text.startswith("x stop talking ?") and text.endswith(" off")
    assert enabled == before


# --- the face is a view of the daemon's session (DK-34) ---------------------------------


@pytest.mark.parametrize(("rows", "cols"), [(22, 72), (40, 120)])
def test_with_the_daemon_down_the_header_says_so_and_the_idle_face_is_drawn(
    tmp_path: Path, rows: int, cols: int
) -> None:
    harness = make_harness(tmp_path, [], hostname="nuc", rows=rows, cols=cols)
    shots: list[str] = []

    def down() -> None:
        harness.daemon.down = True

    harness.screen.keys = [
        FACE,
        -1,
        lambda: shots.append(harness.screen.text()),
        down,
        -1,
        lambda: shots.append(harness.screen.text()),
        ESC,
        "q",
    ]
    assert harness.run() == 0
    up, gone = shots
    header = next(line for line in gone.splitlines() if " FACE " in line)
    assert header.rstrip("║ ").endswith("daemon down")
    assert "daemon down" not in up
    # The same four panels stand, with the idle face in them.
    for panel in ("┌─ Summary ", "┌─ autobot ", "┌─ Skills ", "┌─ Map "):
        assert panel in up and panel in gone
    assert "The listener is down: nothing is being heard." in gone


def test_the_face_opens_no_device_and_runs_no_command(tmp_path: Path) -> None:
    """It runs no router, agent, speaker or capture: the daemon does (DK-34)."""
    harness = make_harness(tmp_path, [], hostname="nuc")
    harness.daemon.down = True
    harness.screen.keys = [
        FACE,
        -1,
        lambda: harness.events.feed(*woke(1)),
        -1,
        -1,
        ESC,
        "q",
    ]
    assert harness.run() == 0
    # With no daemon nothing answers the wake: no stream, no voice, no command.
    assert harness.audio.streams == [] and harness.audio.played == []
    assert harness.voice.calls == []
    assert harness.runner.calls == [] and harness.runner.sessions == []
