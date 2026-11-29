---
run: schiele/0242
at: 2026-11-29T14:20:02.211Z
mode: answer
agent: answer
model: claude:claude-sonnet-5-5
target: docs/plans/active/mother-the-tier-2-persona-PLAN.md
template: answer
prompt-sha: 3d34c59d85cf
template-sha: 90976540f104
commit: 8e4d71d
attachments: []
read:
  - AGENTS.md
  - docs/plans/active/mother-the-tier-2-persona-PLAN.md
outcome: failed
usage:
  input: 31023
  output: 1677
  peak: 31023
  window: 1000000
cost: 0
error: no frontmatter title
---

Only the edited passages are shown below. Everything else in the document is unchanged.

**Step 1, a new bullet after the `DEFAULT_ROUTES` bullet, and an added clause in "Done when":**

```markdown
- Add `TimingConfig`, a `[timing]` table holding the two timing values this plan touches, so they can be tuned after the face is running without a code change:
  - `turn_quiet_seconds`, shipped as `1.2`: the silence Mother waits for before she takes a later turn. It replaces the constant `TURN_QUIET_SECONDS`.
  - `first_word_budget_seconds`, shipped as `2.0`: the budget MO-12 measures against.
  - Each is a positive number. A value that is not is refused in one line. Each carries a one-line comment in `config/autobot.toml` saying what it times.
```

Done when, appended: `load_config()` on the shipped file gives `config.timing.turn_quiet_seconds == 1.2` and `config.timing.first_word_budget_seconds == 2.0`, and a zero or negative value is refused with one line.

**Step 4, Timing bullets:**

```markdown
- Timing (MO-12):
  - She records the time from the owner's speech end (step 5) to the first sentence's `played_at`.
  - The detail panel shows `first word after X s` beside `first token after …`.
  - When the time exceeds `[timing] first_word_budget_seconds` (shipped as 2.0), she adds one line: `over budget: first word after X s (budget 2.0 s)`, with the configured value in place of `2.0`.
  - She waits `[timing] turn_quiet_seconds` before a later turn.
```

**Step 12, choice 3:**

```markdown
3. **Later turns keep the 1.2 s pause.** `[timing] turn_quiet_seconds` is part of "the end of the owner's turn" as measured. This plan ships it at 1.2 s and does not shorten it: MO-12's new measurement shows real numbers first, and over-budget is a detail line, not an error. Both timing values this plan touches are in the `[timing]` table (step 1), so tuning them later is a change to `config/autobot.toml`.
```

**Open Questions** becomes:

```markdown
## Open Questions

- **Other timing variables.** Only `turn_quiet_seconds` and `first_word_budget_seconds` are in `[timing]`. Which other timing values in the listener and the face should move there so they can be tuned once it is running?
```
