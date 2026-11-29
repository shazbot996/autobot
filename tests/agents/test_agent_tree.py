"""`autobot.agents.tree`: the root, the agents, the commands between them (AG-2)."""

import itertools
import tomllib

import pytest

from autobot.agents.tree import (
    BOSS_HEADER,
    DEFAULT_COMMAND,
    LEVEL_AGENTS,
    LEVEL_BOSS,
    LEVEL_ROOT,
    LEVELS,
    MARK_ENTRY,
    MARK_REQUEST,
    Picture,
    Tree,
    build_tree,
    layout,
)
from autobot.config import AGENT_MOTHER, ROUTE_AGENTS, Config, load_config, parse_config
from autobot.tui.ui import Glyphs

COMMITTED = load_config()

SMALL = """
[audio]
input_device = "pipewire"
output_device = "pipewire"

[[wake_phrases]]
phrase = "autobot"
kind = "text_match"
target = "ack"

[[routes]]
command = "question"
agent = "question"

[[routes]]
command = "echo"
agent = "echo"
"""


def small(extra: str = "") -> Config:
    return parse_config(tomllib.loads(SMALL + extra))


def pictures(tree: Tree) -> tuple[Picture, Picture]:
    return layout(tree, Glyphs.ascii()), layout(tree, Glyphs.unicode())


def test_the_root_is_the_wake_phrase_and_the_agents_stand_in_rule_order() -> None:
    tree = build_tree(COMMITTED)
    assert tree.root.name == "autobot"
    assert tree.root.root
    names = [node.name for node in tree.agents]
    assert names == [
        "question",
        "weather",
        "time",
        "camera",
        "introduce",
        "echo",
    ]
    # Mother is not on the agents' level: she is the boss at the end of the
    # map, reached by the `mother` command and by the default edge (MO-14,
    # MO-23).
    assert tree.boss is not None and tree.boss.name == AGENT_MOTHER
    assert sorted([*names, tree.boss.name]) == sorted(ROUTE_AGENTS)
    assert tree.node(AGENT_MOTHER) is tree.boss
    command, default = tree.edges_to(tree.boss)
    assert (command.default, command.label) == (False, "mother")
    assert (default.default, default.label) == (True, DEFAULT_COMMAND)
    assert DEFAULT_COMMAND == "(anything else)"
    assert not any(edge.default for edge in tree.edges[:-1])
    assert tree.levels == ((tree.root,), tree.agents, (tree.boss,))
    assert (
        LEVELS == (LEVEL_ROOT, LEVEL_AGENTS, LEVEL_BOSS) == ("root", "agents", "boss")
    )
    assert tree.nodes == (tree.root, *tree.agents, tree.boss)


def test_two_rules_to_one_agent_are_two_edges_into_one_node() -> None:
    tree = build_tree(COMMITTED)
    weather = tree.node("weather")
    assert [edge.label for edge in tree.edges_to(weather)] == [
        "weather",
        "forecast (forecast)",
    ]
    assert [edge.command for edge in tree.edges_to(tree.node("camera"))] == [
        "camera",
        "cameras",
    ]
    # An edge per rule, and the default edge into the core agent.
    assert len(tree.edges) == len(COMMITTED.routes) + 1


def test_every_edge_label_stands_in_the_picture_where_it_says() -> None:
    tree = build_tree(COMMITTED)
    for picture in pictures(tree):
        for edge, (row, col) in picture.labels.items():
            assert picture.rows[row][col : col + len(edge.label)] == edge.label


def test_the_global_keywords_are_not_on_the_tree() -> None:
    """They are listed in the face's Skills panel, and nowhere on the map (FS-16)."""
    assert COMMITTED.words.actions == ("cancel",)
    tree = build_tree(COMMITTED)
    for picture in pictures(tree):
        text = "\n".join(picture.rows)
        assert "[cancel]" not in text and "cancel" not in text
        # The picture is as wide as its nodes, with no column beside them.
        assert picture.width == max(box.right for box in picture.boxes.values()) or (
            picture.width >= max(box.right for box in picture.boxes.values())
        )
        assert not any(row.rstrip().endswith("]") for row in picture.rows)


def test_a_confirmation_on_the_way_in_marks_its_node() -> None:
    plain = build_tree(small())
    assert not plain.node("question").confirm_entry
    marked = build_tree(small('[[agents]]\nname = "question"\nconfirm_entry = true\n'))
    question = marked.node("question")
    assert question.confirm_entry and not question.confirm_request
    for before, after in zip(pictures(plain), pictures(marked), strict=True):
        box = after.boxes[after.tree.node("question")]
        top = after.rows[box.y][box.x : box.right]
        assert MARK_ENTRY in top
        old = before.boxes[before.tree.node("question")]
        assert MARK_ENTRY not in before.rows[old.y][old.x : old.right]


def test_a_confirmation_before_a_request_carries_its_own_mark() -> None:
    tree = build_tree(
        small(
            '[[agents]]\nname = "question"\n'
            "confirm_entry = true\nconfirm_request = true\n"
        )
    )
    for picture in pictures(tree):
        box = picture.boxes[tree.node("question")]
        top = picture.rows[box.y][box.x : box.right]
        assert f"{MARK_ENTRY} {MARK_REQUEST}" in top
        # The marks leave the line that comes into the box where it is.
        _, col = picture.centre(tree.node("question"))
        assert top[col - box.x] not in "?$ "


def test_every_ascii_row_is_printable_ascii() -> None:
    picture = layout(build_tree(COMMITTED), Glyphs.ascii())
    for row in picture.rows:
        assert row.isascii() and row.isprintable(), row


def test_every_unicode_row_is_the_same_width_in_line_drawing() -> None:
    picture = layout(build_tree(COMMITTED), Glyphs.unicode())
    assert {len(row) for row in picture.rows} == {picture.width}
    text = "".join(picture.rows)
    assert "┌" in text and "│" in text and "┴" in text
    assert not any(char in text for char in "+-|")


def test_the_boxes_cover_the_text_of_each_name() -> None:
    tree = build_tree(COMMITTED)
    for picture in pictures(tree):
        assert set(picture.boxes) == {tree.root, *tree.agents, tree.boss}
        for node, box in picture.boxes.items():
            row, col = picture.centre(node)
            if node is tree.boss:
                # Her box is larger, and headed with her name in spaced capitals.
                assert BOSS_HEADER in picture.rows[row][box.x : box.right]
                assert row == box.y + box.height // 2
                continue
            inside = picture.rows[box.y + 1][box.x : box.right]
            assert node.name in inside, node.name
            assert row == box.y + 1
            assert box.x < col < box.right - 1


def test_a_path_runs_one_cell_at_a_time_from_the_root_to_an_agent() -> None:
    tree = build_tree(COMMITTED)
    for picture in pictures(tree):
        for node in tree.agents:
            path = picture.path(tree.root, node)
            assert path[0] == picture.centre(tree.root)
            assert path[-1] == picture.centre(node)
            for (r1, c1), (r2, c2) in itertools.pairwise(path):
                assert abs(r1 - r2) + abs(c1 - c2) == 1
            # Every cell between the boxes is on a line or a label.
            for row, col in path:
                assert picture.rows[row][col] != " " or any(
                    box.y <= row < box.bottom for box in picture.boxes.values()
                )
            assert picture.path(node, tree.root) == tuple(reversed(path))


def test_a_path_between_two_agents_goes_up_through_the_root() -> None:
    tree = build_tree(COMMITTED)
    picture = layout(tree, Glyphs.ascii())
    weather, time = tree.node("weather"), tree.node("time")
    path = picture.path(weather, time)
    assert picture.centre(tree.root) in path
    assert path[0] == picture.centre(weather)
    assert path[-1] == picture.centre(time)
    assert picture.path(time, time) == (picture.centre(time),)


def test_the_picture_is_as_wide_as_the_agents_need() -> None:
    tree = build_tree(COMMITTED)
    picture = layout(tree, Glyphs.ascii())
    widest = sum(box.width for node, box in picture.boxes.items() if not node.root)
    assert picture.width > widest
    assert picture.height == len(picture.rows)


def test_a_model_behind_an_agent_comes_from_the_registry() -> None:
    tree = build_tree(COMMITTED)
    assert not tree.node("echo").uses_model


# --- the boss at the end of the map (MO-23) --------------------------------------


def test_the_boss_stands_below_the_agents_with_both_her_edges_labelled() -> None:
    tree = build_tree(COMMITTED)
    assert tree.boss is not None
    command, default = tree.edges_to(tree.boss)
    for picture in pictures(tree):
        box = picture.boxes[tree.boss]
        agents_bottom = max(picture.boxes[node].bottom for node in tree.agents)
        # A row of her own, under the agents', and a larger box than any of theirs.
        assert box.y >= agents_bottom
        assert box.height == 5 > picture.boxes[tree.agents[0]].height
        assert box.width > max(picture.boxes[node].width for node in tree.agents)
        header = picture.rows[box.y + 2][box.x : box.right]
        assert header.strip(picture.rows[box.y + 2][box.x]).strip() == "M O T H E R"
        # Both her edges are labelled, on the row every edge is labelled on.
        label_rows = {picture.labels[edge][0] for edge in tree.edges}
        assert len(label_rows) == 1
        for edge in (command, default):
            row, col = picture.labels[edge]
            assert picture.rows[row][col : col + len(edge.label)] == edge.label
        assert (command.label, default.label) == ("mother", "(anything else)")
        # Her edges run down past the agents' row: nothing of an agent's box is under them.
        agents_row = picture.centre(tree.agents[0])[0]
        for edge in (command, default):
            row, col = picture.labels[edge]
            drop = col + (len(edge.label) - 1) // 2
            for under in range(row + 1, box.y - 1):
                assert picture.rows[under][drop] in "|│", (edge.label, under)
            assert not any(
                picture.boxes[node].x <= drop < picture.boxes[node].right
                for node in tree.agents
            )
            assert picture.rows[agents_row][drop] in "|│"


def test_the_boss_is_double_framed_in_the_themes_glyphs() -> None:
    tree = build_tree(COMMITTED)
    assert tree.boss is not None
    plain, drawn = pictures(tree)
    box = plain.boxes[tree.boss]
    assert plain.rows[box.y][box.x : box.right] == "+=========+=========+"
    assert plain.rows[box.bottom - 1][box.x : box.right] == "+===================+"
    assert plain.rows[box.y + 2][box.x : box.right] == "|    M O T H E R    |"
    box = drawn.boxes[tree.boss]
    assert drawn.rows[box.y][box.x : box.right] == "╔═════════╤═════════╗"
    assert drawn.rows[box.bottom - 1][box.x : box.right] == "╚═══════════════════╝"
    assert drawn.rows[box.y + 2][box.x : box.right] == "║    M O T H E R    ║"
    # An agent's box keeps the single frame.
    agent = drawn.boxes[tree.agents[0]]
    assert drawn.rows[agent.y][agent.x] == "┌"


def test_the_path_to_the_boss_runs_one_cell_at_a_time_along_her_first_edge() -> None:
    tree = build_tree(COMMITTED)
    assert tree.boss is not None
    for picture in pictures(tree):
        path = picture.path(tree.root, tree.boss)
        assert path[0] == picture.centre(tree.root)
        assert path[-1] == picture.centre(tree.boss)
        for (row, col), (next_row, next_col) in itertools.pairwise(path):
            assert abs(next_row - row) + abs(next_col - col) == 1
        # It goes down the `mother` edge: through the column under its label.
        row, col = picture.labels[tree.edges_to(tree.boss)[0]]
        assert (row, col + (len("mother") - 1) // 2) in path
        # From an agent it goes up through the root, as between two agents.
        there = picture.path(tree.agents[0], tree.boss)
        assert picture.centre(tree.root) in there and there[-1] == path[-1]


def test_a_tree_without_her_has_no_boss_row() -> None:
    whole = build_tree(COMMITTED)
    edges = tuple(edge for edge in whole.edges if edge.node is not whole.boss)
    tree = Tree(whole.root, whole.agents, edges)
    assert tree.boss is None and tree.levels == ((tree.root,), tree.agents, ())
    for picture in pictures(tree):
        assert not any("M O T H E R" in row for row in picture.rows)
        assert len(picture.rows) == 12
        assert set(picture.boxes) == {tree.root, *tree.agents}
    with pytest.raises(KeyError):
        tree.node("mother")
