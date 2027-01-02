# Connect your coding agent

Works the same with **Antigravity**, **Claude Code** and **Codex**.
Two ways in:

1. **MCP** — your coding agent starts `mcp_server.py` from this
   repo and calls the `configurator_agent` tool with the handoff
   manifest. Config differs per tool, below.
2. **A2A** — identical for all three: run `python3 a2a_server.py
   8765`, read the Agent Card at
   `http://localhost:8765/.well-known/agent-card.json`, send a
   task (`SendMessage`) with the manifest attached as a data part.
   The configurator works and returns artifacts with the verified
   URL or the exact blocker.

In both cases the coding agent first builds the manifest from
[`SKILL.md`](../SKILL.md) in this repo (services, env by name only,
production tests). Install that skill per tool, below. Replace
`<path-to-this-repo>` with where you cloned this repo. No secret
values in any config file.

## Antigravity

MCP config file: `~/.gemini/config/mcp_config.json` (all
projects) or `.agents/mcp_config.json` in the workspace (this
project only). In the app: Settings → Customizations → Installed
→ MCP Servers → Open MCP Config. Paste:

```json
{
  "mcpServers": {
    "hackmas-configurador": {
      "command": "python3",
      "args": ["<path-to-this-repo>/mcp_server.py"],
      "cwd": "<path-to-this-repo>"
    }
  }
}
```

Restart the server / check Customizations → Installed → MCP
Servers, or `/mcp` in the CLI.

Skill: copy this repo's `SKILL.md` to
`.agents/skills/hackmas-configurador-handoff/SKILL.md` in your
project (or `~/.gemini/config/skills/hackmas-configurador-handoff/SKILL.md`
for all projects). Antigravity loads it when a task matches, or
invoke `/hackmas-configurador-handoff`.

## Claude Code

MCP config file: `.mcp.json` in the project root (shared), or
`~/.claude.json` (personal). Or one command:
`claude mcp add hackmas-configurador -- python3 <path-to-this-repo>/mcp_server.py`.
Paste into `.mcp.json`:

```json
{
  "mcpServers": {
    "hackmas-configurador": {
      "type": "stdio",
      "command": "python3",
      "args": ["<path-to-this-repo>/mcp_server.py"]
    }
  }
}
```

Approve the project server when Claude Code asks; check with
`claude mcp list` or `/mcp` in a session.

Skill: copy `SKILL.md` to
`.claude/skills/hackmas-configurador-handoff/SKILL.md` in the
project (or `~/.claude/skills/hackmas-configurador-handoff/SKILL.md`
for all projects). Invoke with `/hackmas-configurador-handoff` or
let it load when the task matches.

## Codex

MCP config file: `~/.codex/config.toml` (all projects), or
`.codex/config.toml` in a trusted project. Or one command:
`codex mcp add hackmas-configurador -- python3 <path-to-this-repo>/mcp_server.py`.
Paste into `config.toml` (TOML, not JSON):

```toml
[mcp_servers.hackmas-configurador]
command = "python3"
args = ["<path-to-this-repo>/mcp_server.py"]
cwd = "<path-to-this-repo>"
```

Check with `codex mcp list`, or `/mcp` in a session.

Skill: copy `SKILL.md` to
`.agents/skills/hackmas-configurador-handoff/SKILL.md` in the
repo (or `~/.agents/skills/hackmas-configurador-handoff/SKILL.md`
for all projects). Invoke by mentioning
`$hackmas-configurador-handoff` or let it load when the task
matches.

## What happens next (all three)

The coding agent sends the manifest; this agent plans with
Gemini, policy authorizes each effect, management APIs
create/configure the services, env vars are injected by
reference, the app deploys, production tests run on the public
URL, and only a green run is reported back as verified online.
Paid/visible effects wait for the human's approval
(`approved: true` only when the human really approved).
