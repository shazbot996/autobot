"""The deck's page, read as files (DK-22, DK-36). No browser is opened (DK-40).

The page is four static files and three fonts. What can be held to the spec
without running them is held here: that nothing is loaded from outside the
NUC, that no speech is recognised or made in the browser, that every font
has its licence beside it, that the page is safe under the policy
`default-src 'self'`, and that the script speaks the daemon's protocol and
draws the eyes from the face's own reaction data.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from autobot.deck.frames import FRAME_SAMPLES, SAMPLE_RATE
from autobot.tui.face_reactions import BUILTIN_REACTIONS

REPO = Path(__file__).resolve().parent.parent.parent
DECK_DIR = REPO / "src" / "autobot" / "deck"
STATIC_DIR = DECK_DIR / "static"
FONTS_DIR = STATIC_DIR / "fonts"

PAGE = "index.html"
STYLE = "deck.css"
SCRIPT = "deck.js"
WORKLET = "capture-worklet.js"
# The four files the daemon serves as text.
TEXT_FILES = (PAGE, STYLE, SCRIPT, WORKLET)
# Michroma for display type, IBM Plex Mono for readouts, DSEG7 Classic for
# the calculator's segments (DK-22).
FONTS = ("michroma", "ibm-plex-mono", "dseg7-classic")
FONT_FAMILIES = ("Michroma", "IBM Plex Mono", "DSEG7 Classic")

# What the daemon sends and the page draws (DK-15).
DOWNSTREAM = (
    "hello",
    "tree",
    "state",
    "wake",
    "transcript",
    "turn",
    "reflex",
    "reflex_status",
    "decision",
    "summary",
    "detail",
    "projection",
    "skills",
    "position",
    "tier",
    "reaction",
    "server",
    "fallback",
    "level",
    "mark",
    "measure",
    "rtt",
    "speech",
    "speech-end",
    "stop",
    "ping",
    "taken-over",
    "error",
)
# The kitchen design's faces, which the deck's page does not use.
KITCHEN_FONTS = ("fraunces", "inter")
# What the page sends.
UPSTREAM = ("mic", "tap", "say", "played", "pong")


def read(name: str) -> str:
    return (STATIC_DIR / name).read_text(encoding="utf-8")


# --- the files -----------------------------------------------------------------------


def test_the_page_is_four_files_and_three_fonts_and_nothing_else() -> None:
    # Beside the deck's own files lie the kitchen's pages, and the two faces
    # of the kitchen's design among the fonts (KW-1).
    assert sorted(path.name for path in STATIC_DIR.iterdir()) == sorted(
        [*TEXT_FILES, "fonts", "kitchen"]
    )
    assert sorted(path.name for path in FONTS_DIR.iterdir()) == sorted(
        name
        for font in (*FONTS, *KITCHEN_FONTS)
        for name in (f"{font}.woff2", f"{font}-OFL.txt")
    )
    # Each is what its name says it is.
    assert read(PAGE).lower().startswith("<!doctype html>")
    assert '"use strict";' in read(SCRIPT) and '"use strict";' in read(WORKLET)
    assert ":root {" in read(STYLE)


def test_every_font_is_a_woff2_with_its_licence_beside_it() -> None:
    css = read(STYLE)
    for font, family in zip(FONTS, FONT_FAMILIES, strict=True):
        assert (FONTS_DIR / f"{font}.woff2").read_bytes()[:4] == b"wOF2"
        licence = (FONTS_DIR / f"{font}-OFL.txt").read_text(encoding="utf-8")
        assert "SIL OPEN FONT LICENSE" in licence
        # The deck serves it itself, and the stylesheet says from where.
        assert f'src: url("/static/fonts/{font}.woff2") format("woff2");' in css
        assert f'font-family: "{family}";' in css
    # The stylesheet loads nothing but the three fonts.
    assert sorted(re.findall(r"url\(([^)]*)\)", css)) == sorted(
        f'"/static/fonts/{font}.woff2"' for font in FONTS
    )
    # A system face stands behind each, so a missing file degrades the look only.
    assert '--display: "Michroma", "Eurostile", system-ui, sans-serif;' in css
    assert '--mono: "IBM Plex Mono", ui-monospace,' in css
    assert (
        '--segment: "DSEG7 Classic", "IBM Plex Mono", ui-monospace, monospace;' in css
    )


# --- nothing from outside, and no speech in the browser (DK-22, DK-36) ----------------


@pytest.mark.parametrize("name", TEXT_FILES)
def test_no_file_names_another_host(name: str) -> None:
    text = read(name)
    lowered = text.lower()
    assert "http://" not in lowered and "https://" not in lowered
    assert "ws://" not in lowered and "wss://" not in lowered
    # No address without a scheme either, and no stylesheet pulled in.
    assert not re.search(r"""["'(=]\s*//[a-z0-9]""", lowered)
    assert "@import" not in lowered and "data:" not in lowered
    assert "blob:" not in lowered


@pytest.mark.parametrize("name", TEXT_FILES)
def test_no_file_uses_the_web_speech_api(name: str) -> None:
    text = read(name)
    assert "SpeechRecognition" not in text and "speechSynthesis" not in text
    assert "SpeechSynthesis" not in text and "SpeechGrammar" not in text


def test_the_page_is_safe_under_default_src_self() -> None:
    page = read(PAGE)
    # One script and one stylesheet, both the deck's own, and nothing inline.
    assert re.findall(r"<script[^>]*>(.*?)</script>", page, re.DOTALL) == [""]
    assert re.findall(r"<script([^>]*)>", page) == [' src="/static/deck.js"']
    assert re.findall(r"<link([^>]*)>", page) == [
        ' rel="stylesheet" href="/static/deck.css"'
    ]
    assert "<style" not in page and "style=" not in page
    assert not re.search(r"\son[a-z]+\s*=", page)
    for address in re.findall(r"""(?:src|href)="([^"]*)\"""", page):
        # Its own files, and the one link to the kitchen's page on the same daemon.
        assert address.startswith("/static/") or address == "/kitchen/", address
    # The script writes text as text, and runs nothing it was sent.
    for name in (SCRIPT, WORKLET):
        script = read(name)
        for word in (
            "innerHTML",
            "outerHTML",
            "insertAdjacentHTML",
            "document.write",
            "eval(",
            "new Function",
            "cssText",
            'setAttribute("style"',
            "localStorage",
            "sessionStorage",
            "indexedDB",
            "document.cookie",
            "fetch(",
            "XMLHttpRequest",
            "importScripts",
        ):
            assert word not in script, (name, word)


def test_node_finds_no_syntax_error_in_the_scripts() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not on the PATH: the scripts are not parsed")
    for name in (SCRIPT, WORKLET):
        done = subprocess.run(
            [node, "--check", str(STATIC_DIR / name)],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        assert done.returncode == 0, done.stderr


# --- the page: four zones, and what the daemon fills in (DK-22, DK-23) -----------------


def test_the_page_has_the_four_zones_and_a_line_for_no_script() -> None:
    page = read(PAGE)
    for zone in ("crt", "calculator", "projection"):
        assert re.search(rf'<section id="{zone}" class="zone"', page), zone
    # The skills HUD is inside the projection (DK-33).
    inside = page.split('<section id="projection"')[1].split("</section>")[0]
    assert '<aside id="hud"' in inside
    assert re.search(r"<noscript><p[^>]*>[^<]+</p></noscript>", page)
    # The indicators of the calculator (DK-26).
    for indicator in ("listener", "server", "mic", "aec", "rtt", "hold"):
        assert f'id="ind-{indicator}"' in page
    # The switch, the meter and the hold lamp of the monitor (DK-24).
    for part in ('id="mic-switch"', 'id="meter"', 'id="lamp-hold"', 'id="tube"'):
        assert part in page
    # The monitor is not Mother's until the daemon says so.
    assert "crt" not in re.findall(r'<div id="tube" class="([^"]*)"', page)[0].split()


def test_the_page_carries_the_frame_from_the_configuration() -> None:
    page = read(PAGE)
    assert (
        '<body data-sample-rate="{{sample_rate}}" data-frame-samples="{{frame_samples}}">'
        in page
    )
    script = read(SCRIPT)
    assert "Number(document.body.dataset.sampleRate)" in script
    assert "Number(document.body.dataset.frameSamples)" in script
    assert (
        "processorOptions: { sampleRate: SAMPLE_RATE, frameSamples: FRAME_SAMPLES }"
        in script
    )
    # Neither script has the numbers written into it: they come from the page.
    for name in (SCRIPT, WORKLET):
        for value in (SAMPLE_RATE, FRAME_SAMPLES):
            assert not re.search(rf"(?<![\d.]){value}(?![\d.])", read(name)), name


def test_the_stylesheet_has_the_tier_colours_and_the_two_layouts() -> None:
    css = read(STYLE)
    for colour in ("--t1: #e8501c;", "--t2: #0f9d6b;", "--t3: #1f5fd6;"):
        assert colour in css
    # Two columns above 900 px, with the projection the wider; a stack below.
    wide = css.split("@media (min-width: 900px) {")[1]
    assert "display: grid;" in wide.split("}")[0]
    assert '"crt projection"' in wide and '"calculator projection"' in wide
    assert "grid-template-columns: minmax(300px, 380px) minmax(0, 1fr);" in wide
    stack = css.split("@media (min-width: 900px) {")[0]
    assert "flex-direction: column;" in stack.split(".deck {")[1].split("}")[0]
    # On a phone the calculator folds to its indicator row, and the HUD is a drawer.
    assert "#calculator.folded .readout { display: none; }" in css
    assert "#projection.hud-open .hud { transform: translateX(0); }" in css


def test_the_phosphor_is_put_on_for_mother_and_for_nothing_else() -> None:
    css = read(STYLE)
    assert ".tube.crt {" in css and "--screen-ink: var(--crt-ink);" in css
    script = read(SCRIPT)
    # One place writes the class, and it follows the persona.
    assert script.count('"crt"') == 1
    assert 'const mother = shown.persona === "mother";' in script
    assert 'tube.classList.toggle("crt", mother);' in script
    assert (
        'const persona = message.persona === "mother" ? "mother" : "reflex";' in script
    )


def test_the_channel_change_is_well_under_a_second_and_gates_nothing() -> None:
    css = read(STYLE)
    for keyframes in ("deck-static", "deck-roll", "deck-fade"):
        assert f"@keyframes {keyframes} {{" in css
    # Each part's length and delay, in ms: the last to end is the change's length.
    rules = "".join(re.findall(r"\.tube\.changing [^{]*\{([^}]*)\}", css))
    parts = re.findall(r"deck-(?:static|roll|fade) (\d+)ms(?: (\d+)ms)?", rules)
    assert len(parts) == 3
    longest = max(int(length) + int(delay or 0) for length, delay in parts)
    script = read(SCRIPT)
    found = re.search(r"^const CHANGE_MS = (\d+);$", script, re.MULTILINE)
    assert found is not None
    assert int(found.group(1)) == longest < 700
    # It is started on a decision, a tier and a state, and nothing waits for it.
    for event in ("state", "decision", "tier"):
        handler = script.split(f"\n  {event}(message) {{")[1].split("\n  },")[0]
        assert "change();" in handler, event
    assert "animationend" not in script and "await change" not in script
    assert "prefers-reduced-motion: reduce" in css


# --- the protocol (DK-13, DK-14, DK-15) -------------------------------------------------


def test_the_socket_is_the_decks_own() -> None:
    script = read(SCRIPT)
    assert 'new WebSocket("wss:" + "//" + location.host + "/ws")' in script
    assert script.count("new WebSocket(") == 1
    assert 'opened.binaryType = "arraybuffer";' in script


def test_the_script_hears_every_event_and_ignores_the_rest() -> None:
    script = read(SCRIPT)
    table = script.split("\nconst ON = {\n")[1].split("\n};\n")[0]
    handled = set(
        re.findall(r'^  "?([a-z_-]+)"?\((?:message)?\) \{$', table, re.MULTILINE)
    )
    assert set(DOWNSTREAM) <= handled
    # The summary is the whole panel each time: what is shown is replaced.
    summary = table.split("\n  summary(message) {")[1].split("\n  },")[0]
    assert "shown.summary = spoken(message.lines);" in summary
    assert "message.text" not in summary
    assert '$("summaries").replaceChildren(...rows(shown.summary));' in script
    # The position's own tier marks the edge the cascade decided.
    position = table.split("\n  position(message) {")[1].split("\n  },")[0]
    assert "const tier = number(message.tier);" in position
    # An unknown event finds no handler, and nothing is done.
    assert "if (handler) handler(message);" in script
    for event in UPSTREAM:
        assert f'send({{ event: "{event}"' in script, event
    # Frames go up as they are: one binary message each, with nothing added.
    assert "socket.send(buffer);" in script


def test_capture_is_chromes_with_its_canceller_and_stops_when_hidden() -> None:
    script = read(SCRIPT)
    assert (
        "audio: { echoCancellation: true, noiseSuppression: true, "
        "autoGainControl: true, channelCount: 1 }"
    ) in script
    assert "track.getSettings().echoCancellation === true" in script
    assert 'audio.audioWorklet.addModule("/static/capture-worklet.js")' in script
    assert 'new AudioWorkletNode(audio, "capture", {' in script
    assert 'registerProcessor("capture", CaptureProcessor);' in read(WORKLET)
    assert "if (document.hidden) micOff();" in script
    assert 'window.addEventListener("pagehide", micOff);' in script
    # The microphone is off until the switch is tapped.
    assert 'aria-pressed="false"' in read(PAGE)
    # A tap on the monitor is a wake only while the microphone is on.
    assert 'if (capture) send({ event: "tap" });' in script


def test_speech_is_played_by_webaudio_in_this_page_and_stop_drops_it_all() -> None:
    script = read(SCRIPT)
    page = read(PAGE)
    # No other playback path: no audio element, in the page or made by the script.
    assert "<audio" not in page and "<video" not in page
    assert "new Audio(" not in script and '"audio")' not in script
    assert "context.createBuffer(1, count, current.rate)" in script
    assert "view.getInt16(index * 2, true) / 32768" in script
    # Each chunk starts where the one before it ends.
    assert "const at = Math.max(nextTime, context.currentTime + LEAD);" in script
    assert "nextTime = at + buffer.duration;" in script
    drop = script.split("function dropSound(tell) {")[1].split("\n}\n")[0]
    for step in ("source.stop();", "sources.clear();", "levels = [];", "line = null;"):
        assert step in drop, step
    assert "stop() {\n    dropSound(true);\n  }," in script


# --- one model, drawn by two screens (DK-29) ----------------------------------------------


def test_the_eyes_play_the_faces_own_reaction_data() -> None:
    script = read(SCRIPT)
    block = script.split("// reactions:begin\n")[1].split("// reactions:end")[0]
    assert block.startswith("const REACTIONS = ") and block.rstrip().endswith(";")
    drawn = json.loads(block.removeprefix("const REACTIONS = ").rstrip().rstrip(";"))
    assert drawn == BUILTIN_REACTIONS


def test_the_worklet_and_the_python_name_each_other() -> None:
    worklet = read(WORKLET)
    reference = (DECK_DIR / "frames.py").read_text(encoding="utf-8")
    assert "autobot/deck/frames.py" in worklet
    assert "static/capture-worklet.js" in reference
    # The same three steps, written the same way in both.
    assert "(this.made * this.rate) / this.to" in worklet
    assert "* rate / to" in reference
    assert "a + (b - a) * share" in worklet
    assert "source[left] + (source[right] - source[left]) * share" in reference
    assert "Math.floor(clipped * INT16_SCALE + 0.5)" in worklet
    assert "np.floor(clipped * INT16_SCALE + 0.5)" in reference
