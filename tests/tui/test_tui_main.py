"""The configuration board on the real `App` (CM-1 to CM-8), and the server's line on it.

The board's model is tested without a terminal in `test_tui_board.py`. Here
the real screen is driven through the scripted fake screen: what it draws,
its keys, the next-step marker and where it opens. The inference server's
state stands beside the listener's on the top line and in the state cell
(IS-13, IS-22, IS-23).
"""

from __future__ import annotations

import curses
from pathlib import Path
from typing import Any

import pytest
from tui_fakes import (
    CONFIG_TEXT,
    DOWN,
    ENTER,
    ESC,
    F1,
    F10,
    Harness,
    Key,
    make_harness,
    open_entry,
    select_entry,
)

from autobot.server.client import ServerClient
from autobot.server.watch import DEGRADED, UP, ServerWatch
from autobot.tui.app import MIN_HEIGHT, MIN_WIDTH
from autobot.tui.board import LABELS, LAYOUT
from autobot.tui.runner import CommandResult
from autobot.tui.screens.main import BANNER, MainMenu
from autobot.tui.ui import fit
from server.server_fakes import (
    FakeClock,
    FakeTransport,
    FakeWatch,
    example,
    inline,
    server_config,
)

# Tab opens the face.
FACE: Key = 9
# F1, to the end of the help, then close it.
HELP_END: list[Key] = [F1, curses.KEY_END, -1, ENTER]


def watch_on(
    tmp_path: Path, transport: FakeTransport, *, token: bool = True
) -> tuple[ServerWatch, FakeClock]:
    """A real watcher on a fake transport and a fake clock, asking inline."""
    clock = FakeClock()
    config = server_config(tmp_path / "server", token=token)
    client = ServerClient(config, transport, clock=clock)
    return ServerWatch(config, client, clock=clock, spawn=inline), clock


def frames_with(harness_frames: list[str], text: str) -> list[int]:
    return [number for number, frame in enumerate(harness_frames) if text in frame]


def test_the_server_line_changes_from_down_to_up_within_the_frames(
    tmp_path: Path,
) -> None:
    (tmp_path / "server").mkdir()
    transport = FakeTransport(error=TimeoutError("timed out"))
    watch, clock = watch_on(tmp_path, transport)

    def comes_up() -> None:
        transport.error = None
        clock.advance(10.0)

    keys: list[Key] = [
        # Two asks that fail, five seconds apart: the server is down.
        lambda: clock.advance(5.0),
        -1,
        comes_up,
        -1,
        "q",
    ]
    harness = make_harness(tmp_path, keys, cols=100, server_watch=watch)
    assert harness.run() == 0
    frames = harness.screen.frames
    # The state cell holds the line, cut to the cell; F1 has it whole.
    looking = frames_with(frames, "│ Server looking")
    down = frames_with(
        frames, "│ " + fit("Server down: the server is away: timed out", 30)
    )
    up = frames_with(frames, "│ Server up (stt, route, chat)")
    assert looking and down and up
    assert looking[-1] < down[0] <= down[-1] < up[0]
    # The badge stands beside the listener's on the top line.
    assert "SERVER DOWN" in frames[down[0]].splitlines()[0]
    assert "SERVER UP" in frames[up[0]].splitlines()[0]
    assert "UNTRAINED" in frames[up[0]].splitlines()[0]


def test_a_missing_token_is_the_reason_on_the_main_screen(tmp_path: Path) -> None:
    (tmp_path / "server").mkdir()
    transport = FakeTransport()
    watch, _clock = watch_on(tmp_path, transport, token=False)
    harness = make_harness(tmp_path, [-1, *HELP_END, "q"], cols=100, server_watch=watch)
    assert harness.run() == 0
    # At 100 columns the state cell's inside is 30 characters.
    assert harness.screen.saw(
        "│ " + fit("Server down: no server token: run make server-token", 30)
    )
    # F1 shows in full what the state cell had to cut (CM-3).
    assert harness.screen.saw("server: down: no server token: run make server-token")
    assert transport.sent == []


def test_a_contract_mismatch_is_the_reason_on_the_main_screen(tmp_path: Path) -> None:
    (tmp_path / "server").mkdir()
    health = example("health.json")
    health["contract_version"] = "2"
    watch, _clock = watch_on(
        tmp_path, FakeTransport(answers={"/health": (200, health)})
    )
    harness = make_harness(tmp_path, [-1, "q"], cols=100, server_watch=watch)
    assert harness.run() == 0
    assert harness.screen.saw("│ " + fit("Server down: contract 2 is not 1", 30))


def test_a_degraded_server_says_which_job_is_not_ready(tmp_path: Path) -> None:
    watch = FakeWatch(DEGRADED, chat="model missing")
    harness = make_harness(tmp_path, [-1, *HELP_END, "q"], cols=120, server_watch=watch)
    assert harness.run() == 0
    # At 120 columns the state cell's inside is 36 characters.
    assert harness.screen.saw(
        "│ " + fit("Server degraded: chat not ready (model missing)", 36)
    )
    assert harness.screen.saw("server: degraded: chat not ready (model missing)")
    assert harness.screen.saw("SERVER DEGRADED")


def test_the_badge_is_on_every_screen(tmp_path: Path) -> None:
    harness = make_harness(tmp_path, [FACE, -1, F10], server_watch=FakeWatch(UP))
    assert harness.run() == 0
    face = next(frame for frame in harness.screen.frames if "═ Face " in frame)
    assert "SERVER UP" in face.splitlines()[0]


def test_the_faces_ticker_records_the_server_coming_up(tmp_path: Path) -> None:
    (tmp_path / "server").mkdir()
    transport = FakeTransport(error=TimeoutError("timed out"))
    watch, clock = watch_on(tmp_path, transport)
    ticker: list[str] = []

    def comes_up() -> None:
        transport.error = None
        clock.advance(10.0)

    def read_ticker() -> None:
        view: Any = harness.app.views[-1]
        ticker.append(view.model.ticker.text)

    keys: list[Key] = [
        # Two asks that fail, five seconds apart: the server is down.
        lambda: clock.advance(5.0),
        -1,
        FACE,
        -1,
        read_ticker,
        comes_up,
        -1,
        -1,
        read_ticker,
        F10,
    ]
    harness = make_harness(tmp_path, keys, cols=100, server_watch=watch)
    assert harness.run() == 0
    assert watch.state == UP
    assert ticker == ["", "server up"]


# --- the board ----------------------------------------------------------------

RIGHT = curses.KEY_RIGHT
LEFT = curses.KEY_LEFT
TAB: Key = 9
# A model installed: the phrase's kind names it, and its file is there.
MODEL = "models/wakeword/autobot.onnx"
INSTALLED = CONFIG_TEXT.replace('kind = "text_match"', 'kind = "openwakeword"').replace(
    'model = ""', f'model = "{MODEL}"'
)
NOT_RUNNING = CommandResult(0, "listener: not running\n")


def place(tmp_path: Path, relative: str) -> None:
    path = tmp_path / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"onnx")


def board_of(harness: Harness) -> MainMenu:
    view = harness.app.views[0]
    assert isinstance(view, MainMenu)
    return view


def selected(harness: Harness) -> str:
    """The label of the board's selected entry."""
    item = board_of(harness).board.current
    assert item is not None
    return item.label


def noting(harness: Harness, into: list[str]) -> Key:
    """A key that notes the selected entry's label."""
    return lambda: into.append(selected(harness))


def panel_column(frame: str, title: str) -> list[str]:
    """The rows of the panel titled `title`, from its title down, cut at its left edge."""
    rows = frame.splitlines()
    top = next(number for number, row in enumerate(rows) if title in row)
    left = rows[top].index(title)
    return [row[left:] for row in rows[top:]]


@pytest.mark.parametrize(
    ("rows", "cols"), [(MIN_HEIGHT, MIN_WIDTH), (24, 80), (40, 120)]
)
def test_the_board_draws_five_panels_seventeen_entries_and_the_state(
    tmp_path: Path, rows: int, cols: int
) -> None:
    harness = make_harness(tmp_path, [-1, "q"], rows=rows, cols=cols)
    assert harness.run() == 0
    frame = harness.screen.frames[-1]
    assert "═ Configuration " in frame and "Main Menu" not in frame
    for spec in LAYOUT:
        # The number and title are set into the frame (CM-5)...
        column = panel_column(frame, f"┌─ {spec.number} {spec.title} ")
        # ...with the purpose line under it, whole, and then the entries, whole.
        assert column[1][2:].startswith(spec.purpose), column[1]
        for offset, label in enumerate(spec.labels):
            assert column[2 + offset][2:].startswith(label), column[2 + offset]
    # The state cell: the badge first.
    state = panel_column(frame, "┌─ State ")
    assert state[1][2:].startswith(" UNTRAINED ")
    # Nothing is cut where a whole label should be, and nothing overflows.
    for label in LABELS:
        assert label in frame, label
    assert "Quit" not in frame.replace("F10 Quit", "")
    assert all(len(row) <= cols for row in frame.splitlines())
    # The grid is two rows of three cells: 1, 2, 3 and then 4, 5, State.
    lines = frame.splitlines()
    first = next(row for row in lines if "1 This NUC" in row)
    second = next(row for row in lines if "4 Agents" in row)
    assert (
        first.index("1 This NUC") < first.index("2 Sound") < first.index("3 Wake word")
    )
    assert (
        second.index("4 Agents") < second.index("5 Connections") < second.index("State")
    )
    assert lines.index(first) < lines.index(second)
    # Nothing was changed or run by looking.
    assert harness.config_text() == CONFIG_TEXT
    assert harness.runner.calls == []


@pytest.mark.parametrize(
    ("rows", "cols", "header"),
    [(MIN_HEIGHT, MIN_WIDTH, False), (24, 80, False), (40, 120, True)],
)
def test_the_banner_and_the_facts_are_drawn_only_with_rows_to_spare(
    tmp_path: Path, rows: int, cols: int, header: bool
) -> None:
    harness = make_harness(tmp_path, [-1, "q"], rows=rows, cols=cols)
    assert harness.run() == 0
    frame = harness.screen.frames[-1]
    assert (BANNER[0] in frame) is header
    assert ("NUC     nuc" in frame) is header
    assert ("configuration" in frame) is header
    if header:
        # The header stands above the grid.
        lines = frame.splitlines()
        banner = next(number for number, row in enumerate(lines) if BANNER[0] in row)
        grid = next(number for number, row in enumerate(lines) if "1 This NUC" in row)
        assert banner < grid


def test_every_entry_is_in_exactly_one_panel_and_there_is_no_quit(
    tmp_path: Path,
) -> None:
    harness = make_harness(tmp_path, [])
    seen: list[list[str]] = []

    def look() -> None:
        board = board_of(harness).board
        seen.extend(
            [item.label for item in panel.items] for panel in board.panels.values()
        )

    harness.screen.keys = [-1, look, "q"]
    assert harness.run() == 0
    assert seen == [list(spec.labels) for spec in LAYOUT]
    labels = [label for panel in seen for label in panel]
    assert sorted(labels) == sorted(LABELS) and len(labels) == 17
    assert "Quit" not in labels
    assert all(len(panel) <= 5 for panel in seen)


def test_the_two_screens_the_menu_lacked_open_and_escape_returns(
    tmp_path: Path,
) -> None:
    keys: list[Key] = [
        open_entry("Reflexes, timing"),
        -1,
        ESC,
        -1,
        open_entry("Inference server"),
        -1,
        ESC,
        -1,
        "q",
    ]
    harness = make_harness(tmp_path, keys)
    assert harness.run() == 0
    frames = harness.screen.frames
    reflexes = frames_with(frames, "═ Reflexes and timing ")
    server = frames_with(frames, "═ Inference server ")
    board = frames_with(frames, "═ Configuration ")
    assert reflexes and server
    # Esc from each returned to the board.
    assert any(reflexes[-1] < number < server[0] for number in board)
    assert board[-1] > server[-1]
    # The Inference server screen says where Mother lives, and changes nothing.
    assert harness.screen.saw("address: http://gameon1.lan:8300")
    assert harness.screen.saw("server: down")
    assert harness.config_text() == CONFIG_TEXT


def test_right_then_enter_from_host_opens_audio(tmp_path: Path) -> None:
    harness = make_harness(tmp_path, ["1", RIGHT, ENTER, -1, ESC, "q"])
    assert harness.run() == 0
    assert harness.screen.saw("═ Audio ")


def test_a_digit_selects_a_panel_and_opens_nothing_until_enter(tmp_path: Path) -> None:
    harness = make_harness(tmp_path, [])
    seen: list[str] = []
    harness.screen.keys = ["5", -1, noting(harness, seen), ENTER, -1, ESC, "q"]
    assert harness.run() == 0
    frames = harness.screen.frames
    # After the digit the board is still the screen, with Deck selected...
    assert seen == ["Deck"]
    deck = frames_with(frames, "═ Deck ")
    assert deck and "═ Configuration " in frames[deck[0] - 1]
    # ...and its hint is in the message bar.
    assert "Run the daemon; approve and label" in frames[deck[0] - 1]


def test_the_four_arrows_and_h_j_k_l_move_alike_and_never_wrap(tmp_path: Path) -> None:
    harness = make_harness(tmp_path, [])
    seen: list[str] = []
    note = noting(harness, seen)
    harness.screen.keys = [
        "1",
        note,
        RIGHT,
        note,
        ord("l"),
        note,
        ord("l"),
        note,
        DOWN,
        ord("j"),
        note,
        LEFT,
        note,
        ord("h"),
        note,
        ord("h"),
        note,
        ord("j"),
        note,
        ord("k"),
        curses.KEY_UP,
        note,
        curses.KEY_HOME,
        note,
        curses.KEY_END,
        note,
        "q",
    ]
    assert harness.run() == 0
    assert seen == [
        "Host",
        "Audio",
        "Recording session",
        # The right edge: Right stays.
        "Recording session",
        "Candidate",
        # The same row of the panel beside, then a shorter panel's last entry.
        "Tones",
        "Service",
        # Column one: Left stays.
        "Service",
        # Past a panel's end, the panel below.
        "Agent editor",
        "Host",
        "Host",
        "Service",
    ]


def test_f1_lists_the_keys_the_facts_and_the_state_in_full(tmp_path: Path) -> None:
    keys: list[Key] = [-1, F1, -1, curses.KEY_NPAGE, -1, curses.KEY_END, -1, ENTER, "q"]
    harness = make_harness(tmp_path, keys)
    assert harness.run() == 0
    screen = harness.screen
    for text in (
        "Up, Down, Left, Right",
        "1 to 5         go to that panel; nothing is opened",
        "● beside an entry marks the next step of the setup",
        "Next: Recording session",
        "NUC: nuc",
        f"Config: {harness.config_file}"[:56],
        "State: untrained: no trained model is installed.",
        "Dataset: 0 positives, 0 negatives, 0 min ambient",
        "Training is offered once a session is complete",
        "server: down",
        # The keys that work everywhere follow the board's own.
        "Tab            switch between the face and the main menu",
    ):
        assert screen.saw(text), text
    # The single column's digit line is gone with the column.
    assert not screen.saw("1 to 9, 0")
    assert all(
        len(line.strip("║ ")) <= 60
        for frame in screen.frames
        if "═ Help " in frame
        for line in frame.splitlines()
        if "═ Help " not in line and line.startswith("║") is False and "║" in line[5:8]
    )


def test_q_and_escape_quit_and_tab_opens_the_face(tmp_path: Path) -> None:
    for quit_key in ("q", ESC, F10):
        harness = make_harness(tmp_path, [-1, quit_key])
        assert harness.run() == 0
        assert harness.app.views == []
    harness = make_harness(tmp_path, [TAB, -1, TAB, -1, "q"])
    assert harness.run() == 0
    assert harness.screen.saw("═ Face ")
    assert "═ Configuration " in harness.screen.frames[-1]
    assert harness.screen.saw("Tab Face")


def test_the_key_bar_names_the_four_arrows(tmp_path: Path) -> None:
    harness = make_harness(tmp_path, [-1, "q"], rows=MIN_HEIGHT, cols=MIN_WIDTH)
    assert harness.run() == 0
    bar = harness.screen.frames[-1].splitlines()[-1]
    assert bar.startswith(" F1 Help   ←↑↓→ Move   Enter Open   Tab Face   F10 Quit")


# --- the next step, and where the board opens (CM-6, CM-7) ---------------------


def test_a_fresh_checkout_opens_on_recording_session(tmp_path: Path) -> None:
    harness = make_harness(tmp_path, [])
    seen: list[str] = []
    harness.screen.keys = [-1, -1, noting(harness, seen), "q"]
    assert harness.run() == 0
    assert seen == ["Recording session"]
    frame = harness.screen.frames[-1]
    assert "●Recording session" in frame
    assert frame.count("●") == 1


def test_an_unnamed_nuc_opens_with_host_selected_and_marked(tmp_path: Path) -> None:
    unnamed = CONFIG_TEXT.replace('nuc_hostname = "nuc"', 'nuc_hostname = ""')
    harness = make_harness(tmp_path, [], config_text=unnamed)
    seen: list[str] = []
    harness.screen.keys = [-1, -1, noting(harness, seen), "q"]
    assert harness.run() == 0
    assert seen == ["Host"]
    frame = harness.screen.frames[-1]
    assert "●Host" in frame and frame.count("●") == 1
    assert "Name this machine as the NUC" in frame


def test_a_listener_that_is_down_marks_service_which_also_says_down(
    tmp_path: Path,
) -> None:
    place(tmp_path, MODEL)
    harness = make_harness(tmp_path, [], config_text=INSTALLED)
    harness.runner.status = NOT_RUNNING
    seen: list[str] = []
    harness.screen.keys = [-1, -1, noting(harness, seen), "q"]
    assert harness.run() == 0
    assert seen == ["Service"]
    frame = harness.screen.frames[-1]
    service = next(
        row for row in panel_column(frame, "┌─ 1 This NUC ") if "Service" in row
    )
    # Marked in the gutter, and the word of its state at the right of its row.
    inside = service.split("│")[1]
    assert inside.startswith("●Service")
    assert inside.rstrip().endswith("down")
    assert "LISTENER DOWN" in frame.splitlines()[0]


def test_a_candidate_file_marks_candidate_which_also_says_ready(tmp_path: Path) -> None:
    place(tmp_path, "models/wakeword/candidate.onnx")
    harness = make_harness(tmp_path, [])
    seen: list[str] = []
    harness.screen.keys = [-1, -1, noting(harness, seen), "q"]
    assert harness.run() == 0
    assert seen == ["Candidate"]
    frame = harness.screen.frames[-1]
    assert "●Candidate" in frame
    # The label is fixed; the word stands at the right of the row (CM-7).
    assert "Candidate (ready)" not in frame
    row = next(row for row in frame.splitlines() if "●Candidate" in row)
    assert row.rstrip("║").rstrip("│ ").endswith("ready")
    # The hint is the one for a candidate that waits.
    assert "A trained model awaits your decision" in frame


def test_an_installed_model_with_its_listener_running_marks_nothing(
    tmp_path: Path,
) -> None:
    place(tmp_path, MODEL)
    harness = make_harness(tmp_path, [], config_text=INSTALLED)
    seen: list[str] = []
    harness.screen.keys = [-1, -1, noting(harness, seen), "q"]
    assert harness.run() == 0
    # Nothing is next: the board opens on Recording session, unmarked.
    assert seen == ["Recording session"]
    assert "●" not in harness.screen.frames[-1]


def test_the_selection_follows_the_marker_until_the_first_key(tmp_path: Path) -> None:
    harness = make_harness(tmp_path, [])
    seen: list[str] = []
    note = noting(harness, seen)

    def train() -> None:
        place(tmp_path, "models/wakeword/candidate.onnx")

    def untrain() -> None:
        (tmp_path / "models/wakeword/candidate.onnx").unlink()

    harness.screen.keys = [
        -1,
        note,
        train,
        -1,
        note,
        # A key: from here the selection is the owner's alone.
        select_entry("Audio"),
        untrain,
        -1,
        -1,
        note,
        "q",
    ]
    assert harness.run() == 0
    assert seen == ["Recording session", "Candidate", "Audio"]


def test_escape_from_a_screen_returns_to_the_entry_it_was_opened_from(
    tmp_path: Path,
) -> None:
    harness = make_harness(tmp_path, [])
    seen: list[str] = []
    harness.screen.keys = [
        open_entry("Dataset"),
        -1,
        ESC,
        -1,
        noting(harness, seen),
        "q",
    ]
    assert harness.run() == 0
    assert harness.screen.saw("═ Dataset ")
    assert seen == ["Dataset"]
