---
name: render-atoms
description: Control render_atoms (Blender Cycles + VTK live preview crystal/molecule renderer) using CLI flags, natural-language scene recipe tapes (--do / --recipe / --save-recipe), per-group selection/polyhedron rules, and YAML/JSON configs. No MCP server required.
---

# `render-atoms` Agent Skill

Use this skill when creating publication figures, interactive previews, or reproducible **Scene Recipe Tapes** for atomic structures (`.cif`, `.extxyz`, `.xyz`, or any ASE-readable format) with `render-atoms`.

## Quick Workflows

### 1. Natural-language scene editing via recipe tape (`--do` / `--recipe` / `--save-recipe`)

```bash
# Compile a natural-language instruction into a validated recipe step,
# save the tape, and inspect the exported Stage 1 JSON without launching Blender:
render-atoms examples/mofs/UiO66.cif \
  --do "look down c*, dramatic lighting, show polyhedra on metals" \
  --save-recipe uio66_recipe.yaml \
  --export-only uio66_stage1.json

# Replay the saved recipe tape on the same or another structure:
render-atoms examples/mofs/UiO66.cif --recipe uio66_recipe.yaml --output uio66.png

# Open the interactive Qt/QML GUI preloaded with the recipe tape:
render-atoms examples/mofs/UiO66.cif --recipe uio66_recipe.yaml --gui

# Use a specific agent backend (e.g. agy, gemini-cli, claude-cli, codex-cli, ollama):
render-atoms examples/mofs/UiO66.cif \
  --do "publication preset, linkers wire, metal polyhedra" \
  --agent-backend agy \
  --save-recipe uio66_pub.yaml
```

### 2. Direct CLI rendering with orientation, translation & selections

```bash
# View along a reciprocal lattice axis (always quote c* in bash!)
render-atoms examples/mofs/UiO66.cif --orientation 'c*' --preset publication --output uio66_cstar.png

# Translate centered structure along view X, Y, Z (Angstroms)
render-atoms examples/mofs/MOF-5.cif --translate 1.5 -0.5 0.0 --export-only mof5.json

# Per-group styling & coordination polyhedra
render-atoms examples/mofs/UiO66-para.cif \
  --select "framework: rep=wire" \
  --select "water: rep=ball+stick" \
  --select "metals: polyhedron=true, polyhedron_opacity=0.45, polyhedron_edges=true" \
  --preset screen-4k \
  --output uio66_water.png

# Natural-language selection only
render-atoms examples/mofs/MIL-53.cif \
  --ask "make all the linkers wire and show polyhedra on metals" \
  --output mil53.png
```

### 3. Non-destructive structure editing (`--edit` / `--save-structure`)

Edit single-frame structures (home-cell operations, non-destructive — never overwrites the input file) with Ghost-Layer diff preview or clean export:

```bash
# Delete guest water, substitute metals with Co, add an H2O molecule, and export a new CIF:
render-atoms examples/mofs/UiO66-para.cif \
  --edit "delete: water" \
  --edit "substitute: metals -> Co" \
  --edit "add-mol: H2O @ 0.5,0.5,0.5; mode=frac; rot=0,45,0" \
  --save-structure uio66_co_h2o.cif

# Edit and inspect Stage 1 JSON or open in the GUI with the Ghost-Layer diff overlay:
render-atoms examples/mofs/MOF-5.cif \
  --edit "add-atom: Li @ 1.5,0,0; mode=relative; query=metals" \
  --gui

# Structure edits via Scene Recipe Tape natural language:
render-atoms examples/mofs/MOF-5.cif \
  --do "delete atoms 1-4, substitute Zn with Co, add CO molecule at 0.5, 0.5, 0.5 frac" \
  --save-recipe mof5_edit.yaml \
  --save-structure mof5_edited.cif

# Functional-group replacement (built-in NH2, OH, CH3, NO2, COOH, CN, CHO, OCH3, CF3, SH, SO3H, F, Cl, Br, I, or fragment file):
render-atoms examples/mofs/UiO66-para.cif \
  --edit "replace-group: index 466 -> NH2; dihedral=0" \
  --save-structure uio66_para_nh2.cif

# LLM-assisted topology-aware edit via --do and selectable backend (e.g. agy, claude-cli, anthropic-api, openai-api, gemini-api):
render-atoms examples/mofs/UiO66-para.cif \
  --do "select the hydrogen meta to nitrogen on the guest ring and replace it with NH2" \
  --agent-backend anthropic-api \
  --save-structure uio66_para_nh2.cif
```

## Key CLI Flags

| Flag | Purpose |
| :--- | :--- |
| `--config`, `-c <path>` | Load a YAML/TOML/JSON `RenderConfig` file. |
| `--save-config <path>` | Write effective validated config to YAML/JSON (or `-` for stdout) and exit. |
| `--output`, `-o <path>` | Output image path (`.png` or `.svg`). |
| `--blend-out <path>` | Output `.blend` path (`''` to skip). |
| `--export-only <path>` | Write Stage 1 structure JSON and exit without launching Blender. |
| `--preset`, `--scene <name>` | Full scene preset: `screen`, `screen-4k`, `publication`, `publication-4k`, `cover`, `minimal`. |
| `--representation`, `--style`, `--rep` | `ball+stick`, `stick`, `wire`, `cpk`, `covalent`, `ball+wire`. |
| `--color-scheme` | `studio`, `jmol`, `vesta`, `cpk`, `vmd`, `pymol`, `pastel`. |
| `--material` | Material preset (e.g. `shiny`, `satin`, `matte`, `glass`, `metallic`). |
| `--bg-color`, `--background` | `white`, `black`, `studio`, `transparent`, named color, `#RRGGBB`, or `r,g,b`. |
| `--atom-color EL=COLOR` | Repeatable per-element color override (e.g. `Zn=#2563eb`). |
| `--orientation`, `--view` | Crystal axis preset: `3/4`, `a`, `b`, `c`, `a*`, `b*`, `c*`. |
| `--translate TX TY TZ` | Translate centered system along view X, Y, Z in Angstroms. |
| `--rx`, `--ry`, `--rz` | Euler rotation angles in degrees. |
| `--projection`, `--proj` | `orthographic` or `perspective`. |
| `--zoom <float>` | Camera zoom factor (>1 zooms in, <1 zooms out). |
| `--unit-cell / --no-unit-cell` | Show or hide unit cell wireframe. |
| `--light-preset`, `--lighting` | Lighting preset (`screen`, `publication`, `dramatic`, `soft`, `studio`, etc.). |
| `--shadows / --no-shadows` | Enable or disable shadows. |
| `--exposure <float>` | AgX exposure in EV stops. |
| `--width`, `--height`, `--samples` | Output resolution and Cycles samples. |
| `--select SPEC` | Repeatable per-group rule `'QUERY: key=val, ...'`. |
| `--edit SPEC` | Repeatable home-cell structure edit (`delete`, `substitute`, `replace-group`, `add-atom`, `add-mol`; single-frame v1). |
| `--save-structure <path>` | Export the edited home-cell structure to a new file (refuses to overwrite `input_file`). |
| `--ask`, `--agent <text>` | Natural-language selection/styling instruction. |
| `--do <instruction>` | Natural-language scene edit compiled into a recipe step. |
| `--recipe <path>` | Load and replay a YAML/JSON Scene Recipe Tape. |
| `--save-recipe <path>` | Save the active recipe tape (steps) to YAML/JSON without exiting. |
| `--agent-backend <name>` | `auto`, `local`, `agy`, `gemini-cli`, `claude-cli`, `codex-cli`, `custom-cmd`, `custom-url`, `gemini-api`, `anthropic-api`, `openai-api`, `ollama`. |
| `--gui` | Launch the interactive Qt 6 / QML GUI with options preloaded. |
| `--ui-theme <name>` | `light`, `dark`, `high-contrast-light`, `high-contrast-dark`, `deuteranopia`, `protanopia`, `tritanopia`, `achromatopsia`. |
| `--list-presets` | Print available schemes, materials, representations, scenes, and light presets. |

## Scene Recipe Tape Schema (YAML / JSON)

A recipe tape is a replayable sequence of validated scene patches:

```yaml
version: 1
# Optional base_config (RenderConfig dict)
steps:
  - id: s1a2b3c
    intent: "look down c*"
    enabled: true
    source: local
    patch:
      orientation: "c*"
  - id: s4d5e6f
    intent: "dramatic lighting and metal polyhedra"
    enabled: true
    source: local
    patch:
      light_preset: dramatic
      shadows: true
      selections_append:
        - query: metals
          polyhedron: true
          polyhedron_opacity: 0.45
          polyhedron_edges: true
```

### Allowed Patch Keys
- **RenderConfig fields:** `representation`, `color_scheme`, `material`, `bg_color`, `atom_color`, `projection`, `zoom`, `rx`, `ry`, `rz`, `translate`, `view_dir`, `unit_cell`, `boundary`, `bond_scale`, `repeat`, `light_preset`, `light_energy`, `light_azimuth`, `light_elevation`, `light_size`, `exposure`, `env_strength`, `shadows`, `width`, `height`, `samples`, `output`, `svg_out`, `svg_only`, `frame`, `fps`, `save_frames`.
- **Convenience keys:**
  - `preset` — expands a scene preset before explicit keys in the same patch.
  - `orientation` — kept unexpanded in the tape; evaluated cell-aware (`3/4`, `a`, `b`, `c`, `a*`, `b*`, `c*`), resetting `rotate=(0,0,0)` and `view_dir=(0,0,1)`.
  - `selections_clear` — boolean; clears existing selection rules **before** `selections_append`.
  - `selections_append` — list of `SelectionRule` dicts (`query`, `representation`, `material`, `color`, `color_scheme`, `atom_scale`, `bond_scale`, `opacity`, `polyhedron`, `polyhedron_opacity`, `polyhedron_edges`, `enabled`, `name`).
  - `structure_ops_clear` — boolean; clears existing structure edit ops **before** `structure_ops_append`.
  - `structure_ops_append` — list of `StructureOp` dicts (`op`, `query`, `element`, `molecule`, `molecule_source`, `group`, `group_source`, `dihedral_deg`, `position`, `coord_mode`, `rotation_deg`, `wrap`, `enabled`, `name`).
- **Disallowed keys:** `frames_dir`, `blend_out`, `rotate`, `ui_theme`, `input_file`, `blender`, `ffmpeg`, `export_only`.

### Selection Query Vocabulary
- Chemical groups: `water`, `hydroxyl`, `metals`, `nonmetals`, `hydrogens`, `heavy`, `guests`/`solvents`, `framework`/`host`, `organic`/`linkers`, `home`, `boundary`.
- Elements & indices: `element Zr`, `index 1-20` (1-based inclusive).
- Spatial / graph filters: `within 3.0 of metals`, `bonded to Zr`, `bymol`.

## GUI Workflow (`Recipe` Popup)
1. Click **Recipe** in the main toolbar (shows `Recipe (N)` when active).
2. Type a natural-language instruction (e.g. `look down c*, dramatic lighting, metal polyhedra`) or click an example chip.
3. Toggle steps on/off, reorder with `↑`/`↓`, edit the `intent` label, or click **Edit JSON** to tweak the validated patch inline.
4. Click **Snap Base** to capture the current live scene as the tape's base.
5. Click **Apply** / **OK** to evaluate the tape onto the live VTK preview, or **Cancel** to roll back completely.
6. Use **Save Recipe...** / **Load Recipe...** to persist and replay tapes across sessions and structures.

## GUI Workflow (`Edit` Popup — Ghost-Layer Diff Stage)
1. Click **Edit** in the main toolbar (shows `Edit (N)` when enabled ops are active). Single-frame structures only; multi-frame trajectories display a banner with **Clear All Ops**.
2. Click atoms directly in the live VTK viewport (`Shift+Click` for multi-select, drag >= 4px to orbit), run a query, or use the **AI Assistant** card (`AI Select` / `AI Edit` with selectable CLI/API backends such as `agy`, `claude-cli`, `anthropic-api`, `openai-api`, `gemini-api`, and optional session-only `API...` credentials) — LLM prompts include the structure's ring and substituent topology with 1-based indices.
3. Use **Delete**, **Substitute** (single element), **Replace Group** (built-in functional groups `NH2`, `OH`, `CH3`, `NO2`, `COOH`, `CN`, `CHO`, `OCH3`, `CF3`, `SH`, `SO3H`, `F`, `Cl`, `Br`, `I`, or fragment file with dihedral angle), or the **Add** form (`Atom`, `Molecule (ASE)`, or `Molecule (File)` with `cartesian`, `fractional`, or `relative` coordinates and optional rotation/wrap).
4. Toggle **Show Diff** / **Diff** (HUD pill) to show or hide Ghost-Layer overlays: red wireframe vacancy ghosts, amber substitution halos, emerald added halos, and magenta steric clash indicators.
5. Toggle, reorder (`↑`/`↓`), or remove (`×`) operation cards — every mutation validates transactionally against the live structure.
6. Click **Save Structure As...** to export the clean home-cell structure to a new file (CIF, EXTXYZ, XYZ, POSCAR).
7. Click **Apply** / **OK** to keep edits, or **Cancel** to roll back unconditionally to the pre-open session.
