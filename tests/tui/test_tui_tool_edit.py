"""The Tool editor's model, and its screens on fakes (TK-14, TK-15). No network, no terminal.

The lists are a dict in this file, and the kitchen store is one that fails
the test when it is opened, so a try reaches no bucket and no kitchen and
writes nothing outside the test's own directory.
"""

import curses
import dataclasses
import tomllib
from datetime import UTC, datetime
from pathlib import Path

import pytest
from tui_fakes import (
    CONFIG_TEXT,
    DOWN,
    ENTER,
    ESC,
    Harness,
    Key,
    make_harness,
    open_entry,
    typed,
)

from autobot.agents.lists_store import ListError, NoSuchList
from autobot.agents.tools.registry import TOOLS, ToolContext, ToolError
from autobot.config import (
    KITCHEN_TOOLS,
    Config,
    ConfigError,
    ParameterConfig,
    ToolEntry,
    parse_config,
)
from autobot.kitchen.store import KitchenStore
from autobot.tui import tool_edit
from autobot.tui.config_edit import ConfigStore
from autobot.tui.tool_edit import (
    READ_ONLY,
    TEXT,
    Field,
    Tried,
    carried_line,
    carriers,
    catalogue,
    failure_line,
    fields,
    lines,
    save,
    table_index,
    try_tool,
    typed_arguments,
    typed_complaint,
    typed_value,
)

END = curses.KEY_END
NOW = datetime(2026, 12, 8, 18, 0, 0, tzinfo=UTC)
NAMES = ["list_lists", "create_list", "add_item", "remove_item", "read_list"]
# The whole default catalogue: the five list tools, then the kitchen's ten.
ALL_NAMES = [*NAMES, *KITCHEN_TOOLS]

# A file that defines two of the five tools and the skill, with comments, and
# one tool's parameters as the nested tables the shipped file has.
CATALOGUE_TEXT = """
[gcp]
buckets = ["autobot-lists"]

# The lists skill's shared settings.
[[skills]]
name = "lists"
bucket = "autobot-lists"  # one of [gcp] buckets
daily_limit = 200

[[tools]]
name = "read_list"
description = "Reads a list."  # sent to the model

# Adds one item.
[[tools]]
name = "add_item"
description = "Adds an item."
skill = "lists"

[[tools.parameters]]
name = "list"
required = true

[[tools.parameters]]
name = "item"
required = true

[[agents]]
name = "mother"
"""


class Lists:
    """A `ListStore` that is a dict, and counts what was asked of it."""

    def __init__(self, **lists: list[str]) -> None:
        self.lists = dict(lists)
        self.calls: list[str] = []
        # The one line every call fails with, when set.
        self.broken = ""

    def _items(self, call: str, name: str) -> list[str]:
        self.calls.append(call)
        if self.broken:
            raise ListError(self.broken)
        if name not in self.lists:
            raise NoSuchList(name)
        return self.lists[name]

    def names(self) -> tuple[str, ...]:
        self.calls.append("names")
        return tuple(self.lists)

    def create(self, name: str) -> None:
        self.calls.append("create")
        self.lists[name] = []

    def add(self, name: str, item: str) -> None:
        self._items("add", name).append(item)

    def remove(self, name: str, item: str) -> bool:
        items = self._items("remove", name)
        if item not in items:
            return False
        items.remove(item)
        return True

    def items(self, name: str) -> tuple[str, ...]:
        return tuple(self._items("items", name))


def no_kitchen() -> KitchenStore:
    """The kitchen store of these tests: none of them asks for the shopping list."""
    raise AssertionError("the kitchen store was opened")


def config(text: str = CONFIG_TEXT) -> Config:
    return parse_config(tomllib.loads(text))


def context(made: Config, tmp_path: Path, store: Lists) -> ToolContext:
    return ToolContext(
        config=made,
        repo=tmp_path,
        wall_clock=lambda: NOW,
        kitchen=no_kitchen,
        lists_store=store,
    )


def field(made: Config, tool: str, label: str) -> Field:
    return next(row for row in fields(made, tool) if row.label == label)


def stored(tmp_path: Path, text: str) -> ConfigStore:
    path = tmp_path / "autobot.toml"
    path.write_text(text, encoding="utf-8")
    return ConfigStore(path)


# --- the catalogue ----------------------------------------------------------------


def test_the_catalogue_is_listed_with_each_tools_skill_and_carriers() -> None:
    made = config()
    # A file that defines no tool has the fifteen defaults, and Mother carries them.
    assert [entry.name for entry in catalogue(made)] == ALL_NAMES
    listed = lines(made)
    assert [line.name for line in listed] == ALL_NAMES
    assert {line.skill for line in listed[:5]} == {"lists"}
    assert len({line.skill for line in listed[5:]}) == 1
    assert {line.carried for line in listed} == {"carried by: mother"}
    assert listed[2].description == made.tool("add_item").description
    # The file's own tools come first, in the file's order.
    assert [line.name for line in lines(config(CONFIG_TEXT + CATALOGUE_TEXT))][:2] == [
        "read_list",
        "add_item",
    ]


def test_a_tools_carriers_are_the_agents_whose_tools_name_it() -> None:
    made = config()
    assert carriers(made, "add_item") == ("mother",)
    assert carried_line(made, "add_item") == "carried by: mother"
    text = CONFIG_TEXT + '\n[[agents]]\nname = "mother"\ntools = ["read_list"]\n'
    text += '\n[[agents]]\nname = "question"\ntools = ["add_item", "read_list"]\n'
    made = config(text)
    assert carried_line(made, "add_item") == "carried by: question"
    assert carried_line(made, "read_list") == "carried by: mother, question"
    assert carriers(made, "list_lists") == ()
    assert carried_line(made, "list_lists") == "carried by: no agent"


# --- one tool's fields --------------------------------------------------------------


def test_add_item_shows_its_entry_its_parameters_and_its_skills_settings() -> None:
    made = config()
    rows = fields(made, "add_item")
    assert [row.label for row in rows] == [
        "Name",
        "Description",
        "Parameters",
        "Skill",
        "lists: bucket",
        "lists: prefix",
        "lists: daily_limit",
        "lists: minute_limit",
    ]
    by_label = {row.label: row for row in rows}
    assert by_label["Name"].text == "add_item" and not by_label["Name"].editable
    # The parameters are shown, each required one marked, and not edited.
    parameters = by_label["Parameters"]
    assert parameters.kind == READ_ONLY
    assert parameters.text == "list (string)*; item (string)*"
    assert parameters.hint == "shown, not edited here: the tool's code reads them"
    assert by_label["Skill"].text == "lists" and not by_label["Skill"].editable
    description = by_label["Description"]
    assert (description.kind, description.table, description.owner) == (
        TEXT,
        "tools",
        "add_item",
    )
    assert description.text == made.tool("add_item").description
    assert description.hint == (
        "Enter changes [[tools]] description of add_item, written at once"
    )
    # The skill's settings are its own: written to its table, not the tool's.
    limit = by_label["lists: daily_limit"]
    assert (limit.table, limit.owner, limit.key, limit.value) == (
        "skills",
        "lists",
        "daily_limit",
        500,
    )
    assert by_label["lists: bucket"].shown == "(not set)"
    assert by_label["lists: prefix"].text == "lists/"
    # What the code does comes from the tool registry.
    assert tool_edit.about("add_item") == TOOLS["add_item"].about
    assert "Adds an item to a list" in tool_edit.about("add_item")
    assert tool_edit.about("set_timer") == tool_edit.NO_ABOUT
    with pytest.raises(KeyError):
        fields(made, "set_timer")


def test_a_setting_is_checked_before_it_is_written() -> None:
    made = config(CONFIG_TEXT + CATALOGUE_TEXT)
    limit = field(made, "add_item", "lists: daily_limit")
    assert limit.value == 200
    assert limit.complaint("0") == "a limit is a positive whole number"
    assert limit.complaint("many") == "a limit is a positive whole number"
    assert limit.complaint(" 40 ") is None
    # Written as a number, never as text.
    assert limit.typed(" 40 ") == 40
    bucket = field(made, "add_item", "lists: bucket")
    assert bucket.complaint("") is None and bucket.complaint("autobot-lists") is None
    assert bucket.complaint("other") == "type one of [gcp] buckets: autobot-lists"
    assert field(config(), "add_item", "lists: bucket").complaint("other") == (
        "[gcp] buckets names no bucket yet: the Google Cloud screen sets it"
    )
    prefix = field(made, "add_item", "lists: prefix")
    assert prefix.complaint("home/lists/") is None
    assert prefix.complaint("/lists/") == "a prefix has no spaces and no leading slash"
    assert prefix.complaint("my lists/") is not None
    assert prefix.typed(" home/ ") == "home/"
    with pytest.raises(ValueError, match="Parameters is not written"):
        field(made, "add_item", "Parameters").typed("x")


# --- writing a field ------------------------------------------------------------------


def test_a_description_edit_changes_only_that_tools_table(tmp_path: Path) -> None:
    text = CONFIG_TEXT + CATALOGUE_TEXT
    store = stored(tmp_path, text)
    before = tomllib.loads(text)
    assert table_index(text, "tools", "add_item") == 1
    assert table_index(text, "tools", "remove_item") is None
    made = save(store, field(store.load(), "add_item", "Description"), " Adds it. ")
    assert made.tool("add_item").description == "Adds it."
    written = store.path.read_text(encoding="utf-8")
    # One line of the file changed, and every comment is still there.
    changed = [
        (old, new)
        for old, new in zip(text.splitlines(), written.splitlines(), strict=True)
        if old != new
    ]
    assert changed == [('description = "Adds an item."', 'description = "Adds it."')]
    after = tomllib.loads(written)
    assert after["tools"][1] == {
        "name": "add_item",
        "description": "Adds it.",
        "skill": "lists",
        "parameters": before["tools"][1]["parameters"],
    }
    assert made.tool("add_item").parameters == store.load().tool("add_item").parameters
    assert [slot.name for slot in made.tool("add_item").parameters] == ["list", "item"]
    assert after["tools"][0] == before["tools"][0]
    assert {key: value for key, value in after.items() if key != "tools"} == {
        key: value for key, value in before.items() if key != "tools"
    }


def test_a_tool_the_file_does_not_define_gets_a_table_of_its_own(
    tmp_path: Path,
) -> None:
    store = stored(tmp_path, CONFIG_TEXT)
    old = store.load()
    made = save(store, field(old, "add_item", "Description"), "Puts it on a list.")
    written = store.path.read_text(encoding="utf-8")
    # The file is what it was, with one new table holding the name and the key.
    assert written.startswith(CONFIG_TEXT)
    assert tomllib.loads(written) == {
        **tomllib.loads(CONFIG_TEXT),
        "tools": [{"name": "add_item", "description": "Puts it on a list."}],
    }
    # Everything else of the tool, and every other tool, is still the default.
    assert made.tool("add_item") == dataclasses.replace(
        old.tool("add_item"), description="Puts it on a list."
    )
    assert {entry.name for entry in made.tools} == set(ALL_NAMES)
    for name in ALL_NAMES:
        if name != "add_item":
            assert made.tool(name) == old.tool(name)
    assert carried_line(made, "add_item") == "carried by: mother"
    # A second edit finds the table it made, and adds no other.
    again = save(store, field(made, "add_item", "Description"), "Adds it.")
    assert again.tool("add_item").description == "Adds it."
    assert len(tomllib.loads(store.path.read_text(encoding="utf-8"))["tools"]) == 1


def test_a_skills_setting_is_written_to_the_skills_table(tmp_path: Path) -> None:
    text = CONFIG_TEXT + CATALOGUE_TEXT
    store = stored(tmp_path, text)
    made = save(store, field(store.load(), "read_list", "lists: daily_limit"), "40")
    assert made.skill("lists").daily_limit == 40
    after = tomllib.loads(store.path.read_text(encoding="utf-8"))
    assert after["skills"] == [
        {"name": "lists", "bucket": "autobot-lists", "daily_limit": 40}
    ]
    assert after["tools"] == tomllib.loads(text)["tools"]
    # A key the table lacks is added to it.
    made = save(store, field(made, "add_item", "lists: prefix"), "home/")
    assert made.skill("lists").prefix == "home/"
    after = tomllib.loads(store.path.read_text(encoding="utf-8"))
    assert after["skills"][0]["prefix"] == "home/" and len(after["skills"]) == 1
    assert "# one of [gcp] buckets" in store.path.read_text(encoding="utf-8")
    # A skill the file does not define gets its table, as a tool does.
    bare = stored(tmp_path, CONFIG_TEXT)
    made = save(bare, field(bare.load(), "add_item", "lists: minute_limit"), "5")
    assert made.skill("lists").minute_limit == 5
    assert tomllib.loads(bare.path.read_text(encoding="utf-8"))["skills"] == [
        {"name": "lists", "minute_limit": 5}
    ]


def test_a_setting_the_configuration_refuses_is_not_written(tmp_path: Path) -> None:
    text = CONFIG_TEXT + CATALOGUE_TEXT
    store = stored(tmp_path, text)
    made = store.load()
    # The file is parsed again before it is replaced, as every save is.
    with pytest.raises(ConfigError, match="is not one of \\[gcp\\] buckets"):
        save(store, field(made, "add_item", "lists: bucket"), "somewhere-else")
    with pytest.raises(ConfigError, match="minute_limit"):
        save(store, field(made, "add_item", "lists: minute_limit"), "0")
    assert store.path.read_text(encoding="utf-8") == text
    # A bucket of `[gcp] buckets` is accepted, and so is none.
    unset = save(store, field(made, "add_item", "lists: bucket"), "")
    assert unset.skill("lists").bucket == ""
    assert tool_edit.describe(field(made, "add_item", "lists: bucket"), "") == (
        '[[skills]] lists: bucket = ""'
    )


# --- the arguments of a try -------------------------------------------------------------


def test_a_typed_argument_becomes_a_value_of_the_parameters_type() -> None:
    text = ParameterConfig(name="list", required=True)
    count = ParameterConfig(name="count", type="integer")
    amount = ParameterConfig(name="amount", type="number")
    done = ParameterConfig(name="done", type="boolean")
    assert typed_value(text, " shopping ") == "shopping"
    assert typed_value(text, "12") == "12"
    assert typed_value(count, " 12 ") == 12
    assert typed_value(amount, "1.5") == 1.5
    assert typed_value(done, "Yes") is True and typed_value(done, "off") is False
    assert typed_complaint(text, "shopping") is None
    # An empty value for a required parameter is refused; an optional one may be empty.
    assert typed_complaint(text, "") == "list is required"
    assert typed_complaint(text, "   ") == "list is required"
    assert typed_complaint(count, "") is None
    # Text that is not of the type is refused in the registry's own words.
    assert typed_complaint(count, "twelve") == "count must be a integer"
    assert typed_complaint(count, "1.5") == "count must be a integer"
    assert typed_complaint(amount, "lots") == "amount must be a number"
    assert typed_complaint(done, "maybe") == "done must be a boolean"


def test_a_typed_argument_is_checked_against_the_parameters_values() -> None:
    day = ParameterConfig(name="day", values=("today", "tomorrow"), required=True)
    size = ParameterConfig(name="size", type="integer", values=(1, 2))
    assert typed_complaint(day, "today") is None
    assert typed_complaint(day, "friday") == "day must be one of: today, tomorrow"
    assert typed_complaint(size, "2") is None
    assert typed_complaint(size, "3") == "size must be one of: 1, 2"
    entry = ToolEntry(name="plan", parameters=(day, size))
    assert typed_arguments(entry, {"day": "tomorrow", "size": " 2 "}) == {
        "day": "tomorrow",
        "size": 2,
    }
    # An optional parameter left empty is not sent at all.
    assert typed_arguments(entry, {"day": "today", "size": ""}) == {"day": "today"}
    with pytest.raises(ToolError, match="day is required"):
        typed_arguments(entry, {"size": "1"})
    with pytest.raises(ToolError, match="size must be one of: 1, 2"):
        typed_arguments(entry, {"day": "today", "size": "9"})
    with pytest.raises(ToolError, match="plan has no argument named hour"):
        typed_arguments(entry, {"day": "today", "hour": "9"})


# --- a try ------------------------------------------------------------------------------


def test_a_try_with_an_empty_required_argument_runs_nothing(tmp_path: Path) -> None:
    made = config()
    store = Lists(chores=[])
    tried = try_tool(
        made,
        context(made, tmp_path, store),
        "add_item",
        {"list": "", "item": "sweep"},
    )
    assert tried == Tried(False, "error: list is required", ran=False)
    # Nothing was asked of the store, and no call was counted.
    assert store.calls == [] and store.lists == {"chores": []}
    assert list(tmp_path.iterdir()) == []


def test_a_try_runs_the_tool_as_mothers_call_would(tmp_path: Path) -> None:
    made = config()
    store = Lists(chores=["dust"])
    made_context = context(made, tmp_path, store)
    tried = try_tool(made, made_context, "add_item", {"list": "chores", "item": "mop"})
    assert tried.ok and tried.ran
    assert store.lists == {"chores": ["dust", "mop"]}
    assert "mop" in tried.text and "\n" not in tried.text
    read = try_tool(made, made_context, "read_list", {"list": " chores "})
    assert read.ok and "dust" in read.text and "mop" in read.text
    # A tool with no parameter takes no argument.
    listed = try_tool(made, made_context, "list_lists", {})
    assert listed.ok and "shopping" in listed.text and "chores" in listed.text
    assert tool_edit.call_text("add_item", {"list": "chores", "item": "mop"}) == (
        "add_item(list='chores', item='mop')"
    )


def test_a_try_that_fails_is_one_line_and_never_a_traceback(tmp_path: Path) -> None:
    made = config()
    store = Lists()
    made_context = context(made, tmp_path, store)
    # The list was never made: the skill's own refusal.
    missing = try_tool(made, made_context, "add_item", {"list": "chores", "item": "x"})
    assert not missing.ok and missing.ran
    assert missing.text.startswith("error: ") and "\n" not in missing.text
    assert "Traceback" not in missing.text
    # A store that fails with several lines is still one line.
    store.broken = "the bucket\n  refused the call"
    broken = try_tool(made, made_context, "read_list", {"list": "chores"})
    assert broken == Tried(False, "error: the bucket refused the call")
    # No bucket is set and no store was given: the tool says so, and reaches nothing.
    bare = ToolContext(
        config=made, repo=tmp_path, wall_clock=lambda: NOW, kitchen=no_kitchen
    )
    unset = try_tool(made, bare, "create_list", {"name": "chores"})
    assert not unset.ok and unset.text.startswith("error: ")
    # A tool the catalogue does not hold is refused before anything runs.
    assert try_tool(made, made_context, "set_timer", {}) == Tried(
        False, "error: there is no tool named set_timer", ran=False
    )
    assert failure_line(ValueError()) == "error: ValueError"
    assert failure_line("  two\nlines ") == "error: two lines"


# --- the screens ------------------------------------------------------------------------

MOTHER = '\n[[agents]]\nname = "mother"\n'


def harness_with(tmp_path: Path, keys: list[Key], text: str, store: Lists) -> Harness:
    """The application on fakes, its tools on the dict and on no kitchen."""
    harness = make_harness(tmp_path, keys, config_text=text)
    harness.app.services.kitchen = no_kitchen
    harness.app.services.lists_store = store
    return harness


def test_the_agents_panel_has_five_entries_with_tools_second(tmp_path: Path) -> None:
    harness = make_harness(tmp_path, [open_entry("Tools"), -1, ESC, "q"])
    assert harness.run() == 0
    screen = harness.screen
    assert screen.saw("═ Tools ")
    for name in NAMES:
        assert screen.saw(name)
    assert screen.saw("carried by: mother")
    board = screen.frames[0].splitlines()
    rows = [
        next(index for index, row in enumerate(board) if label in row)
        for label in (
            "Agent editor",
            "Tools",
            "Agent routing",
            "Word lists",
            "Reflexes, timing",
        )
    ]
    assert rows == list(range(rows[0], rows[0] + 5))
    assert harness.config_text() == CONFIG_TEXT


def test_the_tool_view_shows_add_item_and_writes_its_description(
    tmp_path: Path,
) -> None:
    keys: list[Key] = [
        open_entry("Tools"),
        (DOWN, DOWN, ENTER),
        -1,
        # Description: a prompt on what it holds now.
        (DOWN, ENTER, *typed(" Now."), ENTER),
        -1,
        (ESC, ESC, "q"),
    ]
    store = Lists()
    harness = harness_with(tmp_path, keys, CONFIG_TEXT, store)
    old = harness.app.config.tool("add_item").description
    assert harness.run() == 0
    screen = harness.screen
    assert screen.saw("═ Tools: add_item ")
    assert screen.saw("The add_item tool: what its code does")
    assert screen.saw("carried by: mother")
    assert screen.saw("list (string)*; item (string)*")
    assert screen.saw("Saved: [[tools]] add_item: description = ")
    assert tomllib.loads(harness.config_text()) == {
        **tomllib.loads(CONFIG_TEXT),
        "tools": [{"name": "add_item", "description": f"{old} Now."}],
    }
    assert harness.config_text().startswith(CONFIG_TEXT)
    assert store.calls == []


def test_a_try_on_the_screen_refuses_an_empty_list_then_runs(tmp_path: Path) -> None:
    seen: list[list[str]] = []
    store = Lists(chores=[])
    keys: list[Key] = [
        open_entry("Tools"),
        (DOWN, DOWN, ENTER),
        # The try is the last row. `list` is left empty: refused in the prompt.
        (END, ENTER, ENTER),
        lambda: seen.append(list(store.calls)),
        -1,
        # Typed now, and the item after it: the tool runs.
        (*typed("chores"), ENTER, *typed("mop"), ENTER),
        -1,
        (ESC, ESC, "q"),
    ]
    harness = harness_with(tmp_path, keys, CONFIG_TEXT, store)
    assert harness.run() == 0
    screen = harness.screen
    assert screen.saw("═ Try add_item ")
    assert screen.saw("list (string; required):")
    assert screen.saw("list is required")
    # Nothing had run while the empty value stood refused.
    assert seen == [[]]
    assert store.lists == {"chores": ["mop"]}
    assert screen.saw("add_item(list='chores', item='mop')")
    assert harness.config_text() == CONFIG_TEXT


def test_a_failed_try_is_shown_as_one_line(tmp_path: Path) -> None:
    store = Lists()
    keys: list[Key] = [
        open_entry("Tools"),
        # read_list is the fifth tool of the catalogue.
        (*[DOWN] * 4, ENTER),
        -1,
        (END, ENTER, *typed("chores"), ENTER),
        -1,
        (ESC, ESC, "q"),
    ]
    harness = harness_with(tmp_path, keys, CONFIG_TEXT, store)
    assert harness.run() == 0
    screen = harness.screen
    assert screen.saw("═ Tools: read_list ")
    assert screen.saw("read_list(list='chores')")
    assert screen.saw("error: ")
    assert not screen.saw("Traceback")


def test_the_agent_editor_writes_an_agents_tools_as_a_list_of_names(
    tmp_path: Path,
) -> None:
    keys: list[Key] = [
        open_entry("Agent editor"),
        # Down to the agents, down to Mother, and into her editor.
        (DOWN, DOWN, ENTER),
        -1,
        # Tools is her eighth field: the choice opens on the catalogue.
        (*[DOWN] * 7, ENTER),
        -1,
        # list_lists is left, then taken again, which puts it last.
        ENTER,
        -1,
        ENTER,
        -1,
        (ESC, ESC, ESC, "q"),
    ]
    harness = make_harness(tmp_path, keys, config_text=CONFIG_TEXT + MOTHER)
    assert harness.app.config.agent("mother").tools == tuple(ALL_NAMES)
    assert harness.run() == 0
    screen = harness.screen
    assert screen.saw("═ mother: Tools ")
    assert screen.saw("[x] add_item")
    assert screen.saw("[ ] list_lists")
    assert screen.saw("Enter takes or leaves one; Esc closes")
    after = tomllib.loads(harness.config_text())
    assert after["agents"] == [
        {"name": "mother", "tools": [*ALL_NAMES[1:], ALL_NAMES[0]]}
    ]
    assert "tools" not in {key for key in after if key != "agents"}
    assert harness.app.config.agent("mother").tools == (
        *ALL_NAMES[1:],
        ALL_NAMES[0],
    )
