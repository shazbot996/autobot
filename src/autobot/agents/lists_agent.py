"""The `lists` agent: the keyword door to the lists skill (TK-12). No drawing.

It understands a small fixed set of sentences and calls the one `ListsSkill`
of the face's process, the same one Mother's tools call (TK-5):

    add X to [the] Y list
    remove X from [the] Y list
    read [me] [the] Y list
    what lists / my lists
    make a list called Y / new list Y

"The list", with no name, is the shopping list (TK-7). No language model is
called. The agent never makes a list it was not asked to make: adding to a
list that does not exist says so and names the "make a list called" form. A
sentence outside the forms is answered with one line naming them, and is not
passed to Mother.

The answer is the two parts of AG-4, spoken as the `reflex` persona (MO-7):
one sentence, and the list in the detail panel. An answer slower than
`BUDGET_SECONDS` is one detail line, not an error (IS-4).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from autobot.agents.base import Launch
from autobot.agents.lists_names import SHOPPING, list_key
from autobot.agents.lists_store import ListError, NoSuchList
from autobot.agents.response import Response
from autobot.agents.speech import Reply
from autobot.config import PERSONA_REFLEX
from autobot.kitchen.models import Asker
from autobot.tui.face import FaceContext
from autobot.tui.face_reactions import ReactionSet
from autobot.tui.runner import FunctionTask

if TYPE_CHECKING:
    from autobot.agents.lists_skill import ListsSkill

# IS-4's budget for a keyword-routed local answer.
BUDGET_SECONDS = 1.0
OVER_BUDGET = "over budget: answered after {seconds:.1f} s (budget {budget:.1f} s)"

FORMS = (
    "I can do these: add something to a list, remove something from a list, "
    "read a list, what lists, or make a list called something."
)
MAKE_FORM = 'Say "make a list called {name}" to make it.'
NOT_GIVEN = "the lists skill was not given to this face"
NO_LISTS = "There are no lists."
THE_LISTS = "Your lists are {names}."
EMPTY = "The {name} list is empty."
ONE_ITEM = "The {name} list has one item: {item}."
MANY_ITEMS = "The {name} list has {count} items."

_WORDS = re.compile(r"[^\w'/&-]+")
_ADD = re.compile(r"\badd (?P<item>.+) to (?:the |my |our )?(?:(?P<list>.+) )?lists?$")
_REMOVE = re.compile(
    r"\b(?:remove|delete|take) (?P<item>.+?) (?:from|off|off of) "
    r"(?:the |my |our )?(?:(?P<list>.+) )?lists?$"
)
_READ = re.compile(r"\bread (?:me |us )?(?:the |my |our )?(?:(?P<list>.+) )?lists?$")
_WHICH = re.compile(r"\b(?:what|which) lists\b|\bmy lists\b|\blist (?:my|the) lists\b")
_MAKE = re.compile(
    r"\b(?:make|create|start) (?:a |me a )?(?:new )?list (?:called|named) (?P<list>.+)$"
    r"|\bnew list (?:called |named )?(?P<other>.+)$"
)


@dataclass(frozen=True)
class Ask:
    """What a sentence asks of the skill: one of the five operations."""

    operation: str
    name: str = ""
    item: str = ""


def parse(transcript: str) -> Ask | None:
    """The operation a sentence asks for; None when it is outside the forms."""
    text = " ".join(_WORDS.sub(" ", transcript.lower()).split())
    if match := _MAKE.search(text):
        return Ask("create_list", match["list"] or match["other"])
    if match := _ADD.search(text):
        return Ask("add_item", match["list"] or SHOPPING, match["item"])
    if match := _REMOVE.search(text):
        return Ask("remove_item", match["list"] or SHOPPING, match["item"])
    if match := _READ.search(text):
        return Ask("read_list", match["list"] or SHOPPING)
    if _WHICH.search(text):
        return Ask("list_lists")
    return None


def _spoken(names: list[str]) -> str:
    if len(names) == 1:
        return names[0]
    return f"{', '.join(names[:-1])} and {names[-1]}"


def answer(skill: ListsSkill, ask: Ask) -> Response:
    """Call the skill for `ask` and lay its result out in two parts (AG-4)."""
    if ask.operation == "list_lists":
        names = [str(name) for name in json.loads(skill.list_lists())["lists"]]
        if not names:
            return Response(NO_LISTS)
        return Response(THE_LISTS.format(names=_spoken(names)), tuple(names))
    if ask.operation == "create_list":
        return Response(skill.create_list(ask.name))
    if ask.operation == "add_item":
        try:
            return Response(skill.add_item(ask.name, ask.item))
        except NoSuchList as error:
            # Never made unasked: the owner is told how to make it.
            line = str(error)
            line = line[0].upper() + line[1:]
            return Response(f"{line}. {MAKE_FORM.format(name=list_key(ask.name))}")
    if ask.operation == "remove_item":
        return Response(skill.remove_item(ask.name, ask.item))
    read = json.loads(skill.read_list(ask.name))
    name, items = str(read["list"]), [str(item) for item in read["items"]]
    if not items:
        return Response(EMPTY.format(name=name))
    if len(items) == 1:
        return Response(ONE_ITEM.format(name=name, item=items[0]), tuple(items))
    return Response(MANY_ITEMS.format(name=name, count=len(items)), tuple(items))


class ListsAgent:
    """Answer one sentence about a list, then end."""

    def __init__(self, launch: Launch) -> None:
        self._transcript = launch.transcript
        # The kitchen's journal says who asked, and in which session (KS-4).
        self._asker = Asker(source="voice", person=launch.person, device=launch.device)
        self._task: FunctionTask | None = None
        self._reply: Reply | None = None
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
        given: Callable[[], ListsSkill] | None = face.seams.lists
        if given is None:
            self._trouble(face, NOT_GIVEN)
            return
        asker = self._asker

        def run() -> Response:
            try:
                return answer(given().as_asker(asker), ask)
            except ListError as error:
                # A refusal is an answer: it is said, in one sentence.
                return Response(_sentence(str(error)))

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
            if not result.ok or not isinstance(task.value, Response):
                self._trouble(face, result.summary() or "the list could not be reached")
            else:
                self._say(face, task.value)
            return
        if self._reply is not None:
            self._reply.tick(face)
            if self._reply.done:
                face.react("done")
                self._done = True

    def cancel(self) -> None:
        """The owner said `cancel`: nothing more is said."""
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


def _sentence(line: str) -> str:
    """A refusal's one line, as a sentence to say."""
    text = line[0].upper() + line[1:] if line else line
    return text if text.endswith((".", "?", "!")) else f"{text}."
