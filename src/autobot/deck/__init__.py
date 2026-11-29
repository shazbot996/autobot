"""The deck: autobot in use, in a browser on the house's LAN (DK-1).

The page the daemon serves, and what it needs made once:

- `static/`  the one page, its style, its script, its capture worklet and
  its fonts, each font with its licence beside it (DK-22)
- `frames.py` the worklet's conversion of Chrome's audio into listener
  frames, written once in Python: the reference the JavaScript follows,
  and what the tests run (DK-13)
- `cert.py`  `make deck-cert`: a local certificate authority and the deck's
  certificate, under `secrets/deck/` (DK-38)

The page captures, plays and draws. It processes no speech and holds no
session logic: the daemon is the brain (DK-2, DK-29).
"""
