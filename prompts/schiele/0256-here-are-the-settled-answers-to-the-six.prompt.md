---
run: schiele/0256
at: 2026-11-29T18:06:14.112Z
mode: revise
agent: revise
model: claude:claude-opus-5-5
target: docs/specs/active/autobot-the-deck-a-browser-game-console-on-branch-local-and-the-daemon-behind-it-SPEC.md
template: revise
prompt-sha: cef469cfd366
template-sha: 80089d1722f6
commit: f30c834+
attachments: []
read:
  - AGENTS.md
  - docs/specs/active/autobot-the-deck-a-browser-game-console-on-branch-local-and-the-daemon-behind-it-SPEC.md
outcome: success
usage:
  input: 45739
  output: 24634
  peak: 45739
  window: 1000000
cost: 0
---

Here are the settled answers to the six Open Questions, ready for you to paste back into your agent to lock the spec:

Port 443 or 8443: Settle on [deck] port = 8443 ([https://branch.local:8443](https://branch.local:8443)). Keeping autobot-daemon.service as an unprivileged user unit matching the listener is far cleaner than granting privileged port capabilities; a simple local iptables/nftables redirect from 443 to 8443 can be added on the NUC later if needed.

The camera agent from a device: Accept the recommendation. In a room session, keep opening Firefox on the NUC desktop as built; in any device session, start make fourway-server and return the camera view as a page content item using the NUC's LAN hostname (branch.local / branch.lan) in the agent's pages allowlist. (Note: ensure the camera server either serves over HTTPS or the browser allows mixed-content/LAN framing cleanly, or proxy/serve it over HTTPS if Chrome blocks an http:// iframe inside an [https://branch.local:8443](https://branch.local:8443) page).

A keypad for typed commands: Defer (not in this spec). Keep the initial build strictly voice-first and visual-readout only; a text input drawer/keypad can be added later as a standard upstream turn/text event once the audio pipeline is proven.

Home-screen install (Web Manifest): Defer (not in this spec), or include a minimal manifest.webmanifest only if desired—leaving it out keeps the ADR clean and avoids premature PWA scope creep while testing in Chrome tabs.

Spend with several people: Accept the recommendation. Leave the existing Vertex AI / Gemini caps untouched for the household; no per-person quota logic is needed in this spec.

Randomised MAC addresses: Accept the recommendation. Enforce the MAC whitelist as written and require household devices to use either their hardware MAC or a static per-network MAC on the home SSID, relying on the refusal screen's displayed MAC for one-time onboarding.

One Quick Technical Catch to Flag for Your Agent (Camera page & HTTPS)
In Question 2 (DK-32), if the deck is served over [https://branch.local:8443](https://branch.local:8443) and the camera agent embeds an [http://branch.local](http://branch.local):<port> URL inside a sandboxed <iframe>, Chrome will block it as Mixed Content (https parent framing an http child). Have your agent note in DK-32 / the camera agent update that either:

fourway-server (or a lightweight TLS wrapper / daemon proxy route) must serve the camera view over https://, or

the daemon proxies that allowlisted local path over [https://branch.local:8443](https://branch.local:8443) so it stays same-origin and avoids Chrome's mixed-content block.
