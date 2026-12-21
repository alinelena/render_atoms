# Configuration file for the Sphinx documentation builder.

from __future__ import annotations

project = "render-atoms"
author = "render-atoms contributors"
release = "0.1.0"

extensions: list[str] = []

templates_path = ["_templates"]
exclude_patterns = ["_build", "Thumbs.db", ".DS_Store"]

html_theme = "alabaster"
html_title = "render-atoms Documentation"
html_theme_options = {
    "description": "Blender Cycles + VTK live preview renderer for crystal and molecular structures",
    "fixed_sidebar": True,
}
