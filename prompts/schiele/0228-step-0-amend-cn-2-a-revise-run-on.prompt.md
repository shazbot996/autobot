---
run: schiele/0228
at: 2026-11-29T13:21:39.300Z
mode: revise
agent: revise
model: claude:claude-sonnet-5-5
target: docs/context/CONSTRAINTS.md
template: revise
prompt-sha: f1bfedf63cc6
template-sha: 80089d1722f6
commit: 820ceb9
attachments: []
read:
  - AGENTS.md
  - docs/context/CONSTRAINTS.md
outcome: success
usage:
  input: 23124
  output: 4959
  peak: 23124
  window: 1000000
cost: 0
---

Step 0: amend CN-2 (a revise run on docs/context/CONSTRAINTS.md, owner's decision). Same shape as CN-1: response text may go to /v1/tts on GAMEON1 over the LAN; the server holds it in memory only, never logs or writes it; piper on the NUC stays the fallback; no cloud TTS ever. While you're there, note that ADR 0007 ("home models beside Gemini") is still unwritten; the voice decision can be ADR 0008 or ride along in 0007.
