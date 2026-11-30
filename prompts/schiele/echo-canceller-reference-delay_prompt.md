# The echo canceller's reference delay

Written outside cr2, in Claude Code, by the model claude-fable-5-2, on 2026-11-28, in a session running on the NUC (`branch`), in a git worktree of the repository.

The owner pasted the output of `make echo-check`, run after `make echo-cancel-install`, with no other words. Its last lines:

> attenuation: worst 1.0 dB, mean 1.2 dB over 10 plays (needs at least 20 dB in 10): fail
> self-triggers: 10 of 10 plays (...): fail
> double-talk: not run (TALK=1 runs it): fail
> echo-check: fail
> make: *** [Makefile:108: echo-check] Error 1
