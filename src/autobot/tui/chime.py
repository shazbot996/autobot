"""One of autobot's tones, or of Mother's, played on the face. No drawing.

`Chime` plays the tone of one verb (`autobot.tones`) the way
`autobot.agents.speech.Speaker` plays a line, without the render, since a
tone is made at once: autobot's `open`, `close` and `heard` from `[tones]`,
and Mother's `caught`, `taken`, `waiting` and `fallback` from
`[tones.mother]` (TT-14). With her `volume` at 0 a tone of hers is done at
once: nothing is made, held or played (TT-17). `reverse` plays the tone
backwards in time (TT-13). Each step runs in `tick`, which never blocks:

1. **Wait.** The tone waits while autobot is playing something else, so it
   never cuts a line, and while an older tone has not finished.
2. **Hold.** The listener is asked to hold its ears for the tone's length
   (FS-12), so the tone is never taken for speech. A hold that fails
   because the listener is not running is not trouble; any other is one
   detail line, and the tone plays anyway (`speech.held`).
3. **Play.** The clip plays on the output device, a device's speaker for a
   device's session. `played_at` is the clock at that moment (TT-12). The
   hold is the clip's own length, with no tail after it (TT-15).
4. **Done.** When playback ends the face hears again.

A tone that cannot be made or played ends with its one-line reason in
`error`, which the face shows as a detail line. A tone is made on this
machine from numbers and played here (`CN-2`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from autobot.tones import MOTHER_VERBS, SAMPLE_RATE
from autobot.tones import render as render_tone
from autobot.tui.audio import Clip
from autobot.tui.runner import Task

if TYPE_CHECKING:
    from autobot.tui.face import FaceContext


class Chime:
    """One tone, from the wait for silence to the end of its playback."""

    def __init__(self, verb: str, *, reverse: bool = False) -> None:
        self.verb = verb
        self.reverse = reverse
        # When playback began, on the face's clock; None before.
        self.played_at: float | None = None
        # True for a tone of Mother's with her volume at 0: nothing plays.
        self.silent = False
        # The one-line reason the tone could not be played; empty otherwise.
        self.error = ""
        self._clip: Clip | None = None
        self._hold: Task | None = None
        self._playing = False
        self._done = False

    @property
    def done(self) -> bool:
        """Whether the tone has played, or could not (`error`)."""
        return self._done

    def start(self, face: FaceContext) -> None:
        """Make the tone; one that cannot be made ends at once, with its reason."""
        if self.verb in MOTHER_VERBS:
            hers = face.config.tones.mother
            if hers.volume == 0:
                # Her tones are off: no clip and no hold (TT-17).
                self.silent = True
                self._done = True
                return
            sound, notes, volume = hers.sound, hers.notes, hers.volume
        else:
            tones = face.config.tones
            sound, notes, volume = tones.sound, tones.notes, tones.volume
        try:
            samples = render_tone(
                sound, notes, self.verb, volume=volume, reverse=self.reverse
            )
        except ValueError as error:
            self._fail(face, str(error))
            return
        self._clip = Clip(samples, SAMPLE_RATE)

    def tick(self, face: FaceContext) -> None:
        if self._done:
            return
        from autobot.agents.speech import held
        from autobot.tui.face import FaceError

        clip = self._clip
        assert clip is not None
        if self._playing:
            if not face.playing:
                face.release()
                self._done = True
            return
        if self._hold is None:
            if face.playing or face.ticker.muted:
                # Something else is playing, or about to: the tone waits.
                return
            self._hold = face.hold(clip.seconds)
        if not held(face, self._hold):
            return
        # A tone has no words: a device's page is told no line with it (DK-19).
        face.saying = ("", "")
        try:
            face.play(clip)
        except FaceError as error:
            self._fail(face, str(error))
            return
        self.played_at = face.clock()
        self._playing = True

    def _fail(self, face: FaceContext, reason: str) -> None:
        self.error = reason
        self._clip = None
        if self._hold is not None:
            face.release()
        self._hold = None
        self._done = True
