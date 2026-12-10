"""`autobot.config`: the tool catalogue, `[[tools]]`, and the skills, `[[skills]]` (TK-4)."""

from __future__ import annotations

from typing import Any

import pytest

from autobot.config import (
    AGENT_LISTS,
    AGENT_MOTHER,
    DEFAULT_LISTS_DAILY_LIMIT,
    DEFAULT_LISTS_MINUTE_LIMIT,
    DEFAULT_LISTS_PREFIX,
    DEFAULT_SKILLS,
    DEFAULT_TOOLS,
    KITCHEN_EFFORTS,
    KITCHEN_LEVELS,
    KITCHEN_RECIPE_SOURCES,
    KITCHEN_SLOT_KINDS,
    KITCHEN_TOOL_ENTRIES,
    KITCHEN_TOOLS,
    LISTS_TOOLS,
    SKILL_LISTS,
    SKILL_SETTINGS,
    TOOL_SETTINGS,
    ConfigError,
    ParameterConfig,
    SkillConfig,
    ToolEntry,
    load_config,
    parse_config,
    repo_root,
)


def data(**extra: object) -> dict[str, Any]:
    return {
        "audio": {"input_device": "pipewire", "output_device": "pipewire"},
        "wake_phrases": [{"phrase": "autobot", "kind": "text_match", "target": "ack"}],
        **extra,
    }


def with_tools(*tools: object, **extra: object) -> dict[str, Any]:
    return data(tools=list(tools), **extra)


def with_skills(*skills: object, **extra: object) -> dict[str, Any]:
    return data(skills=list(skills), **extra)


def slot(name: str, **more: object) -> dict[str, object]:
    return {"name": name, "type": "string", "required": True, **more}


# Five `[[tools]]` tables, in an order of their own, each with words of its own.
FIVE_TOOLS: list[dict[str, object]] = [
    {
        "name": "read_list",
        "description": " Reads one list. ",
        "skill": "lists",
        "parameters": [slot("list")],
    },
    {"name": "list_lists", "description": "Names the lists.", "skill": "lists"},
    {
        "name": "create_list",
        "description": "Makes a list.",
        "skill": "lists",
        "parameters": [slot("name")],
    },
    {
        "name": "add_item",
        "description": "Adds to a list.",
        "skill": "lists",
        "parameters": [
            slot("list"),
            slot("item"),
            {"name": "count", "type": "integer", "values": [1, 2, 3]},
        ],
    },
    {
        "name": "remove_item",
        "description": "Takes from a list.",
        "skill": "lists",
        "parameters": [slot("list"), slot("item")],
    },
]
ONE_SKILL: dict[str, object] = {
    "name": "lists",
    "prefix": "notes/",
    "daily_limit": 50,
    "minute_limit": 5,
}


def required(name: str) -> ParameterConfig:
    return ParameterConfig(name=name, type="string", required=True)


# --- what loads ---------------------------------------------------------------


def test_five_tools_and_one_skill_load_as_they_are_written() -> None:
    config = parse_config(data(tools=FIVE_TOOLS, skills=[ONE_SKILL]))

    assert config.tools == (
        ToolEntry(
            name="read_list",
            description="Reads one list.",
            parameters=(required("list"),),
            skill="lists",
        ),
        ToolEntry(name="list_lists", description="Names the lists.", skill="lists"),
        ToolEntry(
            name="create_list",
            description="Makes a list.",
            parameters=(required("name"),),
            skill="lists",
        ),
        ToolEntry(
            name="add_item",
            description="Adds to a list.",
            parameters=(
                required("list"),
                required("item"),
                ParameterConfig(name="count", type="integer", values=(1, 2, 3)),
            ),
            skill="lists",
        ),
        ToolEntry(
            name="remove_item",
            description="Takes from a list.",
            parameters=(required("list"), required("item")),
            skill="lists",
        ),
        # Then the default of every tool the file left out: the kitchen's ten.
        *KITCHEN_TOOL_ENTRIES,
    )
    assert all(entry.settings == {} for entry in config.tools)
    assert config.skills == (
        SkillConfig(
            name="lists", bucket="", prefix="notes/", daily_limit=50, minute_limit=5
        ),
    )


def test_a_tool_and_a_skill_are_looked_up_by_name() -> None:
    config = parse_config(data(tools=FIVE_TOOLS, skills=[ONE_SKILL]))

    assert config.tool("add_item") is config.tools[3]
    assert config.tool("add_item").description == "Adds to a list."
    assert [entry.name for entry in config.tool("add_item").parameters] == [
        "list",
        "item",
        "count",
    ]
    assert config.skill("lists") is config.skills[0]
    assert config.skill(SKILL_LISTS).prefix == "notes/"
    with pytest.raises(KeyError, match="set_timer"):
        config.tool("set_timer")
    with pytest.raises(KeyError, match="timers"):
        config.skill("timers")


def test_a_file_without_tools_or_skills_gets_the_defaults() -> None:
    config = parse_config(data())

    assert config.tools == DEFAULT_TOOLS
    assert config.skills == DEFAULT_SKILLS
    assert tuple(entry.name for entry in config.tools) == (
        *LISTS_TOOLS,
        *KITCHEN_TOOLS,
    )
    # The list tools share the lists skill's settings; a kitchen tool names
    # no skill, for the kitchen store is on this machine (KA-3).
    assert all(
        entry.skill == (SKILL_LISTS if entry.name in LISTS_TOOLS else "")
        for entry in config.tools
    )
    assert config.skill(SKILL_LISTS) == SkillConfig(
        name="lists",
        bucket="",
        prefix=DEFAULT_LISTS_PREFIX,
        daily_limit=DEFAULT_LISTS_DAILY_LIMIT,
        minute_limit=DEFAULT_LISTS_MINUTE_LIMIT,
    )
    assert (DEFAULT_LISTS_PREFIX, DEFAULT_LISTS_DAILY_LIMIT) == ("lists/", 500)
    assert DEFAULT_LISTS_MINUTE_LIMIT == 30
    # Mother's default tools are all in the default catalogue.
    assert config.agent(AGENT_MOTHER).tools == (*LISTS_TOOLS, *KITCHEN_TOOLS)


def test_the_default_tools_take_the_arguments_of_the_five_operations() -> None:
    lists = [entry for entry in DEFAULT_TOOLS if entry.name in LISTS_TOOLS]
    slots = {
        entry.name: [parameter.name for parameter in entry.parameters]
        for entry in lists
    }
    assert slots == {
        "list_lists": [],
        "create_list": ["name"],
        "add_item": ["list", "item"],
        "remove_item": ["list", "item"],
        "read_list": ["list"],
    }
    for entry in lists:
        assert entry.description, entry.name
        assert all(
            parameter == required(parameter.name) for parameter in entry.parameters
        )
    # The lists skill owns the shared settings; the five tools own none.
    assert SKILL_SETTINGS == {
        "lists": ("bucket", "prefix", "daily_limit", "minute_limit")
    }
    assert TOOL_SETTINGS == {}


def test_a_file_that_defines_one_tool_keeps_the_defaults_of_the_others() -> None:
    config = parse_config(
        with_tools({"name": "add_item", "description": "Puts a thing on a list."})
    )

    default = {entry.name: entry for entry in DEFAULT_TOOLS}
    # The file's entry first, then the default of every tool it left out.
    assert [entry.name for entry in config.tools] == [
        "add_item",
        "list_lists",
        "create_list",
        "remove_item",
        "read_list",
        *KITCHEN_TOOLS,
    ]
    assert config.tools[1:] == tuple(
        entry for entry in DEFAULT_TOOLS if entry.name != "add_item"
    )
    # What the entry leaves out keeps its default: the parameters and the skill.
    assert config.tool("add_item") == ToolEntry(
        name="add_item",
        description="Puts a thing on a list.",
        parameters=default["add_item"].parameters,
        skill="lists",
    )


def test_a_tool_of_no_skill_stands_beside_the_defaults() -> None:
    config = parse_config(
        with_tools(
            {
                "name": "set_timer",
                "description": "Sets a timer.",
                "parameters": [
                    {"name": "minutes", "type": "integer", "values": [5, 10]},
                    {"name": "loud", "type": "boolean"},
                ],
            },
            agents=[{"name": "mother", "tools": ["set_timer", "read_list"]}],
        )
    )

    assert config.tools == (
        ToolEntry(
            name="set_timer",
            description="Sets a timer.",
            parameters=(
                ParameterConfig(name="minutes", type="integer", values=(5, 10)),
                ParameterConfig(name="loud", type="boolean"),
            ),
        ),
        *DEFAULT_TOOLS,
    )
    assert config.tool("set_timer").skill == ""
    assert config.agent(AGENT_MOTHER).tools == ("set_timer", "read_list")


def test_a_skill_table_that_names_only_the_skill_keeps_its_defaults() -> None:
    assert parse_config(with_skills({"name": "lists"})).skills == DEFAULT_SKILLS
    changed = parse_config(with_skills({"name": "lists", "minute_limit": 3}))
    assert changed.skill("lists") == SkillConfig(name="lists", minute_limit=3)


def test_a_skill_bucket_is_accepted_when_gcp_lists_it() -> None:
    config = parse_config(
        with_skills(
            {"name": "lists", "bucket": " autobot-lists "},
            gcp={"buckets": ["autobot-state", "autobot-lists"]},
        )
    )
    assert config.skill("lists").bucket == "autobot-lists"
    assert config.skill("lists").prefix == "lists/"
    assert config.gcp.buckets == ("autobot-state", "autobot-lists")


# --- the committed file -------------------------------------------------------


def test_the_committed_config_defines_the_fifteen_tools_and_the_lists_skill() -> None:
    config = load_config(repo_root() / "config" / "autobot.toml")

    assert config.tools == DEFAULT_TOOLS
    assert tuple(entry.name for entry in config.tools) == (
        *LISTS_TOOLS,
        *KITCHEN_TOOLS,
    )
    lists = config.skill(SKILL_LISTS)
    assert config.skills == (lists,)
    # No bucket until the decision that the lists may live there is recorded.
    assert lists.bucket == ""
    assert lists.prefix == "lists/"
    assert (lists.daily_limit, lists.minute_limit) == (500, 30)


def test_the_committed_config_gives_mother_the_tools_and_the_lists_agent_its_skill() -> (
    None
):
    config = load_config(repo_root() / "config" / "autobot.toml")

    assert config.agent(AGENT_MOTHER).tools == (
        "list_lists",
        "create_list",
        "add_item",
        "remove_item",
        "read_list",
        *KITCHEN_TOOLS,
    )
    agent = config.agent(AGENT_LISTS)
    assert agent.name == "lists"
    assert agent.skill == "lists"
    assert agent.model == "none"
    assert agent.tools == ()
    # Nobody else carries a tool or is the door of a skill.
    for other in config.agents:
        if other.name not in (AGENT_MOTHER, AGENT_LISTS):
            assert (other.tools, other.skill) == ((), ""), other.name


def test_the_committed_list_routes_stand_before_the_echo() -> None:
    config = load_config(repo_root() / "config" / "autobot.toml")

    commands = [route.command for route in config.routes]
    assert commands.index("list") < commands.index("echo")
    assert commands.index("lists") < commands.index("echo")
    assert {
        route.command: route.agent
        for route in config.routes
        if route.command in ("list", "lists")
    } == {"list": "lists", "lists": "lists"}


# --- what is refused, in one line ---------------------------------------------


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        # The catalogue.
        (data(tools="add_item"), r"^\[\[tools\]\] must be one or more tables$"),
        (
            data(tools={"name": "add_item"}),
            r"^\[\[tools\]\] must be one or more tables$",
        ),
        (with_tools("add_item"), r"^\[\[tools\]\] entry #1 must be a table$"),
        (
            with_tools({"name": "add_item"}, {"name": "add_item"}),
            r"^\[\[tools\]\] tool 'add_item' is defined more than once$",
        ),
        (
            with_tools({"name": "Add-Item"}),
            (
                r"^\[tools #1\] name = 'Add-Item' is not valid: a name is lower-case "
                r"letters, digits and underscores$"
            ),
        ),
        (
            with_tools({"name": "add_item"}, {"name": "2nd_tool"}),
            r"^\[tools #2\] name = '2nd_tool' is not valid",
        ),
        (with_tools({"description": "No name."}), r"\[tools #1\].*name"),
        (
            with_tools(
                {"name": "add_item", "parameters": [{"name": "list", "type": "text"}]}
            ),
            (
                r"^\[tools #1 tools.parameters #1\] type = 'text' is not one of: "
                r"string, integer, number, boolean$"
            ),
        ),
        (
            with_tools(
                {"name": "add_item", "parameters": [{"name": "a"}, {"name": "a"}]}
            ),
            r"^\[tools #1\] \[\[tools.parameters\]\] 'a' is defined more than once$",
        ),
        (
            with_tools({"name": "add_item", "skill": "timers"}),
            r"^\[tools #1\] skill = 'timers' is not a skill of \[\[skills\]\]$",
        ),
        (
            with_tools({"name": "add_item", "bucket": "autobot-lists"}),
            r"^\[tools #1\] unknown key: bucket$",
        ),
        (
            with_tools({"name": "set_timer", "minutes": 5}),
            r"^\[tools #1\] unknown key: minutes$",
        ),
        # The agents that carry the tools.
        (
            data(agents=[{"name": "mother", "tools": ["set_timer"]}]),
            (
                r"^agent 'mother': tool 'set_timer' is not in the \[\[tools\]\] "
                r"catalogue$"
            ),
        ),
        (
            data(agents=[{"name": "mother", "tools": [{"name": "set_timer"}]}]),
            (
                r"^agent 'mother': \[\[agents.tools\]\] is no longer read; "
                r"move tool 'set_timer' to \[\[tools\]\]$"
            ),
        ),
        (
            data(agents=[{"name": "lists", "skill": "timers"}]),
            r"^\[agents #1\] skill = 'timers' is not a skill of \[\[skills\]\]$",
        ),
        # The skills.
        (data(skills="lists"), r"^\[\[skills\]\] must be one or more tables$"),
        (with_skills("lists"), r"^\[\[skills\]\] entry #1 must be a table$"),
        (
            with_skills({"name": "timers"}),
            r"^\[skills #1\] name = 'timers' is not one of: lists$",
        ),
        (
            with_skills({"name": "lists"}, {"name": "lists"}),
            r"^\[\[skills\]\] skill 'lists' is defined more than once$",
        ),
        (
            with_skills({"name": "lists", "zip_code": "60601"}),
            r"^\[skills #1\] unknown key: zip_code$",
        ),
        (
            with_skills({"name": "lists", "bucket": "autobot-lists"}),
            r"^\[skills #1\] bucket = 'autobot-lists' is not one of \[gcp\] buckets$",
        ),
        (
            with_skills(
                {"name": "lists", "bucket": "autobot-lists"},
                gcp={"buckets": ["autobot-state"]},
            ),
            r"^\[skills #1\] bucket = 'autobot-lists' is not one of \[gcp\] buckets$",
        ),
        (
            with_skills({"name": "lists", "daily_limit": 0}),
            r"^\[skills #1\] daily_limit must be a positive whole number$",
        ),
        (
            with_skills({"name": "lists", "minute_limit": -1}),
            r"^\[skills #1\] minute_limit must be a positive whole number$",
        ),
        (
            with_skills({"name": "lists", "daily_limit": 2.5}),
            r"^\[skills #1\] daily_limit must be a positive whole number$",
        ),
        (
            with_skills({"name": "lists", "minute_limit": True}),
            r"^\[skills #1\] minute_limit must be a positive whole number$",
        ),
        (
            with_skills({"name": "lists", "prefix": "/lists/"}),
            r"^\[skills #1\] prefix = '/lists/' is not valid",
        ),
    ],
)
def test_a_bad_catalogue_is_refused_in_one_line(
    raw: dict[str, Any], message: str
) -> None:
    with pytest.raises(ConfigError, match=message) as raised:
        parse_config(raw)
    assert "\n" not in str(raised.value)


def test_a_tool_whose_skill_the_file_names_is_checked_against_that_file() -> None:
    # The tool's skill is one of the file's `[[skills]]`, read before the tools.
    config = parse_config(
        data(tools=[{"name": "add_item", "skill": "lists"}], skills=[ONE_SKILL])
    )
    assert config.tool("add_item").skill == "lists"
    assert config.skill(config.tool("add_item").skill).prefix == "notes/"


# --- the kitchen's ten (KA-3) -------------------------------------------------


def test_the_kitchen_tools_take_the_arguments_of_ka_3() -> None:
    slots = {
        entry.name: [
            parameter.name + ("*" if parameter.required else "")
            for parameter in entry.parameters
        ]
        for entry in KITCHEN_TOOL_ENTRIES
    }
    assert slots == {
        "get_week_context": ["week"],
        "search_recipes": ["cuisine", "effort", "source", "text"],
        "propose_alternatives": ["date*", "n"],
        "set_slot": ["date*", "kind*", "recipe", "rationale", "servings"],
        "swap_slots": ["date_a*", "date_b*"],
        "add_experiment_recipe": [
            "name*",
            "cuisine_tags*",
            "effort*",
            "servings_base*",
            "ingredients*",
            "steps*",
            "trigger_tags",
        ],
        "add_extra_item": ["text*", "is_produce"],
        "set_pantry_level": ["ingredient*", "level*"],
        "pantry_query": ["ingredient"],
        "explain_plan": ["week"],
    }
    assert tuple(slots) == KITCHEN_TOOLS
    assert all(entry.description and not entry.skill for entry in KITCHEN_TOOL_ENTRIES)
    by_name = {entry.name: entry for entry in KITCHEN_TOOL_ENTRIES}
    types = {
        (entry.name, parameter.name): parameter.type
        for entry in KITCHEN_TOOL_ENTRIES
        for parameter in entry.parameters
        if parameter.type != "string"
    }
    assert types == {
        ("propose_alternatives", "n"): "integer",
        ("set_slot", "servings"): "integer",
        ("add_experiment_recipe", "servings_base"): "integer",
        ("add_extra_item", "is_produce"): "boolean",
    }
    assert by_name["set_slot"].parameters[1].values == KITCHEN_SLOT_KINDS
    assert by_name["set_pantry_level"].parameters[1].values == KITCHEN_LEVELS


def test_the_allowed_values_are_the_kitchen_stores_own() -> None:
    from autobot.kitchen import models

    assert KITCHEN_EFFORTS == models.EFFORTS
    assert KITCHEN_RECIPE_SOURCES == models.RECIPE_SOURCES
    assert KITCHEN_SLOT_KINDS == models.SLOT_KINDS
    assert KITCHEN_LEVELS == models.LEVELS


def test_a_level_outside_the_six_is_refused_naming_them() -> None:
    from autobot.agents.tools.registry import ToolError, check_arguments

    entry = parse_config(data()).tool("set_pantry_level")
    assert check_arguments(entry, {"ingredient": "cumin", "level": "low"}) == {
        "ingredient": "cumin",
        "level": "low",
    }
    with pytest.raises(ToolError) as refused:
        check_arguments(entry, {"ingredient": "cumin", "level": "some"})
    assert str(refused.value) == (
        "level must be one of: out, low, 1/4, half, 3/4, full"
    )
