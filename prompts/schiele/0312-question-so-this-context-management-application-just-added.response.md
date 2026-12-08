---
run: schiele/0312
at: 2026-12-08T18:00:45.189Z
mode: direct
agent: direct:general
model: claude:claude-opus-5-5
target: null
template: direct/general
prompt-sha: 6c94f2ee19ac
template-sha: f7093a112dd1
commit: 90ff824+
attachments: []
read:
  - AGENTS.md
  - docs/design/active/the-kitchen-s-design-parchment-light-and-clear-DESIGN.md
  - docs/specs/active/the-kitchen-pages-the-planner-on-a-phone-and-the-display-on-the-pixel-tablet-SPEC.md
outcome: success
usage:
  input: 1249432
  output: 15315
  peak: 90654
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: build
  turns: 29
  sandbox: true
  changed:
    - AGENTS.md
    - DESIGN.md
    - docs/design/active/the-kitchen-s-design-parchment-light-and-clear-DESIGN.md
    - docs/specs/active/the-kitchen-pages-the-planner-on-a-phone-and-the-display-on-the-pixel-tablet-SPEC.md
    - docs/specs/active/the-kitchen-skill-mother-plans-the-week-and-keeps-the-pantry-SPEC.md
    - docs/specs/active/the-kitchen-store-household-recipes-pantry-and-the-week-on-the-nuc-SPEC.md
---

All three kitchen specs now point to the kitchen design record for how things look. I also wrote a root `DESIGN.md` that says which design applies to which interface, and `AGENTS.md` now refers to both.

**Where `DESIGN.md` goes:** in the root, which is the slot you spotted. The project's board configuration defines `DESIGN.md` as an optional root document of the design type. The Core panel has no design slot. I wrote it as the index you described: it says which design applies to each interface and how a design record is used. It doesn't hold any colours or fonts itself.

**What `DESIGN.md` says:**
- **Which design covers what.** The kitchen design covers everything under `src/autobot/deck/static/kitchen/`. The terminal interface, the deck and the inference server console have no design record yet, so their looks still live in their specs.
- **How a record is used:**
  - Each interface follows exactly one design.
  - A spec says what an interface does and the minimum sizes it must meet. The design record says how it looks.
  - A design can go above a spec's minimum size but never below it.
  - The project's constraints and the "load nothing from outside the NUC" rules always win over a design.
  - Content one interface produces and another draws takes the look of the one drawing it. Example: Mother's week table appears on the face and the deck in their own styles, not the kitchen's.
- **Rules shared by every interface:** the three tier colours always mean the same thing, nothing is loaded from outside the NUC, and a basic set of accessibility rules.
- **Two open questions:** should the deck, terminal and console each get their own design record (I recommend yes, the deck first), and should the kitchen keep sharing the deck's `fonts/` folder (I recommend yes).

**What changed in the specs:**
- **Kitchen pages spec:** this was the only one with visual design written into it.
  - KW-11 said the planner used "the deck's family (the tier colours and type…)". KW-17 said the display used "the contrast of the deck's dark theme". Both now just refer to the kitchen design.
  - KW-1 said "the fonts are the deck's own"; that now reads as the kitchen design's fonts. A new KW-1 bullet says every colour, font, size, spacing and component style comes from the design record, and that the deck's console look isn't used on kitchen pages.
  - The sizes stay as minimums: 44px controls at 360px wide on the phone; 28/48px text and 64px controls on the tablet, with nothing scrolling on the home screen.
  - I also added a matching line under "Settled without asking", and notes under "Changes needed elsewhere" for the deck spec (DK-22) and the glossary ("parchment").
- **Kitchen store spec:** it had no visual design. I only added that the pages are drawn in the kitchen design, and that the store supplies words and values but never says how they're drawn.
- **Kitchen skill spec:** KA-16 now says it defines what the week table contains, not how it looks. A new "Not in this spec" entry says the face and the deck draw the table in their own styles.

**Kitchen design record:** I removed two of its "Changes needed elsewhere" items because this change completes them (the pages spec and `AGENTS.md`). Still open there: the deck spec's DK-22, `GLOSSARY.md` and `CHANGELOG.md`. I left those alone because you didn't ask for them.

The project's document conformance check reports nothing new. Its only warnings are that the specs list code files that haven't been built yet, and those were there before. I didn't run `make test` or the other code checks because only documents changed.

Files changed:
- `DESIGN.md` (new): root design index saying which design applies to each interface and how design records are used.
- `AGENTS.md`: tells agents to read `DESIGN.md` and the kitchen design before building anything a person sees, and the kitchen design rather than `deck.css` for kitchen pages.
- `docs/specs/active/the-kitchen-pages-…-SPEC.md`: deck styling removed from KW-1, KW-11 and KW-17 and replaced with references to the kitchen design; the minimum sizes kept.
- `docs/specs/active/the-kitchen-store-…-SPEC.md`: "Not in this spec" now points to the kitchen design.
- `docs/specs/active/the-kitchen-skill-…-SPEC.md`: KA-16 and "Not in this spec" say the week table is drawn in the face's and deck's own styles.
- `docs/design/active/the-kitchen-s-design-parchment-light-and-clear-DESIGN.md`: removed the two "Changes needed elsewhere" items this change completed.
