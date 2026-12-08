"""The derived views: attendance, the shopping list and the pantry's status (KS-13 to KS-15).

Each is computed from a `Kitchen` snapshot built here from the dataclasses, or
loaded from the fake store holding the committed invented household. The dates
are fixed, and nothing here touches a disk.
"""

from __future__ import annotations

import dataclasses
from datetime import UTC, date, datetime, timedelta

from autobot.kitchen.models import (
    ExtraItem,
    Household,
    Ingredient,
    Observation,
    Override,
    PantryItem,
    Person,
    PlanSlot,
    PresenceRule,
    Recipe,
    RecipeIngredient,
    Week,
)
from autobot.kitchen.views import (
    Kitchen,
    Quantity,
    ShoppingLine,
    attendance,
    load_kitchen,
    pantry_status,
    shopping_list,
)
from kitchen.kitchen_fakes import MONDAY, FakeClock, seeded

TUESDAY = MONDAY + timedelta(days=1)
WEDNESDAY = MONDAY + timedelta(days=2)
THURSDAY = MONDAY + timedelta(days=3)

HOUSEHOLD = Household(
    name="Test house",
    timezone="America/Chicago",
    week_start="mon",
    produce_source="the market",
    owner="Ana",
)

AWAY_TUESDAY = PresenceRule(kind="away_range", start=TUESDAY, until=WEDNESDAY)
ALTERNATE = PresenceRule(
    kind="recurring", pattern="alternate_weeks", anchor_date=MONDAY
)
DEFAULT_AWAY = PresenceRule(kind="default_home", home=False)
DEFAULT_HOME = PresenceRule(kind="default_home", home=True)


def people(*rules: PresenceRule) -> Kitchen:
    """A kitchen of one person, Ana, with those presence rules."""
    return Kitchen(
        household=HOUSEHOLD, people=(Person(display_name="Ana", presence=rules),)
    )


def week_of(start: date = MONDAY, *overrides: Override) -> Week:
    return dataclasses.replace(Week.new(start), overrides=overrides)


# --- attendance ---------------------------------------------------------------


def test_a_person_with_no_rule_is_home() -> None:
    assert attendance(people(), week_of(), MONDAY) == {"Ana"}


def test_default_home_false_keeps_a_person_away() -> None:
    assert attendance(people(DEFAULT_AWAY), week_of(), MONDAY) == set()


def test_default_home_true_keeps_a_person_home() -> None:
    assert attendance(people(DEFAULT_HOME), week_of(), MONDAY) == {"Ana"}


def test_a_recurring_rule_beats_default_home() -> None:
    # Rule order in the list does not matter: the kind decides.
    kitchen = people(DEFAULT_AWAY, ALTERNATE)
    assert attendance(kitchen, week_of(MONDAY), MONDAY) == {"Ana"}
    kitchen = people(DEFAULT_HOME, ALTERNATE)
    next_week = MONDAY + timedelta(days=7)
    assert attendance(kitchen, week_of(next_week), next_week) == set()


def test_an_away_range_beats_a_recurring_rule() -> None:
    kitchen = people(ALTERNATE, AWAY_TUESDAY)
    week = week_of()
    assert attendance(kitchen, week, MONDAY) == {"Ana"}
    assert attendance(kitchen, week, TUESDAY) == set()
    assert attendance(kitchen, week, WEDNESDAY) == set()  # `until` is inclusive
    assert attendance(kitchen, week, THURSDAY) == {"Ana"}


def test_an_override_beats_an_away_range() -> None:
    kitchen = people(AWAY_TUESDAY)
    week = week_of(MONDAY, Override(person="ana", date=TUESDAY, home=True))
    assert attendance(kitchen, week, TUESDAY) == {"Ana"}
    # The override is for one date only.
    assert attendance(kitchen, week, WEDNESDAY) == set()


def test_an_override_can_send_a_person_away_for_one_night() -> None:
    kitchen = people()
    week = week_of(MONDAY, Override(person="Ana", date=TUESDAY, home=False))
    assert attendance(kitchen, week, MONDAY) == {"Ana"}
    assert attendance(kitchen, week, TUESDAY) == set()


def test_an_override_beats_a_recurring_rule_and_default_home() -> None:
    away_week = MONDAY + timedelta(days=7)
    week = week_of(away_week, Override(person="Ana", date=away_week, home=True))
    assert attendance(people(ALTERNATE, DEFAULT_AWAY), week, away_week) == {"Ana"}
    assert (
        attendance(people(ALTERNATE, DEFAULT_AWAY), week, away_week + timedelta(days=1))
        == set()
    )


def test_alternate_weeks_on_both_parities() -> None:
    kitchen = people(ALTERNATE)

    def home(weeks_from_anchor: int) -> bool:
        start = MONDAY + timedelta(days=7 * weeks_from_anchor)
        # Every night of a week has the week's answer.
        answers = {
            bool(attendance(kitchen, week_of(start), start + timedelta(days=day)))
            for day in range(7)
        }
        assert len(answers) == 1
        return answers.pop()

    assert home(0) is True
    assert home(1) is False
    assert home(2) is True
    assert home(3) is False
    assert home(-1) is False
    assert home(-2) is True


def test_attendance_of_the_committed_household() -> None:
    kitchen = load_kitchen(seeded())
    # The anchor week: Tobias is home; Ines is away by default.
    assert attendance(kitchen, week_of(MONDAY), MONDAY) == {"Marta", "Tobias"}
    # The week after: Tobias is away, and Marta's trip covers the 17th to the 19th.
    following = MONDAY + timedelta(days=7)
    week = week_of(following)
    assert attendance(kitchen, week, following) == {"Marta"}
    assert attendance(kitchen, week, date(2026, 12, 17)) == set()
    assert attendance(kitchen, week, date(2026, 12, 19)) == set()
    assert attendance(kitchen, week, date(2026, 12, 20)) == {"Marta"}
    # An override brings Ines home for one night.
    visit = week_of(
        following, Override(person="Ines", date=date(2026, 12, 17), home=True)
    )
    assert attendance(kitchen, visit, date(2026, 12, 17)) == {"Ines"}


# --- the shopping list --------------------------------------------------------

INGREDIENTS = (
    Ingredient(canonical_name="butter", category="dairy"),
    Ingredient(canonical_name="chicken", category="protein"),
    Ingredient(canonical_name="cilantro", category="produce", is_produce=True),
    Ingredient(canonical_name="cumin", category="spice"),
    Ingredient(canonical_name="eggs", category="dairy"),
    Ingredient(canonical_name="onions", category="produce", is_produce=True),
    Ingredient(canonical_name="rice", category="pantry"),
    Ingredient(canonical_name="apples", category="produce", is_produce=True),
)

TACOS = Recipe(
    name="Tacos",
    effort="quick",
    servings_base=4,
    ingredients=(
        RecipeIngredient("chicken", 1, "lb"),
        RecipeIngredient("cumin", 2, "tsp"),
        RecipeIngredient("onions", 1, "count"),
        RecipeIngredient("butter", 1, "tbsp"),
        RecipeIngredient("cilantro", 0.5, "bunch", optional=True),
    ),
)
SOUP = Recipe(
    name="Soup",
    effort="normal",
    servings_base=2,
    ingredients=(
        RecipeIngredient("Chicken", 1, "lb"),
        RecipeIngredient("onions", 2, "count"),
        RecipeIngredient("butter", 4, "oz"),
        RecipeIngredient("rice", 1, "cup"),
    ),
)
OMELETTE = Recipe(
    name="Omelette",
    effort="quick",
    servings_base=2,
    ingredients=(RecipeIngredient("eggs", 4, "count"),),
)

SEEN = datetime(2026, 12, 1, 18, 0, tzinfo=UTC)


def observed(level: str | int, at: datetime = SEEN) -> Observation:
    return Observation(level=level, at=at, source="voice", person="Ana")


def level_item(ingredient: str, target: str, *levels: str) -> PantryItem:
    return PantryItem(
        ingredient=ingredient,
        target=target,
        observations=tuple(observed(level) for level in levels),
    )


def count_item(ingredient: str, target: int, *counts: int) -> PantryItem:
    return PantryItem(
        ingredient=ingredient,
        tracking="count",
        target=target,
        observations=tuple(observed(count) for count in counts),
    )


def kitchen_with(*pantry: PantryItem) -> Kitchen:
    return Kitchen(
        household=HOUSEHOLD,
        ingredients=INGREDIENTS,
        recipes=(TACOS, SOUP, OMELETTE),
        pantry=pantry,
    )


def planned(*slots: PlanSlot, extras: tuple[ExtraItem, ...] = ()) -> Week:
    by_date = {slot.date: slot for slot in slots}
    week = Week.new(MONDAY)
    return dataclasses.replace(
        week,
        slots=tuple(by_date.get(slot.date, slot) for slot in week.slots),
        extra_items=extras,
    )


def cook(on: date, recipe: str, servings: int) -> PlanSlot:
    return PlanSlot(date=on, kind="cook", recipe=recipe, servings=servings)


def by_name(lines: tuple[ShoppingLine, ...]) -> dict[str, ShoppingLine]:
    named = {line.name: line for line in lines}
    assert len(named) == len(lines), "a name stands on the list more than once"
    return named


TWO_DINNERS = planned(cook(MONDAY, "Tacos", 2), cook(TUESDAY, "Soup", 4))


def test_quantities_are_scaled_and_summed_across_two_recipes() -> None:
    result = shopping_list(kitchen_with(), TWO_DINNERS)
    delivery = by_name(result.delivery)
    produce = by_name(result.produce)
    # Tacos at 2 of 4 servings is half; soup at 4 of 2 servings is double.
    assert delivery["chicken"].quantities == (Quantity(2.5, "lb"),)
    assert delivery["cumin"].quantities == (Quantity(1.0, "tsp"),)
    assert delivery["rice"].quantities == (Quantity(2.0, "cup"),)
    assert produce["onions"].quantities == (Quantity(4.5, "count"),)
    assert delivery["chicken"].reasons == ("recipe",)
    assert delivery["chicken"].category == "protein"


def test_two_units_of_one_ingredient_are_two_quantities_on_one_line() -> None:
    delivery = by_name(shopping_list(kitchen_with(), TWO_DINNERS).delivery)
    assert delivery["butter"].quantities == (Quantity(8.0, "oz"), Quantity(0.5, "tbsp"))


def test_an_optional_ingredient_is_left_off() -> None:
    result = shopping_list(kitchen_with(), TWO_DINNERS)
    assert "cilantro" not in by_name(result.delivery)
    assert "cilantro" not in by_name(result.produce)


def test_produce_is_split_out() -> None:
    result = shopping_list(kitchen_with(), TWO_DINNERS)
    assert [line.name for line in result.produce] == ["onions"]
    assert all(line.is_produce for line in result.produce)
    assert [line.name for line in result.delivery] == [
        "butter",
        "rice",
        "chicken",
        "cumin",
    ]
    assert not any(line.is_produce for line in result.delivery)


def test_an_ingredient_with_no_pantry_item_is_listed() -> None:
    delivery = by_name(shopping_list(kitchen_with(), TWO_DINNERS).delivery)
    assert "cumin" in delivery


def test_cumin_is_dropped_when_the_pantry_says_half() -> None:
    kitchen = kitchen_with(level_item("cumin", "half", "half"))
    assert "cumin" not in by_name(shopping_list(kitchen, TWO_DINNERS).delivery)


def test_cumin_is_listed_when_the_pantry_says_low() -> None:
    kitchen = kitchen_with(level_item("cumin", "half", "full", "low"))
    line = by_name(shopping_list(kitchen, TWO_DINNERS).delivery)["cumin"]
    assert line.quantities == (Quantity(1.0, "tsp"),)
    assert line.reasons == ("recipe", "below_target")


def test_the_newest_observation_is_the_one_that_counts() -> None:
    kitchen = kitchen_with(level_item("cumin", "half", "low", "full"))
    assert "cumin" not in by_name(shopping_list(kitchen, TWO_DINNERS).delivery)


def test_a_pantry_item_never_observed_is_not_on_hand_and_not_below_target() -> None:
    kitchen = kitchen_with(level_item("cumin", "half"), level_item("rice", "half"))
    # Needed by a recipe: listed, since nobody has said there is any.
    assert by_name(shopping_list(kitchen, TWO_DINNERS).delivery)["cumin"].reasons == (
        "recipe",
    )
    # Needed by nothing: not listed.
    assert shopping_list(kitchen, Week.new(MONDAY)) == shopping_list(
        Kitchen(), Week.new(MONDAY)
    )


def test_an_item_below_target_is_listed_even_when_no_recipe_needs_it() -> None:
    kitchen = kitchen_with(level_item("rice", "half", "1/4"))
    result = shopping_list(kitchen, Week.new(MONDAY))
    assert result.produce == ()
    assert result.delivery == (
        ShoppingLine(
            name="rice",
            category="pantry",
            is_produce=False,
            quantities=(),
            reasons=("below_target",),
            ingredient="rice",
        ),
    )


def test_an_item_at_or_above_target_is_not_listed() -> None:
    kitchen = kitchen_with(
        level_item("rice", "half", "half"),
        level_item("cumin", "1/4", "full"),
    )
    result = shopping_list(kitchen, Week.new(MONDAY))
    assert result.delivery == ()
    assert result.produce == ()


def test_low_and_out_are_below_every_target() -> None:
    kitchen = kitchen_with(
        level_item("rice", "out", "out"),
        level_item("cumin", "low", "low"),
    )
    delivery = by_name(shopping_list(kitchen, Week.new(MONDAY)).delivery)
    assert set(delivery) == {"rice", "cumin"}


def test_needed_and_below_target_appears_once_with_the_recipe_quantity() -> None:
    # A quarter is on hand, and it is below the half target.
    kitchen = kitchen_with(level_item("rice", "half", "1/4"))
    lines = [
        line
        for line in shopping_list(kitchen, TWO_DINNERS).delivery
        if line.ingredient == "rice"
    ]
    assert len(lines) == 1
    assert lines[0].quantities == (Quantity(2.0, "cup"),)
    assert "below_target" in lines[0].reasons


def test_a_count_of_zero_is_not_on_hand() -> None:
    week = planned(cook(MONDAY, "Omelette", 2))
    kitchen = kitchen_with(count_item("eggs", 6, 0))
    line = by_name(shopping_list(kitchen, week).delivery)["eggs"]
    assert line.quantities == (Quantity(4.0, "count"),)
    assert line.reasons == ("recipe", "below_target")


def test_a_count_below_target_is_listed_and_one_at_target_is_not() -> None:
    below = kitchen_with(count_item("eggs", 6, 4))
    line = by_name(shopping_list(below, Week.new(MONDAY)).delivery)["eggs"]
    assert line.reasons == ("below_target",)
    assert line.quantities == ()
    enough = kitchen_with(count_item("eggs", 6, 6))
    assert shopping_list(enough, Week.new(MONDAY)).delivery == ()
    # On hand, and at target: a recipe that needs eggs does not list them.
    week = planned(cook(MONDAY, "Omelette", 2))
    assert shopping_list(enough, week).delivery == ()


def test_extra_items_go_on_the_list_by_category_and_produce() -> None:
    extras = (
        ExtraItem(text="parchment paper", category="household"),
        ExtraItem(text="birthday candles"),
        ExtraItem(
            text="apples", ingredient="apples", category="produce", is_produce=True
        ),
    )
    result = shopping_list(kitchen_with(), planned(extras=extras))
    delivery = by_name(result.delivery)
    assert delivery["parchment paper"].category == "household"
    assert delivery["parchment paper"].reasons == ("extra",)
    assert delivery["parchment paper"].quantities == ()
    assert delivery["birthday candles"].category == "other"
    assert [line.name for line in result.produce] == ["apples"]
    assert result.produce[0].reasons == ("extra",)


def test_an_extra_item_of_a_listed_ingredient_stays_one_line() -> None:
    extras = (ExtraItem(text="more rice", ingredient="rice", category="pantry"),)
    week = dataclasses.replace(TWO_DINNERS, extra_items=extras)
    lines = [
        line
        for line in shopping_list(kitchen_with(), week).delivery
        if line.ingredient == "rice"
    ]
    assert len(lines) == 1
    assert lines[0].name == "rice"
    assert lines[0].quantities == (Quantity(2.0, "cup"),)
    assert lines[0].reasons == ("recipe", "extra")


def test_each_list_is_sorted_by_category_then_name() -> None:
    extras = (
        ExtraItem(text="Zip bags", category="household"),
        ExtraItem(text="dish soap", category="household"),
        ExtraItem(text="string"),
        ExtraItem(text="pears", category="produce", is_produce=True),
        ExtraItem(text="Apples", category="produce", is_produce=True),
        ExtraItem(text="flowers", category="other", is_produce=True),
    )
    week = dataclasses.replace(TWO_DINNERS, extra_items=extras)
    result = shopping_list(kitchen_with(), week)
    assert [(line.category, line.name) for line in result.delivery] == [
        ("dairy", "butter"),
        ("household", "dish soap"),
        ("household", "Zip bags"),
        ("other", "string"),
        ("pantry", "rice"),
        ("protein", "chicken"),
        ("spice", "cumin"),
    ]
    assert [(line.category, line.name) for line in result.produce] == [
        ("other", "flowers"),
        ("produce", "Apples"),
        ("produce", "onions"),
        ("produce", "pears"),
    ]


def test_only_planned_cook_slots_contribute() -> None:
    week = planned(
        PlanSlot(date=MONDAY, kind="leftovers", recipe="Tacos", servings=2),
        PlanSlot(date=TUESDAY, kind="eat_out", servings=2),
        PlanSlot(date=WEDNESDAY, kind="not_home"),
        # Thursday to Sunday are the new week's unplanned cook slots.
    )
    result = shopping_list(kitchen_with(), week)
    assert result.delivery == ()
    assert result.produce == ()


def test_a_new_week_with_an_empty_pantry_has_an_empty_list() -> None:
    result = shopping_list(kitchen_with(), Week.new(MONDAY))
    assert result.delivery == ()
    assert result.produce == ()


def test_the_committed_household_shops_for_a_planned_dinner() -> None:
    kitchen = load_kitchen(seeded())
    week = planned(cook(MONDAY, "Lemon salmon with rice", 2))
    result = shopping_list(kitchen, week)
    delivery = by_name(result.delivery)
    # Base 4, cooked for 2.
    assert delivery["salmon fillets"].quantities == (Quantity(2.0, "count"),)
    assert delivery["butter"].quantities == (Quantity(1.0, "tbsp"),)
    # The seed's rice stands at 1/4 against a half target: on hand, and below target.
    assert delivery["rice"].quantities == (Quantity(1.0, "cup"),)
    assert delivery["rice"].reasons == ("below_target",)
    assert [line.name for line in result.produce] == ["lemons"]
    # Cumin at half, olive oil full, twelve eggs, dish soap full: none is listed.
    assert not {"cumin", "olive oil", "eggs", "dish soap", "garlic powder"} & set(
        delivery
    )


def test_the_views_write_nothing() -> None:
    clock = FakeClock()
    store = seeded(clock)
    writes, files, journal = store.writes, dict(store.files), list(store.journal)
    kitchen = load_kitchen(store)
    week = planned(cook(MONDAY, "Lemon salmon with rice", 2))
    attendance(kitchen, week, MONDAY)
    shopping_list(kitchen, week)
    for item in kitchen.pantry:
        pantry_status(kitchen, item, clock())
    assert store.writes == writes
    assert store.files == files
    assert store.journal == journal
    assert store.list_weeks() == ()


# --- the pantry's status ------------------------------------------------------


def test_pantry_status_is_the_newest_observation() -> None:
    first = datetime(2026, 11, 20, 23, 30, tzinfo=UTC)
    last = datetime(2026, 12, 5, 23, 45, tzinfo=UTC)
    item = PantryItem(
        ingredient="rice",
        target="half",
        observations=(
            Observation(level="full", at=first, source="voice", person="Ana"),
            Observation(level="1/4", at=last, source="web", person="Ben"),
        ),
    )
    now = datetime(2026, 12, 8, 18, 0, tzinfo=UTC)
    status = pantry_status(kitchen_with(item), item, now)
    assert status.ingredient == "rice"
    assert status.tracking == "level"
    assert status.target == "half"
    assert status.tracked is True
    assert status.level == "1/4"
    assert status.at == last
    assert status.person == "Ben"
    assert status.source == "web"
    assert status.age_days == 3


def test_pantry_status_of_a_count() -> None:
    item = count_item("eggs", 6, 12, 5)
    status = pantry_status(kitchen_with(item), item, SEEN)
    assert status.tracking == "count"
    assert status.level == 5
    assert status.target == 6
    assert status.age_days == 0


def test_an_item_with_no_observation_is_never_tracked() -> None:
    item = level_item("cumin", "half")
    status = pantry_status(kitchen_with(item), item, SEEN)
    assert status.tracked is False
    assert status.level is None
    assert status.at is None
    assert status.person == ""
    assert status.source == ""
    assert status.age_days is None
    assert status.ingredient == "cumin"
    assert status.target == "half"


def test_age_crosses_midnight_in_the_households_timezone() -> None:
    # Seen at 23:30 on the 7th in Chicago, asked at 01:00 on the 8th: both
    # moments fall on the 8th by UTC, and the house says "yesterday".
    seen = datetime(2026, 12, 8, 5, 30, tzinfo=UTC)
    now = datetime(2026, 12, 8, 7, 0, tzinfo=UTC)
    item = PantryItem(ingredient="rice", observations=(observed("half", seen),))
    assert pantry_status(kitchen_with(item), item, now).age_days == 1
    # A kitchen with no household counts in UTC, and gets the other answer.
    assert pantry_status(Kitchen(pantry=(item,)), item, now).age_days == 0


def test_age_is_zero_on_one_chicago_day_that_spans_two_utc_dates() -> None:
    # Seen at 10:00 and asked at 20:00 on the 7th in Chicago; by UTC the
    # asking is on the 8th.
    seen = datetime(2026, 12, 7, 16, 0, tzinfo=UTC)
    now = datetime(2026, 12, 8, 2, 0, tzinfo=UTC)
    item = PantryItem(ingredient="rice", observations=(observed("half", seen),))
    assert pantry_status(kitchen_with(item), item, now).age_days == 0
    assert pantry_status(Kitchen(pantry=(item,)), item, now).age_days == 1


def test_pantry_status_of_the_committed_household() -> None:
    clock = FakeClock(datetime(2026, 12, 8, 18, 0, tzinfo=UTC))
    kitchen = load_kitchen(seeded(clock))
    rice = kitchen.pantry_item("rice")
    garlic = kitchen.pantry_item("garlic powder")
    assert rice is not None and garlic is not None
    status = pantry_status(kitchen, rice, clock())
    assert status.level == "1/4"
    assert status.person == "Marta"
    assert status.source == "voice"
    # Seen on December 5 and asked on December 8, both in Chicago.
    assert status.age_days == 3
    assert pantry_status(kitchen, garlic, clock()).tracked is False
