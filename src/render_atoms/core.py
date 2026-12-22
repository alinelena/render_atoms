#!/usr/bin/env python3
"""Render any .cif or .extxyz structure with Blender (Cycles PNG and/or Line Art SVG).

Dual-stage script:
  1. Structure stage (runs in the installed Python environment with ASE & NumPy):
     Reads any CIF, EXTXYZ, or XYZ file (periodic crystals, slabs, isolated
     molecules, multi-frame trajectories), detects covalent/coordination bonds,
     optionally repeats a supercell and completes boundary faces/organic rings,
     computes element radii and shiny studio materials (curated jewel tones for
     common elements, automatic Jmol/covalent-radii fallback for all others),
     and passes a JSON payload to Blender.
  2. Blender stage (runs inside Blender 5.x with bpy/bmesh/mathutils):
     Builds high-res spheres grouped by element, merged two-tone half-cylinder
     bonds, an optional champagne-gold unit-cell wireframe, procedural studio
     reflections, scaled 3-point + top softbox lighting, AgX color management,
     optional baked multi-layer color-coded Grease Pencil Line Art SVG export,
     saves a .blend file, and renders a denoised Cycles PNG.

Usage (after installing the package, see README.md; `python -m render_atoms` also works):
  # Shiny Cycles PNG + Line Art SVG from a CIF (white background by default)
  render-atoms MOF-5.cif -o mof5_render.png --svg-out mof5_render.svg

  # Custom background colour (named colour, #RRGGBB, r,g,b, studio, or transparent)
  render-atoms MOF-5.cif --bg-color "#1e293b" -o mof5_slate.png
  render-atoms MOF-5.cif --bg-color studio -o mof5_studio.png
  render-atoms MOF-5.cif --bg-color transparent -o mof5_alpha.png

  # Fast Grease Pencil Line Art SVG only (~2 s)
  render-atoms MOF-5.cif -o mof5_render.svg

  # Multi-frame .extxyz/.xyz -> film (auto-detected when file has >1 frame)
  render-atoms trajectory.extxyz -o movie.mp4 --fps 24
  render-atoms trajectory.extxyz -o movie.mp4 --frames-dir frames/ --fps 12
  render-atoms trajectory.extxyz --frame 0:20:2 -o subset.gif --save-frames

  # Specific single frame from a multi-frame .extxyz trajectory
  render-atoms trajectory.extxyz --frame 3 -o frame3.png

  # Boundary modes: vesta (default; completes metal clusters + organic linkers/guests across PBC),
  # complete (compact face + 2-hop aromatic rings), or raw (exact unit cell only)
  render-atoms UiO66-para.cif --boundary vesta -o uio66_para.png

  # Colour schemes (studio, jmol, vesta, cpk, vmd, pymol, pastel) & materials
  # (shiny, glossy/plastic, satin/ceramic, matte/chalk/clay, metallic/metal, glass/crystal)
  render-atoms MOF-5.cif --color-scheme vesta --material glossy -o mof5_vesta.png
  render-atoms MOF-5.cif --color-scheme jmol --material matte -o mof5_jmol_matte.png
  render-atoms MOF-5.cif --color-scheme pymol --material glass --atom-color Zn=#2563eb -o mof5_glass.png
  render-atoms --list-presets

  # Supercell repeat for a periodic crystal .extxyz or .cif
  render-atoms silicon.extxyz --repeat 2 2 2 -o si_2x2x2.png

  # Default orientation matches VESTA (+a right, +b up, +c toward viewer).
  # Rotate the centered system (degrees, applied X -> Y -> Z) or change camera direction:
  render-atoms MOF-5.cif --rotate 20 -35 45 -o mof5_rotated.png
  render-atoms MOF-5.cif --ry 45 -o mof5_ry45.png
  render-atoms MOF-5.cif --view-dir 1 -1.35 0.58 -o mof5_3quarter.png
  # Orthographic projection is the default (use --projection perspective for perspective view):
  render-atoms MOF-5.cif --projection perspective -o mof5_persp.png

  # Lighting presets (studio, soft, dramatic, bright, overhead, vesta, none) and overrides:
  render-atoms MOF-5.cif --light-preset dramatic --light-azimuth 45 --key-color "#ffe0b2" -o mof5_dramatic.png
  render-atoms MOF-5.cif --light-energy 1.3 --no-shadows --exposure 0.1 -o mof5_bright.png

  # Load validated settings from YAML, TOML, or JSON (CLI flags override config values)
  render-atoms --save-config mof5_config.yaml
  render-atoms --config mof5_config.yaml --material glossy -o out.png

  # Launch the interactive Qt 6 / QML GUI (standalone or preloaded with CLI/config options)
  render-atoms MOF-5.cif --gui
  render-atoms-gui MOF-5.cif
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import deque
from pathlib import Path
from typing import Annotated, Any, Literal, Optional

# Optional Stage 1 CLI/config deps (not bundled inside Blender's embedded Python)
try:
    import tomllib
except ImportError:  # pragma: no cover
    tomllib = None  # type: ignore[assignment]

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None  # type: ignore[assignment]

try:
    import typer
    from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
except ImportError:  # pragma: no cover
    typer = None  # type: ignore[assignment]
    BaseModel = object  # type: ignore[assignment,misc]
    ConfigDict = None  # type: ignore[assignment]
    Field = None  # type: ignore[assignment]
    ValidationError = Exception  # type: ignore[assignment,misc]
    field_validator = None  # type: ignore[assignment]
    model_validator = None  # type: ignore[assignment]

# ---------------------------------------------------------------------------
# Shared chemistry & styling constants
# ---------------------------------------------------------------------------

BOND_RADIUS = 0.13

NON_METALS = {
    "H", "He", "B", "C", "N", "O", "F", "Ne",
    "Si", "P", "S", "Cl", "Ar",
    "Ge", "As", "Se", "Br", "Kr",
    "Sb", "Te", "I", "Xe", "At", "Rn",
}

ORGANIC_RING_ELEMENTS = {"C", "N", "O", "S"}

# Curated shiny studio styles for common elements.
# Tuple format:
#   (radius_A, linear_base_rgba, metallic, roughness, coat_weight, coat_roughness, svg_linear_rgba)
CURATED_ELEMENT_STYLES: dict[str, tuple] = {
    # Non-metals & organics
    "H":  (0.28, (0.88, 0.91, 0.96, 1.0), 0.08, 0.10, 0.95, 0.025, (0.30, 0.34, 0.40, 1.0)),
    "B":  (0.44, (0.82, 0.44, 0.40, 1.0), 0.18, 0.12, 0.90, 0.030, (0.50, 0.18, 0.16, 1.0)),
    "C":  (0.46, (0.045, 0.052, 0.068, 1.0), 0.55, 0.11, 1.00, 0.025, (0.03, 0.035, 0.045, 1.0)),
    "N":  (0.48, (0.055, 0.18, 0.80, 1.0), 0.12, 0.09, 1.00, 0.022, (0.04, 0.12, 0.62, 1.0)),
    "O":  (0.50, (0.72, 0.022, 0.032, 1.0), 0.10, 0.08, 1.00, 0.020, (0.58, 0.02, 0.03, 1.0)),
    "F":  (0.42, (0.18, 0.78, 0.24, 1.0), 0.10, 0.09, 0.95, 0.025, (0.08, 0.42, 0.12, 1.0)),
    "Si": (0.64, (0.76, 0.56, 0.36, 1.0), 0.72, 0.14, 0.75, 0.035, (0.46, 0.28, 0.14, 1.0)),
    "P":  (0.56, (0.86, 0.30, 0.03, 1.0), 0.12, 0.09, 0.95, 0.025, (0.58, 0.16, 0.02, 1.0)),
    "S":  (0.58, (0.88, 0.70, 0.04, 1.0), 0.14, 0.09, 0.95, 0.025, (0.52, 0.38, 0.02, 1.0)),
    "Cl": (0.54, (0.06, 0.68, 0.14, 1.0), 0.12, 0.09, 0.95, 0.025, (0.04, 0.40, 0.08, 1.0)),
    "Br": (0.60, (0.46, 0.04, 0.04, 1.0), 0.22, 0.10, 0.95, 0.025, (0.36, 0.03, 0.03, 1.0)),
    "I":  (0.66, (0.30, 0.03, 0.48, 1.0), 0.28, 0.10, 0.95, 0.025, (0.24, 0.03, 0.40, 1.0)),
    # Alkali & alkaline-earth metals
    "Li": (0.62, (0.56, 0.32, 0.86, 1.0), 0.85, 0.12, 0.55, 0.040, (0.32, 0.14, 0.56, 1.0)),
    "Na": (0.68, (0.42, 0.24, 0.88, 1.0), 0.86, 0.12, 0.55, 0.040, (0.26, 0.12, 0.58, 1.0)),
    "K":  (0.76, (0.36, 0.18, 0.78, 1.0), 0.86, 0.13, 0.55, 0.040, (0.24, 0.10, 0.52, 1.0)),
    "Mg": (0.66, (0.28, 0.78, 0.22, 1.0), 0.88, 0.12, 0.55, 0.040, (0.12, 0.44, 0.10, 1.0)),
    "Ca": (0.74, (0.18, 0.72, 0.36, 1.0), 0.86, 0.12, 0.55, 0.040, (0.08, 0.40, 0.18, 1.0)),
    # Transition & post-transition metals
    "Al": (0.64, (0.68, 0.72, 0.78, 1.0), 0.94, 0.11, 0.50, 0.035, (0.28, 0.32, 0.38, 1.0)),
    "Ti": (0.70, (0.58, 0.64, 0.74, 1.0), 0.94, 0.11, 0.50, 0.035, (0.22, 0.28, 0.40, 1.0)),
    "V":  (0.68, (0.44, 0.48, 0.56, 1.0), 0.92, 0.12, 0.50, 0.035, (0.20, 0.22, 0.30, 1.0)),
    "Cr": (0.68, (0.42, 0.56, 0.78, 1.0), 0.95, 0.09, 0.55, 0.030, (0.18, 0.26, 0.44, 1.0)),
    "Mn": (0.68, (0.52, 0.26, 0.68, 1.0), 0.90, 0.11, 0.55, 0.035, (0.30, 0.12, 0.44, 1.0)),
    "Fe": (0.70, (0.78, 0.26, 0.08, 1.0), 0.92, 0.11, 0.55, 0.035, (0.52, 0.14, 0.04, 1.0)),
    "Co": (0.68, (0.18, 0.36, 0.86, 1.0), 0.92, 0.10, 0.55, 0.035, (0.08, 0.18, 0.58, 1.0)),
    "Ni": (0.68, (0.26, 0.72, 0.44, 1.0), 0.94, 0.10, 0.55, 0.035, (0.10, 0.42, 0.22, 1.0)),
    "Cu": (0.68, (0.86, 0.34, 0.16, 1.0), 0.95, 0.10, 0.50, 0.030, (0.56, 0.18, 0.06, 1.0)),
    "Zn": (0.72, (0.35, 0.54, 0.90, 1.0), 0.92, 0.10, 0.55, 0.030, (0.08, 0.22, 0.62, 1.0)),
    "Zr": (0.78, (0.26, 0.76, 0.78, 1.0), 0.92, 0.11, 0.55, 0.035, (0.08, 0.42, 0.46, 1.0)),
    "Pd": (0.72, (0.22, 0.46, 0.58, 1.0), 0.94, 0.09, 0.55, 0.030, (0.10, 0.28, 0.38, 1.0)),
    "Ag": (0.74, (0.82, 0.84, 0.88, 1.0), 0.98, 0.07, 0.45, 0.025, (0.32, 0.34, 0.40, 1.0)),
    "Pt": (0.74, (0.72, 0.74, 0.80, 1.0), 0.96, 0.08, 0.50, 0.030, (0.28, 0.30, 0.36, 1.0)),
    "Au": (0.76, (0.96, 0.66, 0.14, 1.0), 0.98, 0.08, 0.45, 0.025, (0.56, 0.36, 0.04, 1.0)),
}


# ---------------------------------------------------------------------------
# Stage 1: Structure extraction (ASE + NumPy, run in janus env)
# ---------------------------------------------------------------------------

COLOR_SCHEMES = ("studio", "jmol", "vesta", "cpk", "vmd", "pymol", "pastel")

COLOR_SCHEME_DESCRIPTIONS = {
    "studio": "Curated jewel-tone studio palette (default; Jmol fallback for rare elements)",
    "jmol":   "Classic Jmol 118-element scientific palette (via ASE)",
    "vesta":  "Official VESTA crystallography palette (via pymatgen, Jmol fallback >109)",
    "cpk":    "Classic Corey-Pauling-Koltun palette (via ASE)",
    "vmd":    "Classic VMD palette (cyan carbons, bright red oxygens, royal blue nitrogens)",
    "pymol":  "Classic PyMOL palette (signature green carbons, bright heteroatoms)",
    "pastel": "Soft publication-friendly pastel palette",
}

MATERIAL_PRESETS = ("shiny", "glossy", "satin", "matte", "metallic", "glass")

MATERIAL_ALIASES = {
    "plastic": "glossy",
    "ceramic": "satin",
    "chalk": "matte",
    "clay": "matte",
    "metal": "metallic",
    "crystal": "glass",
}

MATERIAL_DESCRIPTIONS = {
    "shiny":    "Mixed metallic metals + high-gloss clearcoated non-metals (default)",
    "glossy":   "High-gloss clearcoated plastic/lacquer finish (alias: plastic)",
    "satin":    "Soft semi-gloss ceramic finish (alias: ceramic)",
    "matte":    "Diffuse chalk/clay finish without sharp glare (aliases: chalk, clay)",
    "metallic": "Polished mirror-like metal finish on all elements (alias: metal)",
    "glass":    "Translucent Fresnel crystal/glass finish (alias: crystal)",
}

REPRESENTATION_STYLES = ("ball+stick", "stick", "wire", "cpk", "covalent", "ball+wire")
SELECTION_REPRESENTATION_STYLES = REPRESENTATION_STYLES + ("hidden",)

UI_THEME_NAMES = (
    "light",
    "dark",
    "high-contrast-light",
    "high-contrast-dark",
    "deuteranopia",
    "protanopia",
    "tritanopia",
    "achromatopsia",
)

UI_THEME_ALIASES = {
    "default": "light",
    "hc-light": "high-contrast-light",
    "high_contrast_light": "high-contrast-light",
    "hc": "high-contrast-dark",
    "high-contrast": "high-contrast-dark",
    "hc-dark": "high-contrast-dark",
    "high_contrast_dark": "high-contrast-dark",
    "deutan": "deuteranopia",
    "green-blind": "deuteranopia",
    "protan": "protanopia",
    "red-blind": "protanopia",
    "tritan": "tritanopia",
    "blue-yellow": "tritanopia",
    "mono": "achromatopsia",
    "monochrome": "achromatopsia",
    "grayscale": "achromatopsia",
    "greyscale": "achromatopsia",
}

REPRESENTATION_ALIASES = {
    "ball-and-stick": "ball+stick",
    "ball_and_stick": "ball+stick",
    "ball_stick": "ball+stick",
    "ballstick": "ball+stick",
    "bs": "ball+stick",
    "sticks": "stick",
    "licorice": "stick",
    "tube": "stick",
    "tubes": "stick",
    "wireframe": "wire",
    "line": "wire",
    "lines": "wire",
    "vdw": "cpk",
    "spacefill": "cpk",
    "space-filling": "cpk",
    "space_filling": "cpk",
    "spheres": "cpk",
    "cov": "covalent",
    "balls": "covalent",
    "ball-wire": "ball+wire",
    "ball_wire": "ball+wire",
}

REPRESENTATION_DESCRIPTIONS = {
    "ball+stick": "Spheres for atoms connected by cylindrical bonds (default)",
    "stick":      "Equal-radius bonds and joint spheres (aliases: licorice, tube)",
    "wire":       "Thin wireframe lines with matching joints (aliases: wireframe, line)",
    "cpk":        "Space-filling van der Waals spheres without bonds (aliases: vdw, spacefill)",
    "covalent":   "Covalent-radius spheres without bonds (aliases: cov, balls)",
    "ball+wire":  "Compact atom spheres connected by thin wire bonds",
}

REPRESENTATION_BOND_RADIUS = {
    "ball+stick": BOND_RADIUS,
    "stick": 0.17,
    "wire": 0.045,
    "cpk": 0.0,
    "covalent": 0.0,
    "ball+wire": 0.055,
}

# Fallback VESTA sRGB [0..1] colors if pymatgen is unavailable
VESTA_FALLBACK_SRGB: dict[str, tuple[float, float, float]] = {
    "H":  (1.000, 0.800, 0.800),
    "C":  (0.298, 0.298, 0.298),
    "N":  (0.690, 0.725, 0.902),
    "O":  (0.996, 0.012, 0.000),
    "F":  (0.690, 0.725, 0.902),
    "Si": (0.106, 0.231, 0.980),
    "P":  (0.753, 0.612, 0.761),
    "S":  (1.000, 0.980, 0.000),
    "Cl": (0.122, 0.941, 0.122),
    "Fe": (0.710, 0.443, 0.000),
    "Co": (0.000, 0.000, 0.686),
    "Ni": (0.722, 0.733, 0.741),
    "Cu": (0.133, 0.278, 0.863),
    "Zn": (0.561, 0.561, 0.506),
    "Zr": (0.000, 1.000, 0.000),
}

# Classic VMD sRGB [0..1] palette (Jmol fallback for unlisted elements)
VMD_SRGB: dict[str, tuple[float, float, float]] = {
    "H":  (0.96, 0.96, 0.96),
    "C":  (0.20, 0.78, 0.78),
    "N":  (0.14, 0.25, 0.88),
    "O":  (0.90, 0.08, 0.08),
    "F":  (0.40, 0.85, 0.55),
    "Si": (0.86, 0.70, 0.45),
    "P":  (0.76, 0.56, 0.34),
    "S":  (0.92, 0.82, 0.16),
    "Cl": (0.12, 0.78, 0.22),
    "Fe": (0.85, 0.42, 0.12),
    "Cu": (0.78, 0.42, 0.18),
    "Zn": (0.62, 0.64, 0.72),
    "Zr": (0.20, 0.76, 0.72),
}

# Classic PyMOL sRGB [0..1] palette (Jmol fallback for unlisted elements)
PYMOL_SRGB: dict[str, tuple[float, float, float]] = {
    "H":  (0.92, 0.92, 0.92),
    "C":  (0.20, 0.90, 0.20),
    "N":  (0.20, 0.35, 1.00),
    "O":  (1.00, 0.24, 0.24),
    "F":  (0.65, 0.95, 0.65),
    "Si": (0.92, 0.76, 0.60),
    "P":  (1.00, 0.50, 0.05),
    "S":  (0.92, 0.78, 0.24),
    "Cl": (0.12, 0.92, 0.12),
    "Br": (0.65, 0.16, 0.16),
    "I":  (0.55, 0.08, 0.65),
    "Fe": (0.88, 0.40, 0.20),
    "Cu": (0.78, 0.48, 0.20),
    "Zn": (0.49, 0.50, 0.69),
    "Zr": (0.58, 0.88, 0.88),
}

# Soft publication-friendly pastel sRGB [0..1] palette
PASTEL_SRGB: dict[str, tuple[float, float, float]] = {
    "H":  (0.93, 0.94, 0.96),
    "C":  (0.34, 0.38, 0.44),
    "N":  (0.42, 0.58, 0.88),
    "O":  (0.92, 0.42, 0.44),
    "F":  (0.56, 0.86, 0.62),
    "Si": (0.86, 0.72, 0.54),
    "P":  (0.94, 0.62, 0.40),
    "S":  (0.94, 0.84, 0.44),
    "Cl": (0.46, 0.82, 0.54),
    "Fe": (0.84, 0.52, 0.38),
    "Cu": (0.86, 0.58, 0.44),
    "Zn": (0.52, 0.66, 0.88),
    "Zr": (0.44, 0.80, 0.78),
}

NAMED_COLORS: dict[str, tuple[int, int, int]] = {
    "white": (255, 255, 255),
    "black": (0, 0, 0),
    "gray": (128, 128, 128),
    "grey": (128, 128, 128),
    "lightgray": (236, 239, 244),
    "light-gray": (236, 239, 244),
    "lightgrey": (236, 239, 244),
    "light-grey": (236, 239, 244),
    "darkgray": (36, 40, 48),
    "dark-gray": (36, 40, 48),
    "darkgrey": (36, 40, 48),
    "dark-grey": (36, 40, 48),
    "silver": (208, 212, 220),
    "cream": (250, 247, 240),
    "ivory": (252, 250, 242),
    "navy": (18, 26, 46),
    "slate": (30, 41, 59),
    "blue": (37, 99, 235),
    "red": (220, 38, 38),
    "green": (22, 163, 74),
    "yellow": (234, 179, 8),
    "orange": (234, 88, 12),
    "purple": (147, 51, 234),
    "cyan": (6, 182, 212),
    "pink": (236, 72, 153),
    "gold": (217, 164, 4),
}


def _srgb_to_linear(c: float) -> float:
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def _parse_rgb_color(spec: str) -> tuple[int, int, int]:
    """Parse a named colour, hex string (#RGB/#RRGGBB), or 'r,g,b' into (0..255) ints."""
    s = spec.strip().lower()
    if s in NAMED_COLORS:
        return NAMED_COLORS[s]
    if re.fullmatch(r"#?[0-9a-f]{3}", s):
        h = s.lstrip("#")
        return (int(h[0] * 2, 16), int(h[1] * 2, 16), int(h[2] * 2, 16))
    if re.fullmatch(r"#?[0-9a-f]{6}", s):
        h = s.lstrip("#")
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    if "," in s:
        parts = [p.strip() for p in s.split(",")]
        if len(parts) == 3:
            try:
                vals = [float(p) for p in parts]
            except ValueError as exc:
                raise ValueError(f"Invalid RGB colour: {spec!r}") from exc
            if all(0.0 <= v <= 1.0 for v in vals) and any("." in p for p in parts):
                return tuple(int(round(v * 255.0)) for v in vals)  # type: ignore[return-value]
            return tuple(max(0, min(255, int(round(v)))) for v in vals)  # type: ignore[return-value]
    raise ValueError(
        f"Unrecognised colour {spec!r}. Use a name ({', '.join(sorted(NAMED_COLORS))}), "
        f"'#RRGGBB', or 'r,g,b'."
    )


def _resolve_material_preset(name: str) -> str:
    key = name.strip().lower()
    if key in MATERIAL_PRESETS:
        return key
    if key in MATERIAL_ALIASES:
        return MATERIAL_ALIASES[key]
    all_names = list(MATERIAL_PRESETS) + sorted(MATERIAL_ALIASES)
    raise ValueError(f"Unknown material preset {name!r}. Choose from: {', '.join(all_names)}.")


def _resolve_representation(value: str) -> str:
    key = value.strip().lower()
    if key in REPRESENTATION_STYLES:
        return key
    if key in REPRESENTATION_ALIASES:
        return REPRESENTATION_ALIASES[key]
    all_names = list(REPRESENTATION_STYLES) + sorted(REPRESENTATION_ALIASES)
    raise ValueError(f"Unknown representation {value!r}. Choose from: {', '.join(all_names)}.")


def _resolve_selection_representation(value: str) -> str:
    key = value.strip().lower()
    if key in ("hidden", "hide", "invisible", "none", "off"):
        return "hidden"
    return _resolve_representation(value)


def _resolve_ui_theme_name(name: str) -> str:
    key = str(name).strip().lower()
    if key in UI_THEME_NAMES:
        return key
    if key in UI_THEME_ALIASES:
        return UI_THEME_ALIASES[key]
    all_names = list(UI_THEME_NAMES) + sorted(UI_THEME_ALIASES)
    raise ValueError(f"Unknown GUI theme {name!r}. Choose from: {', '.join(all_names)}.")


def _representation_bond_radius(representation: str) -> float:
    return float(REPRESENTATION_BOND_RADIUS[_resolve_representation(representation)])


def _parse_atom_color_overrides(specs: list[str] | None) -> dict[str, tuple[float, float, float]]:
    """Parse repeatable EL=COLOR strings into {Element: (lin_r, lin_g, lin_b)}."""
    overrides: dict[str, tuple[float, float, float]] = {}
    if not specs:
        return overrides
    for raw in specs:
        if "=" not in raw:
            raise ValueError(f"Invalid --atom-color entry {raw!r}; expected format EL=COLOR (e.g., Zn=#2563eb).")
        el_raw, col_raw = raw.split("=", 1)
        el = el_raw.strip().capitalize()
        if not el:
            raise ValueError(f"Missing element symbol in --atom-color {raw!r}.")
        r, g, b = _parse_rgb_color(col_raw)
        overrides[el] = (
            _srgb_to_linear(r / 255.0),
            _srgb_to_linear(g / 255.0),
            _srgb_to_linear(b / 255.0),
        )
    return overrides


def _load_vesta_colors() -> dict[str, tuple[float, float, float]]:
    """Return VESTA sRGB [0..1] colour map using pymatgen when available."""
    vesta = dict(VESTA_FALLBACK_SRGB)
    try:
        from pymatgen.vis.structure_vtk import EL_COLORS

        for sym, rgb255 in EL_COLORS.get("VESTA", {}).items():
            vesta[sym] = (rgb255[0] / 255.0, rgb255[1] / 255.0, rgb255[2] / 255.0)
    except Exception:
        pass
    return vesta


def _get_scheme_linear_rgb(
    sym: str,
    z: int,
    scheme: str,
    jmol_colors,
    cpk_colors,
    vesta_colors: dict[str, tuple[float, float, float]],
) -> tuple[float, float, float]:
    """Return (lin_r, lin_g, lin_b) for an element under the chosen colour scheme."""
    def _jmol_srgb() -> tuple[float, float, float]:
        if 0 < z < len(jmol_colors):
            return (float(jmol_colors[z][0]), float(jmol_colors[z][1]), float(jmol_colors[z][2]))
        return (0.55, 0.60, 0.68)

    if scheme == "studio":
        if sym in CURATED_ELEMENT_STYLES:
            bc = CURATED_ELEMENT_STYLES[sym][1]
            return (float(bc[0]), float(bc[1]), float(bc[2]))
        rgb = _jmol_srgb()
    elif scheme == "jmol":
        rgb = _jmol_srgb()
    elif scheme == "vesta":
        rgb = vesta_colors.get(sym) or _jmol_srgb()
    elif scheme == "cpk":
        if 0 < z < len(cpk_colors):
            rgb = (float(cpk_colors[z][0]), float(cpk_colors[z][1]), float(cpk_colors[z][2]))
        else:
            rgb = _jmol_srgb()
    elif scheme == "vmd":
        rgb = VMD_SRGB.get(sym) or _jmol_srgb()
    elif scheme == "pymol":
        rgb = PYMOL_SRGB.get(sym) or _jmol_srgb()
    elif scheme == "pastel":
        if sym in PASTEL_SRGB:
            rgb = PASTEL_SRGB[sym]
        else:
            jr, jg, jb = _jmol_srgb()
            t = 0.45
            rgb = (jr * (1 - t) + 0.94 * t, jg * (1 - t) + 0.94 * t, jb * (1 - t) + 0.95 * t)
    else:
        raise ValueError(f"Unknown colour scheme {scheme!r}. Choose from: {', '.join(COLOR_SCHEMES)}.")

    return (_srgb_to_linear(rgb[0]), _srgb_to_linear(rgb[1]), _srgb_to_linear(rgb[2]))


def _print_presets() -> None:
    print("Colour schemes (--color-scheme / --colors):")
    for name in COLOR_SCHEMES:
        print(f"  {name:<10} {COLOR_SCHEME_DESCRIPTIONS[name]}")
    print("\nMaterial presets (--material / --material-style):")
    for name in MATERIAL_PRESETS:
        print(f"  {name:<10} {MATERIAL_DESCRIPTIONS[name]}")
    print("\nRepresentations (--representation / --style / --rep):")
    for name in REPRESENTATION_STYLES:
        print(f"  {name:<11} {REPRESENTATION_DESCRIPTIONS[name]}")
    print("\nScene presets (--preset / --scene):")
    for name in SCENE_PRESETS:
        print(f"  {name:<15} {SCENE_PRESET_DESCRIPTIONS[name]}")
    print("\nLighting presets (--light-preset / --lighting):")
    for name, desc in LIGHT_PRESET_DESCRIPTIONS.items():
        print(f"  {name:<10} {desc}")
    print("\nProjection modes (--projection / --proj):")
    print("  orthographic  Parallel projection with no foreshortening (default; aliases: ortho, parallel)")
    print("  perspective   Perspective camera projection (alias: persp)")
    print("\nPer-element overrides:")
    print("  --atom-color EL=COLOR   (repeatable, e.g. --atom-color C=#222222 --atom-color Zn=blue)")


def _build_element_styles(
    symbols: list[str],
    color_scheme: str = "studio",
    material_preset: str = "shiny",
    atom_color_overrides: dict[str, tuple[float, float, float]] | None = None,
    representation: str = "ball+stick",
) -> dict[str, dict]:
    """Build Principled/Glass BSDF & Line Art SVG style definitions for each element."""
    import numpy as np
    from ase.data import atomic_numbers, covalent_radii, vdw_radii
    from ase.data.colors import cpk_colors, jmol_colors

    try:
        from ase.data.vdw_alvarez import vdw_radii as vdw_radii_alvarez
    except Exception:
        vdw_radii_alvarez = None

    rep = _resolve_representation(representation)
    overrides = atom_color_overrides or {}
    vesta_colors = _load_vesta_colors() if color_scheme == "vesta" else {}

    styles: dict[str, dict] = {}
    for sym in sorted(set(symbols)):
        is_metal = sym not in NON_METALS
        z = atomic_numbers.get(sym, 0)
        r_cov = float(covalent_radii[z]) if z > 0 else 0.0

        # Radius
        if sym in CURATED_ELEMENT_STYLES:
            base_rad = float(CURATED_ELEMENT_STYLES[sym][0])
        else:
            base_rad = float(np.clip(0.58 * r_cov, 0.28, 0.85)) if r_cov > 0 else 0.50

        if rep == "ball+stick":
            rad = base_rad
        elif rep == "ball+wire":
            rad = max(0.18, 0.60 * base_rad)
        elif rep == "stick":
            rad = float(REPRESENTATION_BOND_RADIUS["stick"])
        elif rep == "wire":
            rad = float(REPRESENTATION_BOND_RADIUS["wire"])
        elif rep == "cpk":
            r_vdw = float(vdw_radii[z]) if z > 0 and z < len(vdw_radii) else float("nan")
            if not (math.isfinite(r_vdw) and r_vdw > 0.0) and vdw_radii_alvarez is not None and z > 0 and z < len(vdw_radii_alvarez):
                r_vdw = float(vdw_radii_alvarez[z])
            if math.isfinite(r_vdw) and r_vdw > 0.0:
                rad = r_vdw
            else:
                rad = max(1.55 * r_cov, 1.50) if r_cov > 0.0 else 1.70
        elif rep == "covalent":
            rad = r_cov if r_cov > 0.0 else 0.75
        else:
            rad = base_rad

        # Base colour (linear RGB)
        overridden = sym in overrides
        if overridden:
            lin_rgb = overrides[sym]
        else:
            lin_rgb = _get_scheme_linear_rgb(sym, z, color_scheme, jmol_colors, cpk_colors, vesta_colors)
        base_rgba = (lin_rgb[0], lin_rgb[1], lin_rgb[2], 1.0)

        # SVG stroke colour (keep curated dark SVG tones for un-overridden studio scheme)
        if color_scheme == "studio" and not overridden and sym in CURATED_ELEMENT_STYLES:
            svg_rgba = CURATED_ELEMENT_STYLES[sym][6]
        else:
            lum = 0.2126 * lin_rgb[0] + 0.7152 * lin_rgb[1] + 0.0722 * lin_rgb[2]
            if lum > 0.55:
                scale = 0.35
            elif lum > 0.35:
                scale = 0.58
            else:
                scale = 0.85
            svg_rgba = (lin_rgb[0] * scale, lin_rgb[1] * scale, lin_rgb[2] * scale, 1.0)

        # Material finish parameters
        shader = "principled"
        spec_ior = 0.80
        coat_ior = 1.60 if not is_metal else 1.50

        if material_preset == "shiny":
            if sym in CURATED_ELEMENT_STYLES:
                _, _, metallic, roughness, coat_w, coat_r, _ = CURATED_ELEMENT_STYLES[sym]
            elif is_metal:
                metallic, roughness, coat_w, coat_r = 0.90, 0.10, 0.50, 0.030
            else:
                metallic, roughness, coat_w, coat_r = 0.10, 0.09, 0.98, 0.025
        elif material_preset == "glossy":
            metallic, roughness, spec_ior, coat_w, coat_r, coat_ior = 0.0, 0.08, 0.85, 1.0, 0.020, 1.60
        elif material_preset == "satin":
            metallic, roughness, spec_ior, coat_w, coat_r, coat_ior = 0.04, 0.28, 0.55, 0.30, 0.120, 1.50
        elif material_preset == "matte":
            metallic, roughness, spec_ior, coat_w, coat_r, coat_ior = 0.0, 0.78, 0.20, 0.0, 0.500, 1.45
        elif material_preset == "metallic":
            metallic, roughness, spec_ior, coat_w, coat_r, coat_ior = 0.95, 0.10, 0.80, 0.40, 0.030, 1.50
        elif material_preset == "glass":
            shader = "glass"
            metallic, roughness, spec_ior, coat_w, coat_r, coat_ior = 0.05, 0.04, 0.85, 1.0, 0.020, 1.52
        else:
            raise ValueError(f"Unknown material preset {material_preset!r}.")

        styles[sym] = {
            "radius": float(rad),
            "base_color": [float(x) for x in base_rgba],
            "shader": shader,
            "metallic": float(metallic),
            "roughness": float(roughness),
            "specular_ior_level": float(spec_ior),
            "coat_weight": float(coat_w),
            "coat_roughness": float(coat_r),
            "coat_ior": float(coat_ior),
            "svg_color": [float(x) for x in svg_rgba],
            "is_metal": bool(is_metal),
        }
    return styles


def _rotation_matrix_xyz(rx_deg: float, ry_deg: float, rz_deg: float):
    """Return a 3x3 right-handed rotation matrix R = Rz @ Ry @ Rx (angles in degrees)."""
    import numpy as np

    rx, ry, rz = np.deg2rad([rx_deg, ry_deg, rz_deg])
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)

    mat_x = np.array([[1.0, 0.0, 0.0], [0.0, cx, -sx], [0.0, sx, cx]], dtype=float)
    mat_y = np.array([[cy, 0.0, sy], [0.0, 1.0, 0.0], [-sy, 0.0, cy]], dtype=float)
    mat_z = np.array([[cz, -sz, 0.0], [sz, cz, 0.0], [0.0, 0.0, 1.0]], dtype=float)
    return mat_z @ mat_y @ mat_x


ORIENTATION_PRESETS = ("3/4", "a", "b", "c", "a*", "b*", "c*")

ORIENTATION_ALIASES = {
    "three-quarter": "3/4",
    "three_quarter": "3/4",
    "a-axis": "a",
    "b-axis": "b",
    "c-axis": "c",
    "a-star": "a*",
    "astar": "a*",
    "a*": "a*",
    "b-star": "b*",
    "bstar": "b*",
    "b*": "b*",
    "c-star": "c*",
    "cstar": "c*",
    "c*": "c*",
}


def _resolve_orientation(name: str) -> str:
    key = str(name).strip().lower()
    if key in ORIENTATION_PRESETS:
        return key
    if key in ORIENTATION_ALIASES:
        return ORIENTATION_ALIASES[key]
    raise ValueError(
        f"Unknown orientation {name!r}. Choose from: {', '.join(ORIENTATION_PRESETS)}."
    )


def _rotation_matrix_to_euler_xyz(rot_mat) -> tuple[float, float, float]:
    """Extract (rx, ry, rz) degrees matching R = Rz @ Ry @ Rx."""
    import numpy as np

    r = np.asarray(rot_mat, dtype=float)
    sy = float(np.clip(-r[2, 0], -1.0, 1.0))
    ry = math.asin(sy)
    cy = math.cos(ry)
    if abs(cy) > 1e-6:
        rx = math.atan2(float(r[2, 1]), float(r[2, 2]))
        rz = math.atan2(float(r[1, 0]), float(r[0, 0]))
    else:
        rz = 0.0
        rx = math.atan2(float(-r[1, 2]), float(r[1, 1]))
    return (
        round(math.degrees(rx), 2),
        round(math.degrees(ry), 2),
        round(math.degrees(rz), 2),
    )


def _compute_orientation_euler(cell, orientation: str) -> tuple[float, float, float]:
    """Compute (rx, ry, rz) degrees for 3/4, a, b, c, a*, b*, or c*.

    Uses real lattice vectors (a, b, c) or reciprocal plane normals (a*, b*, c*)
    when a valid 3D cell is provided; falls back to Cartesian X, Y, Z otherwise.
    """
    import numpy as np

    key = _resolve_orientation(orientation)
    if key == "3/4":
        return (22.0, -32.0, 0.0)

    arr = np.asarray(cell, dtype=float).reshape(3, 3) if cell is not None else np.eye(3, dtype=float)
    if abs(float(np.linalg.det(arr))) < 1e-6:
        arr = np.eye(3, dtype=float)

    a_vec, b_vec, c_vec = arr[0], arr[1], arr[2]

    def _unit(v):
        n = float(np.linalg.norm(v))
        if n < 1e-12:
            return np.array([0.0, 0.0, 1.0], dtype=float)
        return v / n

    if key == "a":
        n_vec, up_pref, up_alt = a_vec, b_vec, c_vec
    elif key == "b":
        n_vec, up_pref, up_alt = b_vec, c_vec, a_vec
    elif key == "c":
        n_vec, up_pref, up_alt = c_vec, b_vec, a_vec
    elif key == "a*":
        n_vec, up_pref, up_alt = np.cross(b_vec, c_vec), b_vec, c_vec
    elif key == "b*":
        n_vec, up_pref, up_alt = np.cross(c_vec, a_vec), c_vec, a_vec
    else:  # "c*"
        n_vec, up_pref, up_alt = np.cross(a_vec, b_vec), b_vec, a_vec

    z_hat = _unit(n_vec)
    u_proj = up_pref - float(np.dot(up_pref, z_hat)) * z_hat
    if float(np.linalg.norm(u_proj)) < 1e-6:
        u_proj = up_alt - float(np.dot(up_alt, z_hat)) * z_hat
    y_hat = _unit(u_proj)
    x_hat = _unit(np.cross(y_hat, z_hat))

    rot_mat = np.vstack([x_hat, y_hat, z_hat])
    return _rotation_matrix_to_euler_xyz(rot_mat)


VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".gif"}


def _parse_frame_index(frame_spec: Optional[str]) -> int | str:
    """Parse --frame into an ASE index (':' for all, int for single, slice str)."""
    if frame_spec is None:
        return ":"
    s = str(frame_spec).strip()
    if not s or s == ":":
        return ":"
    if re.fullmatch(r"[+-]?\d+", s):
        return int(s)
    if ":" in s:
        return s
    raise ValueError(
        f"Invalid --frame specification {frame_spec!r}. Use an integer (e.g. 0, 3, -1) "
        "or an ASE slice (e.g. 0:20, ::2)."
    )


def _extract_frame_raw(
    atoms,
    repeat: tuple[int, int, int] | None = None,
    bond_scale: float = 1.20,
    boundary_mode: str = "vesta",
) -> dict:
    """Expand boundary atoms for one ASE Atoms frame (before centering/rotation/bonding)."""
    import numpy as np
    from ase.data import covalent_radii
    from ase.neighborlist import neighbor_list

    atoms = atoms.copy()
    if repeat is not None and any(atoms.pbc):
        atoms = atoms.repeat(repeat)

    pbc = np.array(atoms.pbc, dtype=bool)
    cell = np.array(atoms.get_cell(), dtype=float)
    has_cell = bool(np.any(pbc)) and abs(float(np.linalg.det(cell))) > 1e-6

    # Wrap periodic coordinates into [0, 1) in vesta mode so atoms at 1.000
    # duplicate cleanly onto boundary faces rather than shifting out to 2.000.
    if has_cell and boundary_mode == "vesta":
        atoms.wrap(eps=1e-5)

    symbols = atoms.get_chemical_symbols()
    numbers = atoms.get_atomic_numbers()
    cell = np.array(atoms.get_cell(), dtype=float)
    positions = np.array(atoms.get_positions(), dtype=float)
    n_atoms = len(atoms)

    per_atom_cutoffs = np.array([bond_scale * max(float(covalent_radii[z]), 0.30) for z in numbers], dtype=float)
    idx_i, idx_j, dists, shifts = neighbor_list("ijdS", atoms, per_atom_cutoffs)

    # Identify metals coordinated to non-metals (e.g., Zn in Zn4O, Zr in Zr6O8).
    # Suppress spurious M-M sticks in such coordinated clusters while preserving
    # real M-M bonds in pure metals/alloys.
    metal_has_ligand: set[int] = set()
    for a, b, d in zip(idx_i, idx_j, dists):
        a_i, b_i, d_f = int(a), int(b), float(d)
        if d_f > 1e-4 and symbols[a_i] not in NON_METALS and symbols[b_i] in NON_METALS:
            metal_has_ligand.add(a_i)

    adj: list[list[tuple[int, float, tuple[int, int, int]]]] = [[] for _ in range(n_atoms)]
    for a, b, d, s in zip(idx_i, idx_j, dists, shifts):
        a = int(a)
        b = int(b)
        d = float(d)
        if d <= 1e-4:
            continue
        if symbols[a] not in NON_METALS and symbols[b] not in NON_METALS:
            if a in metal_has_ligand or b in metal_has_ligand:
                continue
        adj[a].append((b, d, (int(s[0]), int(s[1]), int(s[2]))))

    visited: set[tuple[int, tuple[int, int, int]]] = {(k, (0, 0, 0)) for k in range(n_atoms)}
    node_order: list[tuple[int, tuple[int, int, int]]] = [(k, (0, 0, 0)) for k in range(n_atoms)]

    if has_cell and boundary_mode in ("vesta", "complete"):
        # Step 1: complete boundary faces/edges/corners for symmetric unit cells
        frac = atoms.get_scaled_positions(wrap=(boundary_mode != "vesta"))
        tol = 0.01 if boundary_mode == "vesta" else 1e-3
        for k in range(n_atoms):
            axis_opts: list[tuple[int, ...]] = []
            for ax in range(3):
                if pbc[ax] and float(frac[k, ax]) <= tol:
                    axis_opts.append((0, 1))
                elif pbc[ax] and float(frac[k, ax]) >= 1.0 - tol:
                    axis_opts.append((0, -1))
                else:
                    axis_opts.append((0,))
            for shift in itertools.product(*axis_opts):
                if shift == (0, 0, 0):
                    continue
                key = (k, shift)
                if key not in visited:
                    visited.add(key)
                    node_order.append(key)

        if boundary_mode == "vesta":
            # Step 2: 1-hop metal -> non-metal coordination shell completion
            #         (completes ZnO4 / ZrO8 clusters at unit-cell faces/edges/corners)
            for cur_idx, cur_shift in list(node_order):
                if symbols[cur_idx] not in NON_METALS:
                    for nbr_idx, _, rel_shift in adj[cur_idx]:
                        if symbols[nbr_idx] in NON_METALS:
                            new_shift = (
                                cur_shift[0] + rel_shift[0],
                                cur_shift[1] + rel_shift[1],
                                cur_shift[2] + rel_shift[2],
                            )
                            key = (nbr_idx, new_shift)
                            if key not in visited:
                                visited.add(key)
                                node_order.append(key)

            # Step 3: per-component finite non-metal molecule/linker completion
            #         Continues organic linkers (e.g. BDC) and guest molecules (e.g. paracetamol)
            #         across PBC without expanding infinite covalent networks (Si, diamond, zeolites).
            max_hops = 30
            max_component_atoms = 300
            expanded_nm: set[tuple[int, tuple[int, int, int]]] = set()
            seed_nonmetals = [(idx, sh) for idx, sh in node_order if symbols[idx] in NON_METALS]

            for seed in seed_nonmetals:
                if seed in expanded_nm:
                    continue
                comp_visited: set[tuple[int, tuple[int, int, int]]] = {seed}
                comp_new: list[tuple[int, tuple[int, int, int]]] = []
                queue = deque([(seed[0], seed[1], 0)])
                is_infinite = False

                while queue:
                    ci, csh, hop = queue.popleft()
                    if hop >= max_hops or len(comp_visited) > max_component_atoms:
                        is_infinite = True
                        break
                    for nbr_idx, _, rel_shift in adj[ci]:
                        if symbols[nbr_idx] not in NON_METALS:
                            continue
                        nsh = (
                            csh[0] + rel_shift[0],
                            csh[1] + rel_shift[1],
                            csh[2] + rel_shift[2],
                        )
                        nkey = (nbr_idx, nsh)
                        if nkey not in comp_visited:
                            comp_visited.add(nkey)
                            if nkey not in visited:
                                comp_new.append(nkey)
                            queue.append((nbr_idx, nsh, hop + 1))

                expanded_nm.update(comp_visited)
                if not is_infinite:
                    for nkey in comp_new:
                        if nkey not in visited:
                            visited.add(nkey)
                            node_order.append(nkey)

            # Step 4: enclosed metal coordination-center closure
            #         Matches VESTA: include any outside metal atom whose full
            #         crystal-bonded non-metal ligand shell is already present
            #         (e.g. the 6 outer apex Zr atoms on face-centered Zr6O8
            #         octahedra in UiO-66). Single-pass so infinite solids stay bounded.
            candidate_metals: set[tuple[int, tuple[int, int, int]]] = set()
            for cur_idx, cur_shift in node_order:
                if symbols[cur_idx] in NON_METALS:
                    for nbr_idx, _, rel_shift in adj[cur_idx]:
                        if symbols[nbr_idx] not in NON_METALS:
                            m_shift = (
                                cur_shift[0] + rel_shift[0],
                                cur_shift[1] + rel_shift[1],
                                cur_shift[2] + rel_shift[2],
                            )
                            m_key = (nbr_idx, m_shift)
                            if m_key not in visited:
                                candidate_metals.add(m_key)

            for m_idx, m_shift in sorted(candidate_metals):
                ligand_keys = [
                    (
                        nbr_idx,
                        (
                            m_shift[0] + rel_shift[0],
                            m_shift[1] + rel_shift[1],
                            m_shift[2] + rel_shift[2],
                        ),
                    )
                    for nbr_idx, _, rel_shift in adj[m_idx]
                    if symbols[nbr_idx] in NON_METALS
                ]
                if ligand_keys and all(lk in visited for lk in ligand_keys):
                    m_key = (m_idx, m_shift)
                    if m_key not in visited:
                        visited.add(m_key)
                        node_order.append(m_key)
        else:
            # Compact 'complete' mode: bounded 2-hop aromatic/organic ring completion
            max_hops = 2
            queue = deque([(k, (0, 0, 0), 0) for k in range(n_atoms)])
            while queue:
                cur_idx, cur_shift, hop = queue.popleft()
                if hop >= max_hops:
                    continue
                cur_sym = symbols[cur_idx]
                if cur_sym not in ORGANIC_RING_ELEMENTS:
                    continue
                for nbr_idx, d, rel_shift in adj[cur_idx]:
                    nbr_sym = symbols[nbr_idx]
                    is_ring_backbone = nbr_sym in ORGANIC_RING_ELEMENTS and d <= 1.48
                    is_ring_h = nbr_sym == "H" and d <= 1.25
                    if not (is_ring_backbone or is_ring_h):
                        continue
                    new_shift = (
                        cur_shift[0] + rel_shift[0],
                        cur_shift[1] + rel_shift[1],
                        cur_shift[2] + rel_shift[2],
                    )
                    key = (nbr_idx, new_shift)
                    if key not in visited:
                        visited.add(key)
                        node_order.append(key)
                        if is_ring_backbone:
                            queue.append((nbr_idx, new_shift, hop + 1))

    # Build expanded atom list with near-coincident Cartesian safety deduplication
    expanded_symbols: list[str] = []
    expanded_cutoffs: list[float] = []
    expanded_positions: list[np.ndarray] = []
    expanded_home_indices: list[int] = []
    expanded_is_boundary: list[bool] = []
    seen_coords: set[tuple[int, int, int]] = set()
    for atom_idx, shift in node_order:
        shift_vec = shift[0] * cell[0] + shift[1] * cell[1] + shift[2] * cell[2]
        pos = positions[atom_idx] + shift_vec
        coord_key = (
            int(round(float(pos[0]) * 1000.0)),
            int(round(float(pos[1]) * 1000.0)),
            int(round(float(pos[2]) * 1000.0)),
        )
        if coord_key in seen_coords:
            continue
        seen_coords.add(coord_key)
        expanded_symbols.append(symbols[atom_idx])
        expanded_cutoffs.append(float(per_atom_cutoffs[atom_idx]))
        expanded_positions.append(pos)
        expanded_home_indices.append(atom_idx)
        expanded_is_boundary.append(shift != (0, 0, 0))

    return {
        "n_home": n_atoms,
        "has_cell": has_cell,
        "cell": cell,
        "symbols": expanded_symbols,
        "cutoffs": np.array(expanded_cutoffs, dtype=float),
        "raw_pos": np.vstack(expanded_positions),
        "home_indices": expanded_home_indices,
        "is_boundary": expanded_is_boundary,
        "metal_has_ligand": metal_has_ligand,
    }


def extract_trajectory(
    input_path: Path,
    frame_spec: Optional[str] = None,
    repeat: tuple[int, int, int] | None = None,
    bond_scale: float = 1.20,
    boundary_mode: str = "vesta",
    color_scheme: str = "studio",
    material_preset: str = "shiny",
    atom_color_overrides: dict[str, tuple[float, float, float]] | None = None,
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    representation: str = "ball+stick",
    selections: list[Any] | None = None,
    translation: tuple[float, float, float] = (0.0, 0.0, 0.0),
    structure_ops: list[Any] | None = None,
) -> dict:
    """Read one or more frames from any CIF, EXTXYZ, or XYZ file for Blender."""
    import numpy as np
    from ase.io import read as ase_read

    rep = _resolve_representation(representation)
    bond_radius = _representation_bond_radius(rep)

    ase_index = _parse_frame_index(frame_spec)
    loaded = ase_read(str(input_path), index=ase_index)
    atoms_list = loaded if isinstance(loaded, list) else [loaded]
    if not atoms_list:
        raise ValueError(f"No structures found in {input_path} for frame={frame_spec!r}.")
    for i, at in enumerate(atoms_list):
        if len(at) == 0:
            raise ValueError(f"Structure in {input_path} (frame {i}) contains zero atoms.")

    enabled_ops = [
        op for op in (structure_ops or [])
        if (op.enabled if hasattr(op, "enabled") else (op.get("enabled", True) if isinstance(op, dict) else True))
    ]
    if enabled_ops:
        if len(atoms_list) > 1:
            raise ValueError(
                "Structure editing currently supports single-frame structures "
                "(pass --frame N to select one frame)."
            )
        from render_atoms.structure_edit import apply_structure_ops

        base_at = atoms_list[0].copy()
        if repeat is not None and any(base_at.pbc):
            base_at = base_at.repeat(repeat)
        edited_at = apply_structure_ops(base_at, enabled_ops, bond_scale=bond_scale)["atoms"]
        raw_frames = [
            _extract_frame_raw(
                edited_at,
                repeat=None,
                bond_scale=bond_scale,
                boundary_mode=boundary_mode,
            )
        ]
    else:
        raw_frames = [
            _extract_frame_raw(at, repeat=repeat, bond_scale=bond_scale, boundary_mode=boundary_mode)
            for at in atoms_list
        ]

    # Global element styles across all frames
    all_symbols: list[str] = []
    for rf in raw_frames:
        all_symbols.extend(rf["symbols"])
    element_styles = _build_element_styles(
        all_symbols,
        color_scheme=color_scheme,
        material_preset=material_preset,
        atom_color_overrides=atom_color_overrides,
        representation=rep,
    )

    # Consistent centering across frames:
    # - Periodic frames center at their unit-cell midpoint.
    # - Non-periodic frames share ONE global bounding-box center to avoid camera jitter.
    non_periodic_frames = [rf for rf in raw_frames if not rf["has_cell"]]
    global_nonp_center = None
    if non_periodic_frames:
        gmin = np.min(np.vstack([rf["raw_pos"].min(axis=0) for rf in non_periodic_frames]), axis=0)
        gmax = np.max(np.vstack([rf["raw_pos"].max(axis=0) for rf in non_periodic_frames]), axis=0)
        global_nonp_center = 0.5 * (gmin + gmax)

    rx_deg, ry_deg, rz_deg = (float(rotation_deg[0]), float(rotation_deg[1]), float(rotation_deg[2]))
    has_rot = any(abs(a) > 1e-12 for a in (rx_deg, ry_deg, rz_deg))
    rot_mat = _rotation_matrix_xyz(rx_deg, ry_deg, rz_deg) if has_rot else None

    corners_frac = np.array(
        [
            [0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0],
            [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1],
        ],
        dtype=float,
    )
    unit_cell_edges = [
        [0, 1], [1, 2], [2, 3], [3, 0],
        [4, 5], [5, 6], [6, 7], [7, 4],
        [0, 4], [1, 5], [2, 6], [3, 7],
    ]

    frames_out: list[dict] = []
    global_bbox_r = 1.0
    has_selections = bool(selections)
    global_style_table: dict[str, dict] = {}
    global_style_key_to_id: dict[tuple[Any, ...], str] = {}

    for idx, rf in enumerate(raw_frames):
        cell = rf["cell"]
        if rf["has_cell"]:
            center = 0.5 * (cell[0] + cell[1] + cell[2])
            cell_corners = corners_frac @ cell - center
            cell_edges = unit_cell_edges
        else:
            center = global_nonp_center if global_nonp_center is not None else np.zeros(3)
            cell_corners = np.zeros((0, 3), dtype=float)
            cell_edges = []

        pos_arr = rf["raw_pos"] - center
        if rot_mat is not None:
            pos_arr = pos_arr @ rot_mat.T
            if len(cell_corners):
                cell_corners = cell_corners @ rot_mat.T
        tx, ty, tz = (float(translation[0]), float(translation[1]), float(translation[2]))
        if abs(tx) > 1e-12 or abs(ty) > 1e-12 or abs(tz) > 1e-12:
            t_vec = np.array([tx, ty, tz], dtype=float)
            pos_arr = pos_arr + t_vec
            if len(cell_corners):
                cell_corners = cell_corners + t_vec

        syms = rf["symbols"]
        cut_arr = rf["cutoffs"]
        home_indices = rf["home_indices"]
        metal_has_ligand = rf["metal_has_ligand"]
        n_expanded = len(syms)
        bonds: list[dict] = []
        if n_expanded > 1:
            max_cut = float(2.0 * cut_arr.max())
            try:
                from scipy.spatial import cKDTree

                tree = cKDTree(pos_arr)
                candidate_pairs = sorted(tree.query_pairs(r=max_cut))
            except Exception:
                diff = pos_arr[:, None, :] - pos_arr[None, :, :]
                dist_mat = np.linalg.norm(diff, axis=-1)
                upper = np.triu(np.ones((n_expanded, n_expanded), dtype=bool), k=1)
                pi, pj = np.where(upper & (dist_mat > 1e-4) & (dist_mat <= max_cut))
                candidate_pairs = list(zip(pi.tolist(), pj.tolist()))

            for a, b in candidate_pairs:
                dist = float(np.linalg.norm(pos_arr[a] - pos_arr[b]))
                if dist <= 1e-4 or dist > float(cut_arr[a] + cut_arr[b]):
                    continue
                if syms[a] not in NON_METALS and syms[b] not in NON_METALS:
                    if home_indices[a] in metal_has_ligand or home_indices[b] in metal_has_ligand:
                        continue
                bonds.append({"i": a, "j": b, "sym_i": syms[a], "sym_j": syms[b]})

        atoms_frame = [
            {"symbol": sym, "pos": [float(c) for c in pos]}
            for sym, pos in zip(syms, pos_arr)
        ]
        bonds_frame = bonds

        if has_selections:
            from render_atoms.selections import resolve_frame_styles

            resolved = resolve_frame_styles(
                atoms=atoms_frame,
                bonds=bonds_frame,
                home_indices=home_indices,
                n_home=rf["n_home"],
                base_color_scheme=color_scheme,
                base_material=material_preset,
                base_representation=rep,
                base_atom_color_overrides=atom_color_overrides,
                selections=selections or [],
                non_metals=NON_METALS,
            )
            # Remap local style_ids into global_style_table
            local_to_global: dict[str, str] = {}
            for local_sid, entry in resolved["style_table"].items():
                skey = (
                    entry.get("symbol"),
                    entry.get("representation"),
                    entry.get("material_preset"),
                    tuple(round(float(x), 5) for x in entry.get("base_color", ())),
                    round(float(entry.get("radius", 0.5)), 5),
                    round(float(entry.get("opacity", 1.0)), 4),
                    entry.get("shader"),
                )
                gsid = global_style_key_to_id.get(skey)
                if gsid is None:
                    gsid = f"s{len(global_style_table)}"
                    global_style_key_to_id[skey] = gsid
                    global_style_table[gsid] = dict(entry)
                local_to_global[local_sid] = gsid

            atoms_frame = [
                {
                    "symbol": a["symbol"],
                    "pos": a["pos"],
                    "style_id": local_to_global[a["style_id"]],
                }
                for a in resolved["atoms"]
            ]
            bonds_frame = [
                {
                    **b,
                    "style_i": local_to_global[b["style_i"]],
                    "style_j": local_to_global[b["style_j"]],
                }
                for b in resolved["bonds"]
            ]
            polyhedra_frame = [
                {
                    **p,
                    "style_id": local_to_global[p["style_id"]],
                }
                for p in resolved.get("polyhedra", [])
            ]
            if atoms_frame:
                vis_pos = np.array([a["pos"] for a in atoms_frame], dtype=float)
                vis_r = np.array([global_style_table[a["style_id"]]["radius"] for a in atoms_frame], dtype=float)
                max_atom_r = float(np.max(np.linalg.norm(vis_pos, axis=1) + vis_r))
            else:
                max_atom_r = 1.0
        else:
            polyhedra_frame = []
            atom_radii_arr = np.array([element_styles[s]["radius"] for s in syms], dtype=float)
            max_atom_r = float(np.max(np.linalg.norm(pos_arr, axis=1) + atom_radii_arr))

        max_cell_r = float(np.max(np.linalg.norm(cell_corners, axis=1))) if len(cell_corners) else 0.0
        global_bbox_r = max(global_bbox_r, max_atom_r, max_cell_r)

        counts: dict[str, int] = {}
        for a in atoms_frame:
            s = a["symbol"]
            counts[s] = counts.get(s, 0) + 1

        frames_out.append({
            "frame_index": idx,
            "has_cell": rf["has_cell"],
            "home_atom_count": rf["n_home"],
            "element_counts": counts,
            "atoms": atoms_frame,
            "bonds": bonds_frame,
            "polyhedra": polyhedra_frame,
            "cell_corners": [[float(c) for c in pt] for pt in cell_corners],
            "cell_edges": cell_edges,
        })

    is_traj = len(frames_out) > 1
    first = frames_out[0]
    cell_info = "periodic" if first["has_cell"] else "non-periodic"
    rot_info = f", rot=({rx_deg:g}, {ry_deg:g}, {rz_deg:g}) deg" if has_rot else ""
    rep_info = f", rep={rep}" if rep != "ball+stick" else ""
    if is_traj:
        print(
            f"Extracted {input_path.name} ({len(frames_out)} frames, {cell_info}, "
            f"colors={color_scheme}, material={material_preset}{rep_info}{rot_info}): "
            f"frame0={len(first['atoms'])} atoms {first['element_counts']}, "
            f"{len(first['bonds'])} bonds, global_bbox_radius={global_bbox_r:.2f} A"
        )
    else:
        print(
            f"Extracted {input_path.name} (frame {frame_spec if frame_spec is not None else 0}, "
            f"{cell_info}, colors={color_scheme}, material={material_preset}{rep_info}{rot_info}): "
            f"{len(first['atoms'])} atoms {first['element_counts']} "
            f"(home cell: {first['home_atom_count']}, added boundary: {len(first['atoms']) - first['home_atom_count']}), "
            f"{len(first['bonds'])} bonds, bbox_radius={global_bbox_r:.2f} A"
        )

    payload = {
        "source_file": str(input_path),
        "is_trajectory": is_traj,
        "num_frames": len(frames_out),
        "frame_spec": frame_spec,
        "boundary_mode": boundary_mode,
        "color_scheme": color_scheme,
        "material_preset": material_preset,
        "representation": rep,
        "bond_radius": bond_radius,
        "rotation_deg": [rx_deg, ry_deg, rz_deg],
        "element_styles": element_styles,
        "bbox_radius": global_bbox_r,
        "frames": frames_out,
    }
    if global_style_table:
        payload["style_table"] = global_style_table
    # Preserve top-level single-frame keys for backward compatibility
    if not is_traj:
        payload.update({
            "frame_index": first["frame_index"],
            "has_cell": first["has_cell"],
            "home_atom_count": first["home_atom_count"],
            "element_counts": first["element_counts"],
            "atoms": first["atoms"],
            "bonds": first["bonds"],
            "polyhedra": first["polyhedra"],
            "cell_corners": first["cell_corners"],
            "cell_edges": first["cell_edges"],
        })
    return payload


def _parse_bg_color(spec: str) -> dict:
    """Parse background specification into a JSON-serializable dict."""
    s = spec.strip().lower()
    if s in ("transparent", "none"):
        return {"mode": "transparent", "rgb": None, "hex": None, "linear": None}
    if s in ("studio", "dark"):
        return {"mode": "studio", "rgb": None, "hex": None, "linear": None}

    try:
        r, g, b = _parse_rgb_color(spec)
    except ValueError as exc:
        raise ValueError(
            f"Unrecognised background colour {spec!r}. Use a name "
            f"({', '.join(sorted(NAMED_COLORS))}), 'studio', 'transparent', "
            f"'#RRGGBB', or 'r,g,b'."
        ) from exc

    return {
        "mode": "solid",
        "rgb": [r, g, b],
        "hex": f"#{r:02x}{g:02x}{b:02x}",
        "linear": [_srgb_to_linear(r / 255.0), _srgb_to_linear(g / 255.0), _srgb_to_linear(b / 255.0), 1.0],
    }


def _composite_solid_background(png_path: str, rgb: list[int]) -> None:
    """Composite a transparent RGBA Cycles PNG onto an exact sRGB solid background."""
    from PIL import Image

    path = Path(png_path)
    with Image.open(path) as img:
        rgba = img.convert("RGBA")
        canvas = Image.new("RGBA", rgba.size, (rgb[0], rgb[1], rgb[2], 255))
        composited = Image.alpha_composite(canvas, rgba).convert("RGB")
        composited.save(path, format="PNG")


def _encode_film(frames_dir: Path, film_out: Path, fps: float, ffmpeg_exe: str) -> None:
    """Encode frame_%04d.png inside frames_dir into a video or animated GIF."""
    suffix = film_out.suffix.lower()
    film_out.parent.mkdir(parents=True, exist_ok=True)
    input_pattern = str(frames_dir / "frame_%04d.png")

    if Path(ffmpeg_exe).exists():
        if suffix == ".gif":
            cmd = [
                ffmpeg_exe,
                "-y",
                "-framerate",
                f"{fps:g}",
                "-i",
                input_pattern,
                "-vf",
                "split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse",
                str(film_out),
            ]
        elif suffix == ".webm":
            cmd = [
                ffmpeg_exe,
                "-y",
                "-framerate",
                f"{fps:g}",
                "-i",
                input_pattern,
                "-c:v",
                "libvpx",
                "-crf",
                "10",
                "-b:v",
                "2M",
                str(film_out),
            ]
        else:
            cmd = [
                ffmpeg_exe,
                "-y",
                "-framerate",
                f"{fps:g}",
                "-i",
                input_pattern,
                "-vf",
                "pad=ceil(iw/2)*2:ceil(ih/2)*2",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-crf",
                "18",
                "-movflags",
                "+faststart",
                str(film_out),
            ]
        print(f"Encoding film: {' '.join(cmd)}")
        subprocess.run(cmd, check=True)
        print(f"Saved film: {film_out}")
        return

    if suffix == ".gif":
        from PIL import Image

        frame_paths = sorted(frames_dir.glob("frame_*.png"))
        if not frame_paths:
            raise ValueError(f"No frames found in {frames_dir} to encode GIF.")
        imgs = [Image.open(p).convert("RGBA") for p in frame_paths]
        duration_ms = max(1, int(round(1000.0 / fps)))
        imgs[0].save(
            film_out,
            save_all=True,
            append_images=imgs[1:],
            duration=duration_ms,
            loop=0,
        )
        print(f"Saved GIF (Pillow fallback): {film_out}")
        return

    raise FileNotFoundError(
        f"ffmpeg executable not found ({ffmpeg_exe!r}); required to encode {suffix} films."
    )


PROJECTION_ALIASES: dict[str, str] = {
    "perspective": "perspective",
    "persp": "perspective",
    "orthographic": "orthographic",
    "ortho": "orthographic",
    "parallel": "orthographic",
}


def _resolve_projection(value: str) -> str:
    key = value.strip().lower()
    if key in PROJECTION_ALIASES:
        return PROJECTION_ALIASES[key]
    raise ValueError(
        f"Unknown projection mode {value!r}. "
        f"Choose one of: {', '.join(sorted(PROJECTION_ALIASES))}."
    )


LIGHT_PRESET_DESCRIPTIONS: dict[str, str] = {
    "screen": "Crisp high-contrast 4-light rig for screens and slides (default; aliases: display, slide)",
    "publication": "Clean even high-key lighting without hard shadows for papers (aliases: paper, journal, print)",
    "studio": "Balanced 4-light softbox rig",
    "soft": "Low-contrast diffused lightbox with generous fill (aliases: diffuse, even)",
    "dramatic": "High-contrast cover-art rig with sharp key and strong rim (aliases: rim, contrast)",
    "bright": "High-key bright lighting with soft even illumination (alias: flat)",
    "overhead": "Strong top-down showcase lighting (alias: top)",
    "vesta": "Front camera-side headlamp illumination (aliases: headlamp, front)",
    "none": "No area lights; procedural reflection environment only (aliases: env, ambient)",
}

LIGHT_PRESET_ALIASES: dict[str, str] = {
    "display": "screen",
    "slide": "screen",
    "slides": "screen",
    "paper": "publication",
    "journal": "publication",
    "print": "publication",
    "diffuse": "soft",
    "even": "soft",
    "rim": "dramatic",
    "contrast": "dramatic",
    "flat": "bright",
    "top": "overhead",
    "headlamp": "vesta",
    "front": "vesta",
    "env": "none",
    "ambient": "none",
}

LIGHT_PRESETS: dict[str, dict[str, Any]] = {
    "screen": {
        "env_strength": 1.25,
        "lights": [
            {"slot": "key", "name": "Key_Softbox", "type": "area", "space": "camera", "location": (2.1, 1.7, 2.1), "target": (0.0, 0.0, 0.0), "intensity": 5.6, "color": (1.0, 0.96, 0.90), "size": 1.2, "size_y": 1.0, "shadows": True},
            {"slot": "fill", "name": "Fill_Softbox", "type": "area", "space": "camera", "location": (-2.2, -0.3, 1.6), "target": (0.0, 0.0, 0.0), "intensity": 1.9, "color": (0.70, 0.85, 1.0), "size": 1.8, "size_y": 1.4, "shadows": True},
            {"slot": "rim", "name": "Rim_Strip", "type": "area", "space": "camera", "location": (-1.5, 2.0, -2.1), "target": (0.0, 0.0, 0.0), "intensity": 5.5, "color": (0.95, 0.98, 1.0), "size": 2.0, "size_y": 0.5, "shadows": True},
            {"slot": "top", "name": "Top_Softbox", "type": "area", "space": "camera", "location": (0.0, 2.8, 0.6), "target": (0.0, 0.0, 0.0), "intensity": 2.4, "color": (0.94, 0.97, 1.0), "size": 1.6, "size_y": 1.6, "shadows": True},
        ],
    },
    "publication": {
        "env_strength": 1.55,
        "lights": [
            {"slot": "key", "name": "Key_Softbox", "type": "area", "space": "camera", "location": (1.7, 1.5, 2.6), "target": (0.0, 0.0, 0.0), "intensity": 5.0, "color": (1.0, 1.0, 1.0), "size": 2.8, "size_y": 2.4, "shadows": False},
            {"slot": "fill", "name": "Fill_Softbox", "type": "area", "space": "camera", "location": (-1.9, -0.1, 2.4), "target": (0.0, 0.0, 0.0), "intensity": 3.8, "color": (0.96, 0.98, 1.0), "size": 2.8, "size_y": 2.4, "shadows": False},
            {"slot": "rim", "name": "Rim_Strip", "type": "area", "space": "camera", "location": (-1.1, 2.0, -2.2), "target": (0.0, 0.0, 0.0), "intensity": 3.6, "color": (1.0, 1.0, 1.0), "size": 2.6, "size_y": 1.4, "shadows": False},
            {"slot": "top", "name": "Top_Softbox", "type": "area", "space": "camera", "location": (0.0, 2.9, 0.8), "target": (0.0, 0.0, 0.0), "intensity": 3.2, "color": (1.0, 1.0, 1.0), "size": 2.8, "size_y": 2.8, "shadows": False},
        ],
    },
    "studio": {
        "env_strength": 1.15,
        "lights": [
            {"slot": "key", "name": "Key_Softbox", "type": "area", "space": "camera", "location": (2.0, 1.8, 2.2), "target": (0.0, 0.0, 0.0), "intensity": 5.0, "color": (1.0, 0.96, 0.90), "size": 1.4, "size_y": 1.1, "shadows": True},
            {"slot": "fill", "name": "Fill_Softbox", "type": "area", "space": "camera", "location": (-2.2, -0.4, 1.6), "target": (0.0, 0.0, 0.0), "intensity": 2.0, "color": (0.74, 0.87, 1.0), "size": 1.8, "size_y": 1.4, "shadows": True},
            {"slot": "rim", "name": "Rim_Strip", "type": "area", "space": "camera", "location": (-1.4, 2.0, -2.2), "target": (0.0, 0.0, 0.0), "intensity": 4.5, "color": (1.0, 1.0, 1.0), "size": 2.2, "size_y": 0.6, "shadows": True},
            {"slot": "top", "name": "Top_Softbox", "type": "area", "space": "camera", "location": (0.0, 2.8, 0.6), "target": (0.0, 0.0, 0.0), "intensity": 2.6, "color": (0.94, 0.97, 1.0), "size": 1.6, "size_y": 1.6, "shadows": True},
        ],
    },
    "soft": {
        "env_strength": 1.45,
        "lights": [
            {"slot": "key", "name": "Key_Softbox", "type": "area", "space": "camera", "location": (1.8, 1.6, 2.4), "target": (0.0, 0.0, 0.0), "intensity": 4.2, "color": (1.0, 0.98, 0.95), "size": 2.6, "size_y": 2.2, "shadows": True},
            {"slot": "fill", "name": "Fill_Softbox", "type": "area", "space": "camera", "location": (-2.0, 0.2, 2.2), "target": (0.0, 0.0, 0.0), "intensity": 3.4, "color": (0.88, 0.94, 1.0), "size": 2.8, "size_y": 2.4, "shadows": True},
            {"slot": "rim", "name": "Rim_Strip", "type": "area", "space": "camera", "location": (0.0, 1.8, -2.4), "target": (0.0, 0.0, 0.0), "intensity": 3.0, "color": (1.0, 1.0, 1.0), "size": 2.8, "size_y": 1.6, "shadows": True},
            {"slot": "top", "name": "Top_Softbox", "type": "area", "space": "camera", "location": (0.0, 3.0, 0.8), "target": (0.0, 0.0, 0.0), "intensity": 3.0, "color": (0.98, 0.99, 1.0), "size": 2.6, "size_y": 2.6, "shadows": True},
        ],
    },
    "dramatic": {
        "env_strength": 0.75,
        "lights": [
            {"slot": "key", "name": "Key_Softbox", "type": "area", "space": "camera", "location": (2.6, 1.6, 1.6), "target": (0.0, 0.0, 0.0), "intensity": 7.5, "color": (1.0, 0.92, 0.80), "size": 0.7, "size_y": 0.6, "shadows": True},
            {"slot": "fill", "name": "Fill_Softbox", "type": "area", "space": "camera", "location": (-2.4, -0.6, 1.4), "target": (0.0, 0.0, 0.0), "intensity": 0.7, "color": (0.55, 0.75, 1.0), "size": 1.8, "size_y": 1.4, "shadows": True},
            {"slot": "rim", "name": "Rim_Strip", "type": "area", "space": "camera", "location": (-1.8, 2.2, -2.0), "target": (0.0, 0.0, 0.0), "intensity": 8.0, "color": (0.90, 0.95, 1.0), "size": 2.0, "size_y": 0.4, "shadows": True},
            {"slot": "top", "name": "Top_Softbox", "type": "area", "space": "camera", "location": (0.0, 2.8, 0.2), "target": (0.0, 0.0, 0.0), "intensity": 1.2, "color": (0.90, 0.94, 1.0), "size": 1.2, "size_y": 1.2, "shadows": True},
        ],
    },
    "bright": {
        "env_strength": 1.65,
        "lights": [
            {"slot": "key", "name": "Key_Softbox", "type": "area", "space": "camera", "location": (1.6, 1.4, 2.6), "target": (0.0, 0.0, 0.0), "intensity": 5.5, "color": (1.0, 0.99, 0.97), "size": 2.8, "size_y": 2.4, "shadows": False},
            {"slot": "fill", "name": "Fill_Softbox", "type": "area", "space": "camera", "location": (-1.8, -0.2, 2.4), "target": (0.0, 0.0, 0.0), "intensity": 4.2, "color": (0.94, 0.97, 1.0), "size": 2.8, "size_y": 2.4, "shadows": False},
            {"slot": "rim", "name": "Rim_Strip", "type": "area", "space": "camera", "location": (-1.0, 2.0, -2.2), "target": (0.0, 0.0, 0.0), "intensity": 4.5, "color": (1.0, 1.0, 1.0), "size": 2.8, "size_y": 1.4, "shadows": False},
            {"slot": "top", "name": "Top_Softbox", "type": "area", "space": "camera", "location": (0.0, 2.8, 0.8), "target": (0.0, 0.0, 0.0), "intensity": 3.8, "color": (1.0, 1.0, 1.0), "size": 2.8, "size_y": 2.8, "shadows": False},
        ],
    },
    "overhead": {
        "env_strength": 1.00,
        "lights": [
            {"slot": "key", "name": "Key_Softbox", "type": "area", "space": "camera", "location": (0.8, 2.9, 1.2), "target": (0.0, 0.0, 0.0), "intensity": 7.0, "color": (1.0, 0.98, 0.94), "size": 1.8, "size_y": 1.8, "shadows": True},
            {"slot": "fill", "name": "Fill_Softbox", "type": "area", "space": "camera", "location": (-1.6, -1.8, 2.0), "target": (0.0, 0.0, 0.0), "intensity": 1.4, "color": (0.78, 0.88, 1.0), "size": 2.2, "size_y": 1.8, "shadows": True},
            {"slot": "rim", "name": "Rim_Strip", "type": "area", "space": "camera", "location": (0.0, 1.6, -2.4), "target": (0.0, 0.0, 0.0), "intensity": 3.2, "color": (1.0, 1.0, 1.0), "size": 2.2, "size_y": 0.8, "shadows": True},
            {"slot": "top", "name": "Top_Softbox", "type": "area", "space": "camera", "location": (0.0, 3.2, 0.2), "target": (0.0, 0.0, 0.0), "intensity": 4.2, "color": (0.96, 0.98, 1.0), "size": 2.0, "size_y": 2.0, "shadows": True},
        ],
    },
    "vesta": {
        "env_strength": 1.20,
        "lights": [
            {"slot": "key", "name": "Key_Softbox", "type": "area", "space": "camera", "location": (0.6, 0.8, 3.0), "target": (0.0, 0.0, 0.0), "intensity": 5.5, "color": (1.0, 1.0, 1.0), "size": 2.2, "size_y": 2.2, "shadows": True},
            {"slot": "fill", "name": "Fill_Softbox", "type": "area", "space": "camera", "location": (-1.6, -0.8, 2.4), "target": (0.0, 0.0, 0.0), "intensity": 2.2, "color": (0.94, 0.96, 1.0), "size": 2.2, "size_y": 1.8, "shadows": True},
            {"slot": "rim", "name": "Rim_Strip", "type": "area", "space": "camera", "location": (0.0, 1.4, -2.4), "target": (0.0, 0.0, 0.0), "intensity": 2.0, "color": (1.0, 1.0, 1.0), "size": 2.2, "size_y": 1.0, "shadows": True},
            {"slot": "top", "name": "Top_Softbox", "type": "area", "space": "camera", "location": (0.0, 2.4, 1.6), "target": (0.0, 0.0, 0.0), "intensity": 2.0, "color": (1.0, 1.0, 1.0), "size": 2.0, "size_y": 2.0, "shadows": True},
        ],
    },
    "none": {
        "env_strength": 1.50,
        "lights": [],
    },
}


def _resolve_light_preset(name: str) -> str:
    key = name.strip().lower()
    if key in LIGHT_PRESETS:
        return key
    if key in LIGHT_PRESET_ALIASES:
        return LIGHT_PRESET_ALIASES[key]
    all_names = list(LIGHT_PRESETS) + sorted(LIGHT_PRESET_ALIASES)
    raise ValueError(f"Unknown light preset {name!r}. Choose from: {', '.join(all_names)}.")


SCENE_PRESET_DESCRIPTIONS: dict[str, str] = {
    "screen": "1080p perspective studio showcase for screens/slides (default; aliases: display, slide)",
    "screen-4k": "4K UHD (3840×2160, 128 spp) perspective studio showcase (aliases: 4k, uhd)",
    "publication": "2400×2400 orthographic white-bg VESTA satin figure for papers (aliases: pub, paper, journal, print)",
    "publication-4k": "4K (3840×2160, 192 spp) orthographic white-bg publication figure (aliases: pub-4k, print-4k)",
    "cover": "4K dramatic cover-art perspective render with strong rim light (aliases: cover-4k, dramatic)",
    "minimal": "Clean pastel matte orthographic render on white (alias: clean)",
}

SCENE_PRESET_ALIASES: dict[str, str] = {
    "4k": "screen-4k",
    "uhd": "screen-4k",
    "display": "screen",
    "slide": "screen",
    "slides": "screen",
    "pub": "publication",
    "paper": "publication",
    "journal": "publication",
    "print": "publication",
    "pub-4k": "publication-4k",
    "print-4k": "publication-4k",
    "cover-4k": "cover",
    "dramatic": "cover",
    "clean": "minimal",
}

SCENE_PRESETS: dict[str, dict[str, Any]] = {
    "screen": {
        "representation": "ball+stick",
        "color_scheme": "studio",
        "material": "shiny",
        "bg_color": "studio",
        "projection": "perspective",
        "rx": 18.0,
        "ry": -28.0,
        "rz": 0.0,
        "view_dir": (0.0, 0.0, 1.0),
        "light_preset": "screen",
        "light_energy": 1.05,
        "light_azimuth": 0.0,
        "light_elevation": 0.0,
        "light_size": 1.0,
        "exposure": -0.15,
        "shadows": True,
        "width": 1920,
        "height": 1080,
        "samples": 96,
    },
    "screen-4k": {
        "representation": "ball+stick",
        "color_scheme": "studio",
        "material": "shiny",
        "bg_color": "studio",
        "projection": "perspective",
        "rx": 18.0,
        "ry": -28.0,
        "rz": 0.0,
        "view_dir": (0.0, 0.0, 1.0),
        "light_preset": "screen",
        "light_energy": 1.05,
        "light_azimuth": 0.0,
        "light_elevation": 0.0,
        "light_size": 1.0,
        "exposure": -0.15,
        "shadows": True,
        "width": 3840,
        "height": 2160,
        "samples": 128,
    },
    "publication": {
        "representation": "ball+stick",
        "color_scheme": "vesta",
        "material": "satin",
        "bg_color": "white",
        "projection": "orthographic",
        "rx": 12.0,
        "ry": -22.0,
        "rz": 0.0,
        "view_dir": (0.0, 0.0, 1.0),
        "light_preset": "publication",
        "light_energy": 1.0,
        "light_azimuth": 0.0,
        "light_elevation": 0.0,
        "light_size": 1.2,
        "exposure": -0.10,
        "shadows": False,
        "width": 2400,
        "height": 2400,
        "samples": 128,
    },
    "publication-4k": {
        "representation": "ball+stick",
        "color_scheme": "vesta",
        "material": "satin",
        "bg_color": "white",
        "projection": "orthographic",
        "rx": 12.0,
        "ry": -22.0,
        "rz": 0.0,
        "view_dir": (0.0, 0.0, 1.0),
        "light_preset": "publication",
        "light_energy": 1.0,
        "light_azimuth": 0.0,
        "light_elevation": 0.0,
        "light_size": 1.2,
        "exposure": -0.10,
        "shadows": False,
        "width": 3840,
        "height": 2160,
        "samples": 192,
    },
    "cover": {
        "representation": "ball+stick",
        "color_scheme": "studio",
        "material": "shiny",
        "bg_color": "studio",
        "projection": "perspective",
        "rx": 22.0,
        "ry": -32.0,
        "rz": 0.0,
        "view_dir": (0.0, 0.0, 1.0),
        "light_preset": "dramatic",
        "light_energy": 1.1,
        "light_azimuth": 15.0,
        "light_elevation": 5.0,
        "light_size": 0.9,
        "exposure": -0.20,
        "shadows": True,
        "width": 3840,
        "height": 2160,
        "samples": 192,
    },
    "minimal": {
        "representation": "ball+stick",
        "color_scheme": "pastel",
        "material": "matte",
        "bg_color": "white",
        "projection": "orthographic",
        "rx": 0.0,
        "ry": 0.0,
        "rz": 0.0,
        "view_dir": (0.0, 0.0, 1.0),
        "light_preset": "soft",
        "light_energy": 1.0,
        "light_azimuth": 0.0,
        "light_elevation": 0.0,
        "light_size": 1.2,
        "exposure": -0.15,
        "shadows": False,
        "width": 1920,
        "height": 1080,
        "samples": 64,
    },
}


def _resolve_scene_preset(name: str) -> str:
    key = name.strip().lower()
    if key in SCENE_PRESETS:
        return key
    if key in SCENE_PRESET_ALIASES:
        return SCENE_PRESET_ALIASES[key]
    all_names = list(SCENE_PRESETS) + sorted(SCENE_PRESET_ALIASES)
    raise ValueError(f"Unknown scene preset {name!r}. Choose from: {', '.join(all_names)}.")


def _color_str_to_linear_rgb(color_str: str) -> tuple[float, float, float]:
    r, g, b = _parse_rgb_color(color_str)
    return (
        _srgb_to_linear(r / 255.0),
        _srgb_to_linear(g / 255.0),
        _srgb_to_linear(b / 255.0),
    )


def _build_lighting_payload(cfg: "RenderConfig") -> dict[str, Any]:
    preset_name = _resolve_light_preset(cfg.light_preset)
    preset = LIGHT_PRESETS[preset_name]

    slot_energy = {
        "key": cfg.key_energy,
        "fill": cfg.fill_energy,
        "rim": cfg.rim_energy,
        "top": cfg.top_energy,
    }
    slot_color = {
        "key": cfg.key_color,
        "fill": cfg.fill_color,
        "rim": cfg.rim_color,
        "top": cfg.top_color,
    }
    slot_pos = {
        "key": cfg.key_pos,
        "fill": cfg.fill_pos,
        "rim": cfg.rim_pos,
        "top": cfg.top_pos,
    }

    resolved_lights: list[dict[str, Any]] = []
    for base in preset["lights"]:
        slot = base["slot"]
        base_intensity = float(base["intensity"]) if slot_energy[slot] is None else float(slot_energy[slot])
        intensity = base_intensity * float(cfg.light_energy)
        if intensity <= 0.0:
            continue
        col_lin = (
            _color_str_to_linear_rgb(slot_color[slot])
            if slot_color[slot] is not None
            else tuple(float(c) for c in base["color"])
        )
        loc_src = slot_pos[slot] if slot_pos[slot] is not None else base["location"]
        resolved_lights.append(
            {
                "name": base["name"],
                "type": base["type"],
                "space": base["space"],
                "location": [float(x) for x in loc_src],
                "target": [float(x) for x in base["target"]],
                "intensity": intensity,
                "color": [float(c) for c in col_lin],
                "size": float(base["size"]) * float(cfg.light_size),
                "size_y": float(base["size_y"]) * float(cfg.light_size),
                "shadows": bool(base["shadows"] and cfg.shadows),
            }
        )

    for idx, custom in enumerate(cfg.lights):
        intensity = float(custom.intensity) * float(cfg.light_energy)
        if intensity <= 0.0:
            continue
        col_lin = _color_str_to_linear_rgb(custom.color)
        size_x = float(custom.size) * float(cfg.light_size)
        size_y = float(custom.size_y if custom.size_y is not None else custom.size) * float(cfg.light_size)
        resolved_lights.append(
            {
                "name": custom.name or f"Custom_Light_{idx + 1}",
                "type": custom.type,
                "space": custom.space,
                "location": [float(x) for x in custom.location],
                "target": [float(x) for x in custom.target],
                "intensity": intensity,
                "color": [float(c) for c in col_lin],
                "size": size_x,
                "size_y": size_y,
                "shadows": bool(custom.shadows and cfg.shadows),
            }
        )

    env_strength = float(preset["env_strength"]) if cfg.env_strength is None else float(cfg.env_strength)
    return {
        "preset": preset_name,
        "azimuth_deg": float(cfg.light_azimuth),
        "elevation_deg": float(cfg.light_elevation),
        "env_strength": env_strength,
        "exposure": float(cfg.exposure),
        "lights": resolved_lights,
    }


if typer is not None and ConfigDict is not None:

    class LightConfig(BaseModel):
        """Custom light definition for YAML/TOML/JSON config files."""

        model_config = ConfigDict(extra="forbid")

        name: str = "Custom_Light"
        type: Literal["area", "point", "sun", "spot"] = "area"
        space: Literal["camera", "world"] = "camera"
        location: tuple[float, float, float] = (2.0, 1.8, 2.2)
        target: tuple[float, float, float] = (0.0, 0.0, 0.0)
        intensity: float = Field(default=4.0, ge=0.0)
        color: str = "#ffffff"
        size: float = Field(default=1.4, gt=0.0)
        size_y: Optional[float] = Field(default=None, gt=0.0)
        shadows: bool = True

        @field_validator("type", "space", mode="before")
        @classmethod
        def _normalize_lower(cls, v: Any) -> Any:
            if isinstance(v, str):
                return v.strip().lower()
            return v

        @field_validator("color")
        @classmethod
        def _validate_color(cls, v: str) -> str:
            _parse_rgb_color(v)
            return v

    class SelectionRule(BaseModel):
        """Per-group atom selection and style override rule."""

        model_config = ConfigDict(extra="forbid")

        query: str
        representation: Optional[str] = None
        material: Optional[str] = None
        color: Optional[str] = None
        color_scheme: Optional[Literal["studio", "jmol", "vesta", "cpk", "vmd", "pymol", "pastel"]] = None
        atom_scale: Optional[float] = Field(default=None, gt=0.0, le=10.0)
        bond_scale: Optional[float] = Field(default=None, gt=0.0, le=10.0)
        opacity: Optional[float] = Field(default=None, ge=0.0, le=1.0)
        polyhedron: Optional[bool] = None
        polyhedron_opacity: Optional[float] = Field(default=None, ge=0.0, le=1.0)
        polyhedron_edges: Optional[bool] = None
        enabled: bool = True
        name: str = ""

        @field_validator("query")
        @classmethod
        def _validate_query(cls, v: str) -> str:
            from render_atoms.selections import validate_query

            return validate_query(v)

        @field_validator("representation", mode="before")
        @classmethod
        def _validate_sel_rep(cls, v: Any) -> Optional[str]:
            if v is None or (isinstance(v, str) and not v.strip()):
                return None
            return _resolve_selection_representation(str(v))

        @field_validator("material", mode="before")
        @classmethod
        def _validate_sel_mat(cls, v: Any) -> Optional[str]:
            if v is None or (isinstance(v, str) and not v.strip()):
                return None
            return _resolve_material_preset(str(v))

        @field_validator("color", mode="before")
        @classmethod
        def _validate_sel_color(cls, v: Any) -> Optional[str]:
            if v is None or (isinstance(v, str) and not v.strip()):
                return None
            s = str(v).strip()
            _parse_rgb_color(s)
            return s

        @field_validator("color_scheme", mode="before")
        @classmethod
        def _normalize_sel_scheme(cls, v: Any) -> Any:
            if v is None or (isinstance(v, str) and not v.strip()):
                return None
            return str(v).strip().lower()

    class StructureOp(BaseModel):
        """Non-destructive home-cell atomic structure editing operation."""

        model_config = ConfigDict(extra="forbid")

        op: Literal["delete", "substitute", "replace_group", "add_atom", "add_molecule"]
        query: Optional[str] = None
        element: Optional[str] = None
        molecule: Optional[str] = None
        molecule_source: Literal["auto", "ase", "file"] = "auto"
        group: Optional[str] = None
        group_source: Literal["auto", "builtin", "file"] = "auto"
        dihedral_deg: float = 0.0
        position: Optional[tuple[float, float, float]] = None
        coord_mode: Literal["cartesian", "fractional", "relative"] = "cartesian"
        rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0)
        wrap: bool = True
        enabled: bool = True
        name: str = ""

        @model_validator(mode="after")
        def _validate_op_fields(self) -> "StructureOp":
            from render_atoms.selections import validate_query
            from render_atoms.structure_edit import (
                resolve_functional_group,
                validate_element_symbol,
            )

            if self.position is not None and not all(math.isfinite(float(c)) for c in self.position):
                raise ValueError("StructureOp position must contain finite numbers.")
            if not all(math.isfinite(float(c)) for c in self.rotation_deg):
                raise ValueError("StructureOp rotation_deg must contain finite numbers.")
            if not math.isfinite(float(self.dihedral_deg)):
                raise ValueError("StructureOp dihedral_deg must be a finite number.")

            if self.op == "delete":
                if not self.query or not self.query.strip():
                    raise ValueError("delete op requires a non-empty 'query'.")
                self.query = validate_query(self.query)
            elif self.op == "substitute":
                if not self.query or not self.query.strip():
                    raise ValueError("substitute op requires a non-empty 'query'.")
                self.query = validate_query(self.query)
                if not self.element or not self.element.strip():
                    raise ValueError("substitute op requires a non-empty 'element'.")
                self.element = validate_element_symbol(self.element)
            elif self.op == "replace_group":
                if not self.query or not self.query.strip():
                    raise ValueError("replace_group op requires a non-empty 'query'.")
                self.query = validate_query(self.query)
                if not self.group or not self.group.strip():
                    raise ValueError("replace_group op requires a non-empty 'group'.")
                grp = self.group.strip()
                if self.group_source == "builtin":
                    canon = resolve_functional_group(grp)
                    if canon is None:
                        raise ValueError(f"Unknown built-in functional group: {grp!r}.")
                    self.group = canon
                elif self.group_source == "auto":
                    if Path(grp).expanduser().is_file():
                        self.group = grp
                    else:
                        canon = resolve_functional_group(grp)
                        if canon is None:
                            raise ValueError(f"Unknown functional group or missing file: {grp!r}.")
                        self.group = canon
                else:
                    self.group = grp
            elif self.op == "add_atom":
                if not self.element or not self.element.strip():
                    raise ValueError("add_atom op requires a non-empty 'element'.")
                self.element = validate_element_symbol(self.element)
                if self.position is None:
                    raise ValueError("add_atom op requires a 3-element 'position'.")
                if self.coord_mode == "relative":
                    if not self.query or not self.query.strip():
                        raise ValueError("add_atom with coord_mode='relative' requires a non-empty 'query'.")
                    self.query = validate_query(self.query)
            elif self.op == "add_molecule":
                if not self.molecule or not self.molecule.strip():
                    raise ValueError("add_molecule op requires a non-empty 'molecule' name or path.")
                self.molecule = self.molecule.strip()
                if self.position is None:
                    raise ValueError("add_molecule op requires a 3-element 'position'.")
                if self.coord_mode == "relative":
                    if not self.query or not self.query.strip():
                        raise ValueError("add_molecule with coord_mode='relative' requires a non-empty 'query'.")
                    self.query = validate_query(self.query)
            return self

    class RenderConfig(BaseModel):
        """Validated configuration schema for rendering CIF/EXTXYZ structures."""

        model_config = ConfigDict(extra="forbid")

        input_file: str = "MOF-5.cif"
        output: str = ""
        svg_out: str = ""
        svg_only: bool = False
        blend_out: Optional[str] = None
        frame: Optional[str] = None
        fps: float = Field(default=24.0, gt=0.0)
        save_frames: bool = False
        frames_dir: str = ""
        repeat: Optional[tuple[int, int, int]] = None
        bond_scale: float = Field(default=1.20, gt=0.0)
        boundary: Literal["vesta", "complete", "raw"] = "vesta"
        color_scheme: Literal["studio", "jmol", "vesta", "cpk", "vmd", "pymol", "pastel"] = "studio"
        material: str = "shiny"
        representation: str = "ball+stick"
        atom_color: dict[str, str] = Field(default_factory=dict)
        selections: list[SelectionRule] = Field(default_factory=list)
        structure_ops: list[StructureOp] = Field(default_factory=list)
        bg_color: str = "studio"
        rotate: tuple[float, float, float] = (0.0, 0.0, 0.0)
        rx: float = 18.0
        ry: float = -28.0
        rz: float = 0.0
        translate: tuple[float, float, float] = (0.0, 0.0, 0.0)
        view_dir: tuple[float, float, float] = (0.0, 0.0, 1.0)
        projection: Literal["perspective", "orthographic"] = "perspective"
        zoom: float = Field(default=1.0, gt=0.0, le=20.0)
        light_preset: str = "screen"
        light_energy: float = Field(default=1.05, ge=0.0)
        light_azimuth: float = 0.0
        light_elevation: float = 0.0
        light_size: float = Field(default=1.0, gt=0.0)
        key_energy: Optional[float] = Field(default=None, ge=0.0)
        fill_energy: Optional[float] = Field(default=None, ge=0.0)
        rim_energy: Optional[float] = Field(default=None, ge=0.0)
        top_energy: Optional[float] = Field(default=None, ge=0.0)
        key_color: Optional[str] = None
        fill_color: Optional[str] = None
        rim_color: Optional[str] = None
        top_color: Optional[str] = None
        key_pos: Optional[tuple[float, float, float]] = None
        fill_pos: Optional[tuple[float, float, float]] = None
        rim_pos: Optional[tuple[float, float, float]] = None
        top_pos: Optional[tuple[float, float, float]] = None
        env_strength: Optional[float] = Field(default=None, ge=0.0)
        exposure: float = -0.15
        shadows: bool = True
        lights: list[LightConfig] = Field(default_factory=list)
        unit_cell: bool = True
        width: int = Field(default=1920, gt=0)
        height: int = Field(default=1080, gt=0)
        samples: int = Field(default=96, gt=0)
        blender: Optional[str] = None
        ffmpeg: Optional[str] = None
        export_only: str = ""
        ui_theme: Optional[str] = None

        @field_validator("frame", mode="before")
        @classmethod
        def _normalize_frame(cls, v: Any) -> Optional[str]:
            if v is None:
                return None
            if isinstance(v, bool):
                raise ValueError("frame must be an integer, slice string (e.g. '0:10:2'), or null.")
            s = str(v).strip()
            if not s:
                return None
            _parse_frame_index(s)
            return s

        @field_validator("repeat")
        @classmethod
        def _validate_repeat(cls, v: Optional[tuple[int, int, int]]) -> Optional[tuple[int, int, int]]:
            if v is not None and any(n <= 0 for n in v):
                raise ValueError("All --repeat values must be positive integers.")
            return v

        @field_validator("color_scheme", mode="before")
        @classmethod
        def _normalize_color_scheme(cls, v: Any) -> Any:
            if isinstance(v, str):
                return v.strip().lower()
            return v

        @field_validator("boundary", mode="before")
        @classmethod
        def _normalize_boundary(cls, v: Any) -> Any:
            if isinstance(v, str):
                return v.strip().lower()
            return v

        @field_validator("projection", mode="before")
        @classmethod
        def _normalize_projection(cls, v: Any) -> Any:
            if isinstance(v, str):
                return _resolve_projection(v)
            return v

        @field_validator("light_preset")
        @classmethod
        def _validate_light_preset(cls, v: str) -> str:
            return _resolve_light_preset(v)

        @field_validator("key_color", "fill_color", "rim_color", "top_color")
        @classmethod
        def _validate_light_colors(cls, v: Optional[str]) -> Optional[str]:
            if v is not None:
                _parse_rgb_color(v)
            return v

        @field_validator("material")
        @classmethod
        def _validate_material(cls, v: str) -> str:
            return _resolve_material_preset(v)

        @field_validator("representation")
        @classmethod
        def _validate_representation(cls, v: str) -> str:
            return _resolve_representation(v)

        @field_validator("atom_color", mode="before")
        @classmethod
        def _normalize_atom_color(cls, v: Any) -> dict[str, str]:
            if v is None:
                return {}
            result: dict[str, str] = {}
            if isinstance(v, dict):
                items = list(v.items())
            elif isinstance(v, list):
                items = []
                for entry in v:
                    if not isinstance(entry, str) or "=" not in entry:
                        raise ValueError(
                            f"Invalid atom_color entry {entry!r}; expected 'EL=COLOR'."
                        )
                    el_part, col_part = entry.split("=", 1)
                    items.append((el_part, col_part))
            else:
                raise ValueError("atom_color must be a mapping {EL: COLOR} or list of 'EL=COLOR'.")

            for el_raw, col_raw in items:
                el = str(el_raw).strip().capitalize()
                if not el:
                    raise ValueError(f"Empty element symbol in atom_color ({el_raw!r}).")
                col_str = str(col_raw).strip()
                _parse_rgb_color(col_str)
                result[el] = col_str
            return result

        @field_validator("bg_color")
        @classmethod
        def _validate_bg_color(cls, v: str) -> str:
            _parse_bg_color(v)
            return v

        @field_validator("view_dir")
        @classmethod
        def _validate_view_dir(cls, v: tuple[float, float, float]) -> tuple[float, float, float]:
            vx, vy, vz = v
            if math.sqrt(vx * vx + vy * vy + vz * vz) < 1e-8:
                raise ValueError("view_dir must be a non-zero vector.")
            return v

        @field_validator("ui_theme", mode="before")
        @classmethod
        def _validate_ui_theme(cls, v: Any) -> Optional[str]:
            if v is None:
                return None
            if isinstance(v, str) and not v.strip():
                return None
            return _resolve_ui_theme_name(str(v))

        def effective_rotation(self) -> tuple[float, float, float]:
            return (
                float(self.rotate[0]) + float(self.rx),
                float(self.rotate[1]) + float(self.ry),
                float(self.rotate[2]) + float(self.rz),
            )

        def to_serializable_dict(self) -> dict[str, Any]:
            raw = self.model_dump()
            if raw["repeat"] is not None:
                raw["repeat"] = list(raw["repeat"])
            raw["rotate"] = list(raw["rotate"])
            raw["translate"] = list(raw["translate"])
            raw["view_dir"] = list(raw["view_dir"])
            for pos_key in ("key_pos", "fill_pos", "rim_pos", "top_pos"):
                if raw[pos_key] is not None:
                    raw[pos_key] = list(raw[pos_key])
            raw["lights"] = [
                {
                    **lt,
                    "location": list(lt["location"]),
                    "target": list(lt["target"]),
                }
                for lt in raw["lights"]
            ]
            raw["structure_ops"] = [
                {
                    **op,
                    "position": list(op["position"]) if op.get("position") is not None else None,
                    "rotation_deg": list(op["rotation_deg"]),
                }
                for op in raw.get("structure_ops", [])
            ]
            return raw


def _coerce_atom_color_dict(value: Any) -> dict[str, str]:
    """Convert a config mapping or list of 'EL=COLOR' strings into a normalized dict."""
    if value is None:
        return {}
    if isinstance(value, dict):
        return {str(k).strip().capitalize(): str(v).strip() for k, v in value.items()}
    if isinstance(value, list):
        out: dict[str, str] = {}
        for entry in value:
            if isinstance(entry, str) and "=" in entry:
                el, col = entry.split("=", 1)
                out[el.strip().capitalize()] = col.strip()
            else:
                raise ValueError(f"Invalid atom_color entry {entry!r}; expected 'EL=COLOR'.")
        return out
    raise ValueError("atom_color must be a mapping {EL: COLOR} or list of 'EL=COLOR'.")


def load_config_file(config_path: Path) -> dict[str, Any]:
    """Load a render configuration dict from a YAML, TOML, or JSON file."""
    path = config_path.expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Config file not found: {path}")

    suffix = path.suffix.lower()
    text = path.read_text(encoding="utf-8")

    if suffix in (".yaml", ".yml"):
        if yaml is None:
            raise ValueError("PyYAML is required to read YAML config files.")
        loaded = yaml.safe_load(text)
        data = {} if loaded is None else loaded
    elif suffix == ".toml":
        if tomllib is None:
            raise ValueError("tomllib is required to read TOML config files.")
        data = tomllib.loads(text)
        for section in ("render", "render_atoms"):
            if section in data and isinstance(data[section], dict) and len(data) == 1:
                data = data[section]
                break
    elif suffix == ".json":
        data = json.loads(text)
    else:
        raise ValueError(
            f"Unsupported config format {suffix!r} for {path.name}. "
            "Use .yaml, .yml, .toml, or .json."
        )

    if not isinstance(data, dict):
        raise ValueError(f"Config file {path.name} must contain a top-level mapping/object.")
    return data


def save_config_file(cfg: "RenderConfig", target: str) -> None:
    """Serialize a validated RenderConfig to YAML (or JSON for .json) or stdout ('-')."""
    payload = cfg.to_serializable_dict()
    if target == "-":
        if yaml is not None:
            print(yaml.safe_dump(payload, sort_keys=False), end="")
        else:
            print(json.dumps(payload, indent=2))
        return

    out_path = Path(target).expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.suffix.lower() == ".json":
        out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    else:
        if yaml is None:
            raise ValueError("PyYAML is required to write YAML config files.")
        out_path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    print(f"Saved config to {out_path}")


def run_stage1(cfg: "RenderConfig") -> None:
    input_path = Path(cfg.input_file).resolve()
    if not input_path.is_file():
        raise FileNotFoundError(f"Structure file not found: {input_path}")

    bg = _parse_bg_color(cfg.bg_color)
    color_scheme = cfg.color_scheme.lower()
    material_preset = _resolve_material_preset(cfg.material)
    atom_color_overrides = _parse_atom_color_overrides(
        [f"{el}={col}" for el, col in cfg.atom_color.items()]
    )
    repeat = tuple(cfg.repeat) if cfg.repeat is not None else None
    rotation_deg = cfg.effective_rotation()
    view_dir = [float(c) for c in cfg.view_dir]

    data = extract_trajectory(
        input_path,
        frame_spec=cfg.frame,
        repeat=repeat,
        bond_scale=cfg.bond_scale,
        boundary_mode=cfg.boundary,
        color_scheme=color_scheme,
        material_preset=material_preset,
        atom_color_overrides=atom_color_overrides,
        rotation_deg=rotation_deg,
        representation=cfg.representation,
        selections=cfg.selections,
        translation=cfg.translate,
        structure_ops=cfg.structure_ops,
    )
    data["bg"] = bg
    data["view_dir"] = view_dir
    data["projection"] = cfg.projection
    data["zoom"] = float(cfg.zoom)
    data["lighting"] = _build_lighting_payload(cfg)

    if cfg.export_only:
        export_path = Path(cfg.export_only).resolve()
        export_path.parent.mkdir(parents=True, exist_ok=True)
        export_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        print(f"Exported structure JSON to {export_path}")
        return

    blender_exe = cfg.blender or shutil.which("blender") or "/usr/bin/blender"
    if not Path(blender_exe).exists():
        raise FileNotFoundError(f"Blender executable not found: {blender_exe}")
    ffmpeg_exe = cfg.ffmpeg or shutil.which("ffmpeg") or "/usr/bin/ffmpeg"

    is_traj = bool(data["is_trajectory"])
    stem = input_path.stem
    svg_out = str(Path(cfg.svg_out).resolve()) if cfg.svg_out else ""
    svg_only = bool(cfg.svg_only)
    output_png = ""
    film_out: Optional[Path] = None

    raw_output = cfg.output
    if is_traj:
        if raw_output and raw_output.lower().endswith(".svg") and not svg_out:
            svg_out = str(Path(raw_output).resolve())
            svg_only = True
        elif not svg_only:
            if not raw_output:
                film_out = Path(f"{stem}.mp4").resolve()
            else:
                out_p = Path(raw_output).resolve()
                if out_p.suffix.lower() in VIDEO_EXTENSIONS:
                    film_out = out_p
                else:
                    film_out = out_p.with_suffix(".mp4")
                    print(
                        f"Note: input has {data['num_frames']} frames; saving film to {film_out} "
                        "(pass --frame N to render a single frame image)."
                    )
    else:
        if not raw_output and not svg_out:
            raw_output = f"{stem}_render.png"
        if raw_output and raw_output.lower().endswith(".svg") and not svg_out:
            svg_out = str(Path(raw_output).resolve())
            svg_only = True
        elif raw_output and not svg_only:
            output_png = str(Path(raw_output).resolve())

    if output_png:
        Path(output_png).parent.mkdir(parents=True, exist_ok=True)
    if svg_out:
        Path(svg_out).parent.mkdir(parents=True, exist_ok=True)
    if film_out is not None:
        film_out.parent.mkdir(parents=True, exist_ok=True)

    keep_frames = bool(cfg.save_frames or cfg.frames_dir or (is_traj and svg_only))
    if cfg.frames_dir:
        persistent_frames_dir: Optional[Path] = Path(cfg.frames_dir).resolve()
    elif keep_frames:
        base_stem = film_out.stem if film_out is not None else (Path(output_png).stem if output_png else stem)
        persistent_frames_dir = Path(f"{base_stem}_frames").resolve()
    else:
        persistent_frames_dir = None

    if cfg.blend_out is None:
        blend_out = str(Path(f"{stem}.blend").resolve())
    elif cfg.blend_out:
        blend_out = str(Path(cfg.blend_out).resolve())
    else:
        blend_out = ""
    if blend_out:
        Path(blend_out).parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="mol_blender_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        json_path = tmp_path / "structure.json"
        json_path.write_text(json.dumps(data), encoding="utf-8")

        active_frames_dir = ""
        if is_traj:
            frames_target = persistent_frames_dir if persistent_frames_dir is not None else (tmp_path / "frames")
            frames_target.mkdir(parents=True, exist_ok=True)
            active_frames_dir = str(frames_target)

        cmd = [
            blender_exe,
            "--background",
            "--factory-startup",
            "--python-exit-code",
            "1",
            "--python",
            str(Path(__file__).resolve()),
            "--",
            "--blender-stage",
            str(json_path),
            "--output",
            output_png,
            "--svg-out",
            svg_out,
            "--blend-out",
            blend_out,
            "--frames-dir",
            active_frames_dir,
            "--width",
            str(cfg.width),
            "--height",
            str(cfg.height),
            "--samples",
            str(cfg.samples),
        ]
        if svg_only:
            cmd.append("--svg-only")
        if not cfg.unit_cell:
            cmd.append("--no-unit-cell")

        # Prevent uv/conda Python env paths from leaking into Blender's embedded Python
        blender_env = os.environ.copy()
        for var in ("PYTHONHOME", "PYTHONPATH", "PYTHONEXECUTABLE", "__PYVENV_LAUNCHER__", "VIRTUAL_ENV"):
            blender_env.pop(var, None)
        for var in list(blender_env):
            if var.startswith("UV"):
                blender_env.pop(var, None)
        if "PATH" in blender_env:
            # Drop the bin dirs of any Python environment (uv/venv, conda/micromamba, the
            # running interpreter): Blender's embedded Python searches PATH for "python" and
            # would otherwise pick up that environment's stdlib and fail to start.
            own_bins = {Path(sys.executable).parent, Path(sys.prefix) / "bin"}
            venv_root = os.environ.get("VIRTUAL_ENV")
            if venv_root:
                own_bins.add(Path(venv_root) / "bin")

            def _is_python_env_bin(entry: str) -> bool:
                if not entry:
                    return False
                d = Path(entry)
                return (
                    d in own_bins
                    or (d.parent / "pyvenv.cfg").exists()
                    or (d.parent / "conda-meta").is_dir()
                )

            clean_path = [p for p in blender_env["PATH"].split(os.pathsep) if not _is_python_env_bin(p)]
            blender_env["PATH"] = os.pathsep.join(clean_path)

        print(f"Launching Blender: {' '.join(cmd)}")
        subprocess.run(cmd, check=True, env=blender_env)

        if is_traj:
            frames_path = Path(active_frames_dir)
            if not svg_only and bg["mode"] == "solid":
                for fp in sorted(frames_path.glob("frame_*.png")):
                    _composite_solid_background(str(fp), bg["rgb"])
                print(f"Composited {len(data['frames'])} frames onto solid background {bg['hex']}")
            if film_out is not None and not svg_only:
                _encode_film(frames_path, film_out, cfg.fps, ffmpeg_exe)
            if persistent_frames_dir is not None:
                print(f"Saved independent frames in {persistent_frames_dir}")
        else:
            if output_png and not svg_only and bg["mode"] == "solid":
                _composite_solid_background(output_png, bg["rgb"])
                print(f"Composited {output_png} onto solid background {bg['hex']}")
            if persistent_frames_dir is not None:
                persistent_frames_dir.mkdir(parents=True, exist_ok=True)
                if output_png and not svg_only:
                    shutil.copy2(output_png, persistent_frames_dir / "frame_0000.png")
                if svg_out:
                    shutil.copy2(svg_out, persistent_frames_dir / "frame_0000.svg")
                print(f"Saved independent frame in {persistent_frames_dir}")


# ---------------------------------------------------------------------------
# Stage 2: Scene building & rendering (runs inside Blender 5.x)
# ---------------------------------------------------------------------------

def _ensure_nodes(datablock) -> None:
    """Enable nodes only when needed (avoids Blender 5.x deprecation warnings)."""
    import bpy

    if bpy.app.version < (5, 0) and not datablock.use_nodes:
        datablock.use_nodes = True


def _set_input(node, name: str, value) -> None:
    sock = node.inputs.get(name)
    if sock is not None:
        sock.default_value = value


def _create_principled_material(
    name: str,
    base_color: tuple[float, float, float, float],
    metallic: float = 0.0,
    roughness: float = 0.12,
    specular_ior_level: float = 0.75,
    coat_weight: float = 0.8,
    coat_roughness: float = 0.03,
    coat_ior: float = 1.5,
    alpha: float = 1.0,
):
    import bpy

    mat = bpy.data.materials.new(name=name)
    _ensure_nodes(mat)
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (300, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (0, 0)

    _set_input(bsdf, "Base Color", base_color)
    _set_input(bsdf, "Metallic", metallic)
    _set_input(bsdf, "Roughness", roughness)
    _set_input(bsdf, "Specular IOR Level", specular_ior_level)
    _set_input(bsdf, "Coat Weight", coat_weight)
    _set_input(bsdf, "Coat Roughness", coat_roughness)
    _set_input(bsdf, "Coat IOR", coat_ior)
    if alpha < 0.999:
        _set_input(bsdf, "Alpha", max(0.0, min(1.0, float(alpha))))

    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _create_glass_material(
    name: str,
    base_color: tuple[float, float, float, float],
    roughness: float = 0.04,
    specular_ior_level: float = 0.85,
    coat_weight: float = 1.0,
    coat_roughness: float = 0.02,
    ior: float = 1.52,
    alpha: float = 1.0,
):
    """Translucent Fresnel crystal/glass shader without dark refraction artifacts."""
    import bpy

    mat = bpy.data.materials.new(name=name)
    _ensure_nodes(mat)
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (600, 0)

    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.location = (350, 0)

    # Lift transparent tint so dark elements (e.g., C) remain smoky-translucent
    tr_r = min(1.0, 0.45 + 0.55 * base_color[0])
    tr_g = min(1.0, 0.45 + 0.55 * base_color[1])
    tr_b = min(1.0, 0.45 + 0.55 * base_color[2])
    transparent = nt.nodes.new("ShaderNodeBsdfTransparent")
    transparent.location = (0, 140)
    transparent.inputs["Color"].default_value = (tr_r, tr_g, tr_b, 1.0)

    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (0, -80)
    _set_input(bsdf, "Base Color", base_color)
    _set_input(bsdf, "Metallic", 0.05)
    _set_input(bsdf, "Roughness", roughness)
    _set_input(bsdf, "IOR", ior)
    _set_input(bsdf, "Specular IOR Level", specular_ior_level)
    _set_input(bsdf, "Coat Weight", coat_weight)
    _set_input(bsdf, "Coat Roughness", coat_roughness)

    layer_weight = nt.nodes.new("ShaderNodeLayerWeight")
    layer_weight.location = (-360, 260)
    layer_weight.inputs["Blend"].default_value = 0.35

    map_range = nt.nodes.new("ShaderNodeMapRange")
    map_range.location = (-120, 260)
    map_range.clamp = True
    map_range.inputs["From Min"].default_value = 0.0
    map_range.inputs["From Max"].default_value = 1.0
    alpha_scale = max(0.0, min(1.0, float(alpha)))
    map_range.inputs["To Min"].default_value = 0.28 * alpha_scale
    map_range.inputs["To Max"].default_value = 0.82 * alpha_scale

    nt.links.new(layer_weight.outputs["Facing"], map_range.inputs["Value"])
    nt.links.new(map_range.outputs["Result"], mix.inputs["Fac"])
    nt.links.new(transparent.outputs["BSDF"], mix.inputs[1])
    nt.links.new(bsdf.outputs["BSDF"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return mat


def _build_materials(element_styles: dict[str, dict]) -> dict:
    materials: dict = {}
    for sym, style in sorted(element_styles.items()):
        shader = style.get("shader", "principled")
        base_color = tuple(style["base_color"])
        alpha = float(style.get("opacity", 1.0))
        if shader == "glass":
            materials[sym] = _create_glass_material(
                f"Mat_{sym}",
                base_color=base_color,
                roughness=float(style["roughness"]),
                specular_ior_level=float(style.get("specular_ior_level", 0.85)),
                coat_weight=float(style["coat_weight"]),
                coat_roughness=float(style["coat_roughness"]),
                ior=float(style.get("coat_ior", 1.52)),
                alpha=alpha,
            )
        else:
            materials[sym] = _create_principled_material(
                f"Mat_{sym}",
                base_color=base_color,
                metallic=float(style["metallic"]),
                roughness=float(style["roughness"]),
                specular_ior_level=float(style.get("specular_ior_level", 0.80)),
                coat_weight=float(style["coat_weight"]),
                coat_roughness=float(style["coat_roughness"]),
                coat_ior=float(style.get("coat_ior", 1.60 if not style["is_metal"] else 1.50)),
                alpha=alpha,
            )
    materials["Default"] = _create_principled_material(
        "Mat_Default",
        base_color=(0.55, 0.60, 0.68, 1.0),
        metallic=0.45,
        roughness=0.14,
        coat_weight=0.70,
        coat_roughness=0.04,
    )
    materials["UnitCell_Frame"] = _create_principled_material(
        "Mat_UnitCell_Frame",
        base_color=(0.82, 0.64, 0.30, 1.0),
        metallic=0.92,
        roughness=0.20,
        specular_ior_level=0.70,
        coat_weight=0.25,
        coat_roughness=0.06,
    )
    return materials


def _cylinder_matrix(p1, p2):
    """Return a 4x4 transform placing a unit-Z cylinder (height=1, centered) from p1 to p2."""
    from mathutils import Matrix, Quaternion, Vector

    v1 = Vector(p1)
    v2 = Vector(p2)
    diff = v2 - v1
    length = diff.length
    if length < 1e-8:
        return None
    direction = diff / length
    z_axis = Vector((0.0, 0.0, 1.0))

    dot = z_axis.dot(direction)
    if dot < -0.999999:
        rot = Quaternion((1.0, 0.0, 0.0), math.pi)
    else:
        rot = z_axis.rotation_difference(direction)

    mid = (v1 + v2) * 0.5
    mat_loc = Matrix.Translation(mid)
    mat_rot = rot.to_matrix().to_4x4()
    mat_scale = Matrix.Diagonal((1.0, 1.0, length, 1.0))
    return mat_loc @ mat_rot @ mat_scale


def _add_cylinder_to_bm(bm, p1, p2, radius: float, segments: int = 20, cap_ends: bool = False) -> None:
    import bmesh

    mat = _cylinder_matrix(p1, p2)
    if mat is None:
        return
    ret = bmesh.ops.create_cone(
        bm,
        cap_ends=cap_ends,
        cap_tris=False,
        segments=segments,
        radius1=radius,
        radius2=radius,
        depth=1.0,
        matrix=mat,
    )
    verts = set(ret["verts"])
    for f in bm.faces:
        if all(v in verts for v in f.verts):
            f.smooth = True


def _add_sphere_to_bm(bm, center, radius: float, u_segments: int = 16, v_segments: int = 10) -> None:
    import bmesh
    from mathutils import Matrix, Vector

    ret = bmesh.ops.create_uvsphere(
        bm,
        u_segments=u_segments,
        v_segments=v_segments,
        radius=radius,
        matrix=Matrix.Translation(Vector(center)),
    )
    verts = set(ret["verts"])
    for f in bm.faces:
        if all(v in verts for v in f.verts):
            f.smooth = True


def _make_collection(name: str, parent):
    import bpy

    col = bpy.data.collections.new(name)
    parent.children.link(col)
    return col


def _build_atom_mesh(symbol: str, radius: float, material):
    import bmesh
    import bpy

    mesh = bpy.data.meshes.new(f"Mesh_Atom_{symbol}")
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=radius)
    for f in bm.faces:
        f.smooth = True
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(material)
    return mesh


def _build_atoms(
    atoms_data: list[dict],
    element_styles: dict[str, dict],
    materials: dict,
    root_col,
    templates: dict | None = None,
) -> dict:
    import bpy

    col = _make_collection("Atoms", root_col)
    sub_cols = {}
    if templates is None:
        templates = {}
    for i, atom in enumerate(atoms_data):
        sym = atom["symbol"]
        style_key = atom.get("style_id") or sym
        if style_key not in templates:
            mat = materials.get(style_key, materials["Default"])
            rad = float(element_styles[style_key]["radius"]) if style_key in element_styles else 0.50
            templates[style_key] = _build_atom_mesh(style_key, rad, mat)
        if sym not in sub_cols:
            sub_cols[sym] = _make_collection(f"Atoms_{sym}", col)
        obj = bpy.data.objects.new(f"{sym}_{i}", templates[style_key])
        obj.location = tuple(atom["pos"])
        sub_cols[sym].objects.link(obj)
    return templates


def _clear_collection_hierarchy(name: str, keep_meshes: set | None = None) -> None:
    """Remove a top-level collection, its child collections, objects, and non-shared meshes."""
    import bpy

    col = bpy.data.collections.get(name)
    if col is None:
        return
    keep = keep_meshes or set()

    def _collect(c):
        objs = list(c.objects)
        cols = [c]
        for child in list(c.children):
            co, cc = _collect(child)
            objs.extend(co)
            cols.extend(cc)
        return objs, cols

    objs, cols = _collect(col)
    meshes_to_remove = set()
    for obj in objs:
        if obj.type == "MESH" and obj.data is not None and obj.data not in keep:
            meshes_to_remove.add(obj.data)
        bpy.data.objects.remove(obj, do_unlink=True)
    for c in reversed(cols):
        bpy.data.collections.remove(c)
    for m in meshes_to_remove:
        if m.users == 0:
            bpy.data.meshes.remove(m)


def _remove_lineart_objects() -> None:
    import bpy

    for obj in [o for o in bpy.data.objects if o.name.startswith("LineArt")]:
        data = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        if data is not None and data.users == 0:
            bpy.data.grease_pencils.remove(data)
    for mat in [m for m in bpy.data.materials if m.name.startswith("GP_") and m.users == 0]:
        bpy.data.materials.remove(mat)


def _build_bonds(
    atoms_data: list[dict],
    bonds_data: list[dict],
    materials: dict,
    root_col,
    bond_radius: float = BOND_RADIUS,
) -> None:
    import bmesh
    import bpy
    from mathutils import Vector

    if not bonds_data:
        return

    col = _make_collection("Bonds", root_col)
    bms: dict[tuple[str, float], bmesh.types.BMesh] = {}

    for bond in bonds_data:
        ai = atoms_data[bond["i"]]
        aj = atoms_data[bond["j"]]
        pi = Vector(ai["pos"])
        pj = Vector(aj["pos"])
        mid = (pi + pj) * 0.5
        si = bond.get("style_i") or bond["sym_i"]
        sj = bond.get("style_j") or bond["sym_j"]
        ri = float(bond.get("rad_i", bond_radius))
        rj = float(bond.get("rad_j", bond_radius))

        if ri > 0.0:
            ki = (si, round(ri, 4))
            if ki not in bms:
                bms[ki] = bmesh.new()
            _add_cylinder_to_bm(bms[ki], pi, mid, ri, segments=20, cap_ends=False)
        if rj > 0.0:
            kj = (sj, round(rj, 4))
            if kj not in bms:
                bms[kj] = bmesh.new()
            _add_cylinder_to_bm(bms[kj], mid, pj, rj, segments=20, cap_ends=False)

    for (style_key, rad), bm in sorted(bms.items()):
        mesh = bpy.data.meshes.new(f"Mesh_Bonds_{style_key}_{rad:.4f}")
        bm.to_mesh(mesh)
        bm.free()
        mesh.materials.append(materials.get(style_key, materials["Default"]))
        obj = bpy.data.objects.new(f"Bonds_{style_key}_{rad:.4f}", mesh)
        col.objects.link(obj)


def _build_polyhedra(
    polyhedra_data: list[dict],
    styles_map: dict[str, dict],
    materials: dict,
    root_col,
) -> None:
    """Build flat-faceted coordination polyhedra and optional sharp wireframe edges."""
    import bmesh
    import bpy

    if not polyhedra_data:
        return

    col = _make_collection("Polyhedra", root_col)
    by_style: dict[str, list[dict]] = {}
    for p in polyhedra_data:
        sid = str(p.get("style_id") or p.get("symbol") or "Default")
        by_style.setdefault(sid, []).append(p)

    edge_radius = 0.028
    for sid, plist in sorted(by_style.items()):
        bm = bmesh.new()
        edge_bm = bmesh.new()
        has_edges = False
        for p in plist:
            verts = p.get("vertices") or []
            faces = p.get("faces") or []
            if len(verts) < 3 or not faces:
                continue
            bm_verts = [bm.verts.new(tuple(v)) for v in verts]
            for tri in faces:
                if len(tri) != 3:
                    continue
                try:
                    f = bm.faces.new((bm_verts[tri[0]], bm_verts[tri[1]], bm_verts[tri[2]]))
                    f.smooth = False
                except ValueError:
                    pass
            if p.get("show_edges", True):
                for edge in p.get("edges") or []:
                    if len(edge) == 2:
                        _add_cylinder_to_bm(
                            edge_bm,
                            verts[edge[0]],
                            verts[edge[1]],
                            edge_radius,
                            segments=10,
                            cap_ends=False,
                        )
                        has_edges = True

        mesh = bpy.data.meshes.new(f"Mesh_Polyhedra_{sid}")
        bm.to_mesh(mesh)
        bm.free()
        mesh.materials.append(materials.get(sid, materials["Default"]))
        obj = bpy.data.objects.new(f"Polyhedra_{sid}", mesh)
        col.objects.link(obj)

        if has_edges:
            style = styles_map.get(sid) or {}
            bc = style.get("base_color") or (0.55, 0.60, 0.68, 1.0)
            op = float(style.get("opacity", 0.45))
            edge_mat = _create_principled_material(
                f"Mat_PolyEdge_{sid}",
                base_color=(0.35 * float(bc[0]), 0.35 * float(bc[1]), 0.35 * float(bc[2]), 1.0),
                metallic=0.15,
                roughness=0.25,
                coat_weight=0.2,
                coat_roughness=0.08,
                alpha=min(1.0, op + 0.35),
            )
            emesh = bpy.data.meshes.new(f"Mesh_PolyhedraEdges_{sid}")
            edge_bm.to_mesh(emesh)
            emesh.materials.append(edge_mat)
            eobj = bpy.data.objects.new(f"PolyhedraEdges_{sid}", emesh)
            col.objects.link(eobj)
        edge_bm.free()


def _build_unit_cell(
    corners: list[list[float]],
    edges: list[list[int]],
    bbox_radius: float,
    materials: dict,
    root_col,
) -> None:
    import bmesh
    import bpy

    if not corners or not edges:
        return

    edge_radius = max(0.025, min(0.09, 0.0025 * bbox_radius))
    col = _make_collection("UnitCell", root_col)
    bm = bmesh.new()
    for ia, ib in edges:
        _add_cylinder_to_bm(bm, corners[ia], corners[ib], edge_radius, segments=16, cap_ends=False)
    for pt in corners:
        _add_sphere_to_bm(bm, pt, edge_radius, u_segments=16, v_segments=10)

    mesh = bpy.data.meshes.new("Mesh_UnitCell_Frame")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(materials["UnitCell_Frame"])
    obj = bpy.data.objects.new("UnitCell_Frame", mesh)
    col.objects.link(obj)


def _setup_world(scene, bg: dict, env_strength: float = 1.15) -> None:
    import bpy

    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    _ensure_nodes(world)
    nt = world.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    out.location = (650, 0)

    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.location = (420, 0)

    light_path = nt.nodes.new("ShaderNodeLightPath")
    light_path.location = (120, 260)

    # Camera background: studio gradient, solid colour (for .blend viewport), or neutral
    bg_cam = nt.nodes.new("ShaderNodeBackground")
    bg_cam.location = (180, -140)
    bg_cam.inputs["Strength"].default_value = 1.0

    if bg["mode"] == "studio":
        tc_cam = nt.nodes.new("ShaderNodeTexCoord")
        tc_cam.location = (-520, -180)
        sep_cam = nt.nodes.new("ShaderNodeSeparateXYZ")
        sep_cam.location = (-320, -180)
        ramp_cam = nt.nodes.new("ShaderNodeValToRGB")
        ramp_cam.location = (-100, -180)
        cr = ramp_cam.color_ramp
        cr.elements[0].position = 0.0
        cr.elements[0].color = (0.015, 0.020, 0.034, 1.0)
        cr.elements[1].position = 0.55
        cr.elements[1].color = (0.042, 0.055, 0.082, 1.0)
        e_top = cr.elements.new(1.0)
        e_top.color = (0.012, 0.016, 0.028, 1.0)

        nt.links.new(tc_cam.outputs["Window"], sep_cam.inputs["Vector"])
        nt.links.new(sep_cam.outputs["Y"], ramp_cam.inputs["Fac"])
        nt.links.new(ramp_cam.outputs["Color"], bg_cam.inputs["Color"])
    elif bg["mode"] == "solid" and bg.get("linear"):
        bg_cam.inputs["Color"].default_value = tuple(bg["linear"])
    else:
        bg_cam.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)

    # Reflection environment: crisp high-contrast procedural studio softbox strips
    bg_env = nt.nodes.new("ShaderNodeBackground")
    bg_env.location = (180, 60)
    bg_env.inputs["Strength"].default_value = float(env_strength)

    tc_env = nt.nodes.new("ShaderNodeTexCoord")
    tc_env.location = (-520, 80)
    sep_env = nt.nodes.new("ShaderNodeSeparateXYZ")
    sep_env.location = (-320, 80)
    ramp_env = nt.nodes.new("ShaderNodeValToRGB")
    ramp_env.location = (-100, 80)
    ecr = ramp_env.color_ramp
    ecr.interpolation = "LINEAR"
    ecr.elements[0].position = 0.0
    ecr.elements[0].color = (0.05, 0.07, 0.11, 1.0)
    ecr.elements[1].position = 0.30
    ecr.elements[1].color = (0.14, 0.20, 0.30, 1.0)
    stops = [
        (0.42, (0.95, 0.97, 1.00, 1.0)),
        (0.48, (0.08, 0.11, 0.18, 1.0)),
        (0.62, (0.68, 0.82, 1.00, 1.0)),
        (0.69, (0.12, 0.14, 0.20, 1.0)),
        (0.84, (1.00, 0.96, 0.90, 1.0)),
        (0.92, (0.10, 0.13, 0.20, 1.0)),
    ]
    for pos, col in stops:
        elem = ecr.elements.new(pos)
        elem.color = col

    env_map = nt.nodes.new("ShaderNodeMapRange")
    env_map.location = (-210, 80)
    env_map.inputs["From Min"].default_value = -1.0
    env_map.inputs["From Max"].default_value = 1.0

    nt.links.new(tc_env.outputs["Normal"], sep_env.inputs["Vector"])
    nt.links.new(sep_env.outputs["Z"], env_map.inputs["Value"])
    nt.links.new(env_map.outputs["Result"], ramp_env.inputs["Fac"])
    nt.links.new(ramp_env.outputs["Color"], bg_env.inputs["Color"])

    nt.links.new(light_path.outputs["Is Camera Ray"], mix.inputs["Fac"])
    nt.links.new(bg_env.outputs["Background"], mix.inputs[1])
    nt.links.new(bg_cam.outputs["Background"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])


def _aim_object_at(obj, target) -> None:
    from mathutils import Vector

    direction = Vector(target) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def _add_light(
    name: str,
    light_type: str,
    location,
    color: tuple[float, float, float],
    intensity: float,
    size_x: float,
    size_y: float,
    col,
    target=(0.0, 0.0, 0.0),
    shadows: bool = True,
):
    import bpy
    from mathutils import Vector

    lt = light_type.upper()
    if lt not in ("AREA", "POINT", "SUN", "SPOT"):
        lt = "AREA"

    light_data = bpy.data.lights.new(name=name, type=lt)
    light_data.color = tuple(color)
    light_data.use_shadow = bool(shadows)

    loc_vec = Vector(location)
    tgt_vec = Vector(target)
    dist = (loc_vec - tgt_vec).length

    if lt == "AREA":
        light_data.shape = "RECTANGLE"
        light_data.size = size_x
        light_data.size_y = size_y
        light_data.energy = intensity * (dist ** 2)
    elif lt == "SUN":
        light_data.angle = max(0.005, min(math.pi / 2.0, math.radians(size_x * 4.0)))
        light_data.energy = intensity
    else:
        light_data.shadow_soft_size = size_x
        light_data.energy = intensity * (dist ** 2)

    light_obj = bpy.data.objects.new(name=name, object_data=light_data)
    light_obj.location = tuple(loc_vec)
    if lt != "POINT":
        _aim_object_at(light_obj, tgt_vec)
    col.objects.link(light_obj)
    return light_obj


def _setup_lighting(
    bbox_radius: float,
    root_col,
    cam_obj=None,
    lighting: dict | None = None,
) -> None:
    from mathutils import Euler, Matrix, Vector

    col = _make_collection("Lights", root_col)
    r = bbox_radius

    if cam_obj is not None:
        cam_rot = cam_obj.rotation_euler.to_matrix()
    else:
        cam_rot = Matrix.Identity(3)

    if lighting is None:
        lighting = {
            "azimuth_deg": 0.0,
            "elevation_deg": 0.0,
            "lights": [
                {"name": "Key_Softbox", "type": "area", "space": "camera", "location": (2.0, 1.8, 2.2), "target": (0.0, 0.0, 0.0), "intensity": 5.0, "color": (1.0, 0.96, 0.90), "size": 1.4, "size_y": 1.1, "shadows": True},
                {"name": "Fill_Softbox", "type": "area", "space": "camera", "location": (-2.2, -0.4, 1.6), "target": (0.0, 0.0, 0.0), "intensity": 2.0, "color": (0.74, 0.87, 1.0), "size": 1.8, "size_y": 1.4, "shadows": True},
                {"name": "Rim_Strip", "type": "area", "space": "camera", "location": (-1.4, 2.0, -2.2), "target": (0.0, 0.0, 0.0), "intensity": 4.5, "color": (1.0, 1.0, 1.0), "size": 2.2, "size_y": 0.6, "shadows": True},
                {"name": "Top_Softbox", "type": "area", "space": "camera", "location": (0.0, 2.8, 0.6), "target": (0.0, 0.0, 0.0), "intensity": 2.6, "color": (0.94, 0.97, 1.0), "size": 1.6, "size_y": 1.6, "shadows": True},
            ],
        }

    az = math.radians(float(lighting.get("azimuth_deg", 0.0)))
    el = math.radians(float(lighting.get("elevation_deg", 0.0)))
    rig_rot = Euler((el, az, 0.0), "YXZ").to_matrix()
    basis = cam_rot @ rig_rot
    cam_right = basis @ Vector((1.0, 0.0, 0.0))
    cam_up = basis @ Vector((0.0, 1.0, 0.0))
    cam_front = basis @ Vector((0.0, 0.0, 1.0))

    def _to_world(vec_xyz, space: str) -> Vector:
        vx, vy, vz = (float(vec_xyz[0]), float(vec_xyz[1]), float(vec_xyz[2]))
        if space == "world":
            return rig_rot @ Vector((vx * r, vy * r, vz * r))
        return cam_right * (vx * r) + cam_up * (vy * r) + cam_front * (vz * r)

    for lt in lighting.get("lights", []):
        space = str(lt.get("space", "camera")).lower()
        loc = _to_world(lt.get("location", (2.0, 1.8, 2.2)), space)
        tgt = _to_world(lt.get("target", (0.0, 0.0, 0.0)), space)
        lt_type = str(lt.get("type", "area")).lower()
        size_x = float(lt.get("size", 1.4))
        size_y = float(lt.get("size_y", size_x))
        if lt_type != "sun":
            size_x *= r
            size_y *= r
        _add_light(
            name=str(lt.get("name", "Light")),
            light_type=lt_type,
            location=loc,
            target=tgt,
            color=tuple(float(c) for c in lt.get("color", (1.0, 1.0, 1.0))),
            intensity=float(lt.get("intensity", 4.0)),
            size_x=size_x,
            size_y=size_y,
            col=col,
            shadows=bool(lt.get("shadows", True)),
        )


def _setup_camera(
    scene,
    bbox_radius: float,
    root_col,
    view_dir=(0.0, 0.0, 1.0),
    projection: str = "orthographic",
    zoom: float = 1.0,
):
    import bpy
    from mathutils import Vector

    z = max(0.05, float(zoom))
    cam_data = bpy.data.cameras.new("Camera")
    cam_data.lens = 60.0
    cam_data.sensor_width = 36.0
    cam_data.clip_start = max(0.01, bbox_radius * 0.005)
    cam_data.clip_end = max(500.0, bbox_radius * 20.0)

    res_x = scene.render.resolution_x
    res_y = scene.render.resolution_y
    aspect = res_x / res_y if res_y else 1.0
    half_fov_h = math.atan((cam_data.sensor_width * 0.5) / cam_data.lens)
    half_fov_v = math.atan(math.tan(half_fov_h) / aspect)
    limiting_half_fov = min(half_fov_h, half_fov_v)
    fill_factor = 0.96
    distance = (bbox_radius / fill_factor) / math.sin(limiting_half_fov)

    if projection == "orthographic":
        cam_data.type = "ORTHO"
        cam_data.sensor_fit = "AUTO"
        cam_data.ortho_scale = ((2.0 * bbox_radius / fill_factor) * max(aspect, 1.0 / aspect)) / z
    else:
        cam_data.type = "PERSP"
        cam_data.lens = 60.0 * z

    cam_dir = Vector(tuple(view_dir)).normalized()
    cam_obj = bpy.data.objects.new("Camera", cam_data)
    cam_obj.location = cam_dir * distance

    # Match VESTA's default identity orientation exactly when viewing along +c / -c
    if cam_dir.z > 0.999999:
        cam_obj.rotation_euler = (0.0, 0.0, 0.0)
    elif cam_dir.z < -0.999999:
        cam_obj.rotation_euler = (math.pi, 0.0, 0.0)
    else:
        _aim_object_at(cam_obj, (0.0, 0.0, 0.0))

    root_col.objects.link(cam_obj)
    scene.camera = cam_obj
    return cam_obj


def _configure_render(
    scene,
    width: int,
    height: int,
    samples: int,
    output_png: str,
    bg: dict,
    exposure: float = -0.25,
) -> None:
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.02
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"

    scene.cycles.max_bounces = 12
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 6
    scene.cycles.transmission_bounces = 8
    scene.cycles.transparent_max_bounces = 24

    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = bg["mode"] in ("solid", "transparent")
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.filepath = output_png

    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Punchy"
    scene.view_settings.exposure = float(exposure)


def _normalize_svg_layer_widths(svg_path: str, layer_widths: dict[str, float]) -> None:
    """Set crisp uniform stroke-width per Grease Pencil layer group in the exported SVG.

    In headless Blender 5.x, region_3d.perspective_matrix cannot be refreshed via
    r3d.update() (which segfaults without an OpenGL context), so Blender's SVG
    exporter can compute skewed per-stroke widths from a stale viewport matrix.
    Normalizing per layer keeps every contour crisp and publication-ready.
    """
    path = Path(svg_path)
    text = path.read_text(encoding="utf-8")

    def _replace_layer_group(match: re.Match[str]) -> str:
        layer_name = match.group(1)
        layer_uuid = match.group(2)
        body = match.group(3)
        width = layer_widths.get(layer_name)
        if width is not None:
            body = re.sub(
                r'stroke-width="[0-9.]+"',
                f'stroke-width="{width:.2f}"',
                body,
            )
        return f'<g id="layer.{layer_name}.{layer_uuid}">{body}</g>'

    pattern = re.compile(
        r'<g id="layer\.([^."]+)\.([^"]+)">(.*?)</g>',
        re.DOTALL,
    )
    updated = pattern.sub(_replace_layer_group, text)
    path.write_text(updated, encoding="utf-8")


def _inject_svg_background(svg_path: str, bg: dict) -> None:
    """Insert a matching background rect or studio gradient right after the opening <svg> tag."""
    if bg["mode"] == "transparent":
        return

    if bg["mode"] == "solid" and bg.get("hex"):
        bg_markup = f'\n\t<rect width="100%" height="100%" fill="{bg["hex"]}" />'
    elif bg["mode"] == "studio":
        bg_markup = (
            '\n\t<defs>'
            '<linearGradient id="studio_bg" x1="0" y1="0" x2="0" y2="1">'
            '<stop offset="0%" stop-color="#1c2231" />'
            '<stop offset="45%" stop-color="#384255" />'
            '<stop offset="100%" stop-color="#202636" />'
            '</linearGradient>'
            '</defs>'
            '\n\t<rect width="100%" height="100%" fill="url(#studio_bg)" />'
        )
    else:
        return

    path = Path(svg_path)
    text = path.read_text(encoding="utf-8")
    updated, count = re.subn(r"(<svg\b[^>]*>)", rf"\1{bg_markup}", text, count=1)
    if count:
        path.write_text(updated, encoding="utf-8")


def _build_and_export_lineart_svg(
    scene,
    root_col,
    element_styles: dict[str, dict],
    bbox_radius: float,
    bg: dict,
    svg_out: str,
) -> None:
    """Bake multi-layer color-coded Grease Pencil Line Art and export to SVG."""
    import bpy

    scene.frame_start = 1
    scene.frame_end = 1
    scene.frame_set(1)

    gp_data = bpy.data.grease_pencils.new("LineArt")
    gp_obj = bpy.data.objects.new("LineArt", gp_data)
    gp_obj.hide_render = True
    root_col.objects.link(gp_obj)

    rad_scale = max(0.25, bbox_radius / 22.0)

    # Bottom-to-top layer order: UnitCell -> Bonds -> H -> non-metals -> metals
    layer_specs: list[tuple[str, tuple, float, float]] = [
        ("UnitCell", (0.60, 0.42, 0.12, 1.0), 0.085 * rad_scale, 2.2),
        ("Bonds", (0.16, 0.18, 0.22, 1.0), 0.075 * rad_scale, 1.6),
    ]

    atom_cols = [c for c in bpy.data.collections if c.name.startswith("Atoms_")]

    def _atom_sort_key(col) -> tuple[int, str]:
        sym = col.name[len("Atoms_"):]
        if sym == "H":
            return (0, sym)
        style = element_styles.get(sym, {})
        if not style.get("is_metal", False):
            return (1, sym)
        return (2, sym)

    for col in sorted(atom_cols, key=_atom_sort_key):
        sym = col.name[len("Atoms_"):]
        style = element_styles.get(sym)
        if style is not None:
            svg_rgba = tuple(style["svg_color"])
            if sym == "H":
                gp_rad, svg_w = 0.085 * rad_scale, 1.7
            elif not style["is_metal"]:
                gp_rad, svg_w = 0.115 * rad_scale, 2.1
            else:
                gp_rad, svg_w = 0.140 * rad_scale, 2.4
        else:
            svg_rgba = (0.20, 0.24, 0.30, 1.0)
            gp_rad, svg_w = 0.110 * rad_scale, 2.0
        layer_specs.append((col.name, svg_rgba, gp_rad, svg_w))

    created_layers = []
    layer_widths: dict[str, float] = {}
    for col_name, linear_rgba, radius, svg_width in layer_specs:
        col = bpy.data.collections.get(col_name)
        if col is None or len(col.objects) == 0:
            continue

        layer = gp_data.layers.new(col_name, set_active=True)
        layer.frames.new(1)

        mat = bpy.data.materials.new(f"GP_{col_name}")
        bpy.data.materials.create_gpencil_data(mat)
        mat.grease_pencil.color = linear_rgba
        if bpy.app.version < (5, 0):
            mat.grease_pencil.show_stroke = True
            mat.grease_pencil.show_fill = False
        gp_data.materials.append(mat)

        mod = gp_obj.modifiers.new(f"LA_{col_name}", "LINEART")
        mod.source_type = "COLLECTION"
        mod.source_collection = col
        mod.target_layer = layer.name
        mod.target_material = mat
        mod.use_cache = True
        mod.radius = radius
        mod.use_contour = True
        mod.use_crease = False
        mod.use_intersection = True

        created_layers.append(layer)
        layer_widths[col_name] = svg_width

    if not created_layers:
        print("Warning: no collections found for Line Art SVG export.")
        return

    for obj in list(bpy.context.selected_objects):
        obj.select_set(False)
    gp_obj.select_set(True)
    bpy.context.view_layer.objects.active = gp_obj
    bpy.context.view_layer.update()

    bpy.ops.object.lineart_bake_strokes()

    counts = {
        layer.name: len(layer.frames[0].drawing.strokes) if layer.frames and layer.frames[0].drawing else 0
        for layer in created_layers
    }
    print(f"Baked Line Art strokes: {counts}")

    # Align the active 3D viewport to scene.camera (do NOT call r3d.update(),
    # which segfaults in --background mode without an OpenGL context).
    if scene.camera is not None:
        wm = bpy.context.window_manager
        if wm and wm.windows:
            for area in wm.windows[0].screen.areas:
                if area.type == "VIEW_3D":
                    r3d = area.spaces[0].region_3d
                    r3d.view_perspective = "CAMERA"
                    r3d.view_matrix = scene.camera.matrix_world.inverted()
                    break

    bpy.ops.wm.grease_pencil_export_svg(
        filepath=svg_out,
        selected_object_type="ACTIVE",
        frame_mode="ACTIVE",
        use_clip_camera=True,
        use_uniform_width=True,
        use_fill=False,
    )
    _normalize_svg_layer_widths(svg_out, layer_widths)
    _inject_svg_background(svg_out, bg)
    print(f"Exported SVG: {svg_out}")


def run_blender_stage(argv: list[str]) -> None:
    import bpy

    parser = argparse.ArgumentParser(description="Blender rendering stage for CIF/EXTXYZ structures")
    parser.add_argument("--blender-stage", required=True)
    parser.add_argument("--output", default="")
    parser.add_argument("--svg-out", default="")
    parser.add_argument("--svg-only", action="store_true")
    parser.add_argument("--blend-out", default="")
    parser.add_argument("--frames-dir", default="")
    parser.add_argument("--width", type=int, default=1440)
    parser.add_argument("--height", type=int, default=1440)
    parser.add_argument("--samples", type=int, default=64)
    parser.add_argument("--no-unit-cell", action="store_true")
    args = parser.parse_args(argv)

    data = json.loads(Path(args.blender_stage).read_text(encoding="utf-8"))

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    root_col = scene.collection

    bg = data.get("bg") or {"mode": "solid", "rgb": [255, 255, 255], "hex": "#ffffff", "linear": [1.0, 1.0, 1.0, 1.0]}
    lighting = data.get("lighting") or {}

    _configure_render(
        scene,
        args.width,
        args.height,
        args.samples,
        args.output,
        bg,
        exposure=float(lighting.get("exposure", -0.25)),
    )
    _setup_world(scene, bg, env_strength=float(lighting.get("env_strength", 1.15)))

    element_styles = data["element_styles"]
    styles_map = data.get("style_table") or element_styles
    bbox_radius = float(data["bbox_radius"])
    bond_radius = float(data.get("bond_radius", BOND_RADIUS))
    materials = _build_materials(styles_map)

    view_dir = data.get("view_dir") or (0.0, 0.0, 1.0)
    projection = data.get("projection") or "orthographic"
    zoom = float(data.get("zoom") or 1.0)
    cam_obj = _setup_camera(scene, bbox_radius, root_col, view_dir=view_dir, projection=projection, zoom=zoom)
    _setup_lighting(bbox_radius, root_col, cam_obj=cam_obj, lighting=lighting or None)

    frames = data.get("frames") or [data]
    is_traj = len(frames) > 1
    atom_templates: dict = {}

    if not is_traj:
        frame_data = frames[0]
        _build_atoms(frame_data["atoms"], styles_map, materials, root_col, templates=atom_templates)
        _build_bonds(frame_data["atoms"], frame_data["bonds"], materials, root_col, bond_radius=bond_radius)
        _build_polyhedra(frame_data.get("polyhedra") or [], styles_map, materials, root_col)
        if not args.no_unit_cell and frame_data["cell_corners"]:
            _build_unit_cell(frame_data["cell_corners"], frame_data["cell_edges"], bbox_radius, materials, root_col)

        if args.svg_out:
            _build_and_export_lineart_svg(scene, root_col, element_styles, bbox_radius, bg, args.svg_out)

        if args.blend_out:
            bpy.ops.wm.save_as_mainfile(filepath=args.blend_out)
            print(f"Saved Blender file: {args.blend_out}")

        if args.output and not args.svg_only:
            bpy.ops.render.render(write_still=True)
            print(f"Rendered image: {args.output}")
        return

    frames_dir = Path(args.frames_dir)
    frames_dir.mkdir(parents=True, exist_ok=True)
    n_frames = len(frames)

    for idx, frame_data in enumerate(frames):
        keep_meshes = set(atom_templates.values())
        _clear_collection_hierarchy("Atoms", keep_meshes=keep_meshes)
        _clear_collection_hierarchy("Bonds")
        _clear_collection_hierarchy("Polyhedra")
        _clear_collection_hierarchy("UnitCell")
        _remove_lineart_objects()

        _build_atoms(frame_data["atoms"], styles_map, materials, root_col, templates=atom_templates)
        _build_bonds(frame_data["atoms"], frame_data["bonds"], materials, root_col, bond_radius=bond_radius)
        _build_polyhedra(frame_data.get("polyhedra") or [], styles_map, materials, root_col)
        if not args.no_unit_cell and frame_data["cell_corners"]:
            _build_unit_cell(frame_data["cell_corners"], frame_data["cell_edges"], bbox_radius, materials, root_col)

        if args.svg_out or args.svg_only:
            svg_frame_path = str(frames_dir / f"frame_{idx:04d}.svg")
            _build_and_export_lineart_svg(scene, root_col, element_styles, bbox_radius, bg, svg_frame_path)

        if args.blend_out and idx == 0:
            bpy.ops.wm.save_as_mainfile(filepath=args.blend_out)
            print(f"Saved Blender file (frame 0): {args.blend_out}")

        if not args.svg_only:
            png_frame_path = str(frames_dir / f"frame_{idx:04d}.png")
            scene.render.filepath = png_frame_path
            bpy.ops.render.render(write_still=True)
            print(f"Rendered frame {idx + 1}/{n_frames}: {png_frame_path}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if typer is not None:
    app = typer.Typer(
        add_completion=False,
        help="Read any .cif or .extxyz file in janus Python and render it with Blender.",
    )

    @app.command()
    def cli(
        input_file: Annotated[
            Optional[str],
            typer.Argument(help="Input structure file (.cif, .extxyz, .xyz, or any ASE-readable format)."),
        ] = None,
        config: Annotated[
            Optional[Path],
            typer.Option("-c", "--config", help="Load settings from a YAML (.yaml/.yml), TOML (.toml), or JSON (.json) config file."),
        ] = None,
        save_config: Annotated[
            Optional[str],
            typer.Option("--save-config", "--dump-config", help="Write the effective validated config to a YAML/JSON path (or '-' for stdout) and exit."),
        ] = None,
        output: Annotated[
            Optional[str],
            typer.Option("-o", "--output", help="Output path (.png for Cycles render, or .svg for Line Art SVG-only; defaults to <stem>_render.png)."),
        ] = None,
        svg_out: Annotated[
            Optional[str],
            typer.Option("--svg-out", help="Optional Grease Pencil Line Art SVG output path (can be combined with PNG render)."),
        ] = None,
        svg_only: Annotated[
            Optional[bool],
            typer.Option("--svg-only/--no-svg-only", help="Skip Cycles PNG render and export only the Grease Pencil Line Art SVG (and .blend)."),
        ] = None,
        blend_out: Annotated[
            Optional[str],
            typer.Option("--blend-out", help="Output .blend path (defaults to <stem>.blend; pass '' to skip)."),
        ] = None,
        frame: Annotated[
            Optional[str],
            typer.Option("--frame", help="Frame index (e.g. 0, 3) or ASE slice (e.g. 0:20:2). Omit to render all frames (film if >1)."),
        ] = None,
        fps: Annotated[
            Optional[float],
            typer.Option("--fps", help="Frames per second for film output (default: 24)."),
        ] = None,
        save_frames: Annotated[
            Optional[bool],
            typer.Option("--save-frames/--no-save-frames", help="Keep independent frame images in a folder (default folder: <stem>_frames/)."),
        ] = None,
        frames_dir: Annotated[
            Optional[str],
            typer.Option("--frames-dir", help="Folder to save independent frame images (implies --save-frames)."),
        ] = None,
        repeat: Annotated[
            Optional[tuple[int, int, int]],
            typer.Option("--repeat", metavar="NX NY NZ", help="Optional supercell repeat for periodic structures (e.g., --repeat 2 2 2)."),
        ] = None,
        bond_scale: Annotated[
            Optional[float],
            typer.Option("--bond-scale", help="Multiplier on covalent radii sums for bond detection."),
        ] = None,
        boundary: Annotated[
            Optional[str],
            typer.Option("--boundary", help="Boundary mode: 'vesta' (default; completes metal clusters and organic linkers/guests across PBC), 'complete' (compact 2-hop rings), or 'raw'."),
        ] = None,
        color_scheme: Annotated[
            Optional[str],
            typer.Option("--color-scheme", "--colors", help="Atom colour scheme: studio, jmol, vesta, cpk, vmd, pymol, pastel."),
        ] = None,
        material: Annotated[
            Optional[str],
            typer.Option("--material", "--material-style", help="Material preset: shiny, glossy (plastic), satin (ceramic), matte (chalk/clay), metallic (metal), glass (crystal)."),
        ] = None,
        representation: Annotated[
            Optional[str],
            typer.Option("--representation", "--style", "--rep", help="Drawing representation: ball+stick (default), stick (licorice), wire (wireframe), cpk (vdw/spacefill), covalent, ball+wire."),
        ] = None,
        atom_color: Annotated[
            Optional[list[str]],
            typer.Option("--atom-color", metavar="EL=COLOR", help="Override an individual element's colour (repeatable, e.g., --atom-color Zn=#2563eb)."),
        ] = None,
        select: Annotated[
            Optional[list[str]],
            typer.Option("--select", metavar="SPEC", help="Per-group selection override: 'QUERY: rep=wire, material=glass, color=blue, atom_scale=1.2, opacity=0.6' (repeatable)."),
        ] = None,
        ask: Annotated[
            Optional[str],
            typer.Option("--ask", "--agent", help="Natural-language selection/styling instruction (e.g., \"water wire, the rest ball and stick\")."),
        ] = None,
        agent_backend: Annotated[
            Optional[str],
            typer.Option("--agent-backend", help="Selection/recipe agent backend: auto (default), local, agy, gemini-cli, claude-cli, codex-cli, custom-cmd, custom-url, gemini-api, anthropic-api, openai-api, ollama."),
        ] = None,
        do_instruction: Annotated[
            Optional[str],
            typer.Option("--do", metavar="INSTRUCTION", help="Natural-language scene edit instruction compiled into a recipe step (e.g., \"look down c*, dramatic lighting, metal polyhedra\")."),
        ] = None,
        recipe_path: Annotated[
            Optional[Path],
            typer.Option("--recipe", metavar="PATH", help="Load and replay a YAML/JSON scene recipe tape file."),
        ] = None,
        save_recipe_path: Annotated[
            Optional[Path],
            typer.Option("--save-recipe", metavar="PATH", help="Save the active recipe tape (steps) to a YAML/JSON file without exiting."),
        ] = None,
        edit: Annotated[
            Optional[list[str]],
            typer.Option("--edit", metavar="SPEC", help="Home-cell structure edit op: 'delete: QUERY', 'substitute: QUERY -> El', 'replace-group: QUERY -> GROUP[; dihedral=DEG][; source=auto|builtin|file][; nowrap]', 'add-atom: El @ x,y,z ...', or 'add-mol: NAME_OR_PATH @ x,y,z ...' (repeatable)."),
        ] = None,
        save_structure_path: Annotated[
            Optional[Path],
            typer.Option("--save-structure", metavar="PATH", help="Export the edited canonical home-cell structure to a new file (refuses overwriting input)."),
        ] = None,
        list_presets: Annotated[
            bool,
            typer.Option("--list-presets", help="Print available colour schemes, materials, representations, scenes, and light presets and exit."),
        ] = False,
        preset: Annotated[
            Optional[str],
            typer.Option("--preset", "--scene", help="Apply a full scene preset (style + camera + lighting + resolution/samples): screen (default), screen-4k, publication, publication-4k, cover, minimal."),
        ] = None,
        bg_color: Annotated[
            Optional[str],
            typer.Option("--bg-color", "--background", help="Background colour: 'white', 'black', 'studio'/'dark', 'transparent', named colour, '#RRGGBB', or 'r,g,b'."),
        ] = None,
        rotate: Annotated[
            Optional[tuple[float, float, float]],
            typer.Option("--rotate", metavar="RX RY RZ", help="Rotate the centered system around X, Y, Z axes in degrees (order: X -> Y -> Z)."),
        ] = None,
        rx: Annotated[
            Optional[float],
            typer.Option("--rx", help="Rotation angle around X axis in degrees (added to rotate)."),
        ] = None,
        ry: Annotated[
            Optional[float],
            typer.Option("--ry", help="Rotation angle around Y axis in degrees (added to rotate)."),
        ] = None,
        rz: Annotated[
            Optional[float],
            typer.Option("--rz", help="Rotation angle around Z axis in degrees (added to rotate)."),
        ] = None,
        translate: Annotated[
            Optional[tuple[float, float, float]],
            typer.Option("--translate", metavar="TX TY TZ", help="Translate the centered system along view X, Y, Z axes in Angstroms."),
        ] = None,
        view_dir: Annotated[
            Optional[tuple[float, float, float]],
            typer.Option("--view-dir", metavar="VX VY VZ", help="Camera viewing direction vector (default: 0 0 1, VESTA orientation: +a right, +b up, +c out)."),
        ] = None,
        orientation: Annotated[
            Optional[str],
            typer.Option("--orientation", "--view", help="Crystal viewing orientation: 3/4, a, b, c, a*, b*, or c*."),
        ] = None,
        projection: Annotated[
            Optional[str],
            typer.Option("--projection", "--proj", help="Camera projection mode: 'orthographic' (default, aliases 'ortho', 'parallel') or 'perspective' (alias 'persp')."),
        ] = None,
        zoom: Annotated[
            Optional[float],
            typer.Option("--zoom", help="Camera zoom factor (default: 1.0; >1 zooms in, <1 zooms out)."),
        ] = None,
        light_preset: Annotated[
            Optional[str],
            typer.Option("--light-preset", "--lighting", help="Lighting preset: studio (default), soft, dramatic, bright, overhead, vesta, none."),
        ] = None,
        light_energy: Annotated[
            Optional[float],
            typer.Option("--light-energy", "--light-intensity", help="Global multiplier on all light intensities (default: 1.0)."),
        ] = None,
        light_azimuth: Annotated[
            Optional[float],
            typer.Option("--light-azimuth", "--light-angle", help="Rotate the light rig horizontally around the camera up axis in degrees."),
        ] = None,
        light_elevation: Annotated[
            Optional[float],
            typer.Option("--light-elevation", help="Tilt the light rig vertically around the camera right axis in degrees."),
        ] = None,
        light_size: Annotated[
            Optional[float],
            typer.Option("--light-size", help="Global multiplier on softbox/light size (controls highlight & shadow softness)."),
        ] = None,
        key_energy: Annotated[
            Optional[float],
            typer.Option("--key-energy", help="Override key light intensity (0 disables it)."),
        ] = None,
        fill_energy: Annotated[
            Optional[float],
            typer.Option("--fill-energy", help="Override fill light intensity (0 disables it)."),
        ] = None,
        rim_energy: Annotated[
            Optional[float],
            typer.Option("--rim-energy", help="Override rim light intensity (0 disables it)."),
        ] = None,
        top_energy: Annotated[
            Optional[float],
            typer.Option("--top-energy", help="Override top light intensity (0 disables it)."),
        ] = None,
        key_color: Annotated[
            Optional[str],
            typer.Option("--key-color", help="Override key light colour (named, '#RRGGBB', or 'r,g,b')."),
        ] = None,
        fill_color: Annotated[
            Optional[str],
            typer.Option("--fill-color", help="Override fill light colour (named, '#RRGGBB', or 'r,g,b')."),
        ] = None,
        rim_color: Annotated[
            Optional[str],
            typer.Option("--rim-color", help="Override rim light colour (named, '#RRGGBB', or 'r,g,b')."),
        ] = None,
        top_color: Annotated[
            Optional[str],
            typer.Option("--top-color", help="Override top light colour (named, '#RRGGBB', or 'r,g,b')."),
        ] = None,
        key_pos: Annotated[
            Optional[tuple[float, float, float]],
            typer.Option("--key-pos", metavar="X Y Z", help="Override key light position in camera space (units of bbox radius)."),
        ] = None,
        fill_pos: Annotated[
            Optional[tuple[float, float, float]],
            typer.Option("--fill-pos", metavar="X Y Z", help="Override fill light position in camera space (units of bbox radius)."),
        ] = None,
        rim_pos: Annotated[
            Optional[tuple[float, float, float]],
            typer.Option("--rim-pos", metavar="X Y Z", help="Override rim light position in camera space (units of bbox radius)."),
        ] = None,
        top_pos: Annotated[
            Optional[tuple[float, float, float]],
            typer.Option("--top-pos", metavar="X Y Z", help="Override top light position in camera space (units of bbox radius)."),
        ] = None,
        env_strength: Annotated[
            Optional[float],
            typer.Option("--env-strength", help="Strength of the procedural reflection environment strips."),
        ] = None,
        exposure: Annotated[
            Optional[float],
            typer.Option("--exposure", help="AgX colour-management exposure in EV stops (default: -0.25)."),
        ] = None,
        shadows: Annotated[
            Optional[bool],
            typer.Option("--shadows/--no-shadows", help="Enable or disable light shadows."),
        ] = None,
        unit_cell: Annotated[
            Optional[bool],
            typer.Option("--unit-cell/--no-unit-cell", help="Show or hide the unit cell wireframe."),
        ] = None,
        width: Annotated[
            Optional[int],
            typer.Option("--width", help="Image width in pixels."),
        ] = None,
        height: Annotated[
            Optional[int],
            typer.Option("--height", help="Image height in pixels."),
        ] = None,
        samples: Annotated[
            Optional[int],
            typer.Option("--samples", help="Cycles samples."),
        ] = None,
        blender: Annotated[
            Optional[str],
            typer.Option("--blender", help="Path to Blender executable."),
        ] = None,
        ffmpeg: Annotated[
            Optional[str],
            typer.Option("--ffmpeg", help="Path to ffmpeg executable for film encoding."),
        ] = None,
        export_only: Annotated[
            Optional[str],
            typer.Option("--export-only", help="Write extracted structure JSON to this path and exit without launching Blender."),
        ] = None,
        gui: Annotated[
            bool,
            typer.Option("--gui", help="Launch the Qt 6 / QML GUI with current options preloaded."),
        ] = False,
        ui_theme: Annotated[
            Optional[str],
            typer.Option("--ui-theme", help="GUI color theme: light, dark, high-contrast-light, high-contrast-dark, deuteranopia, protanopia, tritanopia, achromatopsia."),
        ] = None,
    ) -> None:
        if list_presets:
            _print_presets()
            raise typer.Exit(code=0)

        try:
            merged: dict[str, Any] = load_config_file(config) if config is not None else {}

            recipe_steps: list[dict[str, Any]] = []
            loaded_recipe_base_config: Optional[dict[str, Any]] = None
            if recipe_path is not None:
                from render_atoms.recipe import load_recipe_file

                loaded_recipe = load_recipe_file(recipe_path)
                if loaded_recipe.get("base_config"):
                    loaded_recipe_base_config = dict(loaded_recipe["base_config"])
                    merged.update(loaded_recipe["base_config"])
                recipe_steps.extend(loaded_recipe.get("steps") or [])

            if preset is not None:
                preset_key = _resolve_scene_preset(preset)
                merged.update(SCENE_PRESETS[preset_key])

            # Merge non-None CLI options on top of config-file and preset values
            cli_overrides: dict[str, Any] = {
                "input_file": input_file,
                "output": output,
                "svg_out": svg_out,
                "svg_only": svg_only,
                "blend_out": blend_out,
                "frame": frame,
                "fps": fps,
                "save_frames": save_frames,
                "frames_dir": frames_dir,
                "repeat": repeat,
                "bond_scale": bond_scale,
                "boundary": boundary,
                "color_scheme": color_scheme,
                "material": material,
                "representation": representation,
                "bg_color": bg_color,
                "rotate": rotate,
                "rx": rx,
                "ry": ry,
                "rz": rz,
                "translate": translate,
                "view_dir": view_dir,
                "projection": projection,
                "zoom": zoom,
                "light_preset": light_preset,
                "light_energy": light_energy,
                "light_azimuth": light_azimuth,
                "light_elevation": light_elevation,
                "light_size": light_size,
                "key_energy": key_energy,
                "fill_energy": fill_energy,
                "rim_energy": rim_energy,
                "top_energy": top_energy,
                "key_color": key_color,
                "fill_color": fill_color,
                "rim_color": rim_color,
                "top_color": top_color,
                "key_pos": key_pos,
                "fill_pos": fill_pos,
                "rim_pos": rim_pos,
                "top_pos": top_pos,
                "env_strength": env_strength,
                "exposure": exposure,
                "shadows": shadows,
                "unit_cell": unit_cell,
                "width": width,
                "height": height,
                "samples": samples,
                "blender": blender,
                "ffmpeg": ffmpeg,
                "export_only": export_only,
            }
            for key, val in cli_overrides.items():
                if val is not None:
                    merged[key] = val

            if ui_theme is not None:
                merged["ui_theme"] = ui_theme

            if orientation is not None:
                ori_key = _resolve_orientation(orientation)
                inp_path = Path(str(merged.get("input_file", "MOF-5.cif"))).expanduser().resolve()
                cell_mat = None
                if inp_path.is_file():
                    from ase.io import read as ase_read

                    f_idx = _parse_frame_index(merged.get("frame"))
                    loaded = ase_read(str(inp_path), index=f_idx)
                    first_at = loaded[0] if isinstance(loaded, list) else loaded
                    if bool(first_at.pbc.any()):
                        cell_mat = first_at.get_cell()
                ori_rx, ori_ry, ori_rz = _compute_orientation_euler(cell_mat, ori_key)
                merged["rx"] = ori_rx
                merged["ry"] = ori_ry
                merged["rz"] = ori_rz
                merged["view_dir"] = (0.0, 0.0, 1.0)

            # Merge CLI --atom-color entries on top of config atom_color entries
            if atom_color is not None:
                base_colors = _coerce_atom_color_dict(merged.get("atom_color"))
                cli_colors = _coerce_atom_color_dict(atom_color)
                base_colors.update(cli_colors)
                merged["atom_color"] = base_colors

            # Merge CLI --select and --ask/--agent selection rules
            if select is not None or ask is not None:
                from render_atoms.selections import parse_agent_instruction, parse_cli_select_spec

                sel_rules: list[Any] = list(merged.get("selections") or [])
                if select is not None:
                    for spec in select:
                        sel_rules.append(parse_cli_select_spec(spec))
                if ask is not None and ask.strip():
                    parsed_agent = parse_agent_instruction(
                        ask.strip(),
                        ctx=None,
                        allow_llm=True,
                        backend=agent_backend,
                    )
                    sel_rules.extend(parsed_agent["rules"])
                merged["selections"] = sel_rules

            # Merge CLI --edit structure ops on top of config/recipe base_config ops
            if edit is not None:
                from render_atoms.structure_edit import parse_cli_edit_spec

                ops_list: list[Any] = list(merged.get("structure_ops") or [])
                for spec in edit:
                    ops_list.append(parse_cli_edit_spec(spec))
                merged["structure_ops"] = ops_list

            cfg = RenderConfig.model_validate(merged)

            pre_recipe_cfg: Optional[RenderConfig] = None
            combined_steps: list[dict[str, Any]] = list(recipe_steps)
            if combined_steps or (do_instruction is not None and do_instruction.strip()):
                from render_atoms.recipe import compile_recipe_instruction, evaluate_recipe

                pre_recipe_cfg = cfg
                recipe_cell = None
                inp_path = Path(str(cfg.input_file)).expanduser().resolve()
                if inp_path.is_file():
                    from ase.io import read as ase_read

                    f_idx = _parse_frame_index(cfg.frame)
                    loaded_rec = ase_read(str(inp_path), index=f_idx)
                    first_rec = loaded_rec[0] if isinstance(loaded_rec, list) else loaded_rec
                    if bool(first_rec.pbc.any()):
                        recipe_cell = first_rec.get_cell()

                if combined_steps:
                    cfg = evaluate_recipe(cfg, combined_steps, cell=recipe_cell)

                if do_instruction is not None and do_instruction.strip():
                    do_home_atoms = None
                    if inp_path.is_file():
                        try:
                            from ase.io import read as ase_read
                            from render_atoms.structure_edit import apply_structure_ops

                            loaded_do = ase_read(str(inp_path), index=_parse_frame_index(cfg.frame))
                            atoms_list_do = loaded_do if isinstance(loaded_do, list) else [loaded_do]
                            if len(atoms_list_do) == 1:
                                base_do_atoms = atoms_list_do[0].copy()
                                if cfg.repeat is not None and any(base_do_atoms.pbc):
                                    base_do_atoms = base_do_atoms.repeat(cfg.repeat)
                                do_home_atoms = base_do_atoms
                                enabled_do_ops = [op for op in cfg.structure_ops if op.enabled]
                                if enabled_do_ops:
                                    try:
                                        do_home_atoms = apply_structure_ops(
                                            base_do_atoms,
                                            enabled_do_ops,
                                            bond_scale=cfg.bond_scale,
                                        )["atoms"]
                                    except Exception:
                                        do_home_atoms = base_do_atoms
                        except Exception:
                            do_home_atoms = None

                    res_do = compile_recipe_instruction(
                        do_instruction.strip(),
                        cfg,
                        ctx=None,
                        backend=agent_backend,
                        allow_llm=True,
                        atoms=do_home_atoms,
                    )
                    do_step = res_do["step"]
                    combined_steps.append(do_step)
                    cfg = evaluate_recipe(cfg, [do_step], cell=recipe_cell)

            if save_structure_path is not None:
                from render_atoms.structure_edit import save_edited_structure

                save_res = save_edited_structure(
                    Path(cfg.input_file),
                    save_structure_path,
                    cfg.structure_ops,
                    repeat=cfg.repeat,
                    frame_spec=cfg.frame,
                    bond_scale=cfg.bond_scale,
                )
                print(
                    f"Saved edited structure to {save_res['path']} "
                    f"({save_res['n_atoms']} atoms, {save_res['formula']})"
                )
                if save_res["warning"]:
                    typer.secho(save_res["warning"], fg=typer.colors.YELLOW, err=True)

            if save_recipe_path is not None:
                from render_atoms.recipe import save_recipe_file

                save_recipe_file(
                    combined_steps,
                    save_recipe_path,
                    base_config=loaded_recipe_base_config,
                )

            if save_config is not None:
                save_config_file(cfg, save_config)
                raise typer.Exit(code=0)

            if save_structure_path is not None and not any((
                bool(cfg.output.strip()),
                bool(cfg.svg_out.strip()),
                bool(cfg.svg_only),
                (cfg.blend_out is not None and cfg.blend_out != ""),
                bool(cfg.export_only),
                bool(gui),
            )):
                raise typer.Exit(code=0)

            if gui:
                from render_atoms.gui import launch_gui

                raise typer.Exit(
                    code=launch_gui(
                        initial_config=cfg,
                        ui_theme=ui_theme,
                        initial_recipe_steps=combined_steps if combined_steps else None,
                        initial_recipe_base_config=(
                            pre_recipe_cfg.to_serializable_dict()
                            if (combined_steps and pre_recipe_cfg is not None)
                            else None
                        ),
                    )
                )

            run_stage1(cfg)
        except ValidationError as exc:
            typer.secho(f"Invalid configuration:\n{exc}", fg=typer.colors.RED, err=True)
            raise typer.Exit(code=2) from exc
        except (FileNotFoundError, ValueError) as exc:
            typer.secho(f"Error: {exc}", fg=typer.colors.RED, err=True)
            raise typer.Exit(code=2) from exc


def main() -> None:
    if "--" in sys.argv:
        after_dd = sys.argv[sys.argv.index("--") + 1:]
        if "--blender-stage" in after_dd:
            run_blender_stage(after_dd)
            return

    if "--blender-stage" in sys.argv[1:]:
        run_blender_stage(sys.argv[1:])
        return

    if typer is None:
        raise RuntimeError(
            "Stage 1 requires 'typer' and 'pydantic'. Install the package with `uv sync` (see README.md)."
        )
    app()


if __name__ == "__main__":
    main()
