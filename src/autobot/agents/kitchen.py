"""The `kitchen` agent: the keyword door to the kitchen skill (KA-9, KA-10). No drawing.

It understands a small fixed set of sentences and reads and writes the
kitchen store of the face's process, the same store Mother's kitchen tools
reach (KA-1):

    what's for dinner / what are we having
    we're out of X / we're low on X / halfway through X
    how much X do we have
    what are we low on
    add X to the list
    we're eating out DAY
    undo that

No language model is called, so it answers while the inference server is
away. Every write is one operation of the store, tagged as the voice of the
session it was said in (KA-13), and the door checks nothing the operation
checks: a refusal is the operation's own line, said as one sentence. A
sentence outside the forms is answered with one line naming them, and is not
passed to Mother.

When an ingredient is uncertain the store names the closest (KS-20). The
door then asks once, "Garlic powder?", and listens for a yes or a no for
`[session] idle_seconds`; anything but a yes writes nothing (KA-15). The yes
and no words are built in here: `[words]` has none.

The answer is the two parts of AG-4, spoken as the `reflex` persona (MO-7).
An answer slower than `BUDGET_SECONDS` is one detail line, not an error
(IS-4).
"""

from __future__ import annotations

import dataclasses
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta

from autobot.agents.base import Launch
from autobot.agents.response import KIND_TEXT, Content, Response
from autobot.agents.speech import Reply
from autobot.agents.words import said_alone
from autobot.config import PERSONA_REFLEX
from autobot.kitchen import operations
from autobot.kitchen.models import (
    Asker,
    Household,
    JournalLine,
    KitchenError,
    PlanSlot,
)
from autobot.kitchen.operations import KitchenRefused
from autobot.kitchen.store import KitchenStore
from autobot.kitchen.views import (
    attendance,
    below_target,
    current_week_start,
    load_kitchen,
    pantry_status,
)
from autobot.tui.face import FaceContext
from autobot.tui.face_reactions import ReactionSet
from autobot.tui.runner import FunctionTask

# IS-4's budget for a keyword-routed local answer.
BUDGET_SECONDS = 1.0
OVER_BUDGET = "over budget: answered after {seconds:.1f} s (budget {budget:.1f} s)"

FORMS = (
    "I can do these: what's for dinner, we're out of something, we're low on "
    "something, how much of something do we have, what are we low on, add "
    "something to the list, we're eating out on a day, or undo that."
)
NOT_GIVEN = "the kitchen store was not given to this face"
NO_HOUSEHOLD = "There is no household yet."
NOTHING_PLANNED = "Nothing planned yet."
NOT_THIS_WEEK = "That's not in this week."
NEVER_TRACKED = "Never tracked."
NOTHING_LOW = "Nothing is low."
NOTHING_TO_UNDO = "Nothing to undo."
NOT_WRITTEN = "Not written. Say the name again."
# The words the one question is answered with (KA-15), said alone.
YES_WORDS = ("yes", "yeah", "yep", "sure")
NO_WORDS = ("no", "nope")
# How many names "what are we low on" says before "and n more".
LOW_NAMES = 8

FORM_TONIGHT = "tonight"
FORM_OBSERVE = "observe"
FORM_QUERY = "query"
FORM_LOW = "low"
FORM_ADD = "add"
FORM_EAT_OUT = "eat_out"
FORM_UNDO = "undo"

_WORDS = re.compile(r"[^\w'/&-]+")
_WE = r"(?:we're|we are|were|we)"
_TONIGHT = re.compile(
    r"\bwhat(?:'s| is|s) for (?:dinner|supper)\b"
    r"|\bwhat are we (?:having|eating)\b"
)
_LOW_ON = re.compile(r"\bwhat (?:are|were) we (?:running )?(?:low|out) (?:on|of)$")
_OUT = re.compile(rf"\b{_WE} (?:all )?out of (?P<text>.+)$")
_LOW = re.compile(rf"\b{_WE} (?:running |getting )?low on (?P<text>.+)$")
_HALF = re.compile(r"\bhalf ?way through (?P<text>.+)$")
_QUERY = re.compile(
    r"\bhow (?:much|many) (?P<text>.+?) (?:do we have|have we got|is left|are left|is there)\b"
)
_ADD = re.compile(r"\badd (?P<text>.+) to (?:the |my |our )?(?:shopping )?list$")
_EAT_OUT = re.compile(rf"\b{_WE} eating out(?: on)? (?P<day>.+)$")
_UNDO = re.compile(r"\bundo(?: that| it)?$")
_ARTICLE = re.compile(r"^(?:the|our|some|any) ")

DAY_NAMES = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)
# A pantry level, as it is said.
LEVEL_WORDS = {
    "out": "Out",
    "low": "Low",
    "1/4": "About a quarter",
    "half": "About half",
    "3/4": "About three quarters",
    "full": "Full",
}
KIND_TONIGHT = {
    "eat_out": "Eating out tonight.",
    "not_home": "Nobody is home tonight.",
    "leftovers": "Leftovers tonight.",
}


@dataclass(frozen=True)
class Ask:
    """What a sentence asks of the kitchen: one of the forms of KA-10."""

    form: str
    # The ingredient or the item, as it was said.
    text: str = ""
    # `observe`: the level the sentence means.
    level: str = ""
    # `eat_out`: the day, as it was said.
    day: str = ""


@dataclass(frozen=True)
class Question:
    """The one question of KA-15: the closest ingredient, and the ask to run on a yes."""

    closest: str
    ask: Ask


def _thing(text: str) -> str:
    return _ARTICLE.sub("", text).strip()


def parse(transcript: str) -> Ask | None:
    """The form a sentence is; None when it is outside the forms."""
    text = " ".join(_WORDS.sub(" ", transcript.lower()).split())
    if _TONIGHT.search(text):
        return Ask(FORM_TONIGHT)
    if _LOW_ON.search(text):
        return Ask(FORM_LOW)
    if match := _QUERY.search(text):
        return Ask(FORM_QUERY, _thing(match["text"]))
    if match := _ADD.search(text):
        return Ask(FORM_ADD, _thing(match["text"]))
    if match := _EAT_OUT.search(text):
        return Ask(FORM_EAT_OUT, day=match["day"])
    for pattern, level in ((_OUT, "out"), (_LOW, "low"), (_HALF, "half")):
        if match := pattern.search(text):
            return Ask(FORM_OBSERVE, _thing(match["text"]), level)
    if _UNDO.search(text):
        return Ask(FORM_UNDO)
    return None


def resolve_day(word: str, household: Household, today: date) -> date | None:
    """The date of the current week a spoken day means; None outside it."""
    said = " ".join(word.lower().split())
    for lead in ("on ", "this "):
        said = said.removeprefix(lead)
    start = current_week_start(household, today)
    found: date | None = None
    if said in ("tonight", "today"):
        found = today
    elif said == "tomorrow":
        found = today + timedelta(days=1)
    elif said in DAY_NAMES:
        ahead = (DAY_NAMES.index(said) - start.weekday()) % 7
        found = start + timedelta(days=ahead)
    else:
        try:
            found = date.fromisoformat(said)
        except ValueError:
            return None
    return found if start <= found < start + timedelta(days=7) else None


# --- the answers ------------------------------------------------------------------------


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def _sentence(line: str) -> str:
    """A refusal's one line, as a sentence to say."""
    text = _capital(line)
    return text if text.endswith((".", "?", "!")) else f"{text}."


def _spoken(names: list[str]) -> str:
    if len(names) == 1:
        return names[0]
    return f"{', '.join(names[:-1])} and {names[-1]}"


def _tonight(store: KitchenStore, household: Household, today: date) -> Response:
    week = store.read_week(current_week_start(household, today))[1]
    slot: PlanSlot | None = None
    if week is not None:
        slot = next((slot for slot in week.slots if slot.date == today), None)
    if week is None or slot is None:
        return Response(NOTHING_PLANNED)
    if slot.kind == "leftovers" and slot.recipe:
        summary = f"Leftovers of {slot.recipe} tonight."
    elif slot.kind != "cook":
        summary = KIND_TONIGHT.get(slot.kind, NOTHING_PLANNED)
    elif not slot.recipe:
        return Response(NOTHING_PLANNED)
    else:
        summary = f"{slot.recipe} tonight."
    lines = [slot.recipe or summary]
    eating = sorted(attendance(load_kitchen(store), week, today))
    if eating:
        plural = "" if slot.servings == 1 else "s"
        lines.append(f"For {_spoken(eating)}, {slot.servings} serving{plural}")
    if slot.rationale:
        lines.append(slot.rationale)
    detail = tuple(lines)
    # Tonight is shown as text (KA-16).
    return Response(summary, detail, (Content(KIND_TEXT, lines=detail),))


def _query(store: KitchenStore, ask: Ask, now: datetime) -> Response:
    kitchen = load_kitchen(store)
    item = kitchen.pantry_item(ask.text)
    status = pantry_status(kitchen, item, now) if item is not None else None
    if status is None or not status.tracked or status.at is None:
        return Response(NEVER_TRACKED)
    level = status.level
    words = LEVEL_WORDS.get(str(level), str(level))
    seen = status.at.astimezone(kitchen.zone())
    return Response(
        f"{words}, as of {seen.strftime('%B')} {seen.day}.",
        (
            f"{_capital(status.ingredient)}: {level}",
            f"{status.age_days} days ago, said by {status.person or 'nobody'}",
        ),
    )


def _low(store: KitchenStore) -> Response:
    names = [
        item.ingredient for item in load_kitchen(store).pantry if below_target(item)
    ]
    if not names:
        return Response(NOTHING_LOW)
    said = names[:LOW_NAMES]
    more = len(names) - len(said)
    listed = f"{', '.join(said)} and {more} more" if more else _spoken(said)
    return Response(f"Low on {listed}.", tuple(names))


def undone(line: JournalLine) -> str:
    """What an undo reverted, in one sentence."""
    args = line.operation.get("args", {})
    if line.name == "observe_pantry":
        return f"Undone: the level of {args.get('ingredient_text', 'that')}."
    if line.name == "set_slot":
        return f"Undone: the dinner on {args.get('date', 'that night')}."
    if line.name == "add_extra_item":
        text = args.get("item", {}).get("text", "that")
        return f"Undone: {text} is off the list."
    return f"Undone: {line.name.replace('_', ' ')}."


def answer(
    store: KitchenStore, asker: Asker, clock: Callable[[], datetime], ask: Ask
) -> Response | Question:
    """Do what `ask` asks and lay the result out in two parts (AG-4).

    A `Question` is given, and nothing is written, when the ingredient is
    uncertain (KS-20, KA-15). A refusal of the store is its own line, as one
    sentence.
    """
    household = store.read_household()[1]
    if household is None:
        return Response(NO_HOUSEHOLD)
    if not asker.person:
        # Nobody named: the household's owner asked (KS-7).
        asker = dataclasses.replace(asker, person=household.owner)
    now = clock()
    today = now.astimezone(household.zone()).date()
    start = current_week_start(household, today)
    if ask.form == FORM_TONIGHT:
        return _tonight(store, household, today)
    if ask.form == FORM_LOW:
        return _low(store)
    try:
        if ask.form in (FORM_OBSERVE, FORM_QUERY):
            found = operations.match_ingredient(store.read_ingredients()[1], ask.text)
            if found.ingredient is None and found.candidates:
                closest = found.candidates[0].ingredient.canonical_name
                return Question(closest, replace(ask, text=closest))
            if ask.form == FORM_QUERY:
                return _query(store, ask, now)
            item = operations.observe_pantry(store, asker, clock, ask.text, ask.level)
            return Response(
                f"{_capital(item.ingredient)}: {item.observations[-1].level}."
            )
        if ask.form == FORM_ADD:
            operations.get_or_create_week(store, asker, clock, start)
            operations.add_extra_item(store, asker, clock, start, ask.text)
            return Response(f"{_capital(ask.text)}, on the list.")
        if ask.form == FORM_EAT_OUT:
            on = resolve_day(ask.day, household, today)
            if on is None:
                return Response(NOT_THIS_WEEK)
            operations.get_or_create_week(store, asker, clock, start)
            operations.set_slot(store, asker, clock, start, on, "eat_out")
            return Response(f"{DAY_NAMES[on.weekday()].capitalize()}: eating out.")
        try:
            return Response(undone(operations.undo(store, asker, clock)))
        except KitchenRefused:
            return Response(NOTHING_TO_UNDO)
    except KitchenError as error:
        # A refusal is an answer: the store's line, in one sentence.
        return Response(_sentence(str(error)))


# --- the agent --------------------------------------------------------------------------


class KitchenAgent:
    """Answer one sentence about the kitchen, asking at most one question, then end."""

    def __init__(self, launch: Launch) -> None:
        self._transcript = launch.transcript
        # The kitchen's journal says who asked, and in which session (KS-4, KA-13).
        self._asker = Asker(source="voice", person=launch.person, device=launch.device)
        self._task: FunctionTask | None = None
        self._reply: Reply | None = None
        self._store: Callable[[], KitchenStore] | None = None
        # The question asked and not yet answered, and until when it waits.
        self._question: Question | None = None
        self._asked = False
        self._until: float | None = None
        self._started_at = 0.0
        self._done = False

    @property
    def reactions(self) -> ReactionSet | None:
        return None

    @property
    def done(self) -> bool:
        return self._done

    def start(self, face: FaceContext) -> None:
        self._started_at = face.clock()
        ask = parse(self._transcript)
        if ask is None:
            self._say(face, Response(FORMS))
            return
        self._store = face.seams.kitchen
        if self._store is None:
            self._trouble(face, NOT_GIVEN)
            return
        self._run(face, ask)

    def _run(self, face: FaceContext, ask: Ask) -> None:
        given, asker = self._store, self._asker
        assert given is not None
        wall = face.seams.wall_clock

        def run() -> Response | Question:
            return answer(given(), asker, lambda: wall().astimezone(), ask)

        face.react("working")
        self._task = face.spawn(run)
        self.tick(face)

    def tick(self, face: FaceContext) -> None:
        if self._done:
            return
        task = self._task
        if task is not None:
            result = task.poll()
            if result is None:
                return
            self._task = None
            value = task.value
            if result.ok and isinstance(value, Question) and not self._asked:
                # Asked once, in autobot's own voice (KA-15).
                self._question, self._asked = value, True
                self._say(face, Response(f"{_capital(value.closest)}?"))
            elif result.ok and isinstance(value, Response):
                self._say(face, value)
            elif result.ok:
                self._say(face, Response(NOT_WRITTEN))
            else:
                self._trouble(face, result.summary() or "the kitchen could not be read")
            return
        if self._reply is not None:
            self._reply.tick(face)
            if not self._reply.done:
                return
            self._reply = None
            if self._question is None:
                face.react("done")
                self._done = True
                return
            # The question is said: what was heard before it is not its answer.
            face.heard.clear()
            self._until = face.session_clock() + face.config.session.idle_seconds
            face.react("listening")
        if self._question is not None and self._until is not None:
            self._hear(face)

    def _hear(self, face: FaceContext) -> None:
        question = self._question
        assert question is not None and self._until is not None
        while face.heard:
            said = face.heard.popleft()
            if not said.strip():
                continue
            self._question = self._until = None
            self._started_at = face.clock()
            if said_alone(said, YES_WORDS) is not None:
                self._run(face, question.ask)
            else:
                # A no, or anything that is not a yes: nothing is written.
                self._say(face, Response(NOT_WRITTEN))
            return
        if face.session_clock() >= self._until:
            self._question = self._until = None
            self._started_at = face.clock()
            self._say(face, Response(NOT_WRITTEN))

    def cancel(self) -> None:
        """The owner said `cancel`: nothing more is said, and nothing is written."""
        self._question = None
        self._done = True

    def _say(self, face: FaceContext, response: Response) -> None:
        seconds = face.clock() - self._started_at
        if seconds > BUDGET_SECONDS:
            line = OVER_BUDGET.format(seconds=seconds, budget=BUDGET_SECONDS)
            response = replace(response, detail=(*response.detail, line))
        self._reply = Reply(face, response, PERSONA_REFLEX)
        self.tick(face)

    def _trouble(self, face: FaceContext, reason: str) -> None:
        face.summary.trouble(reason)
        face.react("trouble")
        self._done = True
