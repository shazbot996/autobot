"""The daemon: autobot's brain, headless, for the room and for every device (DK-3).

`python -m autobot.daemon` runs every session: the room's, heard by the
NUC's microphone and spoken on its speaker, and one for each of the
household's devices that has the deck open in a browser. A session is the
face's own model (`autobot.tui.face.FaceModel`) with its router, its agents
and its speakers; the daemon ticks one for each on a single loop.

- `service.py`    the daemon's loop, its seams and its exit statuses
- `sessions.py`   one session per key, `room` or a device's MAC (DK-9)
- `events.py`     what the daemon publishes, on `run/daemon.sock` (DK-6)
- `control.py`    `python -m autobot.daemon.control`: up, down, status, logs
- `neighbours.py` the address-to-MAC table, from `ip -json neigh` (DK-8)
- `devices.py`    the device gate and the list of devices seen (DK-8)
- `web.py`        the deck's HTTPS dispatch, a pure function (DK-37)
- `websocket.py`  RFC 6455, by hand (DK-4, DK-15)
- `tls.py`        the HTTPS server, on the LAN address and loopback only
- `relay.py`      a device's microphone frames, on to the listener (DK-16)
- `device_audio.py` autobot's speech, sent to a device to be played (DK-19)
- `projection.py` what a response shows on the deck (DK-30 to DK-32)
- `scratch.py`    a session's images, under `run/deck/<session>/` (DK-31)

The daemon reaches the listener as the face did: through
`python -m autobot.listener.control` as a subprocess and through the
listener's sockets. It never imports the listener's service (DK-5). It
processes no speech itself: no voice activity detection, no wake word and
no transcription run here or in the page (`CN-1`, DK-16). It runs on the
NUC only (DK-7).
"""
