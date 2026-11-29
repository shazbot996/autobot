"""How an agent speaks one line on the face. No drawing.

`Speaker` runs the steps every spoken line takes, each in `tick`, which
never blocks:

1. **Prepare.** The line is shown in the summary and queued to be spoken
   (`FaceContext.say`), and its render in autobot's voice is started.
2. **Render.** It waits for the render. A render that fails ends the line
   with its one-line reason in `error`.
3. **Hold.** The listener is asked to hold its ears for the clip's length
   (FS-12), so autobot does not wake itself and `cancel` is heard between
   utterances, not over them. A hold that fails because the listener is not
   running is not trouble: nothing is listening. Any other hold failure is
   one detail line, and the line is spoken anyway.
4. **Play.** The clip is played on the output device with the eyes
   *speaking* and the mouth following it; a playback that cannot start ends
   the line with its one-line reason.
5. **Done.** When playback ends the face shows what is heard again.

Three things hold a line back (edge control plane spec EC-8 to EC-12):

- **An aside.** While a side task's answer waits to be spoken, or is being
  spoken (`FaceContext.aside`), a line whose render is ready waits before it
  holds the listener's ears, so the aside plays in the gap. An aside itself
  waits until autobot is silent, and once it plays its length is left out
  of the session's clock (`FaceContext.aside_seconds`).
- **A reflex's confirmation.** While one is open (`FaceContext.speech_waits`),
  a line whose render is ready waits before it holds the listener's ears:
  the line being spoken is finished, and the next ones wait for the answer.
- **A hush.** A line started before `FaceContext.hush` (the `cancel` and
  `quiet` reflexes) ends unsaid, and without an error, wherever it stood.

`Reply` is an agent's whole answer (AG-4): the response's summary spoken by
a `Speaker` and its detail laid out in the panel (`FaceContext.respond`). A
summary that cannot be spoken is still shown, with the reason as one detail
line, so the answer is never lost with the voice.

Every line is spoken as a persona (MO-7): `reflex`, autobot's own voice,
unless the line is an agent's answer and the agent's `voice` names another.
A confirmation question and a side task's answer are always `reflex`,
whoever's session it is.

The voices here are the face's local piper voices: Tier 1's voice, and the
fallback of Mother's. A sentence of hers may instead be spoken by the
inference server's voice, on the house LAN, which is
`autobot.agents.server_voice.StreamSpeaker`; whenever that cannot be used
the sentence is a `Speaker` again, and nothing here ever leaves the machine
(`CN-2`, MV-15, MV-25).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from autobot.config import PERSONA_REFLEX
from autobot.tui.audio import Clip
from autobot.tui.face import FaceContext, FaceError
from autobot.tui.runner import Task

if TYPE_CHECKING:
    from autobot.agents.response import Response

# What `control hold` says when there is no listener to hold.
LISTENER_NOT_RUNNING = "the listener is not running"


def held(face: FaceContext, hold: Task) -> bool:
    """Whether the hold asked for has been answered; a failure is a detail line.

    A listener that is not running is no failure: nothing hears the face.
    """
    result = hold.poll()
    if result is None:
        return False
    if not result.ok and result.summary() != LISTENER_NOT_RUNNING:
        face.detail.append(f"hold: {result.summary()}")
    return True


def _unqueue(face: FaceContext, text: str) -> None:
    """Take `text` off the face's queue of lines to be spoken, once."""
    if text in face.speech:
        face.speech.remove(text)


class Speaker:
    """One line said in a persona's voice, from its render to the end of its playback."""

    def __init__(
        self,
        text: str,
        *,
        aside: bool = False,
        persona: str = PERSONA_REFLEX,
        shown: bool = False,
    ) -> None:
        self.text = text
        # True when the line is in the summary already: a sentence the
        # server's voice could not say, said again here (MV-15).
        self._shown = shown
        # Who says it: a key of `[voices]` (MO-7).
        self.persona = persona
        # True for a side task's answer: it plays in a gap of the others (EC-12).
        self.aside = aside
        # When playback began, on the face's clock; None before.
        self.played_at: float | None = None
        # The one-line reason the line could not be spoken; empty otherwise.
        self.error = ""
        self._started = False
        self._done = False
        self._clip: Clip | None = None
        self._hold: Task | None = None
        # The face's hush count when the line started: a hush since ends it.
        self._hushes = 0

    @property
    def done(self) -> bool:
        """Whether the line has been spoken, or could not be (`error`)."""
        return self._done

    def start(self, face: FaceContext) -> None:
        """Prepare the line and show it; a render already known to fail ends it unsaid."""
        if self._started:
            return
        self._started = True
        self._hushes = face.hushes
        face.voice.prepare(self.text, self.persona)
        error = face.voice.error(self.text, self.persona)
        if error:
            self._fail(face, error)
            return
        if self._shown:
            # Queued to be spoken, and not shown a second time.
            face.speech.append(self.text)
        else:
            face.say(self.text, self.persona)
        self.tick(face)

    def tick(self, face: FaceContext) -> None:
        if self._done or not self._started:
            return
        if face.hushes != self._hushes:
            self._hushed(face)
            return
        if self._clip is None:
            clip = face.voice.clip(self.text, self.persona)
            if clip is None:
                error = face.voice.error(self.text, self.persona)
                if error:
                    self._fail(face, error)
                return
            if face.speech_waits:
                # A reflex's confirmation is open: the line waits for its answer.
                return
            if not face.may_play(self):
                # An aside is due first, or this aside waits for a gap.
                return
            # It is being spoken: off the queue, wherever it stood in it, as
            # a reflex's question is spoken ahead of the lines that wait.
            _unqueue(face, self.text)
            self._clip = clip
            self._hold = face.hold(clip.seconds)
        if self._hold is not None:
            if not held(face, self._hold):
                return
            self._hold = None
            # What a device's page is told with the audio (DK-19).
            face.saying = (self.text, self.persona)
            try:
                face.play(self._clip)
            except FaceError as error:
                self._fail(face, str(error))
                return
            self.played_at = face.clock()
            if self.aside:
                # The session's windows are lengthened by the aside's own length.
                face.aside_seconds += self._clip.seconds
            face.react("speaking")
        if face.playing:
            return
        self._clip = None
        face.release()
        self._done = True

    def _hushed(self, face: FaceContext) -> None:
        """autobot was hushed: the line ends unsaid, and that is no error."""
        _unqueue(face, self.text)
        self._clip = None
        self._hold = None
        face.release()
        self._done = True

    def _fail(self, face: FaceContext, reason: str) -> None:
        self.error = reason
        self._clip = None
        self._hold = None
        face.release()
        self._done = True


# The detail line for a summary that was shown and could not be spoken.
NOT_SPOKEN = "voice: {reason}"


class Reply:
    """An agent's answer on the face, from the first word to the end of its playback."""

    def __init__(
        self, face: FaceContext, response: Response, persona: str = PERSONA_REFLEX
    ) -> None:
        self.response = response
        # The persona of the agent whose answer it is (MO-7).
        self.persona = persona
        self._speaker = face.respond(response, persona)
        self._done = False
        self.tick(face)

    @property
    def done(self) -> bool:
        return self._done

    def tick(self, face: FaceContext) -> None:
        if self._done:
            return
        speaker = self._speaker
        speaker.tick(face)
        if not speaker.done:
            return
        if speaker.error:
            # Shown though not said: the render or the playback failed.
            face.summary.add(self.response.summary)
            face.detail.append(NOT_SPOKEN.format(reason=speaker.error))
        self._done = True
