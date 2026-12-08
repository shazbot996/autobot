---
run: schiele/0298
at: 2026-12-08T17:12:30.229Z
mode: create
agent: create
model: claude:claude-fable-5-1
target: docs/specs/active/the-kitchen-pages-the-planner-on-a-phone-and-the-display-on-the-pixel-tablet-SPEC.md
template: create
prompt-sha: 81582d77473f
template-sha: e4ed5d31de6e
commit: 19a2a44+
attachments: []
read:
  - AGENTS.md
  - prompts/builtin/examples/spec.md
  - docs/specs/active/autobot-the-deck-a-browser-game-console-on-branch-local-and-the-daemon-behind-it-SPEC.md
  - docs/specs/active/the-kitchen-store-household-recipes-pantry-and-the-week-on-the-nuc-SPEC.md
  - docs/specs/active/the-kitchen-skill-mother-plans-the-week-and-keeps-the-pantry-SPEC.md
  - docs/context/BRIEF.md
  - docs/context/INFRASTRUCTURE.md
  - src/autobot/daemon/web.py
  - docs/specs/active/autobot-inference-server-console-SPEC.md
  - tests/daemon/daemon_fakes.py
outcome: success
usage:
  input: 417649
  output: 17243
  peak: 100391
  window: 1000000
cost: 0
---

Create docs/specs/active/the-kitchen-pages-the-planner-on-a-phone-and-the-display-on-the-pixel-tablet-SPEC.md:
"The kitchen pages: the planner on a phone and the display on the Pixel Tablet".
Third of three kitchen specs; it depends on the kitchen store spec (KS-*) and the
kitchen skill spec (KA-*). It settles that the kitchen is served by the daemon on
the house LAN only (DK-2, DK-37), to approved devices (DK-8), with no login (DK-12)
and no public hostname, and that it is the first surface of the deck that writes.
Rules KW-1 onward, each with its reason.

Specify: (1) One mobile-first web application at /kitchen/ on the daemon's port,
standard library, static pages, no framework, no build step, nothing loaded from
outside, Content-Security-Policy default-src 'self' (DK-4, DK-22, IC-3), reachable
from the deck's page and listed as a pages entry of the kitchen agent so the
projection can frame it (DK-32). (2) The writes: a narrow amendment to DK-12: the
daemon accepts POST on /kitchen/api/* only, from an admitted device, with the Origin
check of DK-37, and such a request changes the kitchen store only, never
config/autobot.toml, never a device, never a setting; every other non-GET stays 405.
Each write carries source web or display and the device's person (DK-10). (3) The
kitchen API: GET endpoints returning the collections and the derived views with their
versions, POST endpoints that call the domain operations of KS and return their
one-line refusals; and GET /kitchen/events, a server-sent event stream of store
version changes so a page refetches; no second copy of the logic in JavaScript
(DK-29). (4) The planner, used on phones: one-time setup (household, people with
presence rules, restrictions and preferences, pantry targets, recipe add/edit/rate,
import of the seed); the four-screen "make my week" flow with big tap targets and no
drag-and-drop (who's home grid, cuisine tiles with three-tap cycling, chips and effort
per night remembered from last week, free text), then Make my week, which asks the
daemon to run the planning turn of KA through Mother and shows progress; the review
screen with seven day cards offering swap (three alternatives from
propose_alternatives), lock, change kind, and ask (free text to Mother); Accept week;
and the direct editor of the week for anyone who wants to skip the assistant. (5) The
display, for the Pixel Tablet in kiosk mode as an approved device: home (tonight's
card, who's eating, servings, the week strip, list counts), recipe mode (large type,
ingredients scaled, step by step, one-tap concurrent timers that run in the page and
sound through WebAudio, visible across views), lists (delivery and produce, produce
check-off), the after-dinner thumbs prompt that writes a Rating as source display,
auto-reconnect and survival of a reload; readable at two metres. (6) Kiosk
requirements on the owner: the tablet's hardware or static MAC approved on the Deck
screen (DK-8), the house certificate authority installed (DK-38), Fully Kiosk or app
pinning, screen kept on while docked; nothing in autobot installs any of it. (7)
Tests: DeckApp.handle driven as a pure function with the fake gate and the fake
KitchenStore for every route, every refusal and the Origin check; the pages'
JavaScript holds only what it draws; no browser, no port (DK-40).

Under "Changes needed elsewhere" list: the deck spec (DK-12 amended for the kitchen
writes; DK-4's routes gain /kitchen/; DK-32's pages gains the kitchen page); a new
ADR, "The kitchen: the first web application that writes, served inside the house",
beside the still-unwritten deck ADR that supersedes ADR 0006; BRIEF.md ("what it is
not" no longer excludes a web application for the household); INFRASTRUCTURE.md (the
Pixel Tablet as an approved device, kiosk setup); AGENTS.md (the kitchen pages, and
that agents never approve the tablet or install the certificate); SCHEMA.md (the
kitchen API's shapes and the SSE event). Under "Open Questions" record: whether
timers should later move to the daemon so a voice command can set one; whether the
display should show voice writes as a toast; and Kroger: acting as the owner through
Kroger OAuth cuts across GC-4 and needs its own ADR before a fulfilment spec is
written.
