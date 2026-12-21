"""Unit and CLI integration tests for render_atoms.recipe."""
from __future__ import annotations

import json
import os
import stat
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from render_atoms import core, recipe


def test_validate_recipe_patch() -> None:
    p = recipe.validate_recipe_patch({
        "preset": "clean",
        "orientation": "c*",
        "translate": [1.0, -2.0, 0.5],
        "atom_color": {"zn": "#2563eb"},
        "selections_clear": True,
        "selections_append": [{"query": "metals", "polyhedron": True}],
    })
    assert p["preset"] == "minimal"
    assert p["orientation"] == "c*"
    assert "rx" not in p and "ry" not in p and "rz" not in p
    assert p["translate"] == [1.0, -2.0, 0.5]
    assert p["atom_color"] == {"Zn": "#2563eb"}
    assert p["selections_clear"] is True
    assert len(p["selections_append"]) == 1

    for bad in ("not-a-dict", [1, 2], None):
        try:
            recipe.validate_recipe_patch(bad)
            raise AssertionError(f"Expected ValueError for {bad!r}")
        except ValueError:
            pass

    for bad_key in ("ui_theme", "rotate", "frames_dir", "blend_out", "input_file", "bogus"):
        try:
            recipe.validate_recipe_patch({bad_key: "x"})
            raise AssertionError(f"Expected ValueError for disallowed key {bad_key!r}")
        except ValueError:
            pass


def test_local_compiler_and_signs() -> None:
    cfg = core.RenderConfig(translate=(1.0, 0.0, -1.0))
    res = recipe.compile_recipe_instruction(
        "look down c*, representation cpk, color scheme vmd, material metallic, "
        "matt light, shadows on, shift right 2, shift down 0.5, shift closer 1.5, "
        "hide unit cell, 4k, 128 samples, show polyhedra on metals",
        cfg,
        allow_llm=False,
    )
    assert res["source"] == "local"
    patch = res["step"]["patch"]
    assert patch["orientation"] == "c*"
    assert patch["representation"] == "cpk"
    assert patch["color_scheme"] == "vmd"
    assert patch["material"] == "metallic"
    assert patch["light_preset"] == "soft"
    assert patch["shadows"] is True
    assert patch["translate"] == [3.0, -0.5, 0.5]
    assert patch["unit_cell"] is False
    assert patch["width"] == 3840 and patch["height"] == 2160
    assert patch["samples"] == 128
    assert patch["selections_append"][0]["polyhedron"] is True

    res2 = recipe.compile_recipe_instruction(
        "shift left 3, shift up 2, shift out 1",
        core.RenderConfig(translate=(0.0, 0.0, 0.0)),
        allow_llm=False,
    )
    assert res2["step"]["patch"]["translate"] == [-3.0, 2.0, -1.0]


def test_evaluate_recipe_and_cell() -> None:
    base = core.RenderConfig(
        rotate=(10.0, 20.0, 30.0),
        atom_color={"C": "#111111"},
        selections=[core.SelectionRule(query="water", representation="wire")],
    )
    cell = np.array([
        [10.0, 0.0, 0.0],
        [2.0, 12.0, 0.0],
        [1.5, -1.0, 15.0],
    ])
    steps = [
        {"id": "s1", "enabled": True, "source": "local", "patch": {"orientation": "c*"}},
        {"id": "s2", "enabled": False, "source": "local", "patch": {"bg_color": "black"}},
        {
            "id": "s3",
            "enabled": True,
            "source": "local",
            "patch": {
                "atom_color": {"O": "#ef4444"},
                "selections_clear": True,
                "selections_append": [{"query": "metals", "polyhedron": True}],
            },
        },
    ]
    out_cell = recipe.evaluate_recipe(base, steps, cell=cell)
    out_cart = recipe.evaluate_recipe(base, steps, cell=None)

    assert out_cell.rotate == (0.0, 0.0, 0.0)
    assert out_cell.view_dir == (0.0, 0.0, 1.0)
    assert out_cell.bg_color == base.bg_color
    assert out_cell.atom_color == {"C": "#111111", "O": "#ef4444"}
    assert len(out_cell.selections) == 1 and out_cell.selections[0].query == "metals"
    assert (out_cell.rx, out_cell.ry, out_cell.rz) != (out_cart.rx, out_cart.ry, out_cart.rz)

    s_ov = [{"id": "s4", "enabled": True, "source": "local", "patch": {"orientation": "c*", "rx": 42.0}}]
    assert recipe.evaluate_recipe(base, s_ov, cell=cell).rx == 42.0


def test_save_load_roundtrip() -> None:
    steps = [
        {"id": "s1", "intent": "look down c*", "enabled": True, "source": "local", "patch": {"orientation": "c*"}},
        {"id": "s2", "intent": "dramatic", "enabled": False, "source": "local", "patch": {"light_preset": "dramatic"}},
    ]
    with tempfile.TemporaryDirectory() as td:
        yml_path = Path(td) / "test.recipe.yaml"
        json_path = Path(td) / "test.recipe.json"
        bare_path = Path(td) / "bare.json"

        recipe.save_recipe_file(steps, yml_path, base_config={"width": 1600})
        loaded_yml = recipe.load_recipe_file(yml_path)
        assert loaded_yml["base_config"] == {"width": 1600}
        assert len(loaded_yml["steps"]) == 2
        assert loaded_yml["steps"][1]["enabled"] is False

        recipe.save_recipe_file(steps, json_path)
        loaded_json = recipe.load_recipe_file(json_path)
        assert loaded_json["base_config"] is None
        assert len(loaded_json["steps"]) == 2

        bare_path.write_text(json.dumps(steps), encoding="utf-8")
        assert len(recipe.load_recipe_file(bare_path)["steps"]) == 2


def test_stub_agy_cli() -> None:
    with tempfile.TemporaryDirectory() as td:
        ok_stub = Path(td) / "agy_ok"
        args_log = Path(td) / "args.json"
        ok_stub.write_text(
            f"""#!/usr/bin/env python3
import json, sys
open({str(args_log)!r}, "w").write(json.dumps(sys.argv[1:]))
print(json.dumps({{
    "structured_output": {{
        "intent": "dramatic publication look",
        "patch": {{"preset": "publication", "light_preset": "dramatic", "shadows": True}}
    }}
}}))
""",
            encoding="utf-8",
        )
        ok_stub.chmod(ok_stub.stat().st_mode | stat.S_IXUSR)

        old_env = os.environ.get("RENDER_ATOMS_AGY_BIN")
        os.environ["RENDER_ATOMS_AGY_BIN"] = str(ok_stub)
        try:
            res = recipe.compile_recipe_instruction(
                "make it look like a glowing journal cover",
                core.RenderConfig(),
                backend="agy",
                allow_llm=True,
            )
            assert res["source"] == "agy"
            assert res["step"]["patch"]["preset"] == "publication"
            recorded = json.loads(args_log.read_text(encoding="utf-8"))
            schema = json.loads(recorded[recorded.index("--json-schema") + 1])
            assert "patch" in schema["properties"] and "patch" in schema["required"]
        finally:
            if old_env is None:
                os.environ.pop("RENDER_ATOMS_AGY_BIN", None)
            else:
                os.environ["RENDER_ATOMS_AGY_BIN"] = old_env


def test_cli_save_recipe_preserves_base_config() -> None:
    repo = Path(__file__).resolve().parents[1]
    cli = str(repo / ".pixi/envs/gui/bin/render-atoms")
    cif = str(repo / "examples/mofs/UiO66.cif")
    with tempfile.TemporaryDirectory() as td:
        in_rec = Path(td) / "in.recipe.yaml"
        out_rec = Path(td) / "out.recipe.yaml"
        out_json = Path(td) / "out.json"
        recipe.save_recipe_file(
            [{"id": "s1", "intent": "c*", "enabled": True, "source": "local", "patch": {"orientation": "c*"}}],
            in_rec,
            base_config={"bg_color": "white", "width": 1600},
        )
        proc = subprocess.run(
            [
                cli,
                cif,
                "--recipe",
                str(in_rec),
                "--do",
                "dramatic lighting",
                "--save-recipe",
                str(out_rec),
                "--export-only",
                str(out_json),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        saved = recipe.load_recipe_file(out_rec)
        assert saved["base_config"] == {"bg_color": "white", "width": 1600}
        assert len(saved["steps"]) == 2
