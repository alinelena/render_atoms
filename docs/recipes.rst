Scene Recipe Tapes
===================

A **Scene Recipe Tape** is an ordered, editable, replayable YAML or JSON list of
validated scene patches. It works both from the CLI and in the GUI's **Recipe**
popup.

CLI Usage
---------

.. code-block:: bash

   # Compile a natural-language instruction into a validated recipe step and save it
   render-atoms examples/mofs/UiO66.cif \
     --do "representation cpk, color scheme vmd, material metallic" \
     --save-recipe examples/mofs/uio66_cpk_vmd_metallic.recipe.yaml \
     --export-only /tmp/uio66_stage1.json

   # Replay the recipe with Blender Cycles
   render-atoms examples/mofs/UiO66.cif \
     --recipe examples/mofs/uio66_cpk_vmd_metallic.recipe.yaml \
     -o UiO66_cpk_vmd_metallic.png

   # Open the GUI preloaded with the recipe tape (preserving the pre-recipe base)
   render-atoms examples/mofs/UiO66.cif \
     --recipe examples/mofs/uio66_cpk_vmd_metallic.recipe.yaml --gui

Example Recipe YAML
-------------------

.. code-block:: yaml

   version: 1
   steps:
     - id: s6abd80
       intent: representation cpk, color scheme vmd, material metallic
       enabled: true
       source: local
       patch:
         representation: cpk
         color_scheme: vmd
         material: metallic

Another example included in the repository is
``examples/mofs/mof5_vesta_glass_soft.recipe.yaml`` (``color scheme vesta,
material glass, matt light`` — where ``matt light`` maps to the diffuse ``soft``
lighting preset).

Video Walkthroughs
------------------

UiO-66: CPK · VMD · Metallic
^^^^^^^^^^^^^^^^^^^^^^^^^^^^

.. raw:: html

   <video controls playsinline preload="metadata" width="100%">
     <source src="_static/videos/demo_UiO66_recipe_cpk_vmd_metallic.mp4" type="video/mp4">
     Your browser does not support HTML5 video.
   </video>

Corresponding Blender Cycles render produced by replaying
``examples/mofs/uio66_cpk_vmd_metallic.recipe.yaml``:

.. image:: _static/images/UiO66_cpk_vmd_metallic.png
   :alt: UiO-66 rendered with CPK representation, VMD colour scheme, and metallic material in Blender Cycles
   :width: 100%

MOF-5: VESTA · Glass · Soft light
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

.. raw:: html

   <video controls playsinline preload="metadata" width="100%">
     <source src="_static/videos/demo_MOF5_recipe_vesta_glass_soft.mp4" type="video/mp4">
     Your browser does not support HTML5 video.
   </video>

GUI Workflow
------------

1. Click **Recipe** in the main toolbar (displays ``Recipe (N)`` when steps are active).
2. Type a natural-language instruction or click an example chip.
3. Mute/enable steps, reorder with ``↑``/``↓``, edit the intent label, or click **Edit JSON** to tweak the validated patch inline.
4. Click **Snap Base** to capture the current scene as the tape's base config.
5. Click **Apply** / **OK** to evaluate onto the live VTK preview, or **Cancel** to roll back both the live scene and the recipe tape.
6. Use **Save Recipe...** (validates and applies draft edits first) and **Load Recipe...** to persist and replay tapes.

Allowed Patch Keys
------------------

* **RenderConfig fields:** ``representation``, ``color_scheme``, ``material``, ``bg_color``, ``atom_color``, ``projection``, ``zoom``, ``rx``, ``ry``, ``rz``, ``translate``, ``view_dir``, ``unit_cell``, ``boundary``, ``bond_scale``, ``repeat``, ``light_preset``, ``light_energy``, ``light_azimuth``, ``light_elevation``, ``light_size``, ``exposure``, ``env_strength``, ``shadows``, ``width``, ``height``, ``samples``, ``output``, ``svg_out``, ``svg_only``, ``frame``, ``fps``, ``save_frames``.
* **Convenience keys:** ``preset``, ``orientation`` (kept unexpanded so evaluation is cell-aware), ``selections_clear``, ``selections_append``.
* **Disallowed keys:** ``frames_dir``, ``blend_out``, ``rotate``, ``ui_theme``, ``input_file``, ``blender``, ``ffmpeg``, ``export_only``.
