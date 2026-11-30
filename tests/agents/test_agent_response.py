"""`autobot.agents.response`: an answer in two parts, fitted to the panel (AG-4)."""

from autobot.agents.response import Response, layout, parse_model_response

ANSWER = """\
{"summary": "The moon is about 384,000 kilometres away.",
 "detail": ["Average: 384,400 km", "Closest: 363,300 km", "Farthest: 405,500 km"]}
"""


def test_a_json_answer_is_parsed_into_its_two_parts() -> None:
    assert parse_model_response(ANSWER) == Response(
        "The moon is about 384,000 kilometres away.",
        ("Average: 384,400 km", "Closest: 363,300 km", "Farthest: 405,500 km"),
    )


def test_a_fenced_json_answer_is_unwrapped() -> None:
    fenced = "Here you go:\n```json\n" + ANSWER + "```\n"
    assert parse_model_response(fenced) == parse_model_response(ANSWER)


def test_a_detail_given_as_one_string_is_split_into_lines() -> None:
    text = '{"summary": "Two lines.", "detail": "first\\nsecond"}'
    assert parse_model_response(text) == Response("Two lines.", ("first", "second"))


def test_a_plain_answer_still_gives_both_parts() -> None:
    text = (
        "The moon is about 384,000 kilometres away. It drifts about 3.8 cm "
        "further every year, because the tides slow the earth down."
    )
    response = parse_model_response(text)
    assert response.summary == "The moon is about 384,000 kilometres away."
    assert response.detail == (text,)
    # The whole text is folded into the panel.
    lines = layout(response, 5, 30)
    assert len(lines) == 5
    assert all(len(line) <= 30 for line in lines)
    assert " ".join(lines) == text


def test_json_of_another_shape_is_read_as_plain_text() -> None:
    text = '{"answer": "yes"}'
    assert parse_model_response(text) == Response(text, (text,))


def test_a_long_detail_is_laid_out_to_fit_the_panel() -> None:
    detail = tuple(
        f"line {number}: " + "a fairly long run of words " * 3
        for number in range(1, 13)
    )
    lines = layout(Response("Twelve lines.", detail), 5, 40)
    assert len(lines) == 5
    assert all(len(line) <= 40 for line in lines)
    # The first lines are kept: nothing is scrolled into.
    assert lines[0].startswith("line 1: ")


def test_a_word_longer_than_the_panel_is_cut_and_blank_lines_stay() -> None:
    lines = layout(Response("", ("x" * 12, "", "end")), 10, 5)
    assert lines == ["xxxxx", "xxxxx", "xx", "", "end"]


def test_an_empty_panel_shows_nothing() -> None:
    assert layout(Response("s", ("a",)), 0, 40) == []
    assert layout(Response("s", ("a",)), 5, 0) == []


# --- content: what the deck's projection shows (DK-30) -------------------------------


def test_an_answer_with_no_content_projects_as_one_text_item_of_its_detail() -> None:
    from autobot.agents.response import Content, Response

    response = Response("It is three.", ("15:00", "Sunday"))
    assert response.content == ()
    assert response.projection() == (Content("text", lines=("15:00", "Sunday")),)
    assert response.projection()[0].to_json() == {
        "kind": "text",
        "lines": ["15:00", "Sunday"],
    }
    table = Content(
        "table", columns=("Day", "High"), rows=(("Mon", "50"),), caption="Week"
    )
    assert Response("x", ("y",), (table,)).projection() == (table,)


def test_a_models_table_is_kept_and_an_unknown_kind_and_a_page_are_dropped() -> None:
    import json

    from autobot.agents.response import KINDS, Content, parse_model_response

    answer = json.dumps(
        {
            "summary": "Here is the week.",
            "detail": ["Mon 50"],
            "content": [
                {
                    "kind": "table",
                    "columns": ["Day", "High"],
                    "rows": [["Mon", 50]],
                    "caption": "Week",
                },
                {"kind": "hologram", "lines": ["x"]},
                {"kind": "page", "url": "https://192.168.86.10/", "title": "Cameras"},
                {"kind": "image", "name": "x.png", "alt": "a picture"},
                {"kind": "text", "lines": ["A note."]},
                "not an item",
            ],
        }
    )
    parsed = parse_model_response(answer)
    assert parsed.summary == "Here is the week." and parsed.detail == ("Mon 50",)
    assert parsed.content == (
        Content(
            "table", columns=("Day", "High"), rows=(("Mon", "50"),), caption="Week"
        ),
        Content("text", lines=("A note.",)),
    )
    assert KINDS == ("text", "table", "image", "page")
    # An answer without the list has none, and projects its detail.
    assert parse_model_response('{"summary": "Hi.", "detail": ["a"]}').content == ()


def test_each_kind_is_one_line_for_a_screen_that_draws_text() -> None:
    from autobot.agents.response import Content

    assert (
        Content("table", columns=("Day",), caption="The week").line()
        == "[table: The week]"
    )
    assert (
        Content("image", name="map.png", alt="the route").line() == "[image: the route]"
    )
    assert (
        Content("page", url="https://cams.local/", title="Cameras").line()
        == "[page: Cameras]"
    )
    assert Content("text", lines=("a", "b")).line() == "a b"
    assert Content("page", url="https://cams.local/", title="Cameras").to_json() == {
        "kind": "page",
        "url": "https://cams.local/",
        "title": "Cameras",
    }
