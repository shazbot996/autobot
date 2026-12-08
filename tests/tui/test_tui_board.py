"""`autobot.tui.board`: the configuration board's model. No terminal is opened."""

import pytest

from autobot.tui import board
from autobot.tui.board import (
    GRID,
    LABELS,
    LAYOUT,
    MAX_ENTRIES,
    Board,
    Panel,
    next_step,
    position,
    state_word,
)
from autobot.tui.menu import MenuItem
from autobot.tui.state import State


def make(ran: list[str] | None = None) -> Board:
    """The board of CM-2, each entry's action noting its label in `ran`."""
    noted = [] if ran is None else ran

    def item(label: str) -> MenuItem:
        return MenuItem(label, lambda: noted.append(label), f"the {label} hint")

    return Board(
        [
            Panel(spec.number, spec.title, spec.purpose, tuple(map(item, spec.labels)))
            for spec in LAYOUT
        ]
    )


def at(label: str) -> Board:
    made = make()
    assert made.select_label(label)
    return made


def label(made: Board) -> str:
    assert made.current is not None
    return made.current.label


# --- the layout ---------------------------------------------------------------


def test_the_layout_is_the_five_panels_of_the_spec_in_setup_order() -> None:
    assert [(spec.number, spec.title, spec.purpose) for spec in LAYOUT] == [
        (1, "This NUC", "The machine itself"),
        (2, "Sound", "Hearing and speaking"),
        (3, "Wake word", "Your voice, in order"),
        (4, "Agents", "Work after the wake"),
        (5, "Connections", "Beyond this machine"),
    ]
    assert LAYOUT[2].labels == (
        "Recording session",
        "Train the model",
        "Candidate",
        "Live monitor",
        "Dataset",
    )
    # Tools is second, after the Agent editor: five entries, the most a panel holds (TK-14).
    assert LAYOUT[3].labels == (
        "Agent editor",
        "Tools",
        "Agent routing",
        "Word lists",
        "Reflexes, timing",
    )
    assert board.TOOLS == "Tools" and len(LAYOUT[3].labels) == MAX_ENTRIES
    assert LAYOUT[4].labels == ("Deck", "Google Cloud", "Inference server")
    assert GRID == ((1, 2, 3), (4, 5, None))


def test_every_entry_is_in_exactly_one_panel_and_fits_it() -> None:
    assert len(LABELS) == 18 and len(set(LABELS)) == 18
    assert "Quit" not in LABELS
    for spec in LAYOUT:
        assert 1 <= len(spec.labels) <= MAX_ENTRIES
        assert len(spec.purpose) <= board.PURPOSE_CHARS
        assert all(len(entry) <= board.LABEL_CHARS for entry in spec.labels)
    # A label and its state word share the room of a panel at the minimum width.
    assert len("Candidate") + 1 + len("ready") <= board.WORD_ROOM
    assert len("Service") + 1 + len("down") <= board.WORD_ROOM


def test_an_entrys_place_is_read_from_the_layout() -> None:
    assert position("Host") == (1, 0)
    assert position("Dataset") == (3, 4)
    assert position("Agent editor") == (4, 0)
    assert position("Tools") == (4, 1)
    assert position("Agent routing") == (4, 2)
    assert position("Reflexes, timing") == (4, 4)
    assert position("Inference server") == (5, 2)
    with pytest.raises(KeyError):
        position("Quit")


def test_a_panel_of_more_than_five_entries_is_refused() -> None:
    items = tuple(MenuItem(str(number), lambda: None) for number in range(6))
    with pytest.raises(ValueError, match="at most 5"):
        Board([Panel(1, "Too many", "Six entries", items)])
    made = make()
    with pytest.raises(ValueError, match="at most 5"):
        made.replace([Panel(1, "Too many", "Six entries", items)])


# --- moving (CM-4) ------------------------------------------------------------


def test_the_board_opens_on_its_first_entry() -> None:
    made = make()
    assert made.selection == (1, 0)
    assert label(made) == "Host"


def test_up_and_down_move_within_a_panel() -> None:
    made = at("Recording session")
    made.down()
    assert label(made) == "Train the model"
    made.down()
    made.up()
    assert label(made) == "Train the model"


def test_down_past_a_panels_end_goes_to_the_first_of_the_panel_below() -> None:
    made = at("Service")
    made.down()
    assert label(made) == "Agent editor"
    made = at("Tones")
    made.down()
    assert label(made) == "Deck"


def test_up_past_a_panels_start_goes_to_the_last_of_the_panel_above() -> None:
    made = at("Agent editor")
    made.up()
    assert label(made) == "Service"
    made = at("Deck")
    made.up()
    assert label(made) == "Tones"


def test_right_and_left_keep_the_row() -> None:
    made = at("Tools")
    made.right()
    assert label(made) == "Google Cloud"
    made.left()
    assert label(made) == "Tools"
    made = at("Host")
    made.right()
    assert label(made) == "Audio"
    made.right()
    assert label(made) == "Recording session"


def test_a_shorter_panel_takes_the_selection_on_its_last_entry() -> None:
    made = at("Dataset")
    made.left()
    assert label(made) == "Tones"
    made = at("Reflexes, timing")
    made.right()
    assert label(made) == "Inference server"
    # Going back keeps the row it was clamped to.
    made.left()
    assert label(made) == "Agent routing"


@pytest.mark.parametrize(
    ("start", "move"),
    [
        # The grid's right edge.
        ("Train the model", "right"),
        ("Dataset", "right"),
        # The state cell is below the Wake word panel, and beside Connections.
        ("Dataset", "down"),
        ("Deck", "right"),
        ("Inference server", "right"),
        # Column one, the top row and the bottom row.
        ("Host", "left"),
        ("Agent editor", "left"),
        ("Host", "up"),
        ("Recording session", "up"),
        ("Reflexes, timing", "down"),
        ("Inference server", "down"),
    ],
)
def test_at_an_edge_or_beside_the_state_cell_the_selection_stays(
    start: str, move: str
) -> None:
    made = at(start)
    getattr(made, move)()
    assert label(made) == start


def test_movement_never_wraps() -> None:
    made = make()
    for _ in range(20):
        made.right()
    assert label(made) == "Recording session"
    for _ in range(20):
        made.down()
    assert label(made) == "Dataset"
    for _ in range(20):
        made.left()
    for _ in range(20):
        made.up()
    assert label(made) == "Host"


def test_home_and_end_move_within_the_selected_panel() -> None:
    made = at("Candidate")
    made.end()
    assert label(made) == "Dataset"
    made.home()
    assert label(made) == "Recording session"
    made = at("Host")
    made.end()
    assert label(made) == "Service"


def test_a_digit_selects_a_panels_first_entry_and_runs_nothing() -> None:
    ran: list[str] = []
    made = make(ran)
    for number, first in enumerate(
        ("Host", "Audio", "Recording session", "Agent editor", "Deck"), start=1
    ):
        assert made.select_panel(number)
        assert label(made) == first
    assert ran == []
    # There is no sixth panel, and the selection stays.
    assert not made.select_panel(6)
    assert not made.select_panel(0)
    assert label(made) == "Deck"


def test_enter_runs_the_selected_entry() -> None:
    ran: list[str] = []
    made = make(ran)
    made.select_label("Word lists")
    assert made.activate()
    assert ran == ["Word lists"]
    assert not made.select_label("Quit")
    assert label(made) == "Word lists"


def test_fresh_entries_keep_the_position() -> None:
    made = at("Candidate")
    fresh = make()
    made.replace(list(fresh.panels.values()))
    assert made.selection == (3, 2)
    assert made.current is fresh.panels[3].items[2]


def test_an_empty_board_has_nothing_selected() -> None:
    empty = Board([])
    assert empty.current is None
    assert not empty.activate()
    for move in (empty.up, empty.down, empty.left, empty.right, empty.home, empty.end):
        move()
    assert empty.current is None


# --- the next step (CM-6) -----------------------------------------------------


@pytest.mark.parametrize(
    ("hostname", "state", "complete", "marked"),
    [
        # 1. Host, while the NUC has no name, whatever else is so.
        ("", State.UNTRAINED, False, "Host"),
        ("  ", State.LISTENER_DOWN, True, "Host"),
        ("", State.INSTALLED, True, "Host"),
        # 2. Service, while the listener is down.
        ("nuc", State.LISTENER_DOWN, False, "Service"),
        ("nuc", State.LISTENER_DOWN, True, "Service"),
        # 3. Recording session, while recording or untrained with no session.
        ("nuc", State.RECORDING, False, "Recording session"),
        ("nuc", State.RECORDING, True, "Recording session"),
        ("nuc", State.UNTRAINED, False, "Recording session"),
        # 4. Train the model, untrained with a session complete.
        ("nuc", State.UNTRAINED, True, "Train the model"),
        # 5. Candidate, while one is ready.
        ("nuc", State.CANDIDATE_READY, False, "Candidate"),
        ("nuc", State.CANDIDATE_READY, True, "Candidate"),
        # 6. Nothing, while installed; and nothing while the daemon is down.
        ("nuc", State.INSTALLED, True, None),
        ("nuc", State.DAEMON_DOWN, True, None),
    ],
)
def test_the_next_step_follows_the_specs_precedence(
    hostname: str, state: State, complete: bool, marked: str | None
) -> None:
    assert next_step(hostname, state, complete) == marked


def test_every_marked_entry_is_on_the_board() -> None:
    for state in State:
        for complete in (False, True):
            marked = next_step("nuc", state, complete)
            assert marked is None or marked in LABELS


# --- the state words (CM-7) ---------------------------------------------------


def test_candidate_says_ready_and_service_says_down() -> None:
    assert state_word("Candidate", State.CANDIDATE_READY) == ("ready", "ok")
    assert state_word("Service", State.LISTENER_DOWN) == ("down", "error")


def test_no_other_entry_and_no_other_state_shows_a_word() -> None:
    for entry in LABELS:
        for state in State:
            word = state_word(entry, state)
            expected = (entry, state) in (
                ("Candidate", State.CANDIDATE_READY),
                ("Service", State.LISTENER_DOWN),
            )
            assert (word is not None) == expected
    # Recording session shows none: its state is on the top status line.
    assert state_word("Recording session", State.RECORDING) is None
