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
| everything | [uv](https://docs.astral.sh/uv/) and Python ≥ 3.11 (uv can fetch one for you) |
| rendering | [Blender](https://www.blender.org/) on `PATH` (developed and tested with 5.3), or pass `--blender /path/to/blender` |
| films / GIFs | `ffmpeg` on `PATH` (GIFs fall back to Pillow without it) |
| GUI | the `gui` extra (PySide6 + VTK, installed from PyPI by uv) |

Blender runs its own embedded Python; this package only needs to be importable by the
Python that *launches* Blender, so no extra Python packages have to be installed in Blender.

## Install

### Option A – project environment (development / local use)

```bash
cd blender-molecules
uv sync                 # CLI only
uv sync --extra gui     # CLI + GUI (PySide6 + VTK)
```

This creates `.venv/` and installs the package in editable mode.

### Option B – install as a tool (available everywhere on your `PATH`)

```bash
uv tool install .            # CLI only
uv tool install '.[gui]'     # CLI + GUI
# later:  uv tool upgrade render-atoms   /   uv tool uninstall render-atoms
```

### Option C – run once without installing

```bash
uvx --from . render-atoms MOF-5.cif -o mof5.png
uvx --from '.[gui]' render-atoms-gui MOF-5.cif
```

> Using an existing Python (e.g. a conda/micromamba env)? Point uv at it:
> `uv sync --extra gui --python /opt/micromamba/envs/janus/bin/python`

## Run

Inside the project use `uv run <command>` (or activate `.venv`); if installed as a tool just
use the command directly.

```bash
# Cycles PNG (orthographic, white background, VESTA orientation by default)
uv run render-atoms MOF-5.cif -o mof5.png

# PNG + Line Art SVG
uv run render-atoms MOF-5.cif -o mof5.png --svg-out mof5.svg

# Look & feel
uv run render-atoms UiO66.cif --color-scheme vesta --material metallic --bg-color "#1e293b" -o uio66.png
uv run render-atoms MOF-5.cif --projection perspective --zoom 1.5 --rotate 20 -35 0 -o mof5_persp.png
uv run render-atoms MOF-5.cif --light-preset dramatic --light-azimuth 45 --no-shadows -o mof5_dramatic.png

# Multi-frame trajectory -> film (add --save-frames to keep every frame as an image)
uv run render-atoms UiO-66-traj.extxyz -o movie.mp4 --fps 24

# Reproducible settings: write / reuse a config (YAML, TOML or JSON)
uv run render-atoms MOF-5.cif --material glossy --save-config my.yaml
uv run render-atoms --config my.yaml -o out.png

# Discover options
uv run render-atoms --help
uv run render-atoms --list-presets
```

`python -m render_atoms ...` is equivalent to `render-atoms ...`.

### GUI (needs the `gui` extra)

```bash
uv run render-atoms-gui MOF-5.cif
# or start it from the CLI with options preloaded:
uv run render-atoms UiO66.cif --light-preset dramatic --gui
```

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
pyproject.toml
src/render_atoms/
    __init__.py
    __main__.py        python -m render_atoms
    core.py            CLI + config + extraction + Blender stage
    gui.py / gui.qml   optional Qt 6 / QML GUI
    vtk_preview.py     optional live VTK preview
```

## Troubleshooting

* **`Blender executable not found`** – install Blender or pass `--blender /path/to/blender`
  (or set it as `blender:` in a config file).
* **GUI exits with "needs the optional 'gui' extra"** – `uv sync --extra gui`
  (or `uv tool install '.[gui]'`).
* **Headless machines** – run the GUI with `QT_QPA_PLATFORM=offscreen`; the CLI needs no display.
* **Film output** – `.mp4/.webm/.mkv/.mov` need `ffmpeg`; `.gif` works without it.
