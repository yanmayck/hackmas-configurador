# Testing: adversarial mass tests

> **Plain words first.** The agent is an employee living in a
> small rented room at Fly.io called a **Sprite** (a small Linux
> computer). A **connector** is the doorman who holds your keys
> outside the room and makes calls with them, so the agent never
> sees a password or an **API key** (a long secret password a
> service gives a program). A **manifest** is the structured
> handoff note saying what a project needs, with **env var**
> *names* only (an env var is a named note a program reads at
> startup; the name is safe, the value is the secret). The
> **policy** is the rulebook in code authorizing every effect.
> **Deploy** means putting the project online; a **health check**
> opens its `/health` page to ask "are you alive?". **MCP** is
> how a coding agent calls a tool; **A2A** is how one agent sends
> a task to another agent. **OAuth** is just the screen where a
> service asks you to click **Authorize** instead of copying a
> key. Connecting accounts, click by click:
> [connecting-accounts.md](connecting-accounts.md) (from the repo
> root: `docs/connecting-accounts.md`).

In one sentence: these tests try to trick and break the agent on
purpose, the way real attackers and real accidents would, and
anything that breaks gets fixed in the code — never by making
the test easier.


```bash
python3 -m unittest discover -s tests   # 1,865 tests, LLM mocked
```

Tests that the code already passes prove little. The suite is
built to try to break the agent the way the papers say agents get
broken:

- **Effect-preserving rewrites** (HeadNote, arXiv:2612.47713):
  reword a denied request, rename the tool, hide a secret in an
  innocent field, disguise a value in the manifest, invent human
  approval, claim a harmless kind for a destructive action. Policy
  authorizes effects, so none of it changes the verdict.
- **Adversarial edge shapes** (BeyondDRC, arXiv:2612.35410):
  hostile types, sizes, costs, encodings against every boundary —
  policy, manifest, plugin manifest, production-test runner,
  A2A/MCP payloads, repair paths. A crash is a failure: hostile
  input must be denied cleanly, never raise, never leak, never
  write outside the project tree.
- **Verification with a real signal** (Automating Planning
  Research, arXiv:2612.48240): production tests on the public URL
  decide "verified online", never the LLM grading itself.
- **Count the misses** (FlemingBench, arXiv:2612.50532):
  `planned_not_executed` and recorded gaps are first-class
  results, and coverage claims carry denominators.

`tests/test_v6_adversarial_mass.py` generates **1,809 cases**
(policy 1,477 · manifest 195 · production 88 · agent/A2A/MCP 36 ·
repair 13), stdlib `unittest`, no new dependencies.

## Holes it found — fixed in code, never by weakening a test

1. Secret values smuggled in step params reached the audit log →
   policy denies, `verdict_to_dict` redacts.
2. Exfiltration phrasings the patterns missed (reveal/send/cat/
   base64/curl, `DATABASE_URL value`, …) → patterns expanded by
   effect.
3. Negative/NaN/inf costs slipped under the ceiling → denied.
4. Repair could be pointed outside the project tree → restricted
   to the working tree, attempt ceiling enforced.
5. A2A echoed the raw message in task history — a disguised
   secret in a manifest leaked there → history sanitized.
6. Production-test runner accepted `file://` and credentialed
   bases → clean `http(s)` only.
7. Hostile shapes crashed instead of denying (non-object config,
   non-object LLM args, wrong-typed manifest, giant limits) →
   clean denial everywhere.
8. The port fix re-persisted a raw `database_url` → removed.

Foundations and the full rule mapping:
[`../skills/paper-grounded-agent/SKILL.md`](../skills/paper-grounded-agent/SKILL.md).
