"""Mother's two listening modes, her tones and the semantic check (TT-1 to TT-22).

Everything runs on `AgentRig`: a fixed clock, a fake model, a fake voice and
a fake output device. No terminal, speaker, microphone or network, and no
model is asked: the semantic check's answer comes from the fake model
(TT-21).
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from pathlib import Path

import pytest

from agents.agent_fakes import FRAME, AgentRig, FakeModel, fake_models
from autobot.agents.core import (
    CONTINUATION_WORDS,
    ENDPOINT_PROMPT,
    KEEP_LINE,
    LISTENING,
    MODE_COMPOSING,
    MODE_QUICK,
    MORE_LINE,
    NOTHING_YET_LINE,
    READ_BACK_NOTHING,
    Core,
    likely_unfinished,
    phrase_of,
)
from autobot.agents.gemini import ChatAnswer
from autobot.agents.speech import Speaker
from autobot.config import AGENT_MOTHER, TimingConfig
from autobot.server.watch import DOWN
from autobot.tones import (
    SAMPLE_RATE,
    VERB_CAUGHT,
    VERB_FALLBACK,
    VERB_TAKEN,
    VERB_WAITING,
    render,
)
from autobot.tui.face import Seams
from autobot.tui.runner import FunctionTask
from server.server_fakes import FakeWatch

SAID = "how are you"
QUIET = TimingConfig().turn_quiet_seconds
PROMPT_AFTER = TimingConfig().compose_prompt_seconds
OPENING = "Go ahead. Say autobot, that's all when you're done."
# As she is heard to say it: the wake phrase is scrubbed from every spoken
# line, so that she never wakes the listener herself (EC-15).
OPENING_SPOKEN = "Go ahead. Say, that's all when you're done."
CHECKED = """
[timing]
endpoint_check = true

[server]
stt_enabled = true
"""


def reply(summary: str) -> ChatAnswer:
    return ChatAnswer(json.dumps({"summary": summary, "detail": []}), model="qwen3:8b")


def rig_with(
    tmp_path: Path,
    *,
    local: FakeModel | None = None,
    gemini: FakeModel | None = None,
    watch: FakeWatch | None = None,
    extra: str = "",
) -> AgentRig:
    seams = Seams(
        models=fake_models(gemini=gemini, local=local), watch=watch or FakeWatch()
    )
    return AgentRig(tmp_path, extra=extra, seams=seams)


def until(rig: AgentRig, agent: Core, stage: str, limit: float = 30.0) -> None:
    waited = 0.0
    while agent.stage != stage:
        assert waited < limit, f"not at {stage} after {limit:g} s: {rig.summary}"
        rig.frames(FRAME)
        waited += FRAME


def listening(
    tmp_path: Path, *answers: str, extra: str = "", said: str = SAID
) -> tuple[AgentRig, Core, FakeModel]:
    """Mother after her first answer: listening, in quick mode."""
    local = FakeModel(replies=[reply(answer) for answer in (answers or ("Fine.",))])
    rig = rig_with(tmp_path, local=local, extra=extra)
    agent = rig.run(AGENT_MOTHER, said)
    assert isinstance(agent, Core)
    until(rig, agent, "listening")
    assert agent.mode == MODE_QUICK
    return rig, agent, local


def composing(
    tmp_path: Path, *answers: str, extra: str = ""
) -> tuple[AgentRig, Core, FakeModel]:
    """Mother composing: the phrase was said, and her opening line has been spoken."""
    rig, agent, local = listening(tmp_path, *answers, extra=extra)
    rig.hear("long question")
    until(rig, agent, "composing")
    rig.frames(1.0)
    return rig, agent, local


def tones(rig: AgentRig, verb: str = "") -> list[str]:
    """The detail lines of Mother's tones, in order; of one verb when named."""
    lines = [line for line in rig.detail if line.startswith("tone: ")]
    return [line for line in lines if not verb or line.startswith(f"tone: {verb}")]


def seconds_until(
    rig: AgentRig, done: Callable[[], bool], limit: float = 40.0
) -> float:
    """Run frames until `done`; how long it took."""
    waited = 0.0
    while not done():
        assert waited < limit, f"not after {limit:g} s: {rig.summary}"
        rig.frames(FRAME)
        waited += FRAME
    return waited


# --- quick mode (TT-1, TT-3) -------------------------------------------------------


def test_every_session_starts_quick_and_the_pause_is_point_nine(tmp_path: Path) -> None:
    rig, agent, local = listening(tmp_path, "Fine.", "Noon.")
    assert QUIET == 0.9
    assert rig.face.mode_header == "LISTENING"
    rig.hear("what time")
    rig.frames(FRAME)
    rig.hear("is it")
    # The pause is counted from the last stretch, and nothing is sent before it.
    rig.frames(QUIET - 2 * FRAME)
    assert len(local.chats) == 1 and agent.stage == "listening"
    assert agent.stretches == 2
    took = seconds_until(rig, lambda: len(local.chats) == 2, limit=0.5)
    assert took <= 4 * FRAME
    assert local.chats[1].messages[-1].content == "what time is it"
    assert agent.stretches == 0


# --- her tones (TT-13, TT-14, TT-15, TT-17) ----------------------------------------


def test_taken_plays_as_the_first_request_leaves(tmp_path: Path) -> None:
    local = FakeModel(replies=[reply("Fine.")])
    rig = rig_with(tmp_path, local=local)
    agent = rig.run(AGENT_MOTHER, SAID)
    assert isinstance(agent, Core)
    # Asked for with the turn, before a token has come.
    assert tones(rig) == ["tone: taken"]
    assert rig.detail.index("tone: taken") < next(
        index
        for index, line in enumerate(rig.detail)
        if line.startswith("first token after")
    )
    rig.frames(0.3)
    # The first clip on the device is her tone, from `[tones.mother]`.
    taken = render("sine", ("C4", "G4"), VERB_TAKEN, volume=0.3)
    assert rig.audio.played[0].samples.tolist() == taken.tolist()
    assert rig.audio.played[0].sample_rate == SAMPLE_RATE
    until(rig, agent, "listening")
    assert rig.voice.said == ["Fine."]


def test_a_tone_holds_the_ears_for_its_own_length_with_no_tail(tmp_path: Path) -> None:
    rig, _agent, _local = listening(tmp_path)
    rig.runner.calls.clear()
    played = len(rig.audio.played)
    rig.hear("and another thing")
    rig.frames(0.3)
    clip = rig.audio.played[played]
    caught = render("sine", ("C4", "G4"), VERB_CAUGHT, volume=0.3)
    assert clip.samples.tolist() == caught.tolist()
    # One hold, of the clip's own length: nothing is added after it.
    holds = [call for call in rig.runner.calls if "hold" in call]
    assert len(holds) == 1
    assert float(holds[0][-1]) == pytest.approx(clip.seconds, abs=0.01)
    assert clip.seconds < 0.1


def test_caught_plays_for_each_stretch_in_quick_mode_while_it_is_on(
    tmp_path: Path,
) -> None:
    rig, _agent, _local = listening(tmp_path, "Fine.", "Noon.")
    rig.face.speech_ended_at = rig.clock.now
    rig.hear("what time")
    rig.frames(0.3)
    assert tones(rig, "caught") == ["tone: caught (stretch 1)"]
    rig.hear("is it")
    rig.frames(0.3)
    assert tones(rig, "caught") == [
        "tone: caught (stretch 1)",
        "tone: caught (stretch 2)",
    ]
    # How long after the stretch each began, from the tone's own start (TT-12).
    measured = [line for line in rig.detail if line.startswith("caught tone after ")]
    assert len(measured) == 2
    assert not any("over budget: caught" in line for line in rig.detail)


def test_caught_is_silent_in_quick_mode_when_the_setting_is_off(tmp_path: Path) -> None:
    rig, _agent, local = listening(
        tmp_path, "Fine.", "Noon.", extra="[timing]\nquick_caught_tone = false\n"
    )
    played = len(rig.audio.played)
    rig.hear("what time is it")
    rig.frames(0.5)
    assert tones(rig, "caught") == []
    assert len(rig.audio.played) == played
    # Quick mode's only tone is then `taken`.
    seconds_until(rig, lambda: len(local.chats) == 2)
    assert tones(rig)[-1] == "tone: taken"


def test_a_late_caught_tone_is_one_line_over_budget(tmp_path: Path) -> None:
    rig, _agent, _local = listening(tmp_path)
    rig.face.speech_ended_at = rig.clock.now - 2.0
    rig.hear("late")
    rig.frames(0.3)
    over = [line for line in rig.detail if line.startswith("over budget: caught")]
    assert len(over) == 1 and "(budget 0.5 s)" in over[0]


def test_with_her_volume_at_zero_nothing_plays_and_nothing_is_shown(
    tmp_path: Path,
) -> None:
    rig, agent, local = listening(
        tmp_path, "Fine.", "Noon.", extra="[tones.mother]\nvolume = 0\n"
    )
    rig.runner.calls.clear()
    rig.hear("what time is it")
    seconds_until(rig, lambda: len(local.chats) == 2)
    until(rig, agent, "listening")
    assert tones(rig) == []
    # Only her two sentences were played: no tone, and no hold for one.
    assert len(rig.audio.played) == 2
    assert len([call for call in rig.runner.calls if "hold" in call]) == 1


def test_fallback_plays_once_when_her_answer_comes_from_gemini(tmp_path: Path) -> None:
    gemini = FakeModel(replies=[reply("From afar.")])
    rig = rig_with(tmp_path, local=FakeModel(), gemini=gemini, watch=FakeWatch(DOWN))
    agent = rig.run(AGENT_MOTHER, SAID)
    assert isinstance(agent, Core)
    rig.frames(0.6)
    assert tones(rig) == ["tone: taken", "tone: fallback (gemini)"]
    fallback = render("sine", ("C4", "G4"), VERB_FALLBACK, volume=0.3)
    assert rig.audio.played[1].samples.tolist() == fallback.tolist()
    until(rig, agent, "listening")
    # Before her first sentence, and once.
    assert rig.voice.said == ["From afar."]
    assert len(rig.audio.played) == 3


def test_the_home_model_plays_no_fallback(tmp_path: Path) -> None:
    rig, _agent, _local = listening(tmp_path)
    assert VERB_FALLBACK not in " ".join(
        chime.verb for chime in rig.face.chimes
    ) and not any("fallback" in line for line in rig.detail)


# --- entering composing (TT-5, TT-11) ----------------------------------------------


# --- the standing mode (TT-1) ----------------------------------------------------------

COMPOSING_STANDING = """
[timing]
listening_mode = "composing"
"""


def test_with_the_standing_mode_composing_she_gathers_after_every_answer_in_silence(
    tmp_path: Path,
) -> None:
    local = FakeModel(replies=[reply("Fine."), reply("Here you go.")])
    rig = rig_with(tmp_path, local=local, extra=COMPOSING_STANDING)
    assert rig.face.listening_mode == MODE_COMPOSING
    agent = rig.run(AGENT_MOTHER, SAID)
    assert isinstance(agent, Core)
    # The first turn came whole from the router and is sent as it is.
    until(rig, agent, "composing")
    rig.frames(1.0)
    assert len(local.chats) == 1
    assert agent.mode == MODE_COMPOSING
    assert rig.face.mode_header == "COMPOSING (0)"
    # Nothing is said of it: the header and the caught tones say so (TT-2).
    assert rig.voice.said == ["Fine."]
    assert "mode: composing (the standing mode)" in rig.detail
    assert LISTENING not in rig.summary
    rig.hear("first the flour")
    rig.frames(5.0)
    assert len(local.chats) == 1 and agent.stretches == 1
    assert agent.submit() is True
    assert local.chats[1].messages[-1].content == "first the flour"
    assert "mode: composing (1 sent as one turn)" in rig.detail
    # Her next turn starts composing again, since that is the standing mode.
    until(rig, agent, "composing")
    assert rig.voice.said == ["Fine.", "Here you go."]


def test_the_standing_mode_is_read_from_the_face_each_turn(tmp_path: Path) -> None:
    rig, agent, _local = listening(tmp_path, "Fine.", "Noon.")
    # The compose reflex has set it (reflex_actions): her next turn starts composing.
    rig.face.listening_mode = MODE_COMPOSING
    rig.hear("what time is it")
    until(rig, agent, "composing")
    rig.frames(1.0)
    assert rig.voice.said[-1] == "Noon."
    # And the quick reflex sets it back.
    rig.face.listening_mode = MODE_QUICK
    assert agent.quick(rig.face) is True
    assert agent.stage == "listening" and agent.mode == MODE_QUICK
    assert "mode: quick" in rig.detail


def test_the_quick_verb_keeps_what_she_gathered_for_the_pause_to_take(
    tmp_path: Path,
) -> None:
    rig, agent, local = composing(tmp_path, "Fine.", "Here you go.")
    rig.hear("first the flour")
    rig.frames(FRAME)
    rig.hear("then the water")
    rig.frames(2.0)
    assert agent.quick(rig.face) is True
    assert agent.mode == MODE_QUICK and agent.stretches == 2
    rig.frames(FRAME)
    assert rig.face.mode_header == "LISTENING"
    seconds_until(rig, lambda: len(local.chats) == 2, limit=QUIET + 0.5)
    assert local.chats[1].messages[-1].content == "first the flour then the water"
    # Already quick: nothing happens and nothing is said.
    until(rig, agent, "listening")
    said = len(rig.voice.said)
    assert agent.quick(rig.face) is True
    rig.frames(1.0)
    assert len(rig.voice.said) == said and agent.stage == "listening"


def test_the_quick_verb_forgets_a_compose_that_waited_for_the_answer(
    tmp_path: Path,
) -> None:
    local = FakeModel(replies=[reply("It is three. It is cold.")])
    rig = rig_with(tmp_path, local=local)
    agent = rig.run(AGENT_MOTHER, SAID)
    assert isinstance(agent, Core)
    rig.frames(0.3)
    assert agent.compose(rig.face) is True
    assert agent.quick(rig.face) is True
    until(rig, agent, "listening")
    assert agent.mode == MODE_QUICK
    assert OPENING not in rig.summary


def test_a_composing_phrase_enters_composing_and_is_sent_to_no_model(
    tmp_path: Path,
) -> None:
    rig, agent, local = listening(tmp_path)
    rig.hear("Long question.")
    until(rig, agent, "composing")
    rig.frames(1.0)
    assert agent.mode == MODE_COMPOSING
    assert rig.summary[-1] == OPENING
    assert rig.voice.said[-1] == OPENING_SPOKEN
    # Her voice says it, and no tone of waiting goes with it (TT-2).
    assert rig.voice.voices[-1][1] == rig.config.voices.mother
    assert tones(rig, "waiting") == []
    # The phrase is not a turn: no request, and no message of the owner's.
    assert len(local.chats) == 1
    assert [
        message.content for message in agent.messages if message.role == "user"
    ] == [SAID]
    assert rig.face.mode_header == "COMPOSING (0)"
    assert agent.waiting_on == "you"
    assert "mode: composing" in rig.detail


def test_the_phrase_on_the_first_fall_through_turn_enters_composing(
    tmp_path: Path,
) -> None:
    local = FakeModel(replies=[reply("Fine.")])
    rig = rig_with(tmp_path, local=local)
    agent = rig.run(AGENT_MOTHER, "I have a longer question")
    assert isinstance(agent, Core)
    assert agent.stage == "composing" and local.chats == []
    assert agent.messages == []
    rig.frames(1.0)
    assert rig.summary[-1] == OPENING


def test_a_sentence_that_holds_the_phrase_is_an_ordinary_turn(tmp_path: Path) -> None:
    rig, agent, local = listening(tmp_path, "Fine.", "Go on.")
    rig.hear("I have a longer question about bread")
    seconds_until(rig, lambda: len(local.chats) == 2)
    assert agent.mode == MODE_QUICK


def test_the_opening_line_names_the_configured_submit_phrase(tmp_path: Path) -> None:
    renamed = """
[[reflexes]]
phrase = "cancel"
action = "cancel"

[[reflexes]]
phrase = "send it"
action = "submit"
"""
    rig, agent, _local = composing(tmp_path, extra=renamed)
    assert phrase_of(rig.config, "submit") == "send it"
    assert "Go ahead. Say autobot, send it when you're done." in rig.summary
    assert agent.stage == "composing"


def test_without_a_submit_reflex_she_says_go_ahead_and_the_face_says_why(
    tmp_path: Path,
) -> None:
    only_cancel = """
[[reflexes]]
phrase = "never mind"
action = "cancel"
"""
    extra = only_cancel + "[timing]\ncompose_prompts = 1\n"
    rig, agent, _local = composing(tmp_path, extra=extra)
    assert rig.summary[-1] == "Go ahead."
    assert "reflex action submit is not configured" in rig.detail
    # The exit line names the cancel phrase alone (TT-11).
    seconds_until(rig, lambda: MORE_LINE in rig.summary)
    seconds_until(
        rig,
        lambda: (
            rig.summary[-1]
            == "I'll keep what you said. Say autobot, never mind to leave."
        ),
    )
    assert agent.stage == "composing"


def test_the_compose_reflex_enters_at_once_when_she_listens(tmp_path: Path) -> None:
    rig, agent, _local = listening(tmp_path)
    assert agent.compose(rig.face) is True
    assert agent.stage == "composing"
    rig.frames(1.0)
    said = len(rig.voice.said)
    # Already composing: nothing happens, and nothing is said (TT-5).
    assert agent.compose(rig.face) is True
    rig.frames(1.0)
    assert len(rig.voice.said) == said and agent.stage == "composing"


def test_the_compose_reflex_during_an_answer_waits_for_its_end(tmp_path: Path) -> None:
    local = FakeModel(replies=[reply("It is three. It is cold.")])
    rig = rig_with(tmp_path, local=local)
    agent = rig.run(AGENT_MOTHER, SAID)
    assert isinstance(agent, Core)
    rig.frames(0.3)
    assert agent.stage == "thinking"
    assert agent.compose(rig.face) is True
    assert agent.stage == "thinking"
    until(rig, agent, "composing")
    rig.frames(1.0)
    # She finished her answer, dropped nothing, and then said her line (TT-9).
    assert rig.voice.said == ["It is three.", "It is cold.", OPENING_SPOKEN]
    assert rig.summary[-1] == OPENING
    assert LISTENING not in rig.summary
    assert [message.role for message in agent.messages] == ["user", "assistant"]


# --- gathering, and the session verbs (TT-6, TT-8) ---------------------------------


def test_three_stretches_are_gathered_and_never_taken_on_silence(
    tmp_path: Path,
) -> None:
    rig, agent, local = composing(tmp_path, "Fine.", "Here you go.")
    for stretch in ("first the flour", "then the water", "how long to rest"):
        rig.hear(stretch)
        rig.frames(0.5)
    assert agent.stretches == 3
    assert rig.face.mode_header == "COMPOSING (3)"
    assert tones(rig, "caught")[-3:] == [
        "tone: caught (stretch 1)",
        "tone: caught (stretch 2)",
        "tone: caught (stretch 3)",
    ]
    # Well past the quick pause: nothing is sent, and no model is asked.
    rig.frames(5.0)
    assert len(local.chats) == 1 and agent.stage == "composing"
    # Submit joins them with spaces, as one turn of the owner's.
    assert agent.submit() is True
    assert local.chats[1].messages[-1].content == (
        "first the flour then the water how long to rest"
    )
    assert agent.mode == MODE_QUICK
    assert tones(rig)[-1] == "tone: taken"
    assert "mode: quick (3 sent as one turn)" in rig.detail
    until(rig, agent, "listening")
    assert rig.face.mode_header == "LISTENING"
    assert rig.voice.said[-1] == "Here you go."


def test_a_composed_turn_that_is_a_composing_phrase_is_still_sent(
    tmp_path: Path,
) -> None:
    rig, agent, local = composing(tmp_path, "Fine.", "Yes?")
    rig.hear("long question")
    rig.frames(0.3)
    assert agent.submit() is True
    assert local.chats[1].messages[-1].content == "long question"


def test_submit_with_nothing_gathered_says_so_and_goes_on(tmp_path: Path) -> None:
    rig, agent, local = composing(tmp_path)
    assert agent.submit() is True
    rig.frames(1.0)
    assert rig.summary[-1] == NOTHING_YET_LINE == "I have nothing yet."
    assert agent.stage == "composing" and len(local.chats) == 1


def test_scratch_that_drops_the_last_stretch_and_plays_caught_backwards(
    tmp_path: Path,
) -> None:
    rig, agent, local = composing(tmp_path, "Fine.", "Done.")
    for stretch in ("buy milk", "and eggs", "and a pony"):
        rig.hear(stretch)
        rig.frames(0.5)
    played = len(rig.audio.played)
    assert agent.drop_last() is True
    rig.frames(0.3)
    assert agent.stretches == 2 and rig.face.mode_header == "COMPOSING (2)"
    assert tones(rig)[-1] == "tone: caught (dropped)"
    backwards = render("sine", ("C4", "G4"), VERB_CAUGHT, volume=0.3, reverse=True)
    assert rig.audio.played[played].samples.tolist() == backwards.tolist()
    # She said nothing.
    assert rig.voice.said[-1] == OPENING_SPOKEN
    assert agent.submit() is True
    assert local.chats[1].messages[-1].content == "buy milk and eggs"
    # With nothing gathered there is nothing to drop.
    until(rig, agent, "listening")
    assert agent.drop_last() is False


def test_read_it_back_says_the_turn_in_her_voice_and_goes_on(tmp_path: Path) -> None:
    rig, agent, local = composing(tmp_path)
    nothing = agent.read_back(rig.face)
    assert isinstance(nothing, Speaker) and nothing.text == READ_BACK_NOTHING
    rig.frames(1.0)
    rig.hear("buy milk")
    rig.hear("and eggs")
    rig.frames(0.5)
    spoken = agent.read_back(rig.face)
    assert isinstance(spoken, Speaker) and spoken.aside
    rig.frames(1.0)
    assert rig.voice.voices[-1] == ("buy milk and eggs", rig.config.voices.mother)
    # A side task: it changes nothing, and nothing is sent.
    assert agent.stretches == 2 and agent.stage == "composing"
    assert len(local.chats) == 1


def test_stop_talking_keeps_the_turn_she_is_gathering(tmp_path: Path) -> None:
    rig, agent, _local = composing(tmp_path)
    rig.hear("buy milk")
    rig.frames(0.5)
    agent.read_back(rig.face)
    rig.face.hush()
    agent.quiet()
    rig.frames(0.5)
    assert agent.stage == "composing" and agent.stretches == 1


def test_cancel_drops_the_gathered_turn(tmp_path: Path) -> None:
    rig, agent, local = composing(tmp_path)
    rig.hear("something private")
    rig.frames(0.5)
    agent.cancel()
    rig.frames(0.5)
    assert agent.done and agent.stretches == 0
    assert len(local.chats) == 1
    assert "something private" not in json.dumps(
        [message.content for message in agent.messages]
    )
    assert rig.face.mode_header == ""


def test_the_quick_verbs_take_the_turn_now_or_hold_it_once(tmp_path: Path) -> None:
    rig, agent, local = listening(tmp_path, "Fine.", "Noon.", "Later.")
    # Nothing gathered: there is nothing to submit, hold or scratch.
    assert (agent.submit(), agent.hold(), agent.drop_last()) == (False, False, False)
    rig.hear("what time is it")
    rig.frames(0.2)
    assert agent.submit() is True
    assert len(local.chats) == 2
    assert local.chats[1].messages[-1].content == "what time is it"
    until(rig, agent, "listening")
    # Hold gives the turn one more pause, once.
    rig.hear("and tomorrow")
    rig.frames(QUIET - 2 * FRAME)
    assert agent.hold() is True
    assert agent.hold() is False
    rig.frames(QUIET - 2 * FRAME)
    assert len(local.chats) == 2
    seconds_until(rig, lambda: len(local.chats) == 3, limit=0.5)
    # While she answers there is nothing of the owner's to act on.
    assert (agent.submit(), agent.hold(), agent.drop_last()) == (False, False, False)


# --- the waiting prompt (TT-7) -------------------------------------------------------


def test_a_long_silence_is_a_prompt_and_never_a_submission(tmp_path: Path) -> None:
    rig, agent, local = composing(tmp_path)
    rig.hear("first the flour")
    rig.frames(0.5)
    waited = seconds_until(rig, lambda: MORE_LINE in rig.summary)
    assert PROMPT_AFTER - 0.6 <= waited <= PROMPT_AFTER + 0.3
    rig.frames(0.5)
    assert tones(rig)[-1] == "tone: waiting (prompt 1)"
    assert rig.voice.voices[-1] == ("More?", rig.config.voices.mother)
    waiting = render("sine", ("C4", "G4"), VERB_WAITING, volume=0.3)
    assert rig.audio.played[-2].samples.tolist() == waiting.tolist()
    assert agent.stage == "composing" and len(local.chats) == 1


def test_a_yes_keeps_composing_and_is_not_gathered(tmp_path: Path) -> None:
    rig, agent, local = composing(tmp_path)
    rig.hear("first the flour")
    seconds_until(rig, lambda: MORE_LINE in rig.summary)
    rig.frames(0.5)
    rig.hear("Yeah.")
    rig.frames(0.5)
    assert agent.stretches == 1 and agent.stage == "composing"
    assert 'heard "Yeah.": more to come' in rig.detail
    # With no prompt waiting, the same word is part of the turn.
    rig.hear("yes")
    rig.frames(0.5)
    assert agent.stretches == 2 and len(local.chats) == 1


def test_a_no_takes_the_turn_as_submit_does(tmp_path: Path) -> None:
    rig, agent, local = composing(tmp_path, "Fine.", "Rest it an hour.")
    rig.hear("how long do I rest the dough")
    seconds_until(rig, lambda: MORE_LINE in rig.summary)
    rig.frames(0.5)
    rig.hear("That's it.")
    rig.frames(0.2)
    assert local.chats[1].messages[-1].content == "how long do I rest the dough"
    assert agent.mode == MODE_QUICK


def test_any_other_speech_after_the_prompt_is_gathered(tmp_path: Path) -> None:
    rig, agent, _local = composing(tmp_path)
    rig.hear("first the flour")
    seconds_until(rig, lambda: MORE_LINE in rig.summary)
    rig.frames(0.5)
    rig.hear("then the water")
    rig.frames(0.5)
    assert agent.stretches == 2
    # The owner spoke, so "no" is now a word of his turn and not an answer.
    rig.hear("no")
    rig.frames(0.5)
    assert agent.stretches == 3 and agent.stage == "composing"


def test_she_prompts_three_times_then_says_how_to_leave_and_waits(
    tmp_path: Path,
) -> None:
    rig, agent, local = composing(tmp_path)
    rig.hear("first the flour")
    keep = KEEP_LINE.format(wake="autobot", submit="that's all", cancel="cancel")
    assert keep == (
        "I'll keep what you said. Say autobot, that's all to send it, "
        "or autobot, cancel."
    )
    seconds_until(rig, lambda: keep in rig.summary, limit=60.0)
    assert rig.summary.count(MORE_LINE) == 3
    assert tones(rig, "waiting") == [
        "tone: waiting (prompt 1)",
        "tone: waiting (prompt 2)",
        "tone: waiting (prompt 3)",
    ]
    # No silence ends composing, and she does not ask again.
    said = len(rig.voice.said)
    rig.frames(3 * PROMPT_AFTER)
    assert len(rig.voice.said) == said and rig.summary.count(keep) == 1
    assert agent.stage == "composing" and not agent.done
    assert agent.stretches == 1 and len(local.chats) == 1
    # Until the owner speaks: then the prompts start over.
    rig.hear("then the water")
    seconds_until(rig, lambda: rig.summary.count(MORE_LINE) == 4)


def test_hold_on_restarts_the_prompts_timer(tmp_path: Path) -> None:
    rig, agent, _local = composing(tmp_path)
    rig.hear("first the flour")
    rig.frames(PROMPT_AFTER - 1.0)
    assert agent.hold() is True
    rig.frames(PROMPT_AFTER - 1.0)
    assert MORE_LINE not in rig.summary
    seconds_until(rig, lambda: MORE_LINE in rig.summary, limit=2.0)
    # A hold answers a prompt that waits: a "no" is then part of the turn.
    rig.frames(0.5)
    assert agent.hold() is True
    rig.hear("no")
    rig.frames(0.5)
    assert agent.stretches == 2 and agent.stage == "composing"


# --- the semantic check (TT-4) ---------------------------------------------------------


def test_the_heuristic_says_which_turns_may_be_unfinished() -> None:
    assert likely_unfinished("turn the kitchen lights")
    assert likely_unfinished("Turn the kitchen lights and.")
    assert likely_unfinished("If it rains tomorrow,")
    assert not likely_unfinished("Turn the kitchen lights off.")
    assert not likely_unfinished("What time is it?")
    # One word is never checked: a yes or a no is its likely meaning.
    assert not likely_unfinished("and")
    assert not likely_unfinished("")
    assert "because" in CONTINUATION_WORDS


def checked(
    tmp_path: Path, *replies: ChatAnswer, extra: str = CHECKED
) -> tuple[AgentRig, Core, FakeModel]:
    local = FakeModel(replies=[reply("Fine."), *replies])
    rig = rig_with(tmp_path, local=local, extra=extra)
    agent = rig.run(AGENT_MOTHER, SAID)
    assert isinstance(agent, Core)
    until(rig, agent, "listening")
    return rig, agent, local


def turns(local: FakeModel) -> list[str]:
    """The owner's turns the model was sent as chats, the check's left out."""
    return [
        chat.messages[-1].content
        for chat in local.chats
        if chat.system != ENDPOINT_PROMPT
    ]


def test_a_no_extends_the_pause_once_and_then_the_turn_is_taken(tmp_path: Path) -> None:
    rig, _agent, local = checked(tmp_path, ChatAnswer("No."), reply("Which ones?"))
    rig.hear("turn the kitchen lights")
    took = seconds_until(rig, lambda: len(turns(local)) == 2)
    # One pause, and one more: 1.8 s after its last stretch.
    assert 2 * QUIET - FRAME <= took <= 2 * QUIET + 3 * FRAME
    assert "endpoint check: not complete: pause extended" in rig.detail
    # One request, with the transcript and the question and nothing else.
    (check,) = [chat for chat in local.chats if chat.system == ENDPOINT_PROMPT]
    assert [(m.role, m.content) for m in check.messages] == [
        ("user", "turn the kitchen lights")
    ]
    assert check.stream is False and not check.tools and check.response_schema is None
    assert turns(local)[-1] == "turn the kitchen lights"


def test_more_said_in_the_extension_joins_the_turn(tmp_path: Path) -> None:
    rig, _agent, local = checked(tmp_path, ChatAnswer("no"), reply("Done."))
    rig.hear("turn the kitchen lights")
    rig.frames(QUIET + 0.3)
    assert len(turns(local)) == 1
    rig.hear("off.")
    seconds_until(rig, lambda: len(turns(local)) == 2)
    assert turns(local)[-1] == "turn the kitchen lights off."
    # It is one extension, not a loop: the home model was asked once.
    assert len([chat for chat in local.chats if chat.system == ENDPOINT_PROMPT]) == 1


def test_a_yes_takes_the_turn_at_once(tmp_path: Path) -> None:
    rig, _agent, local = checked(tmp_path, ChatAnswer("Yes."), reply("Which ones?"))
    rig.hear("turn the kitchen lights")
    took = seconds_until(rig, lambda: len(turns(local)) == 2)
    assert took <= QUIET + 2 * FRAME
    assert "endpoint check: complete" in rig.detail


def test_no_answer_in_the_budget_takes_the_turn(tmp_path: Path) -> None:
    rig, _agent, local = checked(tmp_path, reply("Which ones?"))
    release = threading.Event()
    inline = rig.face.spawn
    stuck: list[FunctionTask] = []

    def spawn(function: Callable[[], object]) -> FunctionTask:
        if stuck:
            return inline(function)
        # The first, the check, never answers while the test looks.
        stuck.append(FunctionTask(lambda: release.wait(5.0) and ""))
        return stuck[0]

    rig.face.spawn = spawn
    try:
        rig.hear("turn the kitchen lights")
        took = seconds_until(rig, lambda: len(turns(local)) == 2)
    finally:
        release.set()
    # The pause, then the budget of a quarter of a second.
    assert QUIET + 0.2 <= took <= QUIET + 0.6
    assert "endpoint check: no answer in 0.25 s" in rig.detail
    assert turns(local)[-1] == "turn the kitchen lights"


def test_an_error_takes_the_turn(tmp_path: Path) -> None:
    from autobot.agents.gemini import ModelError

    local = FakeModel(replies=[reply("Fine."), ModelError("timed out"), reply("Yes?")])
    rig = rig_with(tmp_path, local=local, extra=CHECKED)
    agent = rig.run(AGENT_MOTHER, SAID)
    assert isinstance(agent, Core)
    until(rig, agent, "listening")
    rig.hear("turn the kitchen lights")
    took = seconds_until(rig, lambda: len(turns(local)) == 2)
    assert took <= QUIET + 2 * FRAME
    assert "endpoint check: no answer: timed out" in rig.detail


@pytest.mark.parametrize(
    ("extra", "said"),
    [
        # Off, as it ships.
        ("[server]\nstt_enabled = true\n", "turn the kitchen lights"),
        # Text may go to the home model only where the owner allowed speech to.
        ("[timing]\nendpoint_check = true\n", "turn the kitchen lights"),
        # One word: a yes or a no is the likely meaning.
        (CHECKED, "lights"),
        # It reads as finished.
        (CHECKED, "Turn the kitchen lights off."),
    ],
)
def test_the_check_does_not_run(tmp_path: Path, extra: str, said: str) -> None:
    rig, _agent, local = checked(tmp_path, reply("Fine."), extra=extra)
    rig.hear(said)
    took = seconds_until(rig, lambda: len(turns(local)) == 2)
    assert took <= QUIET + 2 * FRAME
    assert not any(chat.system == ENDPOINT_PROMPT for chat in local.chats)
    assert not any(line.startswith("endpoint check") for line in rig.detail)


def test_the_check_does_not_run_while_the_home_model_is_away(tmp_path: Path) -> None:
    rig, _agent, local = checked(tmp_path, reply("Fine."))
    watch = rig.face.seams.watch
    assert isinstance(watch, FakeWatch)
    watch.set(DOWN)
    rig.hear("turn the kitchen lights")
    rig.frames(QUIET + 0.5)
    assert not any(chat.system == ENDPOINT_PROMPT for chat in local.chats)


def test_no_model_is_asked_while_she_composes(tmp_path: Path) -> None:
    rig, agent, local = checked(tmp_path, reply("Fine."))
    rig.hear("long question")
    until(rig, agent, "composing")
    rig.hear("turn the kitchen lights and")
    rig.frames(5.0)
    assert len(local.chats) == 1
    assert not any(line.startswith("endpoint check") for line in rig.detail)
