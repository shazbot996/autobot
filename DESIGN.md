---
type: design
title: "autobot — Design"
authority: prescriptive
status: active
format: design-system/1.0
---

# autobot — Design

This document is autobot's design index: it says which design governs each surface autobot draws, how a design record under `docs/design/` is applied, and the few visual rules every surface shares. It holds no surface's palette, type or components itself. A surface's look lives in exactly one place: a design record under `docs/design/active/` where one has been written, otherwise the spec rules that still carry it. Specs say what a surface does and the measures it must meet; the design that governs it says how it looks. Today one design record exists, the kitchen's (`docs/design/active/the-kitchen-s-design-parchment-light-and-clear-DESIGN.md`), and it governs every kitchen interface; the terminal user interface, the deck and the inference server console are still governed by their specs.

## Design Philosophy & Core Invariants

**Which design governs which surface.**

| Surface | Code | Governed by |
|---|---|---|
| The kitchen pages: the planner (`/kitchen/`) and the display (`/kitchen/display`), and any later kitchen screen | `src/autobot/deck/static/kitchen/**` | `docs/design/active/the-kitchen-s-design-parchment-light-and-clear-DESIGN.md` (theme *parchment*), under the kitchen pages spec (KW-1, KW-11, KW-17). |
| The terminal user interface, the face included | `src/autobot/tui/**` | No design record yet: TS-13 (bulletin board, themes *light*, *dark*, *sun*), CM-5, FS-1, MO-18, and `CONVENTIONS.md` "Control layers". |
| The deck | `src/autobot/deck/static/` except `kitchen/` | No design record yet: DK-22 to DK-33 (the 1980s game console), MO-17, MO-18. |
| The inference server console and the publications | `server/`, `docs/publish/` | No design record yet: MO-17, MO-18 and IC-3; the publication is the reference. |

**How a design record is applied.**

- **One surface, one design.** Every surface has exactly one governing design in the table above. A design record names the files it governs in its `describes`, and no two records describe the same file.
- **Specs carry behaviour and measures; the design carries the look.** A spec for a surface with a design record names no colour, face, type step, spacing, corner, shadow, component style or motion of its own. It cites the record by its path and keeps only behaviour (what is shown, when, and what a tap does) and measures that are requirements of use (minimum target sizes, minimum type at a distance, what may not scroll). A spec rule that says *a mark*, *drawn disabled* or *beside the control* says what is shown; the record says how it is drawn.
- **Measures are floors.** Where a spec gives a measure and the record gives a size, the record may exceed the spec's measure and never go below it. If they disagree, the spec's measure wins and the record is revised.
- **Constraints and specs' rules of reach outrank a design.** `CONSTRAINTS.md`, and every spec rule that keeps a page from loading anything from outside the NUC (`default-src 'self'`, IC-3, DK-22, KW-1), hold over any design record. A design never adds a host, a font service, an image service or a dependency.
- **A design does not cross its surface.** Content that one surface produces and another draws is drawn in the look of the surface that draws it. The week's `table` of KA-16 is drawn by the face and the deck in their own looks, not the kitchen's.
- **A change of look is a revision of the record.** A new surface, or a surface moved off its spec rules, gets a new record under `docs/design/active/` and a row in the table above in the same change, and the spec that carried the look is revised to cite it. A superseded record moves to `docs/design/archive/`, as specs and plans do.

**What every surface shares.**

- **Nothing from outside the NUC.** Every face, icon, image and stylesheet is served by autobot itself, with each font's licence beside it.
- **The tier colours mean the tier.** T1 orange `#e8501c`, T2 green `#0f9d6b` and T3 blue `#1f5fd6` (MO-17) mean who is speaking and which tier decided, on every surface. A surface may use them sparingly or only as marks, as the kitchen does, but never for any other meaning.

## Color System & Theme Tokens

The only colour tokens shared across surfaces are the three tier colours of MO-17. Each surface's own palette is in its governing design:

| Surface | Palette and theme | Token form |
|---|---|---|
| Kitchen pages | *parchment*, light only; T2 green only as the mark beside a line Mother wrote | CSS custom properties prefixed `--k-`, in the kitchen's one stylesheet |
| Terminal user interface | *light*, *dark*, *sun*, switched with `T` and kept in `[tui] theme` (TS-13); tier colours mapped to the eight curses colours (MO-18) | curses colour pairs in the themes module |
| Deck | the console's colours in the tier colours (DK-22) | CSS in `deck.css` |
| Console and publications | bright surfaces, thin rules, the tier colours; the CRT panel is Mother's alone (MO-17) | CSS of the console and the publication |

A record's CSS tokens carry a prefix of their own so that two surfaces' stylesheets can share a page without collision.

## Typography Scale & Hierarchy

Each surface's faces and scale are its governing design's. The faces in use, all served from autobot itself:

| Surface | Faces |
|---|---|
| Kitchen pages | Fraunces (headings) and Inter (everything else), from `src/autobot/deck/static/fonts/` |
| Deck | Michroma, IBM Plex Mono and one segmented-display face (DK-22), from the same directory |
| Console and publications | Michroma and IBM Plex Mono (MO-17, MO-18) |
| Terminal user interface | the terminal's own font; spaced capitals stand in for Michroma (MO-18) |

## Spacing, Layout Grid & Elevation

Each surface's grid, spacing and elevation are its governing design's. The specs' layout requirements are floors every design meets: the planner's 44 CSS pixel controls at 360 pixels wide (KW-11), the display's 28/48 pixel type, 64 pixel controls and a home view that does not scroll (KW-17), the deck's responsive zones (DK-23), and the configuration board's grid (CM-3).

## Component Styling Conventions

How a design record is written and placed:

- **Where.** Under `docs/design/active/`, named `<title-slug>-DESIGN.md`, with the `design` type's frontmatter (`type`, `title`, `authority: prescriptive`, `status`, `format`, `theme`, `tokensProfile`) and a `describes` list of the code it governs.
- **What it holds.** The sections of the `design` type, in order: philosophy, colour tokens, type, spacing and elevation, components, accessibility. It holds no behaviour; a component is named with the spec rule whose behaviour it draws (the kitchen record's *Refusal line (KW-8)*).
- **How a spec cites it.** By its path, once where the surface is introduced (the kitchen pages spec's KW-1), and by that rule's number everywhere else.
- **Where agents find it.** `AGENTS.md`'s context map names this document and every active record, so an agent building a surface reads its design before any existing stylesheet.

## Accessibility & Compliance Invariants

Every web surface meets at least these; a design record may raise them:

- Text meets WCAG AA contrast (4.5:1 for body text, 3:1 for large text) against its background in every theme.
- Colour is never the only signal: every coloured state also carries a word, a mark or a shape.
- Every interactive element shows a visible focus indicator; focus is never removed by style.
- `prefers-reduced-motion` is honoured.
- The viewport never forbids zoom.

The terminal user interface meets the same intent within curses: no state is told by colour alone, and every theme keeps its text readable.

## Open Questions

- **Records for the other surfaces.** Should the terminal user interface, the deck and the console each get a design record extracted from TS-13, DK-22 and MO-17, so that their specs, like the kitchen's, carry behaviour only? Recommended: yes, the deck's first when its pages are next revised, because DK-22 to DK-33 mix look and behaviour most; the terminal's last, because curses leaves little to specify beyond the themes.
- **The deck's `fonts/` directory.** The kitchen's faces are served from the deck's `fonts/` directory. Should the kitchen pages have a `fonts/` of their own under `kitchen/`? Recommended: no, one font directory served by one daemon, because the licences are then kept in one place.
