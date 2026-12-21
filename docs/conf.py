# Configuration file for the Sphinx documentation builder.

from __future__ import annotations

import re
from pathlib import Path

project = "render-atoms"
author = "render-atoms contributors"
_init_text = (Path(__file__).resolve().parents[1] / "src" / "render_atoms" / "__init__.py").read_text(encoding="utf-8")
_ver_match = re.search(r'^__version__\s*=\s*"([^"]+)"', _init_text, re.MULTILINE)
release = _ver_match.group(1) if _ver_match else "0.0.0"

extensions: list[str] = []

templates_path = ["_templates"]
html_static_path = ["_static"]
exclude_patterns = ["_build", "Thumbs.db", ".DS_Store"]

html_theme = "alabaster"
html_title = "render-atoms Documentation"
html_theme_options = {
    "description": "Blender Cycles + VTK live preview renderer for crystal and molecular structures",
    "fixed_sidebar": True,
}
