---
run: schiele/0276
at: 2026-11-30T01:25:43.551Z
mode: answer
agent: answer
model: claude:claude-sonnet-5-5
target: docs/specs/active/autobot-configuration-board-SPEC.md
template: answer
prompt-sha: 4a568c868751
template-sha: 90976540f104
commit: 763662c+
attachments: []
read:
  - AGENTS.md
  - docs/specs/active/autobot-configuration-board-SPEC.md
  - docs/specs/active/autobot-inference-server-console-SPEC.md
outcome: success
usage:
  input: 60027
  output: 6629
  peak: 20671
  window: 1000000
cost: 0
---

---
type: spec
title: autobot — The Configuration Board
authority: prescriptive
status: active
describes:
  - src/autobot/tui/menu.py
  - src/autobot/tui/screens/main.py
  - tests/tui/test_tui_menu.py
  - tests/tui/test_tui_main.py
---

# autobot — The Configuration Board

The main menu of the terminal user interface began as the wake-word training studio's list of five screens and has grown, one spec at a time, into a single column of fifteen entries: the studio, the sound settings, the NUC's service and name, the agents, the deck and Google Cloud. Entries after the tenth have no number, the column no longer fits beside the banner at the minimum terminal size, and nothing on the screen says which entries belong together or what order they are meant to be used in. One screen that was built, **Reflexes and timing** (EC-9, `edge-control-plane-PLAN.md`), was never added to it and cannot be reached at all. This spec replaces the column with a **configuration board**: five framed panels, each a group of related screens with a title and a line saying what the group is for, laid out in a grid of two rows and moved through with all four arrow keys. Rules CM-1 to CM-10 govern the board. It owns the main menu's layout, grouping and keys only: every screen it opens keeps the behaviour its own spec gives it. It builds on TS-1, TS-2, TS-10 and TS-13 of the studio spec, AG-8 of the agents spec and IS-23 of the inference server spec. It overrides AG-8's sentence that "the menu's numbered entries are the configuration functions", GC-1's placing of the **Google Cloud** entry "after **Agent routing**", and the main menu's **Quit** entry. Those documents are not edited here; the plan written from this spec cleans them up once it has worked.

## Numbered rules, each with its reason

1. **CM-1. The main menu is the configuration board, and the studio is one panel of it.** The screen `make launch` opens on, in configuration mode (AG-8), is the configuration board. Its frame is titled **Configuration**, and the banner's tagline reads "configuration" in place of "wake-word training studio". The wake-word training studio's five screens are one panel of the board (CM-2), not the whole of it. Reason: the application's first job was the studio (TS-1), and TS-1 already said later jobs would arrive as further screens of the same interface. They have arrived: nine of the fifteen entries are not about the wake word. Calling the screen the studio now misleads the owner about what it is for.

2. **CM-2. Five panels, numbered in the order the setup goes.** The board holds these panels, in this order, each with its title, its purpose line and its entries, which keep the hints they have today:

   | # | Panel | Purpose line | Entries, in order |
   |||||
   | 1 | **This NUC** | The machine itself | Host, Service |
   | 2 | **Sound** | Hearing and speaking | Audio, Wake phrase |
   | 3 | **Wake word** | Your voice, in order | Recording session, Train the model, Candidate, Live monitor, Dataset |
   | 4 | **Agents** | Work after the wake | Agent editor, Agent routing, Word lists, "Reflexes, timing" |
   | 5 | **Connections** | Beyond this machine | Deck, Google Cloud, Inference server |

   The panels are numbered in the order a fresh install is set up: name the NUC and run its service, pick the microphone and speaker, train the wake word, give the agents their work, then connect the deck and Google Cloud. Inside the Wake word panel the entries read top to bottom in the order of TS-2's road. The **Inference server** entry opens a screen of its own that shows what Mother is and where Mother lives; what it shows is that screen's spec's to say, not this one's. Reason: the owner asked for categories and for hints of "how it's supposed to go and what it's for". Grouping by what a screen acts on (the machine, the sound, the voice model, the agents, the world outside) answers "what it's for". Numbering the panels in setup order answers "how it's supposed to go" without a wizard that would get in the way once setup is done. A purpose line is at most 22 characters and an entry's label at most 18, so that both fit inside a panel at the minimum width (CM-3); the longer explanation of each entry is its hint (CM-5). For that the Reflexes and timing screen's entry reads "Reflexes, timing".

3. **CM-3. The panels sit in a grid of two rows of three cells.** The first row holds panels 1, 2 and 3 from left to right, and the second row holds panels 4 and 5 and, in its third cell, the **state cell**. The state cell is not selectable. It shows the listener's state badge and its sentence (TS-2), the dataset line and the training line the main menu shows today, and the inference server's line (IS-23), each folded or shortened to fit, and F1 shows in full whatever the cell had to cut. Every row of the grid is as tall as its tallest panel. At the minimum terminal size of 72 by 22, the three columns share the width, about 24 characters each, and the two rows fit the 17 rows the frame leaves the view. The block-letter banner and the config file's facts (NUC, Audio, Phrase, Theme, Config) are drawn above the grid only when the terminal has the rows to spare for them; otherwise they are left out, and F1 lists the facts. Reason: a grid uses the width of the screen, which the single column left mostly to the banner, so fifteen entries fit at the minimum size with room to group them. Two rows of three is the only grid of five panels that keeps every panel at least 24 characters wide in 72 columns. Putting the listener's state in the sixth cell keeps TS-2's rule that the main screen always shows it, without stealing a row from the panels.

4. **CM-4. All four arrow keys move, in two dimensions.** One entry of the board is selected at a time.
   - **Up and Down** move within a panel. Past the panel's last entry Down moves to the first entry of the panel below it; past its first entry Up moves to the last entry of the panel above it. Where there is no panel above or below (the state cell is not one), the selection stays.
   - **Left and Right** move to the panel beside, on the entry in the same row of that panel, or its last entry when it is shorter. At the edge of the grid, or beside the state cell, the selection stays.
   - Movement never wraps around the grid.
   - **Home** and **End** move to the first and last entry of the selected panel.
   - **Enter** opens the selected entry's screen.
   - **The digits 1 to 5** move the selection to the first entry of that panel, and do not open it.
   - `h`, `j`, `k` and `l` move as Left, Down, Up and Right do. `j` and `k` already move today.

   Tab opens the face (AG-8), `T` switches the theme (TS-13), F1 lists the board's keys, and F10, `q` or Escape quits, as they do today. The key bar shows the four arrows as "Move". Reason: the owner asked to use all of the arrow keys "in at least two dimensions". A grid that stops at its edges keeps a press of a key predictable: Right always means the panel to the right, never a jump back to the left edge. Digits that only select are safe to press while looking, and the old one-digit-opens-a-screen behaviour no longer has ten entries to number.

5. **CM-5. The board says what it holds.** Every panel is framed in the line-drawing characters of TS-13, with its number and title set into the top of the frame and its purpose line in the theme's dim colour under the title. The panel that holds the selection draws its frame and title in the theme's highlight colour. The selected entry's hint is shown in the message bar, as it is today. Reason: the purpose line says what a group is for before the owner moves into it. The highlighted frame shows where the selection is when the eye is elsewhere on a wide board. The hint line already says what each screen does and stays.

6. **CM-6. The next step is marked.** At most one entry of the board carries a **next** marker, chosen from what the board already knows, in this order of precedence:
   1. **Host**, while `host.nuc_hostname` is empty;
   2. **Service**, while the state is *listener down*;
   3. **Recording session**, while the state is *recording*, or while it is *untrained* and no session is complete;
   4. **Train the model**, while it is *untrained* and a session is complete;
   5. **Candidate**, while it is *candidate ready*;
   6. no marker, while it is *installed*.

   The board opens with the selection on the marked entry, or on Recording session when nothing is marked, and returns to the entry it left from when a screen is closed. The marker is a hint and never a lock: every entry can be opened at any time. Reason: the owner wants hints of how the board is supposed to go. The studio's road (TS-2) and the two facts a fresh NUC lacks, its name and a running listener, are the only orders the project actually has. Opening on the next step saves the owner the walk to it on every launch. Returning to the entry left from keeps the board where he was.

7. **CM-7. An entry may carry a short state word.** Beside its label, on the right of its panel, an entry may show one word of state the board already holds, in the colour of that state: **Candidate** shows *ready* in the *candidate ready* state; **Service** shows *down* in the *listener down* state. A label and its word fit in 19 characters, which is why **Recording session** shows none: its *recording* state is already on the top status line. No other entry shows a word yet, and no entry asks for anything new to show one. Reason: the old menu relabelled Candidate as "Candidate (ready)". A word on the right does the same job for any entry without changing its label, and keeps the labels short enough for CM-3. Words drawn only from state the board already polls add no new checks to a screen that ticks while it is on top.

8. **CM-8. Every screen of the configuration mode is on the board, a panel holds at most five entries, and the board never scrolls.** Each screen the configuration mode opens from the main menu is an entry of exactly one panel. A spec that adds a screen names the panel it goes in. A panel holds at most five entries, because that is what a row of the grid fits at the minimum size. A screen that would be a sixth entry, or a group that would be a sixth panel, is a revision of this spec. The board has no **Quit** entry, because F10, `q` and Escape quit and the key bar says so. The whole board always fits on one screen at the minimum terminal size: it does not scroll, and the revision that adds a sixth panel rearranges the grid, into three rows of two if that is what fits, rather than letting the board scroll. Reason: Reflexes and timing was built and tested but never reached from the menu, because no rule said where a new screen goes. Naming the panel in the spec that adds a screen keeps that from happening again. Five entries keeps the grid inside 72 by 22. A Quit entry repeated a key the key bar already shows and took a row from the panels. The owner finds scrolling bad: a board that has to be scrolled hides entries, which is the problem the board was made to solve.

9. **CM-9. The board's logic does no drawing.** The panels, their entries, the movement of CM-4, the marker of CM-6 and the state words of CM-7 live in modules that do no drawing, beside the single-column `Menu` of `src/autobot/tui/menu.py`, which other screens keep using. They are tested without a terminal, as TS-10 requires. Reason: TS-10 already asks this of the studio's logic. The two-dimensional movement is where the board can go wrong, and it is cheapest to test as a model.

10. **CM-10. Only the main menu changes.** Every screen the board opens keeps its keys, its layout and its behaviour, and Escape from it returns to the board. The other screens built on `MenuView` keep their single column. The top status line, which shows the listener's state on every screen, is unchanged. Reason: the owner's complaint is with the main menu. The screens under it are each governed by their own specs, and changing them here would mix two changes into one plan.

## Settled without asking

- **Default.** The panels' order and contents in CM-2. Host comes before Service because the Service screen refuses off the NUC (WW-9), and naming the NUC is what makes it work. Wake phrase is in Sound, not Wake word, because it sets how autobot hears and acknowledges, and the Wake word panel is full at five.
- **Default.** The Deck goes in Connections, not This NUC. Its daemon runs on the NUC, but the screen is about the household devices that connect to it.
- **Default.** The digits select a panel rather than open an entry (CM-4). With panels, a digit can no longer name an entry, and selecting without opening is the safe reading of a key pressed while looking.
- **Default.** The Quit entry goes (CM-8). F10, `q` and Escape quit today, and the key bar shows F10.
- **Default.** The board opens on the next step (CM-6). TS-2 asks only that the state be shown, and AG-8 that `make launch` opens on the main menu. Which entry is selected on opening is this spec's choice.
- **Resolved.** No decision record is needed. ADR 0006 decided that the terminal user interface is the application; how its main menu is laid out is a spec's choice within that decision.
- **Resolved.** The studio spec keeps its name and its file. It still governs the studio, which is now one panel of the board. Only its `describes` list is too wide: `src/autobot/tui/**` claims the whole interface, and that is listed below.

## Changes needed elsewhere

- **docs/specs/active/autobot-wake-word-training-studio-SPEC.md.** Narrow `describes` from `src/autobot/tui/**` and `tests/tui/**` to the studio's own modules and their tests (`screens/session.py`, `screens/wake_phrase.py`, `screens/candidate.py`, `screens/monitor.py`, `screens/dataset.py`, `screens/audio.py`, `session.py`, `state.py`, `monitor.py`, `audio.py`), keeping `src/autobot/wakeword/**` and `tests/wakeword/**`. Add a revision note: the main screen of TS-2 is the configuration board, whose state cell shows the state (CM-3).
- **docs/specs/active/autobot-agents-and-the-agent-tree-SPEC.md.** AG-8: "the menu's numbered entries are the configuration functions" becomes "the board's panels are the configuration functions" (CM-2), and the Agent editor is the first entry of the Agents panel.
- **docs/specs/active/autobot-google-cloud-configuration-screen-SPEC.md.** GC-1: the Google Cloud entry is in the Connections panel (CM-2), not "after **Agent routing**".
- **docs/specs/active/autobot-edge-control-plane-SPEC.md** and **docs/plans/active/edge-control-plane-PLAN.md.** The Reflexes and timing screen is reached from the Agents panel as "Reflexes, timing". It was never on the menu, which this spec fixes.
- **docs/specs/active/autobot-the-deck-a-browser-game-console-on-branch-local-and-the-daemon-behind-it-SPEC.md.** The Deck screen is in the Connections panel.
- **docs/specs/active/autobot-gpu-inference-server-SPEC.md.** The inference server gets a screen of its own, the **Inference server** entry of the Connections panel (CM-2), showing what Mother is and where Mother lives. The spec says what the screen shows and where its data comes from.
- **AGENTS.md.** The list of the interface's screens is grouped as the board's five panels and adds Reflexes and timing and the Inference server screen. The sentence on studio screens and settings screens becomes the five panels.
- **docs/context/ARCH.md.** The terminal user interface's part opens on the configuration board, five panels in a grid. Its open entry that AGENTS.md omits Face and Agent routing is settled by the AGENTS.md change above.
- **docs/context/GLOSSARY.md.** Add "configuration board", "panel", "state cell" and "next step marker".
- **CHANGELOG.md.** Under Unreleased, Changed: the main menu becomes the configuration board. Added: the Inference server screen. Fixed: the Reflexes and timing screen can be reached.

## Open Questions

- With a sixth panel the grid becomes three rows of two, which has no spare cell for the state cell, and three rows of panels of five entries do not fit the 17 rows the frame leaves at 72 by 22. Where does the state cell go then, and does the minimum terminal size or the panel height change so that everything still fits without scrolling?
