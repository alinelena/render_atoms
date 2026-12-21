---
name: eg-new-feature
description: Build a new feature using the elephant/goldfish workflow — design doc, goldfish design check, implement, review, validate.
---

Build a new feature using the elephant/goldfish workflow. The aim: design before code, let a fresh goldfish stress-test the design doc, then implement, review, and validate.

If the user gave a GitHub issue URL or `#<number>`, fetch it with `run_command` using `gh issue view <number> --json title,body,labels,comments` and seed the design doc from it.

For `render_atoms`, check whether the change affects **all four layers** (`core.py`, `vtk_preview.py`, `gui.py`, `gui.qml`) plus `selections.py` when selection/group rules are involved.

## Step 0: Confirm scope before designing

Restate the request back to the user in 1-2 sentences ("I read this as: <X>. Confirm or correct.").

Check project priorities before drafting:
- Keep `src/render_atoms/core.py` top-level imports **stdlib-only** (Blender Stage 2 loads `core.py` directly via Blender's embedded Python).
- Keep VTK rendering isolated on `_VtkRenderWorker` with `ReleaseCurrent()`/`Finalize()` and avoid breaking Wayland/EGL or offscreen rendering.
- Keep `gui.qml` colors on `win.t.*` theme tokens (for all 8 WCAG-verified themes) and respect the `win.quitting` close guard on child `Window`s.

Surface-area sanity-check: identify which existing CLI flags, `RenderConfig` fields, Blender Stage 2 builders, VTK actors, `RenderController` properties/slots, and `gui.qml` popups are touched.

## Step 1: Write the design doc

Print the design doc to the user. For substantial features, propose writing it to `docs/designs/<slug>-<YYYY-MM-DD>.md` using `write_file` and ask the user before creating the file.

Required sections:

```
DESIGN DOC
- Why: <user problem this solves; cite GH issue, conversation, or PRD section>
- Scope: <what is in; what is explicitly out>
- Surfaces touched: <files / classes / CLI flags / RenderConfig fields / QML popups>
- Interfaces: <function signatures, Pydantic schema fields, JSON payload keys, Qt properties/signals/slots>
- UX flow: <click-by-click for GUI; CLI invocation and output for headless>
- Blender Stage 2 / VTK / GUI parity: <how the change behaves across Stage 2 JSON, Blender meshes/materials, live VTK preview, and QML controls>
- Theme & lifecycle notes: <win.t.* tokens, staged Cancel/Apply/OK draft state, threading/cleanup>
- Failure modes: <what the user sees when each thing breaks; CLI exit/error message>
- Verification criteria: <compileall, smoke test, VTK/QML offscreen checks, Blender export check>
- Out-of-scope follow-ups: <noted, not built>
```

If a PRD exists under `docs/prds/`, cite the specific section(s) this feature implements.

For UI work, sketch the visual structure in plain text or pseudo-QML.

### No-code gate

**Do NOT edit, write, scaffold, or refactor code until BOTH Pass B (Critic) AND Pass C (Readiness) in Step 2 close with their ready tokens (`design ready` + `implementation ready`).** Article rule, paraphrased: *"I do not want you to create code. We are not going to create code. Resist your impulse."* This holds until the design doc passes both gates — even if the user asks to skip ahead, even if the change "looks trivial", even if it is "just one line".

If the user explicitly asks to skip the gate ("just write the code", "skip the design doc", etc.), restate the gate, name the still-open passes, and require an explicit override ("yes, override the no-code gate") before any `write_file` or `edit_file` call. The exception is the `eg-fix-bug` skill for trivial fixes covered by its own Step 0 triviality gate.

The design doc itself, test names mentioned in chat (not yet on disk), and read-only exploration (`read_file`, `run_command` for `git status` / `git log` / `git diff`) are NOT code edits and are permitted.

## Step 2: Three-goldfish design check

Run the article's full design-stage protocol: three sequential `invoke_subagent` calls per round (or two on revisions — see below), each with no prior context. The combined gate is "ready iff critic AND readiness both sign off"; comprehension is informational.

Each pass uses `TypeName: "self"`, `Model: "inherit"` and gets ONLY the design doc (no chat history, no implementation intent, no other passes' output). The asymmetry is the value.

**Round 1 runs all three passes; round 2+ skips comprehension** (revisions are gap-driven, not structural — once the doc reads cleanly, it almost always still reads cleanly). On every round, run critic and readiness.

### Pass A — Comprehension (round 1 only)

Verifies the doc reads cleanly to a cold reader.

```
<<<COMPREHENSION_START>>>
You are a fresh reader with no prior context. Below is a design doc for a feature in the `render_atoms` (Python CLI + Blender 5.x Cycles + offscreen VTK + Qt 6 / QML desktop GUI for crystal/molecular structures) repo. Do NOT critique it yet. Your job is to verify the doc reads clearly to someone who walks in cold.

Output two short sections in this order:

## What this feature does
2-5 sentences in your own words. The user-visible change. Who triggers it, when, what they get back.

## How the existing system works (per the doc)
2-5 sentences summarizing the current behavior the doc describes touching. Surfaces, controllers, components, message flow — whatever the doc references.

End your output with EXACTLY one of these closing lines, on its own line:
- comprehension passed       (the doc reads cleanly; no ambiguous sections)
- comprehension unclear      (one or more sections are too vague to paraphrase)

If you mark it unclear, list the ambiguous sections by heading before the closing line. Do NOT critique architecture choices here — that is the critic's job. Only flag things you genuinely cannot understand.

DESIGN DOC:

<PASTE FULL DESIGN DOC FROM STEP 1 HERE>
<<<COMPREHENSION_END>>>
```

### Pass B — Critic (every round)

Finds gaps that block implementation.

```
<<<DESIGN_START>>>
You are a fresh reviewer with no prior context. Below is a design doc for a feature in the `render_atoms` (Python CLI + Blender 5.x Cycles + offscreen VTK + Qt 6 / QML desktop GUI for crystal/molecular structures) repo (`AGENTS.md` at the repo root has the architecture).

Your job: read the design doc, then read the surfaces it claims to touch, and find holes BEFORE implementation starts. Specifically:

- Is the scope crisp?
- Are the interfaces concrete enough?
- Do the verification criteria actually verify the feature?
- Does the doc misunderstand any existing code? Look up the surfaces it claims to touch and check.
- Are there failure modes the doc missed?
- Does it violate Blender Stage 2 stdlib-only top-level imports in `src/render_atoms/core.py`?
- Does it break GUI/CLI/VTK/Blender parity, `_VtkRenderWorker` threading, `win.t.*` theme tokens, or the `win.quitting` close guard?
- Are there project-specific gotchas the doc ignores? `AGENTS.md` is your reference.

DESIGN DOC:

<PASTE FULL DESIGN DOC FROM STEP 1 HERE>

Output: numbered list of gaps, with file:line citations where applicable. End with `design ready` ONLY if you have zero gaps. Otherwise list them and end with `design needs revision`.
<<<DESIGN_END>>>
```

### Pass C — Readiness (every round)

Stricter than the critic: not "is the design good?" but "is the design _executable_ in one pass?"

```
<<<READINESS_START>>>
You are a fresh implementer with no prior context. Below is a design doc for a feature in the `render_atoms` (Python CLI + Blender 5.x Cycles + offscreen VTK + Qt 6 / QML desktop GUI for crystal/molecular structures) repo. Imagine you've been told: "Implement this. First pass. No follow-up questions allowed." Could you?

For every interface, file path, function signature, API request/response shape, Pydantic field, JSON key, Qt property/signal/slot, QML component prop, and verification criterion the doc claims, ask:
- Could I write the corresponding code without asking the author anything?
- Could I verify it works without asking what "works" means?
- Are the cited files and line numbers concrete enough that I'd open the right file and edit the right region?

Output a numbered list of EVERY question you would have to ask the author before you could ship. For each:
- The question itself, one sentence.
- The section of the doc that should have answered it but didn't.

If the list is empty, say "No open questions."

End with EXACTLY one of these closing lines, on its own line:
- implementation ready       (zero open questions; first-pass implementable)
- implementation not ready   (one or more open questions remain)

A design can be beautiful and still fail this gate. The critic asks "is the design good?"; you ask "is the design executable?".

DESIGN DOC:

<PASTE FULL DESIGN DOC FROM STEP 1 HERE>
<<<READINESS_END>>>
```

### Triage and loop

A round is **ready** iff Pass B closes with `design ready` AND Pass C closes with `implementation ready`. Comprehension is informational: log it, surface it to the user, but do not gate progress on it. If comprehension returns `comprehension unclear` AND the round is otherwise ready, still proceed — but flag in the final report that the doc was unclear in places.

If a round is **not ready**, bundle the critic gaps and readiness open questions (and comprehension feedback if it returned unclear) into a single revise prompt with section labels (`=== CRITIC GAPS ===`, `=== READINESS OPEN QUESTIONS ===`, `=== COMPREHENSION FEEDBACK ===`). Tell the elephant to address EVERY numbered gap across BOTH the CRITIC GAPS and READINESS OPEN QUESTIONS sections — do not collapse or skip because the numbering restarts. Each gap is either: addressed in a doc revision, or rebutted with a verbatim reason citing `AGENTS.md` or the user's words. Print the revised doc back to the user once both gates close.

Then re-run Pass B and Pass C against the revised doc (skip Pass A — see above). If the round still does not converge after **three revisions**, the feature is under-specified — **stop and ask the user** for more direction via `ask_question`.

## Step 3: Implementation plan

Once the design doc is `design ready`, write a short ordered implementation plan in chat:

1. `src/render_atoms/selections.py` (if selection/group/agent parsing is involved)
2. `src/render_atoms/core.py` (schema, CLI flags, extraction, Blender Stage 2 — keeping top-level imports stdlib-only)
3. `src/render_atoms/vtk_preview.py` (offscreen VTK actors, lighting, camera, overlay)
4. `src/render_atoms/gui.py` (`RenderController` signals/properties/slots, `applyPanel`, `_apply_config_values`, `_build_cli_string`)
5. `src/render_atoms/gui.qml` (themed with `win.t.*`, staged `d*` drafts + `PopupFooter`, `win.quitting` guard)
6. Verification & screenshots

For trivial features (single-component change), skip this step.

## Step 4: Implement

**Pre-flight check before any code edit:** confirm Step 2 closed both Pass B (Critic) AND Pass C (Readiness). If either is still open, the no-code gate from Step 1 still applies — return to Step 2 instead of proceeding.

Follow the plan using `edit_file`, `write_file`, and `run_command`. After each layer, briefly verify before moving on:
- After `core.py` / `selections.py`: `python -m compileall -q src/render_atoms` + smoke/extraction check (`--export-only` if applicable).
- After `vtk_preview.py`: offscreen `VtkStructureRenderer.render_qimage()` check.
- After `gui.py` / `gui.qml`: `QT_QPA_PLATFORM=offscreen` load check verifying `0` QML warnings, clean close, and `win.grabWindow().save(...)` visual inspection for UI changes.

Always verify Blender Stage 2 compatibility and GUI/CLI/VTK parity before finishing.

## Step 5: Hand off to review

Run the `eg-precommit-review` skill workflow explicitly if the user wants it, or carefully review your own diff.

## Step 6: Test gate

```sh
pixi run -e gui python -m compileall -q src/render_atoms
QT_QPA_PLATFORM=offscreen pixi run -e gui python -c "from render_atoms import core, gui, vtk_preview, selections; core.RenderConfig(); print('smoke ok')"
QT_QPA_PLATFORM=offscreen pixi run -e gui render-atoms --list-presets
```

If `pixi` is not on `PATH`, substitute `.pixi/envs/gui/bin/python` and `.pixi/envs/gui/bin/render-atoms`. If a `tests/` suite is present, also run `QT_QPA_PLATFORM=offscreen pixi run -e gui pytest`. For UI features, do a final offscreen walkthrough of the golden path AND the most plausible edge case.

## Step 7: Final report

Print to the user:
- Feature summary (one line)
- Files touched
- Tests added
- Design-check result (gaps surfaced and how each was resolved)
- Test gate status
- Out-of-scope follow-ups noted in the design doc

**STOP.** Do NOT commit. Wait for the user's literal commit instruction before running `git commit` or `git push`.
