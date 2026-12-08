---
run: schiele/0310
at: 2026-12-08T17:51:38.633Z
mode: create
agent: create
model: claude:claude-fable-5-1
target: docs/design/active/the-kitchen-s-design-parchment-light-and-clear-DESIGN.md
template: create
prompt-sha: 0a6cd04cb287
template-sha: 6b9f9e7af5a9
commit: fc1f036+
attachments: []
read:
  - AGENTS.md
  - prompts/builtin/examples/design.md
  - docs/specs/active/the-kitchen-pages-the-planner-on-a-phone-and-the-display-on-the-pixel-tablet-SPEC.md
  - docs/specs/active/the-kitchen-skill-mother-plans-the-week-and-keeps-the-pantry-SPEC.md
  - src/autobot/tui/themes.py
  - src/autobot/deck/static/deck.css
  - docs/specs/active/autobot-the-deck-a-browser-game-console-on-branch-local-and-the-daemon-behind-it-SPEC.md
  - docs/context/CONVENTIONS.md
outcome: success
usage:
  input: 311849
  output: 13412
  peak: 87091
  window: 1000000
cost: 0
---

---
type: design
title: The kitchen's design — parchment, light and clear
authority: prescriptive
status: active
format: design-system/1.0
theme: parchment
tokensProfile: css-variables
describes:
  - src/autobot/deck/static/kitchen/**
provenance:
  - run: schiele/0309
    at: 2026-12-08T17:51:38.633Z
    mode: create
---

# The kitchen's design — parchment, light and clear

This is the design system for every interface of the kitchen assistant: the **planner** at `/kitchen/` on a phone and the **display** at `/kitchen/display` on the Pixel Tablet, both pages of the daemon under `src/autobot/deck/static/kitchen/` (the kitchen pages spec, `docs/specs/active/the-kitchen-pages-the-planner-on-a-phone-and-the-display-on-the-pixel-tablet-SPEC.md`, KW-1), and any kitchen screen added after them. The kitchen is not the deck's game console and not the terminal's bulletin board: it is a light page in the manner of parchment paper and an Ina Garten cookbook, biased neutral-to-feminine, and it is light, crisp, clear and simple. The kitchen specs refer to this document wherever they describe an interface; it holds the tokens, the type, the grid and the component conventions, and no behaviour. Everything named here is drawn in CSS and served by the daemon; nothing is loaded from outside the NUC (KW-1).

## Design Philosophy & Core Invariants

- **Parchment, not chrome.** The page is a warm, light sheet of cream. There are no bezels, no glow, no scanlines, no gradients that imitate plastic or glass, no texture image: the parchment is a flat colour and a set of hairline rules. The deck's console look (`src/autobot/deck/static/deck.css`) stops at the kitchen's door.
- **Light only.** One theme, light, on both surfaces. No dark mode is drawn; the tablet's own brightness is how the display suits an evening.
- **Crisp and clear.** High contrast ink on cream, generous white space, one accent colour used sparingly, type set in sentence case. No uppercase letter-spaced labels, no small caps, no decorative rules.
- **Simple.** Every screen is one column of a few large things. A control is a button or a field; nothing is dragged, nothing needs a hover (KW-11). A card is a card: a rule around it and air inside it.
- **Neutral to feminine.** Soft corners, a warm serif for headings, a humanist sans for everything else, herb-green and apricot as the only colours beside ink and cream. Nothing is pink by default and nothing is industrial.
- **The store's words, in the kitchen's type.** A refusal (KW-8), a rationale (KW-13), a pantry age (KS-15) are drawn as the store gives them, in the ink colour, never recoloured into an alert unless this document says so below.
- **The tier colours stay small.** The publication's tier colours (T1 `#e8501c`, T2 `#0f9d6b`, T3 `#1f5fd6`; DK-22 of the deck spec) are not the kitchen's palette. The one place they appear is a small mark beside a line Mother wrote (a `plan` rationale, an `ask` answer; KW-6), in T2 green, so that what the assistant said is still told apart from what a person typed, as it is everywhere else.
- **Nothing from outside.** No font, image, icon set or stylesheet from any host but the NUC; `default-src 'self'` (KW-1). Icons are inline SVG or none.

## Color System & Theme Tokens

All tokens are CSS custom properties on `:root` of the kitchen's one stylesheet, prefixed `--k-` so they never collide with the deck's.

| Role | Token | Value | Use |
|---|---|---|---|
| Paper | `--k-paper` | `#f7f1e6` | The page. Every screen's background. |
| Paper, deep | `--k-paper-deep` | `#efe6d6` | A card's or sheet's fill when it must stand off the page; the display's bottom bar. |
| Paper, white | `--k-paper-white` | `#fdfaf4` | Text fields, the inside of a pressed control, the recipe's step card. |
| Ink | `--k-ink` | `#2b2620` | Body text, headings, icons. Warm near-black, never pure black. |
| Ink, soft | `--k-ink-soft` | `#6b6157` | Secondary text: dates, pantry ages, captions, the day strip's dishes, placeholders. |
| Rule | `--k-rule` | `#d9cfbf` | 1px hairlines: card borders, dividers, table rules, field borders. |
| Herb | `--k-herb` | `#6f8f6b` | The accent: primary button fill, the selected state, the produce check mark, the active tab mark. |
| Herb, ink | `--k-herb-ink` | `#466345` | Herb used as text or as an icon on paper (passes AA where `--k-herb` would not). |
| Herb, wash | `--k-herb-wash` | `#e4ebe0` | A *yes* tile's fill (KW-13), the locked slot's band, the selected day. |
| Apricot | `--k-apricot` | `#d9955f` | The warm second accent: the thumbs prompt (KW-21), the timer strip's running timers (KW-19), a *remembered from last week* mark. |
| Apricot, wash | `--k-apricot-wash` | `#f6e6d6` | A *no* tile's fill (KW-13), a card awaiting a planning result. |
| Refusal | `--k-refusal` | `#9c3b2e` | The store's one-line refusal (KW-8), a failed turn, the disconnected mark. Text and a 2px left rule; never a filled block. |
| Honey | `--k-honey` | `#b9892f` | A warning that is not a refusal: a stale pantry observation, *reconnecting* (KW-22), a timer at zero before it is tapped. |
| Mother | `--k-mother` | `#0f9d6b` | The T2 mark beside a line Mother wrote, and nothing else. |
| Focus | `--k-focus` | `#2b2620` | The focus ring colour (the ink). |
| Shadow | `--k-shadow` | `rgba(43, 38, 32, 0.12)` | The one soft shadow, under sheets and dialogs only. |

Rules of use:

- Text is `--k-ink` or `--k-ink-soft` on `--k-paper`, `--k-paper-deep` or `--k-paper-white`. No other text colour appears but `--k-herb-ink`, `--k-refusal`, `--k-honey` and `--k-mother`, each for the role above.
- `--k-herb` and `--k-apricot` are fills and marks, never body text: on paper their contrast is below 4.5:1.
- Light text appears only on a `--k-herb` fill (the primary button), and there it is `--k-paper-white`.
- A `yes` / `no` / `neither` tile (KW-13) is `--k-herb-wash` with a `--k-herb-ink` mark, `--k-apricot-wash` with a `--k-ink-soft` strike, or plain `--k-paper-white` with a `--k-rule` border, in that order. Colour is never the only signal: each state carries a word or a mark.

## Typography Scale & Hierarchy

Two faces, both served by the daemon from `src/autobot/deck/static/fonts/` with their SIL OFL licence files beside them, as the deck's are (KW-1, DK-22):

| Token | Stack | For |
|---|---|---|
| `--k-serif` | `"Fraunces", "Iowan Old Style", Georgia, serif` | Headings, tonight's dish, a recipe's name, the week's title. Weight 500, optical size *soft*, never bold. |
| `--k-sans` | `"Inter", system-ui, -apple-system, "Segoe UI", Roboto, sans-serif` | Everything else: body, labels, buttons, fields, lists, numbers. Weights 400 and 600 only. |

Numbers that are compared or counted (servings, quantities, timers, list counts) are set in `--k-sans` with `font-variant-numeric: tabular-nums lining-nums`. `font-display: swap` on each face, so a missing file degrades the look and not the page.

**Planner (a phone, 360 px and up):**

| Step | Size / line | Face | Where |
|---|---|---|---|
| Title | 28px / 1.2 | serif 500 | One per screen: *Make my week*, *Setup*, the week's dates. |
| Heading | 22px / 1.25 | serif 500 | A day card's day and date; a Setup section. |
| Lead | 19px / 1.4 | sans 600 | A day card's dish; a person's name. |
| Body | 17px / 1.5 | sans 400 | Text, fields, buttons, list lines, the rationale. |
| Small | 14px / 1.45 | sans 400 | Dates in the week strip, pantry ages, captions, the T2 mark's word. |

**Display (the Pixel Tablet, read at two metres; KW-17):**

| Step | Size / line | Face | Where |
|---|---|---|---|
| Tonight | 64px / 1.1 | serif 500 | Tonight's dish on Home; the recipe's name in Recipe mode. |
| Heading | 48px / 1.15 | serif 500 | A view's title; a step number. |
| Body | 32px / 1.4 | sans 400 | Ingredients, steps, list lines, attendees, the rationale. |
| Small | 28px / 1.35 | sans 400 | The week strip, list counts, the timers strip, the bottom bar's labels. Nothing on the display is smaller. |
| Timer | 56px / 1 | sans 600, tabular | A running timer's remaining time. |

Headings are sentence case. Letter-spacing is the face's own (0) everywhere. No text is italic but a recipe's `source` line and an optional ingredient's *(optional)*.

## Spacing, Layout Grid & Elevation

**Grid.** A 4px base. The scale is `--k-s1` 4px, `--k-s2` 8px, `--k-s3` 12px, `--k-s4` 16px, `--k-s6` 24px, `--k-s8` 32px, `--k-s12` 48px. Nothing is placed off the scale.

**Planner.** One column, `padding: 16px` at the page's edge (24px from 600px up), content `max-width: 560px` centred so a tablet held upright or a desktop window reads as a phone that grew. Cards stack with `gap: 16px`; inside a card, `padding: 16px` and `gap: 12px`. Every control is at least 44px tall (KW-11), full-width in a card, and buttons in a row keep a 12px gap. The attendance grid of KW-13 is the one two-dimensional layout: seven columns of 44px cells at least, scrolled horizontally inside its card when 360px cannot hold them, with the person's name as a sticky first column.

**Display.** One column at `padding: 32px`, `max-width: none`. Home is a fixed grid of `grid-template-rows: auto 1fr auto auto` (tonight's card, the week strip, the list counts, the bottom bar) and nothing scrolls on it (KW-17). Every control is at least 64px tall. The bottom bar is 88px, four equal cells, `--k-paper-deep`, a 1px `--k-rule` above it; the timers strip (KW-19), when a timer runs, sits above the bottom bar at 72px.

**Corners.** `--k-radius` 10px on cards, fields and buttons; 999px on chips, tiles' marks and the thumbs buttons; 0 on the page, the bottom bar and the rules.

**Elevation.** Two levels only:

- *On the paper*: a card, a field, a tile, a button. A 1px `--k-rule` border, no shadow. A primary button has no border and a `--k-herb` fill.
- *Over the paper*: a sheet (the candidate buttons of KW-8 when they open over a field, the import confirmation of KW-12, the swap list of KW-14). `--k-paper-white`, `box-shadow: 0 8px 24px var(--k-shadow)`, `--k-radius` on the top corners when it rises from the bottom edge.

No inset shadow, no border on a border, no third level.

## Component Styling Conventions

- **Primary button** (*Make my week*, *Accept week*, *Save*): `--k-herb` fill, `--k-paper-white` text, sans 600 at body size, 48px tall on the planner and 72px on the display, full-width. One per screen at most.
- **Secondary button** (*Swap*, *Lock*, *Change kind*, *Ask*, *Pick*, *Add to list*, *Undo accept*): `--k-paper-white` fill, 1px `--k-rule` border, `--k-ink` text, sans 400. Pressed: `--k-paper-deep` fill. Disabled (a locked slot's swap, an accepted week's controls; KW-14, KW-15): `--k-ink-soft` text at 60% opacity, border kept, no strike-through; a lock mark beside the label says why.
- **Field** (text, date, select, file picker): `--k-paper-white`, 1px `--k-rule`, 48px tall, 12px horizontal padding, label above in small `--k-ink-soft`. Focus: 2px `--k-focus` ring with a 2px offset. A field in error carries the refusal line beneath it, not a red border.
- **Refusal line** (KW-8): body size, `--k-refusal` text, a 2px `--k-refusal` left rule, 8px left padding, placed directly beneath the control that asked. It is the store's words, unchanged. Candidate buttons (KS-20 through KW-8) follow it as a row of three secondary buttons.
- **Tile** (a cuisine, a chip; KW-13): 56px tall, `--k-radius`, label in body sans, state as the colour section says, with a mark at the right: a check for *yes*, a strike for *no*, nothing for *neither*.
- **Day card** (KW-13, KW-14): heading line of the weekday and date in serif, the dish in lead, attendees' first names and `servings` in small `--k-ink-soft`, the rationale in body with the T2 mark when Mother wrote it, the lock state as a lock mark on the heading line and a `--k-herb-wash` band down the card's left edge. A card awaiting its `plan` `slot` event is `--k-apricot-wash` until the event lands; a refused slot shows the refusal line in place of the dish.
- **Week strip** (KW-18): seven cells, the weekday in small and the dish in small `--k-ink-soft`, today's cell in `--k-herb-wash` with `--k-herb-ink` text.
- **Attendance cell** (KW-13): 44px, a filled `--k-herb` dot for *home*, an empty `--k-rule` ring for *away*, and an override drawn as the dot or ring with a small apricot corner mark, so an override is visible without colour alone.
- **List line** (KW-20): body size, a 1px `--k-rule` beneath, the category as a small `--k-ink-soft` heading above its group. A produce check box is 32px on the planner, 56px on the display, `--k-herb` when checked with a `--k-paper-white` check; a checked line's text goes `--k-ink-soft`, no strike.
- **Timer** (KW-19): a chip in the strip, `--k-apricot-wash` fill, `--k-apricot` 2px left rule, the step's name in small and the remaining time in Timer type. At zero: `--k-honey` fill with `--k-ink` text until tapped; then `--k-paper-deep`, marked *done*.
- **Bottom bar** (KW-17): four cells, label in small `--k-ink-soft`, the active view's label in `--k-herb-ink` with a 3px `--k-herb` bar above it.
- **Thumbs prompt** (KW-21): one line of body ("How was <recipe>?") and two 72px round buttons, `--k-paper-white` with a 1px rule, each with an inline SVG thumb in `--k-ink`; the tapped one fills `--k-apricot` briefly before the prompt leaves.
- **Mark of Mother** (KW-6): a 10px `--k-mother` dot and the word *Mother* in small, before a line she wrote. Nothing else of the kitchen is green of that kind.
- **Reconnecting mark** (KW-22): a 28px line at the top of the display, `--k-honey` text, no fill; it replaces nothing.
- **Table** (a recipe's ingredients, the week in a table where the API gives one): no vertical rules; a 1px `--k-rule` under the head and under each row; head in small `--k-ink-soft`, not uppercase.
- **Progress during a planning turn** (KW-13): no spinner, no bar. The day cards themselves fill in, and one line of small `--k-ink-soft` above them counts *3 of 7 nights planned*.
- **Motion.** Transitions are `150ms ease` on fill and border colour only; a sheet rises over `200ms ease-out`; nothing else moves. `prefers-reduced-motion: reduce` turns every transition off.

## Accessibility & Compliance Invariants

- **Contrast.** `--k-ink` on `--k-paper` is about 12.5:1 and `--k-ink-soft` on `--k-paper` about 5.4:1: body text meets WCAG AA (4.5:1) on every paper token, and headings on `--k-paper` meet AAA. `--k-herb-ink`, `--k-refusal` and `--k-honey` are chosen to meet 4.5:1 as text on `--k-paper`; `--k-herb` and `--k-apricot` are never text. `--k-paper-white` text on `--k-herb` meets AA for the primary button's size (large text, 3:1 at least, and it is set at 17px/600 or larger).
- **Colour is never the only signal.** Every coloured state (yes/no tiles, home/away cells, locked slots, Mother's lines, a running or finished timer, the active tab) also carries a word, a mark or a shape, as the component section gives it.
- **Targets.** 44px at least on the planner, 64px at least on the display (KW-11, KW-17), 12px between adjacent targets.
- **Focus.** Every interactive element shows a visible 2px `--k-focus` ring with 2px offset on `:focus-visible`; focus is never removed by style.
- **Semantics.** Buttons are `<button>`, fields have `<label for>`, the bottom bar is a `<nav>` with `aria-current="page"` on the active view, a tile's three states are a `<button aria-pressed>` with the state word in `aria-label`, the attendance grid is a `<table>` with the dates as column headers and the people as row headers, a refusal line is `role="alert"` so a screen reader hears the store's words when they appear, and a running timer announces at zero through an `aria-live="assertive"` region.
- **Reflow.** The planner works at 360px wide with no horizontal scroll but the attendance grid's own; text zoom to 200% breaks no control.
- **Motion.** `prefers-reduced-motion` is honoured; no content moves on its own but the timer digits.
- **Language and type.** `<html lang="en">`; type sizes are in CSS pixels at the sizes above, with no `maximum-scale` or `user-scalable=no` in the viewport.

## Settled without asking

- **Derived (KW-1, DK-22 in the deck spec).** Fonts are served by the daemon from `src/autobot/deck/static/fonts/` with their OFL licence beside them; nothing is loaded from outside the NUC; icons are inline SVG.
- **Derived (KW-11, KW-17).** The planner's 44px controls at 360px and the display's 28px/48px type with 64px controls and a home view that does not scroll are kept as the spec's measures; this document adds the steps around them.
- **Derived (KW-8).** A refusal is the store's line, unreworded, drawn beside the control; this document gives it one colour and one rule and forbids a filled block.
- **Derived (MO-17 as DK-22 restates it).** The tier colours carry meaning everywhere, so the kitchen keeps T2 green for the one mark beside a line Mother wrote and uses no tier colour otherwise.
- **Derived (`CONVENTIONS.md` "Documentation").** The required sections of the `design` type are kept in order; the document carries the type's frontmatter.
- **Default.** The scope is the two kitchen pages under `src/autobot/deck/static/kitchen/**` and any later kitchen screen; the week `table` Mother shows on the face and the deck's projection (KA-16) is drawn by those surfaces in their own themes and is outside this document, because it is the deck's and the terminal's content, not a kitchen interface.
- **Default.** One light theme and no dark mode, because the transcript asks for a light format and a kiosk tablet has its own brightness.
- **Default.** The parchment is a flat colour and hairline rules with no texture image, because "crisp and clear" and `default-src 'self'` both argue against a paper texture.
- **Default.** Fraunces for headings and Inter for everything else, both OFL, because a soft warm serif over a plain humanist sans is the cookbook register the transcript names, and both ship as woff2 that the daemon can serve.
- **Default.** Herb green as the accent and apricot as the second, because they are the kitchen's own colours (herbs, fruit), read neutral-to-feminine, and sit away from the deck's orange and the terminal's blue.
- **Default.** Token names are prefixed `--k-` so the kitchen's stylesheet can be loaded in a page beside the deck's without a collision.
- **Default.** No `rasterPath`: `docs/images/` holds only `.gitkeep` and no mockup exists; a raster is an open question below.
- **Default.** Two elevation levels, 10px corners, a 4px grid, 150ms colour transitions: the plainest readings of "simple".

## Changes needed elsewhere

- **docs/specs/active/the-kitchen-pages-the-planner-on-a-phone-and-the-display-on-the-pixel-tablet-SPEC.md.** KW-11 says the planner's style is "the deck's family (the tier colours and type of DK-22)" and KW-17 says the display has "the contrast of the deck's dark theme"; both now disagree with this document. Each should refer to this design (light parchment, `--k-` tokens, Fraunces and Inter) and keep only its measures (44px/360px; 28px/48px/64px, nothing scrolls on Home). KW-1's "the same style" should name this document as the style.
- **docs/specs/active/autobot-the-deck-a-browser-game-console-on-branch-local-and-the-daemon-behind-it-SPEC.md.** DK-22's fonts list gains the two kitchen faces served from the same `fonts/` directory, or notes that the kitchen pages carry their own faces under this design.
- **AGENTS.md.** The context map should name this document as the design the kitchen interfaces follow, so an agent building a kitchen page reads it before `deck.css`.
- **docs/context/GLOSSARY.md.** Add "parchment" as the kitchen's theme name, and distinguish the kitchen's design from the deck's console and the terminal's themes.
- **CHANGELOG.md.** Under Unreleased, record the kitchen design system.

## Open Questions

- **The serif.** Fraunces is the recommendation for headings; Lora or Cormorant Garamond would read closer to a classic cookbook. Recommended: Fraunces, because its soft optical size gives the "feminine-leaning" warmth without the thin strokes that fail at two metres on the display.
- **The accent hue.** Herb green is recommended; a soft navy would be the Barefoot Contessa reading. Recommended: herb green, because navy on cream is the one combination that drifts toward the deck's T3 blue and the terminal's blue bars, and the kitchen should not look like either.
- **A night mode for the display.** Should the display dim to a darker parchment after 20:00 in the household's timezone, or stay light always? Recommended: stay light, because the transcript asks for a light format and a second palette doubles every contrast check for a tablet that has a brightness setting of its own.
- **A visual reference.** Should a mockup raster be made and bound as `docs/images/ui-kitchen.png` so drift checks have a picture? Recommended: yes, once the first screen is built, exported from the running page itself rather than drawn first, because no design tool is in use and a drawn mockup would be a second source of truth.
