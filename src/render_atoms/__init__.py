"""render-atoms: render CIF / EXTXYZ structures with Blender, with a Qt/QML + VTK GUI.

Modules:
  render_atoms.core         CLI, config schema, structure extraction, and the Blender stage
                          (this file is also executed directly by Blender, so it must stay
                          importable with only the standard library + bpy).
  render_atoms.selections   Per-group selection query engine & coordination polyhedra.
  render_atoms.recipe       Editable Scene Recipe Tape engine (validation, NL compile, replay).
  render_atoms.gui          Optional Qt 6 / QML GUI (``render-atoms-gui``; needs the ``gui`` extra).
  render_atoms.vtk_preview  Optional live VTK preview used by the GUI.
"""

__version__ = "0.2"
