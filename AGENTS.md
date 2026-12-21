# Working with Antigravity (`render_atoms`)

## Elephant/Goldfish Skills

This project integrates the full **Elephant/Goldfish** skill suite from [`ddmms/elephant-goldfish`](https://github.com/ddmms/elephant-goldfish/tree/ddmms) (via [`ddmms/ddmms-ai-skills`](https://github.com/ddmms/ddmms-ai-skills)), inspired by [Dave Rensin's Elephant/Goldfish pattern](https://drensin.medium.com/elephants-goldfish-and-the-new-golden-age-of-software-engineering-c33641a48874):

- **Elephant**: The working session with full context (`AGENTS.md`, recent turns, architectural history).
- **Goldfish**: A fresh subagent spawned via `invoke_subagent` (`TypeName: "self"` or `"research"`, `Model: "inherit"`) with **no prior context**.

See [`.agents/rules/elephant-goldfish-rules.md`](./.agents/rules/elephant-goldfish-rules.md) for the group execution rules.

### Installed Skills

| Intent | Slash Command / Trigger | Description |
| :--- | :--- | :--- |
| Divergent ideation | `/eg-brainstorm` | Parallel multi-lens goldfish brainstorming, optional web research, and ranked concepts brief. |
| Requirements doc | `/eg-prd` | Codebase-grounded PRD with structured gap-filling, optional research goldfish, and durable doc output. |
| Bug fixing | `/eg-fix-bug` | Problem doc, unanchored goldfish diagnosis check, failing test first, minimal fix, and test gate. |
| New feature | `/eg-new-feature` | Design doc, strict no-code gate until 3-goldfish check (Comprehension/Critic/Readiness) closes, then implement & validate. |
| Independent diff review | `/eg-precommit-review` | Pre-flight checks + unanchored independent-reviewer loop (up to 5 rounds) on the pending diff. |

Each skill workflow stops short of committing. Authorize the commit explicitly when ready.
