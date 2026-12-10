"""The kitchen's pages (KW-1, KW-7, KW-24): the routes, and the page's files read as text.

The routes are driven on a tiny static directory. The two reading tests are
the only ones that open the real stylesheet and the real script: nothing is
loaded in a browser and no port is opened (KW-25).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from daemon_fakes import STRANGER_PEER, KitchenBench

from autobot.daemon.web import STATIC_DIR

KITCHEN = STATIC_DIR / "kitchen"
DESIGN = (
    Path(__file__).resolve().parents[2]
    / "docs/design/active/the-kitchen-s-design-parchment-light-and-clear-DESIGN.md"
)
# What the page must never compute: the store's rules (KW-7, DK-29).
DOMAIN_NAMES = (
    "attendance",
    "shoppingList",
    "candidates",
    "resolve",
    "isHome",
    "belowTarget",
    "clash",
)
DEFINITION = (
    r"(?:\b(?:function\*?|const|let|var|class)\s+{name}\w*)"
    r"|(?:\b{name}\w*\s*[:=]\s*(?:async\s+)?(?:function\b|\([^)]*\)\s*=>|\w+\s*=>))"
)


@pytest.fixture
def bench(tmp_path: Path) -> KitchenBench:
    return KitchenBench(tmp_path)


# --- the routes (KW-1) ----------------------------------------------------------------


def test_both_faces_are_the_one_page_with_its_surface_stamped_in(
    bench: KitchenBench,
) -> None:
    for path, surface in (("/kitchen/", "planner"), ("/kitchen/display", "display")):
        answer = bench.request("GET", path)
        headers = dict(answer.headers)
        assert answer.status == 200, path
        assert headers["Content-Type"] == "text/html; charset=utf-8"
        assert headers["Content-Security-Policy"] == "default-src 'self'"
        assert headers["Cache-Control"] == "no-store"
        assert f'data-surface="{surface}"'.encode() in answer.body
        assert b"{{surface}}" not in answer.body
    assert bench.request("GET", "/kitchen").status == 404
    assert bench.request("GET", "/kitchen/display/").status == 404


def test_the_pages_files_are_served_and_nothing_beside_them(
    bench: KitchenBench,
) -> None:
    css = bench.request("GET", "/kitchen/static/kitchen.css")
    assert css.status == 200
    assert dict(css.headers)["Content-Type"] == "text/css; charset=utf-8"
    assert bench.request("GET", "/kitchen/static/kitchen.js").status == 200
    for path in (
        "/kitchen/static/../deck.js",
        "/kitchen/static/..%2Fdeck.js",
        "/kitchen/static/notes.txt",
        "/kitchen/static/.hidden.css",
        "/kitchen/static/nothing.css",
        "/kitchen/static/",
        "/static/kitchen/kitchen.css",
    ):
        assert bench.request("GET", path).status == 404, path
    # The faces are served; their licences stay on the NUC.
    assert bench.request("GET", "/static/fonts/inter.woff2").status == 200
    assert bench.request("GET", "/static/fonts/inter-OFL.txt").status == 404
    assert bench.request("GET", "/kitchen/", peer=STRANGER_PEER).status == 403


# --- the real shell, read as text -----------------------------------------------------


def test_the_shell_loads_its_own_two_files_and_nothing_else() -> None:
    page = (KITCHEN / "index.html").read_text(encoding="utf-8")
    assert '<html lang="en">' in page
    assert '<body data-surface="{{surface}}">' in page
    assert "maximum-scale" not in page and "user-scalable" not in page
    assert re.findall(r'(?:href|src)="([^"]+)"', page) == [
        "/kitchen/static/kitchen.css",
        "/kitchen/static/kitchen.js",
    ]
    # Nothing inline: the policy is `default-src 'self'`.
    assert "<style" not in page and "style=" not in page and "onclick" not in page
    assert re.findall(r"<script(?![^>]*\bsrc=)", page) == []


def test_the_two_faces_are_committed_with_their_licences() -> None:
    fonts = STATIC_DIR / "fonts"
    for name in ("fraunces", "inter"):
        assert (fonts / f"{name}.woff2").read_bytes()[:4] == b"wOF2", name
        licence = (fonts / f"{name}-OFL.txt").read_text(encoding="utf-8")
        assert "SIL OPEN FONT LICENSE" in licence.upper(), name


def test_the_deck_links_to_the_kitchen() -> None:
    page = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    assert 'href="/kitchen/"' in page


def design_tokens() -> dict[str, str]:
    """The colour table of the design record: each token and its value."""
    rows = re.findall(
        r"^\| [^|]+ \| `(--k-[a-z-]+)` \| `([^`]+)` \|",
        DESIGN.read_text(encoding="utf-8"),
        flags=re.MULTILINE,
    )
    return dict(rows)


def root_block(css: str) -> tuple[str, str]:
    """The stylesheet's `:root` block, and the stylesheet without it."""
    found = re.search(r":root\s*\{([^}]*)\}", css)
    assert found is not None
    return found.group(1), css[: found.start()] + css[found.end() :]


def test_the_stylesheet_declares_every_token_of_the_design_at_its_value() -> None:
    css = (KITCHEN / "kitchen.css").read_text(encoding="utf-8")
    root, rest = root_block(css)
    declared = dict(re.findall(r"(--k-[\w-]+)\s*:\s*([^;]+);", root))
    tokens = design_tokens()
    assert len(tokens) >= 16
    for name, value in tokens.items():
        assert declared.get(name, "").strip().lower() == value.lower(), name
    for name, value in (
        ("--k-s1", "4px"),
        ("--k-s2", "8px"),
        ("--k-s3", "12px"),
        ("--k-s4", "16px"),
        ("--k-s6", "24px"),
        ("--k-s8", "32px"),
        ("--k-s12", "48px"),
        ("--k-radius", "10px"),
    ):
        assert declared.get(name, "").strip() == value, name
    # No colour is written outside `:root`: every rule names a token.
    bare = re.sub(r"/\*.*?\*/", "", rest, flags=re.DOTALL)
    assert re.findall(r"#[0-9a-fA-F]{3,8}\b", bare) == []
    assert re.findall(r"\b(?:rgba?|hsla?|oklch|color-mix)\(", bare) == []
    # One light theme, both faces from the NUC, and motion that can be turned off.
    assert "prefers-color-scheme" not in css
    assert set(re.findall(r'url\("([^"]+)"\)', css)) == {
        "/static/fonts/fraunces.woff2",
        "/static/fonts/inter.woff2",
    }
    assert css.count("font-display: swap") == 2
    assert "prefers-reduced-motion: reduce" in css
    assert ":focus-visible" in css and 'body[data-surface="display"]' in css
    assert "@import" not in css


# --- the script holds only what it draws (KW-7, KW-24, KW-25) -------------------------


def script() -> str:
    return (KITCHEN / "kitchen.js").read_text(encoding="utf-8")


def defined(text: str, name: str) -> list[str]:
    """What `text` defines whose name begins `name`."""
    return re.findall(DEFINITION.format(name=name), text)


def test_the_script_defines_nothing_that_computes_the_domain() -> None:
    text = script()
    for name in DOMAIN_NAMES:
        assert defined(text, name) == [], name


def test_the_review_test_catches_a_copy_of_the_logic() -> None:
    for added in (
        "function attendance() {}",
        "const isHomeTonight = (person) => true;",
        "  shoppingListOf: function (week) {},",
        "let clashes = week => [];",
        "var resolveIngredient = function (text) {};",
    ):
        assert any(defined(script() + "\n" + added, name) for name in DOMAIN_NAMES), (
            added
        )
    assert not any(
        defined("drawAttendance(view.attendance); showCandidates(names);", name)
        for name in DOMAIN_NAMES
    )


def test_the_restrictions_and_the_tags_are_fields_and_never_compared() -> None:
    for line in script().splitlines():
        for word in ("trigger_tags", "restrictions"):
            if word not in line:
                continue
            assert not re.search(r"\b(?:if|while)\s*\(|===|!==|==|\?|&&|\|\|", line), (
                line
            )
            assert not re.search(
                rf"{word}\s*\.\s*(?:includes|some|every|filter|find|indexOf)\b", line
            ), line


def test_the_script_calls_the_kitchen_and_nothing_else() -> None:
    text = script()
    calls = re.findall(r"\bfetch\(\s*([^,)]*)", text)
    assert calls and all(call.startswith("'/kitchen/api/'") for call in calls), calls
    assert re.findall(r"new EventSource\(([^)]*)\)", text) == ["'/kitchen/events'"]
    for word in (
        "getUserMedia",
        "SpeechRecognition",
        "speechSynthesis",
        "http://",
        "https://",
        "XMLHttpRequest",
        "WebSocket",
        "sendBeacon",
        "eval(",
        "innerHTML",
        "document.cookie",
    ):
        assert word not in text, word
    # It says which face it is with the header, never who asked (KW-3, KW-4).
    assert "X-Kitchen-Surface" in text
    # (A recipe's own `source`, family or experiment, is a field of the recipe.)
    assert not re.search(r"[{,]\s*device\s*:", text)
    assert not re.search(r"\bsource\s*:\s*'(?:web|display|voice|agent|import)'", text)


def test_the_only_sound_is_the_timers_tone() -> None:
    text = script()
    assert len(re.findall(r"new \(?[\w.| ]*AudioContext", text)) == 1
    assert "createOscillator" in text
    assert "<audio" not in text and "new Audio(" not in text


def test_the_page_keeps_the_timers_and_the_produce_marks_and_nothing_else() -> None:
    text = script()
    keys = set(re.findall(r"'(kitchen\.[\w.]+)'", text))
    assert keys <= {"kitchen.timers", "kitchen.produce.", "kitchen.thumbs."}, keys
    assert {"kitchen.timers", "kitchen.produce."} <= keys
    stored = re.findall(
        r"localStorage\.(?:setItem|getItem|removeItem)\(\s*([^,)]+)", text
    )
    assert stored, "the timers and the check marks are kept"
