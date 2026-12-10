"""The Word lists screen: the action keywords, the home words and Mother's composing words.

The `[words]` table of `config/autobot.toml` (`autobot.config.WordsConfig`)
holds the lists of spoken switches: the global action keywords, which act
at every level of the tree and are tried before the rules (AG-14); the
home words, which said alone end the session and go home; the composing
phrases, which said alone to Mother make her gather a long turn until she
is told (TT-5, TT-19); and the yes and no words, which answer her "More?"
while she composes and nothing else (TT-7).
This screen shows the lists, edits one as a line of words separated by
commas, and tries a typed sentence against them, as a session would hear it
(`autobot.agents.words`). A word stands in one list only, and a composing
phrase may not be a reflex's phrase or a rule's command: the loader's
refusal, in the loader's words. Every change is written to the config file
(TS-10).

The splitting and the checking of a typed list do no drawing.
"""

from __future__ import annotations

from functools import partial

from autobot.agents.words import match_word, said_alone
from autobot.config import Config, WordsConfig, compose_clash
from autobot.tui.app import MenuView
from autobot.tui.config_edit import Change
from autobot.tui.menu import MenuItem
from autobot.tui.ui import Canvas, Rect, fit

TABLE = "words"
# Each list: its key in the `[words]` table, its menu label, and what one of
# its words is called in a sentence.
LISTS: tuple[tuple[str, str, str], ...] = (
    ("actions", "Global action keywords", "a global action keyword"),
    ("home", "Home words", "a home word"),
    ("compose", "Composing phrases", "a composing phrase"),
    ("yes", "Yes words", "a yes word"),
    ("no", "No words", "a no word"),
)
NAMES = {key: name for key, _, name in LISTS}
HINTS = {
    "actions": "The words that act at every level, as cancel; Enter changes the list",
    "home": "Said alone, they end the session and go home; Enter changes the list",
    "compose": "Said alone to Mother, she gathers a long turn; Enter changes the list",
    "yes": 'They answer Mother\'s "More?" while she composes: more is coming',
    "no": 'They answer Mother\'s "More?" while she composes: that is all',
}
EMPTY = "type at least one word, with commas between words"
NOT_TRIED = "(type a sentence to see which list it hits)"
NO_MATCH = "in no list: it leaves nothing"


def split_words(text: str) -> list[str]:
    """The words of a typed list: split on commas, trimmed, lower-cased, each once."""
    words: list[str] = []
    for part in text.split(","):
        word = " ".join(part.lower().split())
        if word and word not in words:
            words.append(word)
    return words


def complaint(
    key: str, text: str, words: WordsConfig, config: Config | None = None
) -> str | None:
    """The one line that refuses `text` as the list `key`; None when it is valid.

    A list needs a word, and a word that is in another list is refused with
    that list's name. With `config`, a composing phrase that is a reflex's
    phrase or a rule's command is refused in the loader's words (TT-19).
    """
    typed = split_words(text)
    if not typed:
        return EMPTY
    if key == "compose" and config is not None:
        for phrase in typed:
            clash = compose_clash(phrase, config.reflexes, config.routes)
            if clash is not None:
                return clash
    for other, _, name in LISTS:
        if other == key:
            continue
        taken = {word.lower() for word in getattr(words, other)}
        for word in typed:
            if word in taken:
                return f'"{word}" is already {name}'
    return None


def describe(sentence: str, words: WordsConfig) -> str:
    """Which list `sentence` hits, in one line, as a session would hear it.

    A home word said alone is tried first, as the router does; then the
    global action keywords; then a composing phrase said alone, which is
    Mother's to hear.
    """
    home = said_alone(sentence, words.home)
    if home is not None:
        return f'home word "{home}": ends the session and goes home'
    action = match_word(sentence, words.actions)
    if action is not None:
        return f'global action keyword "{action}": leaves what runs'
    compose = said_alone(sentence, words.compose)
    if compose is not None:
        return f'composing phrase "{compose}": said alone to Mother, she composes'
    return NO_MATCH


class WordListsScreen(MenuView):
    title = "Word lists"
    facts_title = "What each list is for"
    panel_rows = 3

    def enter(self) -> None:
        # The last sentence tried, and the list it hit.
        self.tried = ""
        self.result = ""

    # --- actions ------------------------------------------------------------

    def edit_list(self, key: str, label: str) -> None:
        words = self.app.config.words
        typed = self.app.prompt(
            label,
            f"{label}, separated by commas; a word is in one list only:",
            ", ".join(getattr(words, key)),
            lambda text: complaint(key, text, words, self.app.config),
        )
        if typed is not None:
            self.app.save(Change(TABLE, key, split_words(typed)))

    def try_word(self) -> None:
        typed = self.app.prompt(
            "Try a word",
            "What you would say to autobot:",
            self.tried,
        )
        if typed is None:
            return
        self.tried = " ".join(typed.split())
        self.result = describe(self.tried, self.app.config.words)
        self.app.say(
            f'"{self.tried}": {self.result}',
            "warning" if self.result == NO_MATCH else "ok",
        )

    # --- drawing ------------------------------------------------------------

    def facts(self) -> list[tuple[str, str, str]]:
        return [
            ("Action keywords", "act at every level, tried before the rules", "value"),
            ("Home words", "said alone, end the session and go home", "value"),
            (
                "Composing",
                'Mother gathers a long turn; yes and no answer "More?"',
                "value",
            ),
            ("A word", "stands in one list only", "value"),
        ]

    def items(self) -> list[MenuItem]:
        words = self.app.config.words
        # The menu's own margins, pointer and number take the rest of the row.
        width = self.app.canvas.size()[1] - 12
        items = [
            MenuItem(
                fit(f"{label}: {', '.join(getattr(words, key))}", width),
                partial(self.edit_list, key, label),
                HINTS[key],
            )
            for key, label, _ in LISTS
        ]
        items.append(
            MenuItem(
                "Try a word...",
                self.try_word,
                "Type what you would say; see which list it hits",
            )
        )
        items.append(MenuItem("Back", self.app.pop, "Return to the main menu"))
        return items

    def draw_panel(self, canvas: Canvas, rect: Rect) -> None:
        theme = canvas.theme
        width = rect.width - 2
        lines = [
            ("Home words alone first, then the action keywords.", "dim"),
        ]
        if self.tried:
            lines.append((f'Tried: "{self.tried}"', "normal"))
            lines.append((self.result, "warning" if self.result == NO_MATCH else "ok"))
        else:
            lines.append((NOT_TRIED, "dim"))
        for row, (text, role) in enumerate(lines[: rect.height]):
            canvas.put_in(rect, row, 1, fit(text, width), getattr(theme, role))
