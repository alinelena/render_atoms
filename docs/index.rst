render-atoms
============

Render CIF, EXTXYZ, and XYZ structures (MOFs, crystals, slabs, molecules, and
multi-frame trajectories) with **Blender Cycles** (PNG, Line Art SVG, ``.blend``,
films) and an optional **Qt 6 / QML GUI** featuring a live **VTK** preview.

.. toctree::
   :maxdepth: 2
   :caption: Contents

   quickstart
   recipes
   demos
   skills

Highlights
----------

* VESTA-style periodic boundary completion (``--boundary vesta|complete|raw``).
* Crystallographic axis orientations (``3/4``, ``a``, ``b``, ``c``, ``a*``, ``b*``, ``c*``) and XYZ view translation.
* Colour schemes (``studio``, ``jmol``, ``vesta``, ``cpk``, ``vmd``, ``pymol``, ``pastel``), representations, and PBR material presets.
* Per-group selection styling and coordination polyhedra (``--select``, ``--ask``).
* Editable, replayable **Scene Recipe Tapes** (``--do``, ``--recipe``, ``--save-recipe``, GUI **Recipe** popup).
* Standalone no-MCP **Agent Skill** at ``skills/render-atoms/``.
