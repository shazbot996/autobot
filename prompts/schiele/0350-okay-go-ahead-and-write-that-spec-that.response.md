---
run: schiele/0350
at: 2026-12-10T14:01:22.978Z
mode: direct
agent: direct:general
model: claude:claude-fable-5-1
target: null
template: direct/general
prompt-sha: 488635f5fd5b
template-sha: f7093a112dd1
commit: f4eab08+
attachments: []
read:
  - AGENTS.md
  - docs/specs/active/mother-s-voice-text-to-speech-on-the-inference-server-SPEC.md
  - docs/specs/active/autobot-edge-control-plane-SPEC.md
  - docs/specs/active/mother-the-tier-2-persona-and-the-control-boundary-SPEC.md
outcome: success
usage:
  input: 651561
  output: 20229
  peak: 103971
  window: 1000000
cost: 0
harness:
  provider: claude
  kind: sdk
  workspace: self
  access: build
  turns: 16
  sandbox: true
  changed:
    - docs/specs/active/mother-s-turn-taking-and-the-session-reflexes-SPEC.md
---

The spec is written. The conformance check passes on the new file (the two warnings it reports are pre-existing, in `CHANGELOG.md` and the kitchen plan, which I did not touch). I did not run `make test`, `make lint` or `make typecheck`: the change is one markdown document and touches no code, so none of the three can be affected.

## What the spec says

`docs/specs/active/mother-s-turn-taking-and-the-session-reflexes-SPEC.md`, rules **TT-1 to TT-22**, written in the create agent's shape: summary, numbered rules each with a reason, Out of scope, Settled without asking, Changes needed elsewhere, Open Questions, with frontmatter and provenance. It follows the outline from our last exchange, grounded against the code as it stands:

- **Two modes (TT-1 to TT-7).** *Quick* is today's `_listening` loop with `turn_quiet_seconds` down to 0.9 s and an optional, off-by-default semantic endpoint check on the home model that extends the pause once. *Composing* is entered by a `[words] compose` phrase or the `long question` reflex; Mother stays silent, gathers stretches as a list, never submits on silence, and after 8 s asks "More?" (answered with the `[words]` yes/no words, bounded to three prompts). The mode is a state of her experience in the daemon; the listener is not told.
- **Session reflexes (TT-8 to TT-12).** `that's all`→`submit`, `hold on`→`hold`, `scratch that`→`drop_last`, `read it back`→`read_back`, `long question`→`compose`, dispatched to the experience by duck typing exactly as `quiet()` and `progress()` are today. A reflex carries a verb and never content. Mother's spoken instructions read the configured phrase from `[[reflexes]]` so they can't drift. Latency rows in EC-16's shape.
- **Mother's tones (TT-13 to TT-17).** Four verbs — `caught`, `taken`, `waiting`, `fallback` — on a `[tones.mother]` table of the same shape as `[tones]`, rendered by the existing `tones.render`, with a loader refusal when they'd be identical to autobot's, a second column on the Tones screen, a hold without tail (so a tick in a pause doesn't eat the next phrase), and an amendment to MO-13 since `taken` plays concurrently with the request and costs no budget.
- **Settings and screens (TT-18, TT-19)**, **privacy (TT-20)**, **tests (TT-21)**, **visibility (TT-22)**.

Two things I adjusted from the review after reading the code: reflexes **never confirm** any more (`reflex_actions.py` and the config comment say so, superseding EC-9's default), so the new ones don't either; and I dropped the periodic `thinking` tone into Out of scope, because a repeating tone would hold the ears over barge-in and over the server voice's first sentence.

Renaming the wake word or Mother is explicitly out of scope, with the reason we discussed: settle the grammar first, rename only if a name still fights it.

## Files changed

- `docs/specs/active/mother-s-turn-taking-and-the-session-reflexes-SPEC.md` — new spec, TT-1 to TT-22, for Mother's two listening modes, the five session reflexes and her tone vocabulary.
