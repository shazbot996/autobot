---
run: schiele/0338
at: 2026-12-09T17:15:02.303Z
mode: direct
agent: direct:general
model: claude:claude-fable-5-1
target: null
template: direct/general
prompt-sha: 7c520407d7da
template-sha: f7093a112dd1
commit: 6cd0532+
attachments: []
read:
  - AGENTS.md
  - DESIGN.md
  - docs/specs/active/the-kitchen-skill-mother-plans-the-week-and-keeps-the-pantry-SPEC.md
outcome: success
usage:
  input: 1491144
  output: 16025
  peak: 79246
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: build
  turns: 22
  sandbox: true
  changed:
    - docs/specs/active/the-kitchen-skill-mother-plans-the-week-and-keeps-the-pantry-SPEC.md
---

The kitchen skill spec is revised. It is ready for "make a plan to implement this spec".

## What changed in the spec

**1. Planning does not fall back to Gemini (KA-2, KA-11, KA-12).** The planner is Mother on the home model (`local`). Since TK-13 as built offers tools on the inference server's path only, a kitchen request on the Gemini path would be answered without tools, so KA-2 now says: while `GAMEON1` is away, Mother says in one line that she cannot reach the kitchen, writes nothing, and names no dish, level or slot from memory. Her prompt fragment (KA-11) gains that line. The page's `plan` turn (KW-6), which is known to be a kitchen turn before any model is asked, is failed by the daemon with the same line and spends no model call. The keyword `kitchen` agent keeps working, as a `none` agent does. Her `fallback` in `config/autobot.toml` is left as it is for conversation — no config change.

**2. The tag is the session's, named by the client that started it (KA-13).** Your principle as I read it: the client is the parent, the audio channel is a child of whichever client holds it, so one session has one `source` for its life and the channel never changes it. `voice` for a session the listener started (room or deck device), `web` for a planner turn (Make my week / Ask), `display` for the tablet. Mother's tools inherit the three fields; which model answered changes nothing. The confirmation is spoken only in a spoken session; in a page's session the receipt is the `plan`/`ask` event. KS-4's five values are not added to.

**Also:** the summary and the revision note; the "Settled without asking" entries for both points, with a default for how the one line is produced; "Changes needed elsewhere" gained the pages spec (KW-6's "still runs, on `gemini`" has to go; KW-18's toast meaning), TK-13 (the kitchen as its second no-tools case), KS-4 and SCHEMA.md; and the open questions.

## Two open questions I answered for you (check them)

- **Does `qwen3:8b` plan acceptably?** Rewritten so the alternative is no longer "prefer gemini in the chain" (which can't work without tools) but a decision: amend TK-13 to give Gemini kitchen tools, or improve the candidates/prompt. Recommended: measure with KA-18's cases first.
- **A `source` for the face (new).** You said the CLI/face client would need its own source. Today the face and the room both start sessions through the listener, so both are `voice`. I recorded your principle and recommended leaving it at `voice` until a face write needs to be told from a room write, since adding the value is a one-line change to KS-4 and `SOURCES`, and the `device` key already tells them apart. If you want it added now, that's a KS-4 revision, not this spec's.

## Verification

`node .agents/skills/cr2-conformance/scripts/check.mjs` passes apart from expected notes: the spec's `describes` paths match no file (the skill is not yet built — that's the point of the plan), and a pre-existing CHANGELOG section warning. No code changed, so `make test`/`lint`/`typecheck` are unaffected.

## Not done here

The pages spec (KW-6) and the tools spec (TK-13) still carry the old wording; I listed them under "Changes needed elsewhere" rather than editing them, since you asked for the skill spec only.

**Files changed**
- `docs/specs/active/the-kitchen-skill-mother-plans-the-week-and-keeps-the-pantry-SPEC.md` — KA-2 (no Gemini fallback for the kitchen), KA-11, KA-12, KA-13 (source = the session's, from the client that started it), summary, settled list, changes needed elsewhere, open questions, provenance.
