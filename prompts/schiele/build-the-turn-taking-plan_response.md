# Response: build the turn-taking plan

Built all eleven steps of `docs/plans/active/mother-s-turn-taking-and-the-session-reflexes-PLAN.md`. Nine are stamped. Steps 2 and 5 are built and tested but not stamped: each has a "Done when" that plays a tone on the NUC (`python -m autobot.listener.ack taken`, and Play taken on the Tones screen), which is the owner's to hear. Nothing was committed.

`make lint` and `make typecheck` pass. `make test` passes except the four tests that were already failing at HEAD. Under `src/autobot/listener/` only `ack.py` changed.

Adapted from the plan:

- `sine` was not one of the sounds, so it was added as the eleventh.
- The shipped `compose` reflex and the composing list both hold "long question". The loader lets the `compose` reflex's own phrase stand in the list and refuses every other reflex phrase there.
- `[words] yes` and `no` are read again, for the answer to "More?".
- The plan's example "turn the kitchen lights" does not trip the plan's rule for an unfinished turn. The rule also takes any turn of two or more words that ends without `.`, `?` or `!`.
- In quick mode `submit`, `hold` and `drop_last` with nothing gathered say `nothing to <verb>` with the heard tone.
- The keep line is said one more prompt window after the last "More?".
- The Tones screen edits one family at a time and shows both side by side, so that it fits the smallest terminal. The Reflexes and timing screen lost its facts lines for the same reason.
- The Skills panel of the face lists a session reflex only in Mother's session.
- An answer's detail keeps the tone and check lines of its turn, so that the measured rows still show them.
- Older tests that count her speech frame by frame run with her tones at volume 0.
- The composing phrases and the yes and no words are not sent as speech-to-text hints.

Not done: the documents under "Changes needed elsewhere" other than `AGENTS.md` and `CHANGELOG.md`.
