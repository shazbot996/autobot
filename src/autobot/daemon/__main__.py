"""`python -m autobot.daemon`: run the daemon (DK-3)."""

from autobot.daemon.service import main

if __name__ == "__main__":
    raise SystemExit(main())
