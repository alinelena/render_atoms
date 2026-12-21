# Elephant/Goldfish Multi-Agent Execution Rules

When running the **Elephant/Goldfish** workflow skills (`eg-brainstorm`, `eg-prd`, `eg-fix-bug`, `eg-new-feature`, `eg-precommit-review`) from [`ddmms/elephant-goldfish`](https://github.com/ddmms/elephant-goldfish/tree/ddmms):

1. **Context Asymmetry Discipline**:
   - **Elephant**: The primary working session with full institutional context (`AGENTS.md`, conversation history, architectural decisions).
   - **Goldfish**: Fresh subagents spawned via `invoke_subagent` with **zero prior conversation history**.
   - Never leak the elephant's hypothesis into a bug-diagnosis goldfish (`eg-fix-bug`), never leak implementation intent into a pre-commit reviewer goldfish (`eg-precommit-review`), and never leak chat history into design-check goldfish (`eg-new-feature`).

2. **Antigravity Tool Mapping**:
   - Subagents: `invoke_subagent` (`TypeName: "self"` for general/critic/reviewer goldfish, `TypeName: "research"` for read-only codebase/web exploration, `Model: "inherit"`).
   - User framing & decision prompts: `ask_question`.
   - Terminal execution: `run_command`.
   - File edits: `write_file` / `edit_file`.
   - Web research: `search_web`.

3. **Strict No-Code Gate (`eg-new-feature`)**:
   - Do NOT write, edit, scaffold, or refactor code until BOTH Pass B (Critic: `design ready`) AND Pass C (Readiness: `implementation ready`) close, unless the user provides an explicit override.

4. **Test-First Bug Fixing (`eg-fix-bug`)**:
   - Capture every non-trivial bug as a failing test that fails for the right reason before writing the fix.

5. **Runtime Stack Adaptation (`[BOOTSTRAP: ...]`)**:
   - If a target project copied these skills directly without replacing `[BOOTSTRAP: ...]` placeholders, inspect the target repository's `AGENTS.md`, `pyproject.toml`, `package.json`, `Makefile`, or `.github/workflows/*.yml` at runtime to supply concrete lint, typecheck, test, and doc-path commands.

6. **Verbatim Rebuttals & No Auto-Commit**:
   - In `eg-precommit-review` and design-check rounds, every rebutted finding must be surfaced verbatim to the user in the final report.
   - Every `eg-*` workflow stops short of committing; wait for explicit user authorization before running `git commit` or `git push`.

7. **Upstream References**:
   - [ddmms/elephant-goldfish (`ddmms` branch)](https://github.com/ddmms/elephant-goldfish/tree/ddmms) | [Dave Rensin's Elephant/Goldfish Pattern](https://drensin.medium.com/elephants-goldfish-and-the-new-golden-age-of-software-engineering-c33641a48874)
