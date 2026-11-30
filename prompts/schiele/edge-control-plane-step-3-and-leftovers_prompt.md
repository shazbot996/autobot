# Edge control plane: step 3 and the leftovers

Written outside cr2, in Claude Code, by the model claude-fable-5-2, on 2026-11-28, in a session running on the NUC (`branch`), in a git worktree of the repository.

> I just ran a substantial build - the edge control plane plan - the final step had this at the bottom:
>
> For you to do
> Step 3 has to be applied first. Until it is, set [audio] raw_input_device in config/autobot.toml and run make down. Then make echo-check can run, but it only measures the uncancelled pipewire input.
> Regenerate the fixture when the reflexes change: .venv/bin/python tests/fixtures/audio/synthesise.py --only echo-check.
> Two notes outside this step's files:
> tests/fixtures/audio/README.md doesn't list echo-check.wav.
> synthesise.py's docstring already said "none of them the acknowledgement's voice", although near_miss_auto uses en_US-joe-medium. I left that sentence alone and added a paragraph about the echo-check fixture after it.
> The plan's "Changes needed elsewhere" are still to do: AGENTS.md (list make echo-check) and SCHEMA.md ([audio] raw_input_device).
>
> can you help me with as much of that as you can?  then give me next steps to test this part of the app while I build the plan for the inference server console
