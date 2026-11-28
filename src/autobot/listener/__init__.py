"""The wake-word listener: the always-on local process on the NUC.

`python -m autobot.listener` runs the service (`service.py`). The parts:

- `audio.py`     microphone frames (16 kHz mono int16, 80 ms each)
- `fanout.py`    the one capture, offered to each consumer's own bounded queue
- `vad.py`       Silero VAD and the speech gate that keeps silence from detectors
- `detector.py`  the `Detector` protocol, `WakeEvent`, and the kind -> engine factory
- `engines/`     one module per wake phrase kind (`text_match`, later `openwakeword`)
- `reflex.py`    the reflex listener: every stretch transcribed, checked for a reflex
- `session.py`   the session a wake opens: its stretches as turns, by `/v1/stt`
                 or by the local `tiny.en`
- `events.py`    wake, score, transcript, level, reflex and turn JSON lines to the
                 log and to `run/listener.sock`
- `ack.py`       the spoken acknowledgement (piper-tts, rendered once)
- `control.py`   `make up` / `down` / `status` / `logs` and the systemd unit
- `models.py`    local model files and the no-network guard

Everything here runs locally and offline, but for one thing: with `[server]
stt_enabled` on, the stretches said in a session after a wake go to the
inference server's `/v1/stt` on the house LAN, never to a cloud service
(CONSTRAINTS.md CN-1 item 3). The wake path never touches the network.
"""
