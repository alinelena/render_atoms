Agent Skills
============

The ``render-atoms`` agent skill lives in its own standalone folder at
``skills/render-atoms/`` so you can install it into any AI coding agent without
pulling in the rest of this repository's developer skills. No MCP server is
required.

Target Directories
------------------

.. list-table::
   :header-rows: 1

   * - Agent
     - Project-local path
     - Global (user) path
   * - Antigravity / generic ``.agents``
     - ``.agents/skills``
     - ``~/.gemini/config/skills`` or ``~/.agents/skills``
   * - Claude Code
     - ``.claude/skills``
     - ``~/.claude/skills``
   * - Codex CLI
     - ``.agents/skills``
     - ``~/.codex/skills``

Install
-------

Copy from a local clone:

.. code-block:: bash

   mkdir -p <target-skills-dir>
   cp -r /path/to/render_atoms/skills/render-atoms <target-skills-dir>/

Or symlink it so updates apply automatically on ``git pull``:

.. code-block:: bash

   mkdir -p <target-skills-dir>
   ln -s /path/to/render_atoms/skills/render-atoms <target-skills-dir>/render-atoms

Or fetch only ``skills/render-atoms`` via GitHub sparse checkout:

.. code-block:: bash

   git clone --depth 1 --filter=blob:none --sparse \
     https://github.com/alinelena/render_atoms.git /tmp/render_atoms-skill
   git -C /tmp/render_atoms-skill sparse-checkout set skills/render-atoms
   mkdir -p <target-skills-dir>
   cp -r /tmp/render_atoms-skill/skills/render-atoms <target-skills-dir>/
   rm -rf /tmp/render_atoms-skill

Update
------

* **Symlink install:** run ``git pull`` in your ``render_atoms`` clone.
* **Copy install:**

  .. code-block:: bash

     git -C /path/to/render_atoms pull
     rm -rf <target-skills-dir>/render-atoms
     cp -r /path/to/render_atoms/skills/render-atoms <target-skills-dir>/

* **Sparse checkout:** re-run the sparse-checkout install block above.

Uninstall
---------

.. code-block:: bash

   rm -rf <target-skills-dir>/render-atoms
