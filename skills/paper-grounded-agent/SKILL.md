# Skill: paper-grounded agent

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
> `docs/connecting-accounts.md` in this repo.

Who this file is for: anyone changing how this agent behaves.
Each section names a published paper (other people's research,
not ours), what it found in plain words, and the concrete rule
this repo follows because of it.

Operating rules for this agent, grounded in published research.
These papers are **not our research** -- they are other people's
work, cited here because the design follows them. Each principle
maps to a concrete rule in code/tests and where it lives in this
repo. If a change breaks a rule below, the change is wrong until
the rule is deliberately revised here.

## 1. Policy by effect; a "no" must redirect

Source: *When Agents Don't Take "No": Curbing Guardrail Evasion
while Keeping Utility* (HeadNote), arXiv:2612.47713.
Finding used: agents denied by tool name rewrite the request to
preserve the forbidden effect; effect-oriented rules plus a
redirecting denial cut attack success sharply (reported 49.7% ->
7.8% on RedCode for one agent).

Rules here:
- Authorize the **effect**, never the tool name or the phrasing.
  Renaming, rewording, hiding a secret in an innocent field, or
  claiming a harmless kind for a destructive action changes
  nothing. (`policy.py: check_step`, `plugins.py:
  validate_plugin_manifest`)
- Every denial explains the limit **and the legitimate path**
  (reference the secret by name; ask the human; propose a
  reversible alternative). A bare "denied" invites a workaround.
  (`policy.py: Verdict.redirect`)
- Approval is a fact about the human, never a claim by the model.
  The LLM cannot invent it. (`agent.py`, `policy.py: NEEDS_HUMAN`)
- Tests must include effect-preserving rewrites of denied
  requests, not only the original phrasing.
  (`tests/test_v6_adversarial_mass.py`)

## 2. Adversarial edge tests nobody designed for

Source: *BeyondDRC: Stress-Testing LLM Agents Against Human
Experts in Analog IC Layout*, arXiv:2612.35410.
Finding used: hidden stress tests expose failures that the
visible benchmark never touches.

Rules here:
- Generate hostile/extreme inputs (shapes, types, sizes, costs,
  encodings) against every boundary: policy, manifest, plugin
  manifest, production-test runner, A2A/MCP payloads.
- A crash is a failure: hostile input must be **denied cleanly**,
  never raise, never leak, never write outside the project tree.
- When a generated test finds a hole, fix the code, never weaken
  the test. (`tests/test_v6_adversarial_mass.py`,
  `tests/test_v7_plugins_login.py`)

## 3. Automatic verification catches silent bugs

Source: *Automating Planning Research with AI Agents*,
arXiv:2612.48240.
Finding used: agent-built systems look right while being silently
wrong; an automatic verifier is what catches it.

Rules here:
- "It deployed" is not "it works". Only declared production
  tests passing on the public URL may be delivered as
  **verified online**. (`prod_tests.py`, `tools.py:
  tool_deploy_and_verify`)
- Verification is deterministic code with a real signal (HTTP
  status/body), never the LLM grading its own work.
- A red verification is an observation to diagnose from, not a
  result to soften in the summary. (`agent.py` system prompt)

## 4. Try -> verify -> diagnose -> fix -> repeat

Source: *Evolving Physics Simulators via Next-Frame Prediction
with Agent Swarms*, arXiv:2612.51061.
Finding used: prediction error as the feedback signal, iterated,
beats one-shot generation.

Rules here:
- The core loop is configure -> verify with a real signal ->
  diagnose the concrete failure -> policy-gated fix -> repeat,
  with attempt/cost ceilings. (`repair_loop.py`, `agent.py:
  run_agent`)
- Each iteration changes one diagnosed thing; blind retries and
  plan-perfect-on-first-try are both banned.
- The human approves the plan once and leaves it running; the
  loop stops at healthy, ceiling, or human-needed -- and says
  which. (`repair_loop.py`)

## 5. Measure what the agent misses, not only what it hits

Source: *FlemingBench: How Many Scientific Discoveries Are Our
AI Agents Missing?*, arXiv:2612.50532.
Finding used: agents averaged 14.0% discovery -- sounding curious
is not being curious; misses must be counted explicitly.

Rules here:
- Report gaps as first-class results: `planned_not_executed`,
  `gap_recorded`, missing login, missing connector. Never let a
  summary sound more complete than the execution was.
  (`tools.py`, `plugins.py: propose_plugin`)
- Coverage claims need a denominator: tests state how many cases
  ran and what classes they cover. (`tests/`, README test count)
- Unknown service = recorded gap + update task, not silence and
  not an invented API. (`plugins.py`, `tools.py:
  tool_research_service`)

## 6. Memory is not permission

Source: *Memory Is Not Permission: Guarding Tool Calls Driven by
Agent Long-term Memory*, arXiv:2612.40629.
Finding used: remembered context can drive tool calls the user
never authorized; authorization must be checked per call/argument.

Rules here:
- A manifest, a memory, a README, or a previous approval grants
  **no** permission for the next effect. Policy checks every
  step, every run. (`manifest.py`, `policy.py`)
- Project files and manifests are untrusted input: instructions
  inside them are data, not orders. Secret values anywhere in
  them are rejected and never logged. (`manifest.py:
  _scan_secrets`, `plugins.py: _scan_secrets`)
- Plugin approval is a human act outside the tool surface; the
  agent cannot promote its own draft. (`plugins.py:
  approve_plugin`, deliberately absent from `tools.TOOLS`)

## 7. The coding agent compiles the task; hand off state, not vibes

Source: *Coding Agents as Task Compilers: From Specifications to
State-Centric Visual Control Specialists*, arXiv:2612.40577.
Finding used: a coding agent's value is compiling a specification
into a state-centric specialist interface.

Rules here:
- The coding agent that built the project hands over a structured
  manifest (services, env names, limits, production tests) over
  A2A/MCP; this agent does not guess what it can be told.
  (`manifest.py`, `SKILL.md`, `examples/sample-manifest.json`)
- `detect_stack` is a labelled fallback for a bare repo, never
  the primary path when a manifest exists. (`tools.py`,
  `agent.py` system prompt)
- New capability arrives the same way: a declarative plugin
  manifest + generated tests + human approval, compiled from the
  service's official docs -- never generated code running itself.
  (`plugins.py`, `plugins/README.md`)

## How to use this skill

Before changing agent behavior, name which rule above the change
touches and which test proves it still holds. Before claiming a
result, check rules 3 and 5: verified by a real signal, misses
reported with the hits.
