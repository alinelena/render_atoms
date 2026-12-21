---
name: eg-fix-bug
description: Fix a bug using the elephant/goldfish workflow. Enforces a problem doc, goldfish diagnosis check, failing test, fix, and test gate.
---

Fix a bug using the elephant/goldfish workflow. The aim: write a problem doc, goldfish-check the diagnosis (so we are not anchored to the first hypothesis), capture the bug as a failing test, fix it, then run the test gate.

If the user provided a GitHub issue URL or `#<number>`, fetch it first with `run_command` using `gh issue view <number> --json title,body,labels,comments` and seed the problem doc from it.

## Step 0: Triviality gate

**Skip the goldfish/test ceremony for:** typo fixes in copy or comments, dead-code removal, version bumps, formatter-only diffs, single-line config tweaks. Go straight to Step 5 (review/test gate).

**Run the full loop for everything else.**

## Step 1: Write the problem doc (in this conversation)

Print a tight problem doc to the user:

```
PROBLEM DOC
- Symptom: <what the user observes>
- Repro: <steps to reproduce, or "user did not provide; need to derive">
- Suspected area: <file/module/class/QML component>
- Hypothesised root cause: <one sentence>
- Blast radius: <which other surfaces could be affected across core/selections/vtk_preview/gui/Blender>
- "Fixed" means: <specific test passes / specific behavior / specific output>
```

If the user gave no repro and the bug is not obvious, **stop and ask** for a repro path. Do NOT guess.

For GUI/VTK bugs, the repro path is typically `QT_QPA_PLATFORM=offscreen .pixi/envs/gui/bin/python` (or `pixi run -e gui render-atoms <structure.cif> --gui`) driving `RenderController` / `VtkStructureRenderer` / `gui.qml`. For CLI/selection bugs, it is `pixi run -e gui render-atoms <structure.cif> ... --export-only <out.json>` or a direct Python repro script.

## Step 2: Goldfish diagnosis check

Spawn a fresh agent with `invoke_subagent` (`TypeName: "self"` or `"research"`, `Model: "inherit"`):

The goldfish gets ONLY the symptom + repro from Step 1. It does NOT get your hypothesised root cause.

**Prompt body to send:**

```
Independent diagnosis of a bug in this repo (`render_atoms`: Python CLI, Blender 5.x Cycles rendering stage, offscreen VTK preview, and Qt 6 / QML desktop GUI for crystal/molecular structures; `AGENTS.md` at the repo root has the architecture).

Symptom: <FILL IN from Step 1>
Repro: <FILL IN from Step 1>

Investigate. Where in the codebase is the bug most likely to live? Cite specific file:line locations. List the top 1-3 candidate root causes ranked by likelihood. For each candidate, name what evidence in the code supports it and what would falsify it. Do NOT propose a fix yet — just diagnose.
```

**Compare goldfish output to your Step 1 hypothesis.**
- Convergence: proceed to Step 3 with confidence.
- Divergence: re-investigate. Update the problem doc if the goldfish is right.

## Step 3: Capture the bug as a failing test BEFORE fixing

The verification criterion lives in code, not in chat. Pick the right tier:

- **Core / selection / extraction bug**: standalone Python assertion or `pytest` test calling `render_atoms.core` / `render_atoms.selections` on a synthetic structure or an example MOF in `examples/mofs/`.
- **VTK preview bug**: offscreen `VtkStructureRenderer.render_qimage()` check comparing rendered pixel regions / renderer flags.
- **Qt/QML GUI bug**: `QT_QPA_PLATFORM=offscreen` script loading `src/render_atoms/gui.qml`, capturing Qt warnings via `qInstallMessageHandler`, and driving `RenderController` or child `Window`s.
- **Blender Stage 2 bug**: `--export-only` JSON check plus Blender `--background` Stage 2 smoke test if `blender` is available.

Write the test or repro script using `write_file` or `edit_file`. Run it via `run_command`. Confirm it fails for the reason described in the problem doc. If it fails for a different reason, fix the test before touching the implementation.

For UI bugs that cannot be reproduced offscreen, capture a screenshot via `win.grabWindow().save(...)` and inspect it visually before patching.

## Step 4: Fix it

Implement the smallest change that turns the failing test green and matches the "Fixed means" criterion using `edit_file` or `write_file`.

Avoid adjacent refactors. Bug fix scope is the bug, nothing else.

Re-run the failing test. It must go green.

## Step 5: Hand off to review

Run the `eg-precommit-review` workflow explicitly if the user requested a review, or review your own diff critically.

## Step 6: Test gate

Execute the test gate via `run_command` (use `.pixi/envs/gui/bin/python` if `pixi` is not on `PATH`):

```sh
pixi run -e gui python -m compileall -q src/render_atoms
QT_QPA_PLATFORM=offscreen pixi run -e gui python -c "from render_atoms import core, gui, vtk_preview, selections; core.RenderConfig(); print('smoke ok')"
QT_QPA_PLATFORM=offscreen pixi run -e gui render-atoms --list-presets
```

If a `tests/` suite is present, also run `QT_QPA_PLATFORM=offscreen pixi run -e gui pytest`. All required tiers plus the bug-specific failing test must pass.

## Step 7: Final report

Print to the user:
- Bug summary (one line)
- Root cause (one line)
- Fix (file:line)
- Test that captures it (file:test name)
- Goldfish-vs-elephant agreement
- Test gate status

**STOP.** Do NOT commit. Wait for the user's literal commit instruction before running `git commit` or `git push`.
