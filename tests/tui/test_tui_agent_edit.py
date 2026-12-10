"""The Agent editor's model: the selection, the fields and the text area. No terminal."""

import tomllib

import pytest
from tui_fakes import CONFIG_TEXT

from autobot.agents.registry import AGENTS
from autobot.agents.tree import build_tree
from autobot.config import (
    AgentConfig,
    Config,
    ConfigError,
    ParameterConfig,
    parse_config,
)
from autobot.tui.agent_edit import (
    CHOICE,
    CHOICES,
    COMMANDS_NOTE,
    LIST,
    MULTI_LINE,
    READ_ONLY,
    SECRET,
    SECRET_NOTE,
    TEXT,
    TOGGLE,
    Field,
    Selection,
    TextArea,
    commands_text,
    fields,
    limit_complaint,
    parameters_text,
    split_list,
    table_index,
    zip_code_complaint,
)
from autobot.tui.config_edit import Change, apply_changes

# The file defines three agents; the others are the defaults.
AGENTS_TEXT = """
[[agents]]
name = "echo"

[[agents]]
name = "question"

[[agents]]
name = "weather"
zip_code = "43004"
"""


def config() -> Config:
    return parse_config(tomllib.loads(CONFIG_TEXT + AGENTS_TEXT))


def fields_of(name: str, index: int = 0) -> list[Field]:
    settings = config()
    return fields(AGENTS[name], settings.agent(name), index, settings.routes)


def labels(name: str) -> list[str]:
    return [field.label for field in fields_of(name)]


def field(name: str, label: str, index: int = 0) -> Field:
    return next(field for field in fields_of(name, index) if field.label == label)


# --- the selection --------------------------------------------------------------


def test_the_selection_walks_from_the_root_along_the_agents_and_back() -> None:
    selection = Selection(build_tree(config()))
    walked = [selection.current.name]
    selection.down()
    walked.append(selection.current.name)
    for _ in range(7):
        selection.right()
        walked.append(selection.current.name)
    selection.up()
    walked.append(selection.current.name)
    assert walked == [
        "autobot",
        "question",
        "weather",
        "time",
        "camera",
        "introduce",
        "lists",
        "kitchen",
        "echo",
        "autobot",
    ]
    assert selection.current.root


def test_the_selection_stops_at_the_ends_of_a_level_and_of_the_tree() -> None:
    selection = Selection(build_tree(config()))
    selection.up()
    selection.left()
    selection.right()
    assert selection.current.name == "autobot"
    selection.down()
    selection.left()
    assert selection.current.name == "question"
    for _ in range(9):
        selection.right()
    assert selection.current.name == "echo"
    # Past the agents is the boss, on a level of her own (MO-23).
    selection.down()
    assert selection.current.name == "mother"
    selection.down()
    selection.right()
    selection.left()
    assert selection.current.name == "mother"
    selection.up()
    assert selection.current.name in ("question", "echo")


def test_a_selection_keeps_its_place_on_a_tree_built_again() -> None:
    tree = build_tree(config())
    selection = Selection(tree)
    selection.down()
    selection.right()
    again = Selection(tree, selection.level, selection.column)
    assert again.current.name == "weather"
    # A place the tree no longer has is the nearest it does have.
    assert Selection(tree, 7, 99).current.name == "mother"


# --- the fields -----------------------------------------------------------------


def test_the_weather_agents_fields_end_in_its_own_settings() -> None:
    assert labels("weather") == [
        "Name",
        "Description",
        "Commands",
        "Language model",
        "Model",
        "Fallback",
        "Parameters",
        "Tools",
        "Listening",
        "Voice",
        "Linger seconds",
        "zip_code",
        "daily_limit",
        "minute_limit",
        "API key",
    ]


def test_only_an_agent_with_a_model_has_a_prompt_and_introduce_has_a_script() -> None:
    assert "Prompt" not in labels("time") and "Script" not in labels("time")
    assert "Prompt" in labels("question")
    assert "Script" in labels("introduce") and "Prompt" not in labels("introduce")
    assert field("question", "Prompt").kind == MULTI_LINE
    assert field("introduce", "Script").key == "prompt"
    assert field("question", "Language model").value == "yes"
    assert field("introduce", "Language model").value == "no"


def test_no_agent_offers_a_confirmation() -> None:
    for name in ("question", "time", "weather", "camera", "mother"):
        assert not any(label.startswith("Confirm") for label in labels(name)), name
        assert "Question" not in labels(name), name
    assert labels("time") == [
        "Name",
        "Description",
        "Commands",
        "Language model",
        "Model",
        "Fallback",
        "Parameters",
        "Tools",
        "Listening",
        "Voice",
        "Linger seconds",
    ]
    assert labels("camera")[-2:] == ["folder", "commands"]
    assert field("camera", "commands").kind == MULTI_LINE


def test_every_agent_has_its_linger_and_mother_her_stay() -> None:
    linger = field("time", "Linger seconds")
    assert (linger.kind, linger.value, linger.key) == (TEXT, 2.0, "linger_seconds")
    assert linger.complaint("2.5") is None and linger.complaint("0") is None
    assert linger.complaint("61") == "a linger is from 0 to 60 seconds"
    assert linger.complaint("soon") == "a linger is a number of seconds"
    # Written as a number, never as text.
    assert linger.change(" 1.5 ").value == 1.5
    stays = field("mother", "Stays until sent home")
    assert (stays.kind, stays.value, stays.key) == (TOGGLE, True, "stays")
    assert stays.change().value is False
    assert "Stays until sent home" not in labels("time")


def test_the_name_the_commands_and_the_model_are_read_only() -> None:
    name = field("weather", "Name")
    assert (name.kind, name.value, name.editable) == (READ_ONLY, "weather", False)
    commands = field("weather", "Commands")
    assert commands.kind == READ_ONLY
    # The mode a rule carries stands in brackets after its command.
    assert commands.value == "weather, forecast (forecast)"
    assert commands.note == COMMANDS_NOTE == "edited on the Agent routing screen"
    assert commands.hint == COMMANDS_NOTE
    assert field("camera", "Commands").value == "camera, cameras"
    assert commands_text("weather", ()) == "(none)"
    with pytest.raises(ValueError, match="Commands is not written"):
        commands.change("x")


def test_the_api_key_field_holds_the_secrets_name_and_writes_nothing() -> None:
    key = field("weather", "API key")
    assert key.kind == SECRET
    assert key.value == "autobot-weather-api-key"
    assert key.note == SECRET_NOTE == "stored in Secret Manager; never shown"
    assert not key.editable
    with pytest.raises(ValueError):
        key.change("AIza")


def test_each_field_knows_its_change_to_the_agents_table() -> None:
    assert field("weather", "zip_code", 2).change(" 43215 ") == Change(
        "agents", "zip_code", "43215", 2
    )
    # A limit is written as a whole number, not as text.
    assert field("weather", "daily_limit", 2).change("50") == Change(
        "agents", "daily_limit", 50, 2
    )
    assert field("weather", "Description", 2).change("Says the weather.") == Change(
        "agents", "description", "Says the weather.", 2
    )
    # A toggle flips what the definition holds.
    assert field("weather", "Listening", 2).change() == Change(
        "agents", "listening", False, 2
    )
    # A multi-line text is written as it stands.
    assert field("question", "Prompt", 1).change("One.\nTwo.\n") == Change(
        "agents", "prompt", "One.\nTwo.\n", 1
    )


def test_a_bad_value_gets_a_one_line_complaint() -> None:
    zip_code = field("weather", "zip_code")
    assert zip_code.kind == TEXT
    assert zip_code.value == "43004"
    assert zip_code.complaint("4321") == "a zip code is five digits"
    assert zip_code.complaint("4321a") == "a zip code is five digits"
    assert zip_code.complaint("43215") is None
    # Empty is the zip code not set yet, as in the config file.
    assert zip_code_complaint("") is None
    limit = field("weather", "minute_limit")
    for bad in ("", "0", "-3", "ten", "1.5"):
        assert limit.complaint(bad) == "a limit is a positive whole number"
    assert limit_complaint(" 12 ") is None
    assert field("camera", "folder").complaint("") == "it must not be empty"
    assert field("weather", "Description").complaint("") is None


def test_a_field_is_shown_on_one_line_with_a_hint_of_what_enter_does() -> None:
    toggle = field("weather", "Listening")
    assert (toggle.kind, toggle.shown) == (TOGGLE, "on")
    assert field("weather", "Listening").hint == (
        "Enter turns [[agents]] listening off, written at once"
    )
    assert field("weather", "zip_code").hint == (
        "Enter changes [[agents]] zip_code, written at once"
    )
    # Every hint fits the message bar of the smallest terminal.
    for name in ("question", "weather", "camera", "introduce"):
        assert all(len(row.hint) <= 70 for row in fields_of(name)), name
    assert field("weather", "Listening").shown == "on"
    assert field("weather", "daily_limit").shown == "100"
    prompt = field("question", "Prompt")
    assert prompt.shown.startswith("8 lines: You are autobot, a voice assistant")
    assert "Esc closes it and writes [[agents]] prompt" in prompt.hint
    assert Field("Prompt", MULTI_LINE, "").shown == "(empty)"
    assert Field("Prompt", MULTI_LINE, "One.\n").shown == "1 line: One."
    assert "Secret Manager only" in field("weather", "API key").hint
    assert "not edited here" in field("weather", "Name").hint


def test_the_tables_number_is_read_from_the_file_by_the_agents_name() -> None:
    text = CONFIG_TEXT + AGENTS_TEXT
    assert table_index(text, "echo") == 0
    assert table_index(text, "weather") == 2
    # An agent the file does not define has no table to write to.
    assert table_index(text, "camera") is None
    assert table_index(CONFIG_TEXT, "weather") is None
    with pytest.raises(ValueError):
        table_index("[[agents]\n", "weather")


# --- the text area ----------------------------------------------------------------


def test_the_text_area_edits_three_lines() -> None:
    area = TextArea()
    assert not area.typing
    area.open("One.\nTwo.\nThree.")
    assert area.typing
    assert area.lines == ["One.", "Two.", "Three."]
    assert (area.row, area.col) == (0, 0)

    # `T` is a letter here, as every printable key is.
    area.insert("T")
    assert area.text() == "TOne.\nTwo.\nThree."
    area.backspace()
    assert area.text() == "One.\nTwo.\nThree."

    # Down keeps the column; End goes to the line's end.
    area.move_down()
    area.end()
    area.insert(" Too")
    assert area.lines[1] == "Two. Too"
    assert (area.row, area.col) == (1, 8)

    # A newline breaks the line at the cursor.
    for _ in range(4):
        area.move_left()
    area.newline()
    assert area.lines == ["One.", "Two.", " Too", "Three."]
    assert (area.row, area.col) == (2, 0)

    # A backspace at a line's start joins it to the one above.
    area.backspace()
    assert area.lines == ["One.", "Two. Too", "Three."]
    assert (area.row, area.col) == (1, 4)

    # Delete takes the character at the cursor, and at a line's end the break.
    area.delete()
    assert area.lines[1] == "Two.Too"
    area.end()
    area.delete()
    assert area.lines == ["One.", "Two.TooThree."]

    area.close()
    assert not area.typing
    assert area.text() == "One.\nTwo.TooThree."


def test_the_arrows_move_the_cursor_within_the_text() -> None:
    area = TextArea()
    area.open("abc\n\nxy")
    area.move_up()
    area.move_left()
    assert (area.row, area.col) == (0, 0)
    area.end()
    # Right at a line's end goes to the start of the next; left comes back.
    area.move_right()
    assert (area.row, area.col) == (1, 0)
    area.move_left()
    assert (area.row, area.col) == (0, 3)
    # Down onto a shorter line brings the cursor to its end.
    area.move_down()
    assert (area.row, area.col) == (1, 0)
    area.move_down()
    area.end()
    area.move_right()
    area.move_down()
    assert (area.row, area.col) == (2, 2)
    area.home()
    assert (area.row, area.col) == (2, 0)


def test_a_text_that_ends_in_a_newline_comes_back_as_it_was() -> None:
    area = TextArea()
    area.open("make fourway-server\nmake fourway\n")
    assert area.lines == ["make fourway-server", "make fourway", ""]
    assert area.text() == "make fourway-server\nmake fourway\n"
    area.open("")
    assert area.lines == [""]
    assert area.text() == ""


def test_the_window_follows_the_cursor() -> None:
    area = TextArea()
    area.open("\n".join(f"line {number} " + "x" * 30 for number in range(10)))
    assert area.window(3, 12) == ["line 0 xxxxx", "line 1 xxxxx", "line 2 xxxxx"]
    for _ in range(4):
        area.move_down()
    assert area.window(3, 12)[-1] == "line 4 xxxxx"
    assert area.top == 2
    area.end()
    shown = area.window(3, 12)
    # The cursor stands after the last character, inside the window.
    assert area.left == area.col - 11
    assert shown[-1] == "x" * 11
    area.home()
    for _ in range(4):
        area.move_up()
    assert area.window(3, 12)[0] == "line 0 xxxxx"
    assert (area.top, area.left) == (0, 0)


# --- the model, the fallback, the parameters and the tools (IS-18, IS-21) ----------


def test_the_model_is_a_text_field_that_takes_one_of_the_three() -> None:
    model = field("question", "Model")
    assert (model.kind, model.key, model.value) == (TEXT, "model", "gemini")
    assert model.complaint("local") is None and model.complaint(" none ") is None
    assert model.complaint("gpt") == "type one of: none, local, gemini"
    assert model.change("local") == Change("agents", "model", "local", model.index)
    assert field("time", "Model").value == "none"


def test_the_fallback_is_typed_on_one_line_and_written_as_a_list() -> None:
    core = AgentConfig(
        name="mother", model="local", fallback=("gemini", "the server is away")
    )
    rows = fields(AGENTS["question"], core, 6)
    fallback = next(row for row in rows if row.label == "Fallback")
    assert (fallback.kind, fallback.key) == (LIST, "fallback")
    assert fallback.text == "gemini; the server is away"
    assert fallback.editable
    assert fallback.hint == "Enter changes [[agents]] fallback (entries with ; between)"
    assert fallback.change(" local ;  gemini; I   cannot answer now ") == Change(
        "agents", "fallback", ["local", "gemini", "I cannot answer now"], 6
    )
    assert fallback.change("") == Change("agents", "fallback", [], 6)
    assert fallback.complaint("gemini; local") is None
    assert fallback.complaint("the server is away") is None
    assert fallback.complaint("the server is away; gemini") == (
        "'the server is away' is not one of: none, local, gemini; "
        "a spoken line can only be last"
    )
    assert split_list(" a ;; b c ;") == ["a", "b c"]


def test_the_parameters_are_shown_and_edited_in_the_file() -> None:
    slots = (
        ParameterConfig(name="day", values=("today", "tomorrow")),
        ParameterConfig(name="minutes", type="integer", required=True),
    )
    definition = AgentConfig(name="weather", parameters=slots)
    rows = {row.label: row for row in fields(AGENTS["weather"], definition, 2)}
    assert rows["Parameters"].kind == READ_ONLY and not rows["Parameters"].editable
    assert rows["Parameters"].text == (
        "day (string: today, tomorrow); minutes (integer)*"
    )
    assert rows["Parameters"].hint == (
        "edited in config/autobot.toml, as [[agents.parameters]] tables"
    )
    assert parameters_text(()) == "(none)"
    assert field("time", "Parameters").text == "(none)"


# --- the tools: a multiple choice among the catalogue's names (TK-15) -----------

CATALOGUE = ("list_lists", "create_list", "add_item", "remove_item", "read_list")


def tools_field(*carried: str, index: int = 2) -> Field:
    definition = AgentConfig(name="weather", tools=carried)
    rows = fields(AGENTS["weather"], definition, index, catalogue=CATALOGUE)
    return next(row for row in rows if row.label == "Tools")


def test_an_agents_tools_are_a_multiple_choice_among_the_catalogue() -> None:
    tools = tools_field("add_item", "read_list")
    assert (tools.kind, tools.key, tools.editable) == (CHOICES, "tools", True)
    assert tools.choices == CATALOGUE
    assert tools.chosen == ("add_item", "read_list")
    assert tools.shown == "add_item, read_list"
    assert tools.hint == (
        "Enter chooses [[agents]] tools among the catalogue's, written at once"
    )
    # The old nested tables are gone, and so is their hint.
    assert "[[agents.tools]]" not in tools.hint and not tools.note
    # An agent that carries none says so, and still offers the catalogue.
    none = tools_field()
    assert none.chosen == () and none.shown == "(none)"
    assert none.choices == CATALOGUE


def test_a_tool_is_taken_or_left_and_written_as_a_list_of_names() -> None:
    tools = tools_field("add_item", "read_list", index=6)
    # One it does not carry is taken, and goes last.
    assert tools.toggled("list_lists") == ["add_item", "read_list", "list_lists"]
    # One it carries is left.
    assert tools.toggled("add_item") == ["read_list"]
    assert tools.change("add_item; read_list; list_lists") == Change(
        "agents", "tools", ["add_item", "read_list", "list_lists"], 6
    )
    assert tools.change("") == Change("agents", "tools", [], 6)
    # A name is written once, and only a name of the catalogue is written.
    assert tools.change("add_item; add_item").value == ["add_item"]
    with pytest.raises(ValueError, match="set_timer is not one of the choices"):
        tools.change("set_timer")


def test_the_choice_is_written_to_that_agents_table_only() -> None:
    text = CONFIG_TEXT + AGENTS_TEXT
    index = table_index(text, "question")
    assert index == 1
    definition = config().agent("question")
    rows = fields(AGENTS["question"], definition, index, catalogue=CATALOGUE)
    tools = next(row for row in rows if row.label == "Tools")
    assert tools.chosen == ()
    written = apply_changes(text, [tools.change("; ".join(tools.toggled("add_item")))])
    after = tomllib.loads(written)
    assert after["agents"][1] == {"name": "question", "tools": ["add_item"]}
    assert after["agents"][0] == {"name": "echo"}
    assert after["agents"][2] == {"name": "weather", "zip_code": "43004"}
    assert "tools" not in after
    assert parse_config(after).agent("question").tools == ("add_item",)
    # A name the catalogue does not hold is refused when the file is parsed.
    with pytest.raises(ConfigError, match="not in the \\[\\[tools\\]\\] catalogue"):
        apply_changes(text, [Change("agents", "tools", ["set_timer"], index)])


# --- the voice: a choice among the personas (MO-6) -------------------------------


def test_the_voice_is_a_choice_among_the_personas_of_voices() -> None:
    voice = field("time", "Voice", 4)
    assert (voice.kind, voice.key, voice.value) == (CHOICE, "voice", "reflex")
    assert voice.choices == ("reflex", "mother") and voice.editable
    assert voice.shown == "reflex  (one of: reflex, mother)"
    assert voice.hint == "Enter changes [[agents]] voice to mother, written at once"
    # Enter takes the next persona, and wraps; a name may be given instead.
    assert voice.change() == Change("agents", "voice", "mother", 4)
    assert voice.change("reflex") == Change("agents", "voice", "reflex", 4)
    with pytest.raises(ValueError, match="Voice is one of: reflex, mother"):
        voice.change("fleet")
    # Mother's own definition names her persona.
    mother = field("mother", "Voice")
    assert mother.value == "mother" and mother.next_choice == "reflex"


def test_the_choice_follows_the_voices_table() -> None:
    settings = parse_config(
        tomllib.loads(CONFIG_TEXT + AGENTS_TEXT)
        | {
            "voices": {
                "reflex": "en_US-joe-medium",
                "mother": "en_US-lessac-medium",
                "fleet": "en_US-amy-low",
            }
        }
    )
    rows = fields(
        AGENTS["time"],
        settings.agent("time"),
        0,
        settings.routes,
        settings.voices.names,
    )
    voice = next(row for row in rows if row.label == "Voice")
    assert voice.choices == ("reflex", "mother", "fleet")
    assert voice.next_choice == "mother"


def test_setting_the_time_agents_voice_writes_it_to_its_table_with_the_comments_kept() -> (
    None
):
    text = (
        CONFIG_TEXT
        + AGENTS_TEXT
        + """
# The time agent: it says the time.
[[agents]]
name = "time"
# What it is for.
description = "Says the time."
"""
    )
    index = table_index(text, "time")
    assert index == 3
    settings = parse_config(tomllib.loads(text))
    rows = fields(AGENTS["time"], settings.agent("time"), index, settings.routes)
    voice = next(row for row in rows if row.label == "Voice")
    written = apply_changes(text, [voice.change()])
    table = tomllib.loads(written)["agents"][index]
    assert table == {"name": "time", "description": "Says the time.", "voice": "mother"}
    assert 'voice = "mother"' in written
    # Only that line was added: every comment and every other line is kept.
    assert [line for line in written.splitlines() if line not in text.splitlines()] == [
        'voice = "mother"'
    ]
    assert (
        "# The time agent: it says the time." in written
        and "# What it is for." in written
    )
    # Reloading accepts it, and the agent now speaks as Mother.
    assert parse_config(tomllib.loads(written)).agent("time").voice == "mother"
    # A persona `[voices]` does not name is never written.
    with pytest.raises(ConfigError, match="is not a persona of"):
        apply_changes(text, [Change("agents", "voice", "fleet", index)])
