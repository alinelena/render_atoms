---
name: eg-precommit-review
description: Run the pre-commit independent-reviewer loop on the current branch's pending changes.
---

Run the pre-commit review loop. The goal: validate the pending changes locally before commit, with the rigor of an independent code review.

## Step 0: Decide whether to run

**Skip the loop for:** pure documentation-only commits (no code touched), single-line typo fixes, version bumps, dependency updates with no code changes, formatter-only diffs, merge commits.

**Run it for everything else.**

## Step 1: Pre-flight (sequentially, NOT chained with `&&`)

Execute these using `run_command`:

```sh
pixi run -e gui python -m compileall -q src/render_atoms
```
- If `pixi` is not on `PATH`, run `.pixi/envs/gui/bin/python -m compileall -q src/render_atoms`.
- New errors introduced by the diff are blockers.

*(No static typechecker is configured in `pyproject.toml` / `pixi.toml` yet; run `mypy`/`pyright` here if added.)*

```sh
QT_QPA_PLATFORM=offscreen pixi run -e gui python -c "from render_atoms import core, gui, vtk_preview; core.RenderConfig(); print('smoke ok')"
```
- If a `tests/` suite is present, run `QT_QPA_PLATFORM=offscreen pixi run -e gui pytest` as well.
- If a test fails because your implementation legitimately changed its expected behavior, do NOT rewrite the test silently.

```sh
QT_QPA_PLATFORM=offscreen pixi run -e gui render-atoms --list-presets
```

## Step 2: Spawn a fresh independent reviewer

Use `invoke_subagent` with:
- `TypeName: "self"`, `Model: "inherit"`

The reviewer must have NO implementation context — that asymmetry is what makes the review effective.

**Pass the prompt EXACTLY.** Do NOT prepend the implementation plan, the user's original request, what you were trying to do, or any explanation of intent.

**The prompt to send to `invoke_subagent` is exactly the body delimited by `<<<TEMPLATE_START>>>` (exclusive) and `<<<TEMPLATE_END>>>` (exclusive).**

```
<<<TEMPLATE_START>>>
Independent code review of the pending changes on this branch.

Run ALL of the following to capture every kind of pending change:
- `git status` 
- `git diff` 
- `git diff --cached` 
- `git diff main...HEAD` 
- `git log main..HEAD --oneline` 

Also `git ls-files --others --exclude-standard` to find untracked new files. Read the touched files in full where the diff context is not enough.

Find substantive issues. For each finding: cite file:line, name the issue, explain WHY it is a bug or risk (not just what the code does), and suggest a concrete fix. Be specific.

Hunt for:
- Bugs: off-by-ones, null/undefined dereference, wrong variable used, etc.
- Security: injection, XSS, missing auth checks, IDOR.
- Race conditions: shared state without locks, async ordering, TOCTOU.
- Edge cases: empty arrays, NaN, Infinity, negative numbers.
- Error handling: silent catches, swallowed errors.
- Performance: N+1 queries, sync work in hot loops.
- Test coverage gaps: code paths not covered.
- Blender Stage 2 isolation: `src/render_atoms/core.py` is loaded by Blender's embedded Python (`--blender-stage`); top-level imports must remain stdlib-only (no unguarded top-level `ase`, `numpy`, `scipy`, `typer`, `pydantic`, `yaml`, `PySide6`, or `vtkmodules`).
- Qt/VTK threading & Wayland/EGL lifecycle: VTK rendering must stay isolated on `_VtkRenderWorker` with `ReleaseCurrent()`/`Finalize()`; `gui.qml` child `Window`s must not block main-window exit (`win.quitting`).
- GUI/CLI/VTK parity: new `RenderConfig` fields must stay consistent across `core.py` (schema, CLI, Stage 2), `vtk_preview.py`, `gui.py` (`applyPanel`, `_apply_config_values`, `_build_cli_string`), and `gui.qml`.
- Project-rule violations from AGENTS.md or legacy GEMINI.md (cite the relevant section).
- Dead code.

Do NOT surface:
- Stylistic preferences (formatting, naming, ordering)
- Micro-refactors that do not fix a bug
- Speculative concerns without a concrete failure mode

[NO ADDITIONAL FOCUS]

Output format: numbered list. For each finding, lead with `file:line` then the issue and fix. End the response with the literal string `no findings` if (and only if) the diff is clean.
<<<TEMPLATE_END>>>
```

## Step 3: Triage the findings

For each finding the reviewer returns:
- **Fix it** — apply the change using `edit_file` or `write_file`.
- **Rebut it** — write a one-line reason. 

**Surface every rebuttal back to the user verbatim** in the final report. 

## Step 4: Maintain a ledger and re-invoke

Before re-invoking, print to the user:
```
Open findings going into round N:
- [from round 1] file:line — fixed (commit not yet made; in-flight)
- [from round 1] file:line — rebutted: <verbatim reason>
[...]
```

Then re-invoke using `invoke_subagent`. Re-include the FULL original template body, then this addendum:

```
Previous round's fixes:
- file:line — what changed
[...]

Verify each fix is correct and complete. Look for anything you missed in the first pass, especially issues introduced by the fixes themselves.
```

## Step 5: Loop with hard cap

Repeat steps 3-4 until the reviewer returns the literal string `no findings` AND every prior-round finding is fixed-or-rebutted.

**Hard cap: 5 rounds.** Stop if (a) you hit 5 rounds without exiting, or (b) any new finding lands at the same `file:method` as a previous fix.

When tripped, print a brief of open findings, then call `ask_question`:
- `question`: "Review hit the 5-round cap with N findings still open. What do you want to do?"
- `header`: `"R5 cap"`
- `multiSelect`: `false`
- `options`:
  1. **Accept and commit** 
  2. **Keep working on fixes** 
  3. **Abandon the change** 

## Step 6: Final report

Once the loop exits, print to the user:
- Rounds run
- Findings fixed (with file:line each)
- Findings rebutted (verbatim)
- Whether any pre-existing lint/typecheck/test errors were noted as out-of-scope

**STOP at this step.** Do NOT commit. Wait for the user's literal commit instruction. Do not commit untracked build/render artifacts (`*.blend`, `*_render.png`) or push without explicit user authorization.
