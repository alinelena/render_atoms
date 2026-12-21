Quickstart
==========

Installation
------------

Using `pixi <https://pixi.sh/>`_:

.. code-block:: bash

   pixi install            # CLI only
   pixi install -e gui     # CLI + GUI (PySide6 + VTK)

Using `uv <https://docs.astral.sh/uv/>`_:

.. code-block:: bash

   uv sync                 # CLI only
   uv sync --extra gui     # CLI + GUI (PySide6 + VTK)

CLI Rendering
-------------

.. code-block:: bash

   # Default Cycles render
   pixi run render-atoms examples/mofs/MOF-5.cif -o mof5.png

   # Preset + crystallographic orientation (quote reciprocal axes in bash)
   pixi run render-atoms examples/mofs/UiO66.cif --orientation 'c*' --preset publication -o uio66.png

   # Export Stage 1 JSON without launching Blender
   pixi run render-atoms examples/mofs/UiO66.cif --export-only uio66.json

   # List all presets, schemes, materials, and representations
   pixi run render-atoms --list-presets

Interactive GUI
---------------

.. code-block:: bash

   pixi run -e gui render-atoms-gui examples/mofs/UiO66.cif
   # or from the CLI with options preloaded:
   pixi run -e gui render-atoms examples/mofs/UiO66.cif --light-preset dramatic --gui
