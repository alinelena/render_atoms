# render-atoms

Render CIF / EXTXYZ / XYZ structures (MOFs, crystals, slabs, molecules, multi-frame
trajectories) with **Blender** (shiny Cycles PNG, Line Art SVG, `.blend`, films), with an
optional **Qt 6 / QML GUI** that has a live **VTK** preview.

Highlights: VESTA-style periodic boundary completion, orthographic/perspective cameras with
zoom, colour schemes (jmol, vesta, cpk, …), material and lighting presets, YAML/TOML/JSON
config files, and trajectory → film (`.mp4`, `.gif`, …).

## Requirements

| Needed for | What |
|---|---|
| everything | [pixi](https://pixi.sh/) or [uv](https://docs.astral.sh/uv/) and Python ≥ 3.11 (either can fetch Python for you) |
| rendering | [Blender](https://www.blender.org/) on `PATH` (developed and tested with 5.3), or pass `--blender /path/to/blender` |
| films / GIFs | `ffmpeg` on `PATH` or uncomment `ffmpeg = "*"` in `pixi.toml` (GIFs fall back to Pillow without it) |
| GUI | the `gui` extra (PySide6 + VTK, via pixi's `gui` environment or uv's `--extra gui`) |

Blender runs its own embedded Python; this package only needs to be importable by the
Python that *launches* Blender, so no extra Python packages have to be installed in Blender.

## Install

### Option A – project environment with pixi

```bash
cd render_atoms
pixi install            # CLI only (default environment)
pixi install -e gui     # CLI + GUI (PySide6 + VTK)
```

This creates `.pixi/` and installs the package in editable mode. Uncomment `ffmpeg = "*"` in
`pixi.toml` if you want pixi to manage `ffmpeg` as well.

### Option B – project environment with uv

```bash
cd render_atoms
uv sync                 # CLI only
uv sync --extra gui     # CLI + GUI (PySide6 + VTK)
```

This creates `.venv/` and installs the package in editable mode.

### Option C – install as a uv tool (available everywhere on your `PATH`)

```bash
uv tool install .            # CLI only
uv tool install '.[gui]'     # CLI + GUI
# later:  uv tool upgrade render-atoms   /   uv tool uninstall render-atoms
```

### Option D – run once without installing

```bash
uvx --from . render-atoms MOF-5.cif -o mof5.png
uvx --from '.[gui]' render-atoms-gui MOF-5.cif
```

## Run

Inside the project use `pixi run <command>` (or activate with `pixi shell`), or
`uv run <command>` (or activate `.venv`); if installed as a tool just use the command directly.
`pixi.toml` also provides shorthand tasks `render` (`render-atoms`) and `gui`
(`render-atoms-gui`).

```bash
# Cycles PNG (orthographic, white background, VESTA orientation by default)
pixi run render-atoms MOF-5.cif -o mof5.png

# PNG + Line Art SVG
pixi run render-atoms MOF-5.cif -o mof5.png --svg-out mof5.svg

# Look & feel
pixi run render-atoms UiO66.cif --color-scheme vesta --material metallic --bg-color "#1e293b" -o uio66.png
pixi run render-atoms MOF-5.cif --projection perspective --zoom 1.5 --rotate 20 -35 0 -o mof5_persp.png
pixi run render-atoms MOF-5.cif --light-preset dramatic --light-azimuth 45 --no-shadows -o mof5_dramatic.png

# Multi-frame trajectory -> film (add --save-frames to keep every frame as an image)
pixi run render-atoms UiO-66-traj.extxyz -o movie.mp4 --fps 24

# Reproducible settings: write / reuse a config (YAML, TOML or JSON)
pixi run render-atoms MOF-5.cif --material glossy --save-config my.yaml
pixi run render-atoms --config my.yaml -o out.png

# Discover options
pixi run render-atoms --help
pixi run render-atoms --list-presets
```

`python -m render_atoms ...` is equivalent to `render-atoms ...`.

### GUI (needs the `gui` extra)

```bash
pixi run -e gui render-atoms-gui MOF-5.cif
# or using the pixi task shortcut:
pixi run -e gui gui MOF-5.cif
# or start it from the CLI with options preloaded:
pixi run -e gui render-atoms UiO66.cif --light-preset dramatic --gui
```

With `uv`, the equivalent is `uv run render-atoms-gui MOF-5.cif` (or `uv run render-atoms ... --gui`).

* **Live (VTK)** preview updates as you change options. Drag = rotate (synced to the
  *Camera* rotation sliders), Shift+drag = roll, Alt+drag = rotate the light rig,
  mouse wheel / `+` `−` = zoom, double-click = reset rotation.
* `Mat` / `Lights` / `Light Pos` toggle PBR material reflections, light reflection and 3D
  light-position markers in the preview.
* Multi-frame files get playback controls (play/pause, step, scrubber, loop).
* **Render** runs the real Blender render in the background and switches to the **Blender**
  tab when finished; the *CLI* bar always shows the equivalent `render-atoms` command.

## How it works

`render-atoms` runs in two stages:

1. **Stage 1 (your Python env)** – reads the structure with ASE, expands periodic boundaries
   (`--boundary vesta|complete|raw`), detects bonds, resolves colours/materials/lights and
   writes a JSON payload.
2. **Stage 2 (Blender)** – `render_atoms/core.py` is launched by Blender itself
   (`blender --background --python core.py -- --blender-stage payload.json ...`) and builds
   the scene, then renders / exports. This file therefore only uses the standard library
   plus `bpy` at import time; keep it that way.

## Layout

```
pixi.toml
pyproject.toml
skills/
    render-atoms/      standalone agent skill (no MCP required)
        SKILL.md
src/render_atoms/
    __init__.py
    __main__.py        python -m render_atoms
    core.py            CLI + config + extraction + Blender stage
    selections.py      per-group selection & polyhedra engine
    recipe.py          editable scene recipe tape engine
    gui.py / gui.qml   optional Qt 6 / QML GUI
    vtk_preview.py     optional live VTK preview
```

## Agent Skills

The `render-atoms` agent skill lives in its own standalone folder at
[`skills/render-atoms/`](skills/render-atoms/) so you can install it into any
AI coding agent without pulling in the rest of this repository's developer skills.
No MCP server is required.

### Install into your agent

Replace `<target-skills-dir>` with the skills directory for your agent:

| Agent | Project-local path | Global (user) path |
|---|---|---|
| Antigravity / generic `.agents` | `.agents/skills` | `~/.gemini/config/skills` or `~/.agents/skills` |
| Claude Code | `.claude/skills` | `~/.claude/skills` |
| Codex CLI | `.agents/skills` | `~/.codex/skills` |

**From a local clone (copy):**

```bash
mkdir -p <target-skills-dir>
cp -r /path/to/render_atoms/skills/render-atoms <target-skills-dir>/
```

**From a local clone (symlink — stays automatically in sync with `git pull`):**

```bash
mkdir -p <target-skills-dir>
ln -s /path/to/render_atoms/skills/render-atoms <target-skills-dir>/render-atoms
```

**Directly from GitHub (sparse checkout, only `skills/render-atoms`):**

```bash
git clone --depth 1 --filter=blob:none --sparse \
  https://github.com/alinelena/render_atoms.git /tmp/render_atoms-skill
git -C /tmp/render_atoms-skill sparse-checkout set skills/render-atoms
mkdir -p <target-skills-dir>
cp -r /tmp/render_atoms-skill/skills/render-atoms <target-skills-dir>/
rm -rf /tmp/render_atoms-skill
```

Inside this repository itself, `.agents/skills/render-atoms` is already
symlinked to `../../skills/render-atoms`.

### Update the skill

* **If you symlinked it:** just run `git pull` inside your `render_atoms` clone — updates apply immediately.
* **If you copied it from a local clone:**

  ```bash
  git -C /path/to/render_atoms pull
  rm -rf <target-skills-dir>/render-atoms
  cp -r /path/to/render_atoms/skills/render-atoms <target-skills-dir>/
  ```

* **If you installed it via sparse checkout:** re-run the sparse-checkout install block above to replace `<target-skills-dir>/render-atoms` with the latest version.

### Uninstall

```bash
rm -rf <target-skills-dir>/render-atoms
```

## Troubleshooting

* **`Blender executable not found`** – install Blender or pass `--blender /path/to/blender`
  (or set it as `blender:` in a config file).
* **GUI exits with "needs the optional 'gui' extra"** – `pixi install -e gui` and launch with
  `pixi run -e gui ...` (or with uv: `uv sync --extra gui` / `uv tool install '.[gui]'`).
* **Headless machines** – run the GUI with `QT_QPA_PLATFORM=offscreen`; the CLI needs no display.
* **Film output** – `.mp4/.webm/.mkv/.mov` need `ffmpeg` (on `PATH`, or uncommented in `pixi.toml`); `.gif` works without it.
