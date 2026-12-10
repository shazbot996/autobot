"""The kitchen API's writes: one operation each, the refusal unchanged (KW-3 to KW-5, KW-8)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from daemon_fakes import MAC, OTHER_MAC, PHONE_PEER, KitchenBench

from kitchen.kitchen_fakes import MONDAY, seed_object

WEEK = MONDAY.isoformat()
TUESDAY = "2026-12-08"
WEDNESDAY = "2026-12-09"
SALMON = "Lemon salmon with rice"
TACOS = "Chicken tacos"


@pytest.fixture
def bench(tmp_path: Path) -> KitchenBench:
    made = KitchenBench(tmp_path)
    assert made.post("weeks", {"start_date": WEEK})[0] == 200
    return made


def slot_of(view: dict[str, Any], on: str) -> dict[str, Any]:
    found = next(slot for slot in view["week"]["slots"] if slot["date"] == on)
    assert isinstance(found, dict)
    return found


def refusal(answer: tuple[int, Any]) -> str:
    status, data = answer
    assert status == 409, data
    return str(data["refused"])


# --- each endpoint writes and answers the new version ---------------------------------


def test_the_collections_are_written_through_their_operations(
    bench: KitchenBench,
) -> None:
    seed = seed_object()
    household = {**seed["household"], "produce_source": "the co-op"}
    status, answered = bench.post("household", {"household": household})
    assert (status, answered["version"]) == (200, 2)
    assert answered["household"]["produce_source"] == "the co-op"

    person = {**seed["people"][2], "likes": ["pasta"]}
    status, answered = bench.post("people", {"person": person})
    assert (status, answered["version"]) == (200, 2)
    assert answered["person"]["likes"] == ["pasta"]
    assert answered["person"]["has_device"] is False

    ingredient = {"canonical_name": "leeks", "category": "produce", "is_produce": True}
    status, answered = bench.post("ingredients", {"ingredient": ingredient})
    assert (status, answered["version"]) == (200, 2)

    recipe = {**seed["recipes"][2], "effort": "normal"}
    status, answered = bench.post("recipes", {"recipe": recipe})
    assert (status, answered["version"]) == (200, 2)
    assert answered["recipe"]["effort"] == "normal"

    new = {**seed["recipes"][2], "name": "Leek soup", "source": "experiment"}
    status, answered = bench.post("recipes/experiment", {"recipe": new})
    assert (status, answered["version"]) == (200, 3)
    assert "is already a recipe" in refusal(
        bench.post("recipes/experiment", {"recipe": new})
    )

    item = {"ingredient": "leeks", "tracking": "count", "target": 2}
    status, answered = bench.post("pantry", {"item": item})
    assert (status, answered["version"]) == (200, 2)
    status, answered = bench.post("pantry/observe", {"ingredient": "leeks", "level": 3})
    assert (status, answered["version"]) == (200, 3)
    assert answered["item"]["observations"][-1]["level"] == 3

    names = [line.name for line in bench.journal()[-7:]]
    assert names == [
        "set_household",
        "upsert_person",
        "upsert_ingredient",
        "upsert_recipe",
        "add_experiment_recipe",
        "upsert_pantry_item",
        "observe_pantry",
    ]


def test_the_weeks_writes_each_answer_the_week_as_it_now_stands(
    bench: KitchenBench,
) -> None:
    status, view = bench.post(
        f"weeks/{WEEK}/slot",
        {"date": TUESDAY, "kind": "cook", "recipe": SALMON, "rationale": "fish night"},
    )
    assert (status, view["version"]) == (200, 2)
    assert slot_of(view, TUESDAY)["recipe"] == SALMON
    assert "fish night" in slot_of(view, TUESDAY)["rationale"]

    status, view = bench.post(
        f"weeks/{WEEK}/override", {"person": "Ines", "date": TUESDAY, "home": True}
    )
    assert status == 200 and "Ines" in view["attendance"][TUESDAY]

    goals = {**view["week"]["goals"], "notes": "use the leeks", "chips": ["quick"]}
    status, view = bench.post(f"weeks/{WEEK}/goals", {"goals": goals})
    assert status == 200 and view["week"]["goals"]["notes"] == "use the leeks"

    status, view = bench.post(
        f"weeks/{WEEK}/swap", {"date_a": TUESDAY, "date_b": WEDNESDAY}
    )
    assert status == 200 and slot_of(view, WEDNESDAY)["recipe"] == SALMON

    status, view = bench.post(f"weeks/{WEEK}/lock", {"date": WEDNESDAY, "locked": True})
    assert status == 200 and slot_of(view, WEDNESDAY)["locked"] is True

    status, view = bench.post(f"weeks/{WEEK}/extra", {"text": "foil"})
    assert status == 200 and view["week"]["extra_items"][-1]["text"] == "foil"

    status, view = bench.post(f"weeks/{WEEK}/accept")
    assert status == 200 and view["week"]["status"] == "accepted"
    assert view["version"] == 8

    # The lists still grow on an accepted week, and nothing else does (KW-15).
    assert bench.post(f"weeks/{WEEK}/extra", {"text": "napkins"})[0] == 200
    assert "is accepted" in refusal(
        bench.post(f"weeks/{WEEK}/slot", {"date": TUESDAY, "kind": "eat_out"})
    )


# --- who asked is the gate's to say (KW-3, KW-4) --------------------------------------


def test_the_bodys_source_person_and_device_are_never_who_asked(
    bench: KitchenBench,
) -> None:
    status, _ = bench.post(
        f"weeks/{WEEK}/slot",
        {
            "date": TUESDAY,
            "kind": "eat_out",
            "source": "voice",
            "person": "Mallory",
            "device": "ff:ff:ff:ff:ff:ff",
        },
    )
    assert status == 200
    line = bench.journal()[-1]
    assert (line.source, line.person, line.device) == ("web", "Sam", MAC)
    assert "Mallory" not in json.dumps(line.to_json())

    bench.post(f"weeks/{WEEK}/lock", {"date": TUESDAY, "locked": True}, peer=PHONE_PEER)
    line = bench.journal()[-1]
    assert (line.source, line.person, line.device) == ("web", "Alex", OTHER_MAC)


def test_the_display_header_makes_the_write_the_displays(bench: KitchenBench) -> None:
    bench.post(f"weeks/{WEEK}/extra", {"text": "foil"}, display=True)
    assert bench.journal()[-1].source == "display"


def test_the_displays_rating_is_nobodys(bench: KitchenBench) -> None:
    status, answered = bench.post(
        "recipes/Chicken%20tacos/rating",
        {"week": WEEK, "thumbs": "up", "person": ""},
        display=True,
    )
    assert status == 200
    assert "person" not in answered["recipe"]["ratings"][-1]
    line = bench.journal()[-1]
    assert line.source == "display"
    assert line.operation["args"]["person"] is None
    # A planner's rating may name its eater.
    bench.post(
        "recipes/Chicken%20tacos/rating",
        {"week": WEEK, "thumbs": "down", "person": "Tobias"},
    )
    assert bench.journal()[-1].operation["args"]["person"] == "Tobias"
    assert "unknown thumbs" in refusal(
        bench.post("recipes/Chicken%20tacos/rating", {"week": WEEK, "thumbs": "meh"})
    )


# --- the refusals, in the store's words (KW-8, KS-17 to KS-23) -------------------------


def test_a_restriction_is_refused_as_the_operation_says_it(bench: KitchenBench) -> None:
    lines = len(bench.journal())
    line = refusal(
        bench.post(
            f"weeks/{WEEK}/slot", {"date": TUESDAY, "kind": "cook", "recipe": TACOS}
        )
    )
    assert line == f"{TACOS} on {TUESDAY} is tagged reflux, which Marta must not eat"
    assert len(bench.journal()) == lines


def test_a_locked_slot_is_refused_for_a_change_and_for_a_swap(
    bench: KitchenBench,
) -> None:
    bench.post(f"weeks/{WEEK}/lock", {"date": TUESDAY, "locked": True})
    assert (
        refusal(bench.post(f"weeks/{WEEK}/slot", {"date": TUESDAY, "kind": "eat_out"}))
        == f"slot {TUESDAY} is locked"
    )
    assert "is locked" in refusal(
        bench.post(f"weeks/{WEEK}/swap", {"date_a": TUESDAY, "date_b": WEDNESDAY})
    )


def test_goals_on_an_accepted_week_and_an_empty_extra_item_are_refused(
    bench: KitchenBench,
) -> None:
    assert refusal(bench.post(f"weeks/{WEEK}/extra", {"text": " "})) == (
        "an extra item needs its text"
    )
    bench.post(f"weeks/{WEEK}/accept")
    goals = bench.get("weeks/current")[1]["week"]["goals"]
    assert "is accepted" in refusal(bench.post(f"weeks/{WEEK}/goals", {"goals": goals}))


def test_seating_a_person_at_a_dinner_they_must_not_eat_is_refused(
    bench: KitchenBench,
) -> None:
    # Marta is out on Wednesday, so tacos may be planned; she cannot then come home.
    bench.post(
        f"weeks/{WEEK}/override", {"person": "Marta", "date": WEDNESDAY, "home": False}
    )
    assert (
        bench.post(
            f"weeks/{WEEK}/slot", {"date": WEDNESDAY, "kind": "cook", "recipe": TACOS}
        )[0]
        == 200
    )
    line = refusal(
        bench.post(
            f"weeks/{WEEK}/override",
            {"person": "Marta", "date": WEDNESDAY, "home": True},
        )
    )
    assert line.startswith(f"Marta cannot be home on {WEDNESDAY}: {TACOS}")


def test_accepting_checks_the_week_as_it_stands_now(bench: KitchenBench) -> None:
    # Salmon is planned, and then the recipe gains a tag Marta must not eat.
    assert (
        bench.post(
            f"weeks/{WEEK}/slot", {"date": TUESDAY, "kind": "cook", "recipe": SALMON}
        )[0]
        == 200
    )
    recipe = next(r for r in seed_object()["recipes"] if r["name"] == SALMON)
    assert (
        bench.post("recipes", {"recipe": {**recipe, "trigger_tags": ["reflux"]}})[0]
        == 200
    )
    line = refusal(bench.post(f"weeks/{WEEK}/accept"))
    assert SALMON in line and "Marta" in line and "reflux" in line
    assert bench.get("weeks/current")[1]["week"]["status"] == "draft"


def test_an_uncertain_ingredient_comes_back_with_its_three_candidates(
    bench: KitchenBench,
) -> None:
    status, answered = bench.post(
        "pantry/observe", {"ingredient": "garlic s", "level": "low"}
    )
    assert status == 409
    assert answered["refused"].startswith("not sure which ingredient 'garlic s' is")
    assert len(answered["candidates"]) == 3
    assert "garlic salt" in answered["candidates"]
    # Tapping one repeats the write with that name.
    assert (
        bench.post(
            "pantry/observe", {"ingredient": answered["candidates"][0], "level": "low"}
        )[0]
        == 200
    )
    status, answered = bench.post(
        f"weeks/{WEEK}/extra", {"text": "garlic", "ingredient": "garlic s"}
    )
    assert status == 409 and len(answered["candidates"]) == 3


def test_a_stale_version_is_refused_before_anything_is_called(
    bench: KitchenBench,
) -> None:
    bench.post(f"weeks/{WEEK}/extra", {"text": "foil"})
    lines = len(bench.journal())
    status, answered = bench.post(
        f"weeks/{WEEK}/slot", {"date": TUESDAY, "kind": "eat_out", "version": 1}
    )
    assert status == 409 and answered["stale"] is True
    assert answered["refused"] == (
        f"weeks/{WEEK}.json is at version 2, and this write was built from version 1"
    )
    assert len(bench.journal()) == lines
    # Built from the version that stands, it is written.
    assert (
        bench.post(
            f"weeks/{WEEK}/slot", {"date": TUESDAY, "kind": "eat_out", "version": 2}
        )[0]
        == 200
    )
    assert (
        bench.post("people", {"person": seed_object()["people"][0], "version": 7})[0]
        == 409
    )
    assert bench.post(f"weeks/{WEEK}/accept", {"version": "two"})[0] == 400


def test_undo_reverts_this_devices_newest_write_and_no_other(
    bench: KitchenBench,
) -> None:
    assert refusal(bench.post("undo", peer=PHONE_PEER)) == "there is nothing to undo"
    bench.post(f"weeks/{WEEK}/accept")
    status, answered = bench.post("undo")
    assert status == 200 and answered["undone"] == f"accept week: {WEEK}"
    assert answered["versions"]["week"]["version"] == 3
    assert bench.get("weeks/current")[1]["week"]["status"] == "draft"


def test_arguments_that_do_not_fit_are_400_with_one_line(bench: KitchenBench) -> None:
    for path, body in (
        ("weeks", {"start_date": "next monday"}),
        (f"weeks/{WEEK}/slot", {"date": TUESDAY}),
        (f"weeks/{WEEK}/slot", {"date": TUESDAY, "kind": "cook", "servings": "4"}),
        (f"weeks/{WEEK}/lock", {"date": TUESDAY, "locked": "yes"}),
        (f"weeks/{WEEK}/override", {"person": "Ines", "date": TUESDAY}),
        ("household", {"household": {"name": "x"}}),
        ("people", {}),
        ("recipes", {"recipe": {"name": "x", "effort": "heroic", "servings_base": 2}}),
        ("pantry/observe", {"ingredient": "cumin"}),
        ("recipes/Chicken%20tacos/rating", {"thumbs": "up"}),
    ):
        status, answered = bench.post(path, body)
        assert status == 400, (path, answered)
        assert answered["error"] and "\n" not in answered["error"]
    # A date that is not a week's start is the store's refusal, not the API's.
    assert "a week starts on mon" in refusal(
        bench.post("weeks", {"start_date": TUESDAY})
    )


def test_a_read_only_path_answers_post_with_405(bench: KitchenBench) -> None:
    for path in ("versions", f"weeks/{WEEK}", "journal/newest"):
        status, _ = bench.post(path)
        assert status == 405, path
    assert bench.post(f"weeks/{WEEK}/alternatives/{TUESDAY}")[0] == 405
    assert bench.post("nothing")[0] == 404
    assert bench.post(f"weeks/{WEEK}/nothing")[0] == 404


def test_a_seed_is_imported_whole_or_not_at_all(bench: KitchenBench) -> None:
    seed = seed_object()
    seed["household"]["name"] = "The other house"
    status, answered = bench.post("import", seed)
    assert status == 200 and answered["versions"]["household"] == 2
    assert bench.get("household")[1]["household"]["name"] == "The other house"
    assert [line.name for line in bench.journal()[-5:]] == ["import_seed"] * 5

    broken = seed_object()
    broken["household"]["week_start"] = "someday"
    lines = len(bench.journal())
    status, answered = bench.post("import", broken)
    assert status == 400 and "week_start" in answered["error"]
    assert len(bench.journal()) == lines
    assert bench.get("household")[1]["version"] == 2
