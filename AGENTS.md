# Working with Antigravity (`render_atoms`)

## Elephant/Goldfish Skills

This project integrates **`eg-precommit-review`** from [`ddmms/elephant-goldfish`](https://github.com/ddmms/elephant-goldfish/tree/ddmms) (via [`ddmms/ddmms-ai-skills`](https://github.com/ddmms/ddmms-ai-skills)), inspired by [Dave Rensin's Elephant/Goldfish pattern](https://drensin.medium.com/elephants-goldfish-and-the-new-golden-age-of-software-engineering-c33641a48874):

- **Elephant**: The working session with full context (`AGENTS.md`, recent turns, architectural history).
- **Goldfish**: A fresh subagent spawned via `invoke_subagent` (`TypeName: "self"`, `Model: "inherit"`) with **no prior context**, receiving only the diff and review instructions.

See [`.agents/rules/elephant-goldfish-rules.md`](./.agents/rules/elephant-goldfish-rules.md) for the group execution rules.

### Installed Skill

| Intent | Slash Command / Trigger | Description |
| :--- | :--- | :--- |
| Independent diff review | `/eg-precommit-review` | Pre-flight checks + unanchored independent-reviewer loop (up to 5 rounds) on the pending diff. |

Each skill workflow stops short of committing. Authorize the commit explicitly when ready.
