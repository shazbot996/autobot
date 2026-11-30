# GAMEON1 named as gameon1.lan, and its address reserved

Written outside cr2, in Claude Code, by the model claude-fable-5-2, on 2026-11-28, in a session running on `GAMEON1`.

The session had found that `GAMEON1`'s address was `192.168.86.204`, not the `192.168.86.53` written in `config/autobot.toml` and the documents, and had asked whether to reserve the address or to name the server as `gameon1.lan`. The owner answered:

> the pc has had a dhcp reservation added to the router for the .204 address - we should update it in the spec.  if gameon1.lan resolves to this host then yeah let's use that. also remake the firewall rule to let the whole /24 lan able to access ssh - it's password protected
