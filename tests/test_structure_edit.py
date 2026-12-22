"""Comprehensive unit, CLI, recipe, VTK, and offscreen QML tests for structure editing."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import warnings
from pathlib import Path

import numpy as np
from ase import Atoms
from ase.io import read as ase_read, write as ase_write

from render_atoms import core, recipe, structure_edit

REPO_ROOT = Path(__file__).resolve().parent.parent
MOF5 = REPO_ROOT / "examples" / "mofs" / "MOF-5.cif"
UIO66_TRAJ = REPO_ROOT / "examples" / "mofs" / "UiO-66-traj.extxyz"


def test_chained_statuses_and_ghosts() -> None:
    base = Atoms(
        symbols=["C", "O", "N"],
        positions=[[0.0, 0.0, 0.0], [3.0, 0.0, 0.0], [6.0, 0.0, 0.0]],
        cell=[20.0, 20.0, 20.0],
        pbc=True,
    )
    ops = [
        # Add Li at index 3 (after apply) -> then substitute it -> stays 'added'
        core.StructureOp(op="add_atom", element="Li", position=(10.0, 0.0, 0.0)),
        core.StructureOp(op="substitute", query="element Li", element="Na"),
        # Add K -> delete it -> should NOT produce a vacancy ghost
        core.StructureOp(op="add_atom", element="K", position=(14.0, 0.0, 0.0)),
        core.StructureOp(op="delete", query="element K"),
        # Substitute original O -> delete it -> SHOULD produce a vacancy ghost for original O
        core.StructureOp(op="substitute", query="element O", element="S"),
        core.StructureOp(op="delete", query="element S"),
        # Substitute original N -> becomes 'substituted'
        core.StructureOp(op="substitute", query="element N", element="P"),
    ]
    res = structure_edit.apply_structure_ops(base, ops)
    out = res["atoms"]
    assert out.get_chemical_symbols() == ["C", "P", "Na"]
    statuses = res["atom_statuses"]
    assert statuses == ["unchanged", "substituted", "added"], f"Unexpected statuses: {statuses}"
    ghosts = res["deleted_ghosts"]
    assert len(ghosts) == 1, f"Expected 1 ghost (original O), got {ghosts}"
    assert ghosts[0]["symbol"] == "O"
    assert np.allclose(ghosts[0]["pos"], [3.0, 0.0, 0.0])
    assert len(res["deleted_ghosts"]) == 1
    assert res["atom_statuses"].count("substituted") == 1
    assert res["atom_statuses"].count("added") == 1


def test_mof5_cif_metadata_stripped_zero_warnings() -> None:
    base = ase_read(str(MOF5), index=0)
    assert "spacegroup" in base.info or "spacegroup_kinds" in base.arrays
    ops = [core.StructureOp(op="delete", query="index 1")]
    res = structure_edit.apply_structure_ops(base, ops)
    out = res["atoms"]
    assert "spacegroup" not in out.info
    assert "occupancy" not in out.info
    assert "spacegroup_kinds" not in out.arrays
    with tempfile.TemporaryDirectory() as td:
        dst = Path(td) / "mof5_edited.cif"
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            ase_write(str(dst), out)
        sg_warns = [w for w in caught if "spacegroup" in str(w.message).lower() or "occupancy" in str(w.message).lower()]
        assert not sg_warns, f"Unexpected CIF warnings: {[str(w.message) for w in sg_warns]}"
        reloaded = ase_read(str(dst), index=0)
        assert len(reloaded) == len(base) - 1


def test_add_atom_molecule_partial_pbc_and_guards() -> None:
    # Partial PBC slab: wrap x/y, leave z unwrapped
    slab = Atoms(
        symbols=["Cu"],
        positions=[[2.0, 2.0, 12.0]],
        cell=[10.0, 10.0, 30.0],
        pbc=[True, True, False],
    )
    with tempfile.TemporaryDirectory() as td:
        frag_path = Path(td) / "co_frag.xyz"
        frag = Atoms("CO", positions=[[0.0, 0.0, 0.0], [1.13, 0.0, 0.0]])
        ase_write(str(frag_path), frag)

        ops = [
            core.StructureOp(op="add_atom", element="O", position=(12.5, -1.0, 35.0), coord_mode="cartesian", wrap=True),
            core.StructureOp(op="add_molecule", molecule="H2O", molecule_source="ase", position=(0.5, 0.5, 0.5), coord_mode="fractional", rotation_deg=(0.0, 90.0, 0.0), wrap=True),
            core.StructureOp(op="add_molecule", molecule=str(frag_path), molecule_source="file", position=(1.0, 0.0, 2.0), coord_mode="relative", query="index 1", wrap=False),
        ]
        res = structure_edit.apply_structure_ops(slab, ops)
        out = res["atoms"]
        assert len(out) == 1 + 1 + 3 + 2
        # Added O at (12.5, -1.0, 35.0) wraps x->2.5, y->9.0, leaves z=35.0!
        o_pos = out.positions[1]
        assert np.allclose(o_pos, [2.5, 9.0, 35.0], atol=1e-5), f"Partial PBC wrap wrong: {o_pos}"

    # Non-periodic fractional coordinate must fail
    mol = Atoms("H2", positions=[[0.0, 0.0, 0.0], [0.74, 0.0, 0.0]], pbc=False)
    try:
        structure_edit.apply_structure_ops(
            mol,
            [core.StructureOp(op="add_atom", element="He", position=(0.5, 0.5, 0.5), coord_mode="fractional")],
        )
        raise AssertionError("Expected ValueError for fractional coords on non-periodic structure")
    except ValueError:
        pass

    # Non-periodic repeat guard on save_edited_structure (must safely skip repeat instead of crashing)
    with tempfile.TemporaryDirectory() as td:
        src = Path(td) / "h2.xyz"
        dst = Path(td) / "h2_rep.xyz"
        ase_write(str(src), mol)
        res_np = structure_edit.save_edited_structure(src, dst, [], repeat=(2, 1, 1))
        assert res_np["n_atoms"] == len(mol)
        assert Path(res_np["path"]).is_file()


def test_periodic_clashes_self_image_dedup_and_zero_dist() -> None:
    # Self-image dedup: single Zn (r_cov=1.22, cutoff=0.65*1.22=0.793, min_dist=1.586)
    # in a [1.2, 10.0, 10.0] periodic box sees +1.2 and -1.2 self-images along x;
    # apply_structure_ops must deduplicate them to exactly 1 clash.
    single_zn = Atoms("Zn", positions=[[0.0, 5.0, 5.0]], cell=[1.2, 10.0, 10.0], pbc=True)
    res_single = structure_edit.apply_structure_ops(single_zn, [])
    assert len(res_single["clashes"]) == 1, f"Expected 1 deduplicated self-image clash, got {res_single['clashes']}"
    assert res_single["clashes"][0]["i"] == 0 and res_single["clashes"][0]["j"] == 0
    assert abs(res_single["clashes"][0]["dist"] - 1.2) < 1e-3

    # Adding an atom at the EXACT same position (dist == 0 < 1e-4) MUST report a clash
    single_h = Atoms("H", positions=[[0.0, 0.0, 0.0]], cell=[10.0, 10.0, 10.0], pbc=True)
    res_dup = structure_edit.apply_structure_ops(
        single_h,
        [core.StructureOp(op="add_atom", element="He", position=(0.0, 0.0, 0.0), coord_mode="cartesian")],
    )
    assert len(res_dup["clashes"]) == 1, f"Expected 1 zero-distance clash, got {res_dup['clashes']}"
    assert res_dup["clashes"][0]["dist"] < 1e-4

    # Periodic image clash across boundary
    box = Atoms("O", positions=[[0.1, 5.0, 5.0]], cell=[10.0, 10.0, 10.0], pbc=True)
    res_pbc = structure_edit.apply_structure_ops(
        box,
        [core.StructureOp(op="add_atom", element="O", position=(9.9, 5.0, 5.0), coord_mode="cartesian")],
    )
    assert len(res_pbc["clashes"]) == 1
    assert res_pbc["clashes"][0]["dist"] < 0.3


def test_cli_edit_spec_roundtrip() -> None:
    specs = [
        core.StructureOp(op="delete", query="index 1-5"),
        core.StructureOp(op="substitute", query="metals", element="Co"),
        core.StructureOp(
            op="add_atom",
            element="Li",
            position=(1e-05, -2.5, 3.0),
            coord_mode="fractional",
            wrap=False,
        ),
        core.StructureOp(
            op="add_molecule",
            molecule="H2O",
            molecule_source="ase",
            position=(1.0, 2.0, 3.0),
            coord_mode="relative",
            query="index 1",
            rotation_deg=(15.0, 30.0, 45.0),
            wrap=True,
        ),
    ]
    for op in specs:
        fmt = structure_edit.format_cli_edit_spec(op)
        parsed = structure_edit.parse_cli_edit_spec(fmt)
        rebuilt = core.StructureOp.model_validate(parsed)
        assert rebuilt.model_dump() == op.model_dump(), f"Round-trip mismatch: {fmt!r} -> {rebuilt} != {op}"

    # High-precision float round-trip (must NOT truncate to 6 sig digits)
    hp_op = core.StructureOp(
        op="add_atom",
        element="Li",
        position=(0.33333333, 0.12345678, 1.23456789),
        coord_mode="fractional",
    )
    hp_fmt = structure_edit.format_cli_edit_spec(hp_op)
    hp_parsed = structure_edit.parse_cli_edit_spec(hp_fmt)
    assert np.allclose(hp_parsed["position"], (0.33333333, 0.12345678, 1.23456789), rtol=0, atol=1e-10), (
        f"Precision lost in format_cli_edit_spec: {hp_fmt!r} -> {hp_parsed['position']}"
    )

    # Spaces inside rot= and scientific notation (shorthand syntax)
    p = structure_edit.parse_cli_edit_spec(
        "add-mol: H2O @ 1e-05, 0.5, 0.25 frac rot=10, 20, 30 nowrap"
    )
    assert np.allclose(p["position"], (1e-5, 0.5, 0.25))
    assert np.allclose(p["rotation_deg"], (10.0, 20.0, 30.0))
    assert p["coord_mode"] == "fractional"
    assert p["wrap"] is False


def test_save_edited_structure_guards() -> None:
    with tempfile.TemporaryDirectory() as td:
        out_path = Path(td) / "saved.cif"
        # Overwrite refusal
        try:
            structure_edit.save_edited_structure(MOF5, MOF5, [])
            raise AssertionError("Expected ValueError when overwriting input file")
        except ValueError:
            pass

        # Multi-frame refusal without --frame
        try:
            structure_edit.save_edited_structure(UIO66_TRAJ, out_path, [])
            raise AssertionError("Expected ValueError for multi-frame trajectory")
        except ValueError:
            pass

        # Multi-frame with frame_spec='0' succeeds
        res0 = structure_edit.save_edited_structure(UIO66_TRAJ, out_path, [], frame_spec="0")
        assert Path(res0["path"]).is_file() and res0["n_atoms"] > 0

        # Empty ops + periodic repeat succeeds
        rep_out = Path(td) / "mof5_rep.extxyz"
        base_n = len(ase_read(str(MOF5), index=0))
        res_rep = structure_edit.save_edited_structure(MOF5, rep_out, [], repeat=(2, 1, 1))
        assert res_rep["n_atoms"] == base_n * 2


def test_yaml_config_and_recipe_tuple_roundtrip() -> None:
    op = core.StructureOp(
        op="add_molecule",
        molecule="H2O",
        position=(1.0, 2.0, 3.0),
        rotation_deg=(10.0, 20.0, 30.0),
    )
    cfg = core.RenderConfig(input_file=str(MOF5), structure_ops=[op])
    with tempfile.TemporaryDirectory() as td:
        cfg_file = Path(td) / "cfg.yaml"
        core.save_config_file(cfg, str(cfg_file))
        loaded = core.RenderConfig.model_validate(core.load_config_file(cfg_file))
        assert len(loaded.structure_ops) == 1
        assert loaded.structure_ops[0].position == (1.0, 2.0, 3.0)
        assert loaded.structure_ops[0].rotation_deg == (10.0, 20.0, 30.0)

        rec_file = Path(td) / "rec.yaml"
        steps = [
            {
                "id": "e1",
                "intent": "add water",
                "enabled": True,
                "source": "local",
                "patch": {"structure_ops_append": [op.model_dump(mode="json")]},
            }
        ]
        recipe.save_recipe_file(steps, str(rec_file), base_config=cfg.to_serializable_dict())
        rec = recipe.load_recipe_file(str(rec_file))
        assert len(rec["steps"]) == 1


def test_cli_edit_save_export_and_multiframe_exit2() -> None:
    cli_bin = str(Path(sys.executable).parent / "render-atoms")
    with tempfile.TemporaryDirectory() as td:
        saved = Path(td) / "mof5_cli.cif"
        exported = Path(td) / "mof5_stage1.json"

        # Save-only early exit
        p1 = subprocess.run(
            [
                cli_bin,
                str(MOF5),
                "--edit", "delete: index 1-2",
                "--edit", "substitute: metals -> Co",
                "--save-structure", str(saved),
                "--no-svg-only",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert p1.returncode == 0, f"CLI save failed: {p1.stderr}\n{p1.stdout}"
        assert saved.is_file()
        assert "Co" in ase_read(str(saved), index=0).get_chemical_symbols()

        # Combined --save-structure + --export-only must NOT exit early before export
        saved2 = Path(td) / "mof5_cli2.cif"
        p2 = subprocess.run(
            [
                cli_bin,
                str(MOF5),
                "--edit", "delete: index 1",
                "--save-structure", str(saved2),
                "--export-only", str(exported),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert p2.returncode == 0, f"CLI export failed: {p2.stderr}\n{p2.stdout}"
        assert saved2.is_file() and exported.is_file()
        stage1 = json.loads(exported.read_text())
        assert len(stage1["frames"]) == 1

        # Combined --save-structure + --config export_only must NOT exit early
        cfg_file = Path(td) / "export_cfg.yaml"
        exported_cfg = Path(td) / "mof5_cfg_stage1.json"
        saved3 = Path(td) / "mof5_cli3.cif"
        core.save_config_file(
            core.RenderConfig(input_file=str(MOF5), export_only=str(exported_cfg)),
            str(cfg_file),
        )
        p_cfg = subprocess.run(
            [
                cli_bin,
                "--config", str(cfg_file),
                "--edit", "delete: index 1",
                "--save-structure", str(saved3),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert p_cfg.returncode == 0, f"CLI config+save failed: {p_cfg.stderr}\n{p_cfg.stdout}"
        assert saved3.is_file() and exported_cfg.is_file(), "Early exit skipped config export_only!"

        # Multi-frame trajectory with --edit exits 2
        p3 = subprocess.run(
            [
                cli_bin,
                str(UIO66_TRAJ),
                "--edit", "delete: index 1",
                "--export-only", str(Path(td) / "bad.json"),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert p3.returncode == 2, f"Expected exit 2 on multi-frame, got {p3.returncode}: {p3.stderr}"


def test_recipe_multiclause_parsing() -> None:
    cfg = core.RenderConfig()
    instr = (
        "3/4 view, delete atoms 1-5, substitute Zn with Co, "
        "add Co atom at .5, 1., 0.25 frac, add CO molecule at 1, 2, 3, "
        "remove polyhedra on metals, 4k, 128 samples"
    )
    res = recipe.compile_recipe_instruction(instr, cfg, allow_llm=False)
    patch = res["step"]["patch"]
    assert patch["orientation"] == "3/4"
    assert patch["width"] == 3840 and patch["height"] == 2160
    assert patch["samples"] == 128
    ops = patch["structure_ops_append"]
    assert ops[0]["op"] == "delete" and ops[0]["query"] in ("index 1-5", "atoms 1-5")
    assert ops[1]["op"] == "substitute" and ops[1]["element"] == "Co"
    assert ops[2]["op"] == "add_atom" and ops[2]["element"] == "Co" and np.allclose(ops[2]["position"], (0.5, 1.0, 0.25))
    assert ops[2]["coord_mode"] == "fractional"
    assert ops[3]["op"] == "add_molecule" and ops[3]["molecule"] == "CO" and np.allclose(ops[3]["position"], (1.0, 2.0, 3.0))
    # "remove polyhedra on metals" must NOT become a delete atom op
    assert not any(o["op"] == "delete" and "polyhedr" in str(o.get("query", "")) for o in ops)

    # Clear-after-append drops earlier appends in local compile
    res2 = recipe.compile_recipe_instruction("delete atoms 1-2, clear edits", cfg, allow_llm=False)
    p2 = res2["step"]["patch"]
    assert p2.get("structure_ops_clear") is True
    assert not p2.get("structure_ops_append")

    # "delete edits" / "delete all edits" / "delete ops" / "delete selections" clear instead of failing
    for clear_cmd in ("delete edits", "delete all edits", "delete ops"):
        rc = recipe.compile_recipe_instruction(clear_cmd, cfg, allow_llm=False)
        assert rc["step"]["patch"].get("structure_ops_clear") is True, f"{clear_cmd!r} failed: {rc}"
    rs = recipe.compile_recipe_instruction("delete selections", cfg, allow_llm=False)
    assert rs["step"]["patch"].get("selections_clear") is True

    # evaluate_recipe applies structure_ops_clear BEFORE structure_ops_append
    base = core.RenderConfig(structure_ops=[core.StructureOp(op="delete", query="index 1")])
    ev = recipe.evaluate_recipe(
        base,
        [
            {
                "id": "c1",
                "enabled": True,
                "source": "local",
                "patch": {
                    "structure_ops_clear": True,
                    "structure_ops_append": [{"op": "delete", "query": "index 2"}],
                },
            }
        ],
    )
    assert len(ev.structure_ops) == 1 and ev.structure_ops[0].query == "index 2"


def test_analytical_pick_and_vtk_diff_pixels() -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from render_atoms import vtk_preview

    # Empty vis_positions -> clean miss
    empty_snap = {
        "ren_w": 200, "ren_h": 200,
        "vis_positions": np.zeros((0, 3)),
        "vis_radii": np.zeros((0,)),
        "vis_home_indices": [],
        "vis_is_boundary": [],
        "vis_symbols": [],
        "home_centered_pos": np.zeros((0, 3)),
        "raw_home_pos": np.zeros((0, 3)),
    }
    assert vtk_preview.pick_atom_at_normalized_pos(0.5, 0.5, empty_snap)["hit"] is False

    # Synthetic ortho camera snapshot matching pick_atom_at_normalized_pos schema
    snap = {
        "ren_w": 200, "ren_h": 200,
        "cam_params": {
            "projection": "orthographic",
            "cam_pos": np.array([0.0, 0.0, 20.0]),
            "cam_right": np.array([1.0, 0.0, 0.0]),
            "cam_up": np.array([0.0, 1.0, 0.0]),
            "cam_front": np.array([0.0, 0.0, 1.0]),
            "parallel_scale": 5.0,
            "aspect": 1.0,
        },
        "rot": np.eye(3),
        "translate": np.zeros(3),
        "vis_positions": np.array([[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]]),
        "vis_radii": np.array([1.0, 1.0]),
        "vis_home_indices": [0, 0],
        "vis_is_boundary": [True, False],
        "vis_symbols": ["Zn", "Zn"],
        "home_centered_pos": np.array([[0.0, 0.0, 0.0]]),
        "raw_home_pos": np.array([[1.0, 2.0, 3.0]]),
        "has_cell": False,
        "home_cell": np.eye(3),
    }
    hit = vtk_preview.pick_atom_at_normalized_pos(0.5, 0.5, snap)
    assert hit["hit"] is True
    assert hit["home_index"] == 0
    assert hit["is_boundary_copy"] is False, "Coincident home atom should win over boundary copy"

    # PreserveAspectFit letterboxing conversion via RenderController.pickAtomAt
    from render_atoms import gui
    ctrl_pick = gui.RenderController(core.RenderConfig(input_file=str(MOF5)))
    ctrl_pick._last_pick_snapshot = snap
    # Image container 400x200 with 200x200 rendered frame -> drawn box is x=[100,300], y=[0,200]
    miss_letterbox = ctrl_pick.pickAtomAt(10.0, 100.0, 400.0, 200.0, False)
    assert miss_letterbox["hit"] is False
    hit_letterbox = ctrl_pick.pickAtomAt(200.0, 100.0, 400.0, 200.0, False)
    assert hit_letterbox["hit"] is True and hit_letterbox["home_index"] == 0

    # Boundary-copy picking check (only boundary sphere at ray target)
    snap_bnd = dict(snap)
    snap_bnd["vis_positions"] = np.array([[0.0, 0.0, 0.0]])
    snap_bnd["vis_radii"] = np.array([1.0])
    snap_bnd["vis_home_indices"] = [0]
    snap_bnd["vis_is_boundary"] = [True]
    snap_bnd["vis_symbols"] = ["Zn"]
    hit_bnd = vtk_preview.pick_atom_at_normalized_pos(0.5, 0.5, snap_bnd)
    assert hit_bnd["hit"] is True and hit_bnd["is_boundary_copy"] is True

    # Coincident home-atom dedup in _extract_frame_raw (boundary copy keeps is_boundary=True)
    with tempfile.TemporaryDirectory() as td:
        dup_path = Path(td) / "coinc.extxyz"
        coinc = Atoms("OO", positions=[[0.0, 0.0, 0.0], [10.0, 0.0, 0.0]], cell=[10.0, 10.0, 10.0], pbc=True)
        ase_write(str(dup_path), coinc)
        raw_frame = core._extract_frame_raw(coinc, boundary_mode="vesta")
        assert len(raw_frame["is_boundary"]) == len(raw_frame["raw_pos"])
        assert any(raw_frame["is_boundary"]), "Expected boundary copies to be flagged True"

    if not vtk_preview.VTK_AVAILABLE:
        return

    ren = vtk_preview.VtkStructureRenderer()
    try:
        # Unedited frame pick
        cfg_plain = core.RenderConfig(input_file=str(MOF5), width=320, height=240)
        qimg0, *_ = ren.render_qimage(cfg_plain, frame_index=0, max_dim=320, viewport_size=(320, 240), show_diff=True)
        assert not qimg0.isNull()
        snap_plain = ren.last_pick_snapshot
        assert len(snap_plain.get("vis_positions", [])) > 0

        # Hidden selections must not be pickable
        cfg_hid = core.RenderConfig(
            input_file=str(MOF5),
            width=320,
            height=240,
            selections=[core.SelectionRule(query="metals", representation="hidden")],
        )
        ren.render_qimage(cfg_hid, frame_index=0, max_dim=320, viewport_size=(320, 240), show_diff=True)
        assert "Zn" not in ren.last_pick_snapshot.get("vis_symbols", [])

        # Edited frame: show_diff=True vs show_diff=False must produce visible pixel difference
        cfg_edit = core.RenderConfig(
            input_file=str(MOF5),
            width=320,
            height=240,
            structure_ops=[
                core.StructureOp(op="delete", query="index 1"),
                core.StructureOp(op="substitute", query="index 2", element="Co"),
                core.StructureOp(op="add_atom", element="Li", position=(4.0, 4.0, 4.0)),
            ],
        )
        img_on, *_ = ren.render_qimage(cfg_edit, frame_index=0, max_dim=320, viewport_size=(320, 240), show_diff=True)
        img_off, *_ = ren.render_qimage(cfg_edit, frame_index=0, max_dim=320, viewport_size=(320, 240), show_diff=False)
        assert img_on.size() == img_off.size()
        assert bytes(img_on.constBits()) != bytes(img_off.constBits()), "Expected ghost diff overlay to alter rendered pixels"
        assert ren.last_edit_hud["active"] is True
        summary = ren.last_edit_hud["delta_summary"]
        assert "->" in summary and "+1 Co" in summary and "+1 Li" in summary and "-2 Zn" in summary, (
            f"Unexpected delta_summary: {summary!r}"
        )
    finally:
        ren.close()


def test_offscreen_qml_toolbar_edit_flow_and_multiframe() -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QMetaObject, QObject, QUrl, Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine
    from render_atoms import gui

    app = QGuiApplication.instance() or QGuiApplication([])
    cfg = core.RenderConfig(
        input_file=str(MOF5),
        selections=[
            core.SelectionRule(query="metals", polyhedron=True),
            core.SelectionRule(query="organic", representation="wire"),
        ],
    )
    provider = gui.VtkImageProvider() if gui.VTK_AVAILABLE else None
    ctrl = gui.RenderController(cfg, image_provider=provider)
    engine = QQmlApplicationEngine()
    if provider is not None:
        engine.addImageProvider("vtk", provider)
    engine.rootContext().setContextProperty("ctrl", ctrl)
    qml_path = Path(gui.__file__).with_name("gui.qml")
    engine.load(QUrl.fromLocalFile(str(qml_path)))
    assert engine.rootObjects(), "gui.qml failed to load"
    win = engine.rootObjects()[0]
    app.processEvents()

    try:
        # Active badges: Select (2), Recipe (2), Edit (2)
        ok_rec = ctrl.applyRecipeSteps([
            {"id": "r1", "enabled": True, "source": "local", "patch": {"bg_color": "white"}},
            {"id": "r2", "enabled": True, "source": "local", "patch": {"shadows": True}},
        ])
        assert ok_rec
        ok_ops = ctrl.applyStructureOps([
            {"op": "delete", "query": "index 1", "enabled": True},
            {"op": "substitute", "query": "index 2", "element": "Co", "enabled": True},
        ])
        assert ok_ops
        app.processEvents()

        # Toolbar must fit inside default 1140px window without clipping renderBtn
        render_btn = win.findChild(QObject, "renderBtn")
        assert render_btn is not None, "renderBtn not found"
        win_w = float(win.property("width"))
        rb_right = float(render_btn.property("x")) + float(render_btn.property("width"))
        assert rb_right <= win_w, f"Toolbar overflowed: renderBtn right={rb_right} > win width={win_w}"

        # Open Edit popup, verify failed quick action leaves dOps clean
        edit_win = win.findChild(QObject, "editWin")
        assert edit_win is not None, "editWin not found"
        QMetaObject.invokeMethod(edit_win, "openPanel")
        app.processEvents()
        def _dops_list():
            val = edit_win.property("dOps")
            return val.toVariant() if hasattr(val, "toVariant") else list(val)

        before_n = len(_dops_list())
        assert before_n == 2

        edit_sub_el = edit_win.findChild(QObject, "editSubElemInput")
        edit_query = edit_win.findChild(QObject, "editQueryInput")
        edit_query.setProperty("text", "index 3")
        edit_sub_el.setProperty("text", "Zz")  # invalid element
        QMetaObject.invokeMethod(edit_win, "doQuickSubstitute")
        app.processEvents()
        assert len(_dops_list()) == before_n, "Failed quick action mutated dOps!"
        assert str(edit_win.property("panelError")) != ""

        # Valid quick action then unconditional Cancel rollback
        edit_sub_el.setProperty("text", "Ni")
        QMetaObject.invokeMethod(edit_win, "doQuickSubstitute")
        app.processEvents()
        assert len(_dops_list()) == 3
        assert ctrl.structureOpCount == 3
        # Typed query must override stale viewport pick in activeQuickQuery()
        sel_res = ctrl.selectAtomsByQuery("index 1")
        assert sel_res["ok"] is True and ctrl.pickedAtomCount == 1
        edit_query.setProperty("text", "index 4")
        app.processEvents()
        edit_sub_el.setProperty("text", "Cu")
        QMetaObject.invokeMethod(edit_win, "doQuickSubstitute")
        app.processEvents()
        assert _dops_list()[-1]["query"] == "index 4", f"Typed query ignored in favor of stale pick: {_dops_list()[-1]}"

        # Clearing editable molecule combo must fail validation instead of falling back to currentText
        add_kind = edit_win.findChild(QObject, "editAddKindCombo")
        mol_combo = edit_win.findChild(QObject, "editAddMolCombo")
        add_kind.setProperty("currentIndex", 1)
        mol_combo.setProperty("editText", "")
        edit_win.setProperty("panelError", "")
        before_mol_n = len(_dops_list())
        QMetaObject.invokeMethod(edit_win, "doAddFromForm")
        app.processEvents()
        assert len(_dops_list()) == before_mol_n, "Empty editAddMolCombo fell back to currentText!"
        assert str(edit_win.property("panelError")) != ""

        QMetaObject.invokeMethod(edit_win, "cancelAndClose")
        app.processEvents()
        assert ctrl.structureOpCount == 2, "Cancel did not roll back session!"

        # Stale editHudText / editClashCount must clear when ops are cleared in non-live mode
        ctrl._edit_hud_text = "stale hud"
        ctrl._edit_clash_count = 3
        ctrl.editHudChanged.emit()
        prev_mode = ctrl.previewMode
        ctrl.setProperty("previewMode", "blender")
        assert ctrl.applyStructureOps([]) is True
        assert ctrl.editHudText == "" and ctrl.editClashCount == 0, "Stale HUD survived clearing ops in blender mode!"
        ctrl.setProperty("previewMode", prev_mode)
        assert ctrl.applyStructureOps([
            {"op": "delete", "query": "index 1", "enabled": True},
            {"op": "substitute", "query": "index 2", "element": "Co", "enabled": True},
        ]) is True

        # Save Structure via controller
        with tempfile.TemporaryDirectory() as td:
            out_cif = Path(td) / "qml_saved.cif"
            res = ctrl.saveEditedStructure(str(out_cif))
            assert res["ok"] is True and out_cif.is_file()

        # Switch to multi-frame trajectory -> must not deadlock, banner visible, Clear All Ops works
        import time

        ctrl.setProperty("inputFile", str(UIO66_TRAJ))
        if gui.VTK_AVAILABLE:
            deadline = time.monotonic() + 8.0
            while not ctrl.isMultiFrame and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(0.05)
        else:
            ctrl._frame_count = 5
            ctrl.frameCountChanged.emit()
        app.processEvents()
        assert ctrl.isMultiFrame is True, "Timed out waiting for multi-frame UiO-66-traj.extxyz detection"
        QMetaObject.invokeMethod(edit_win, "openPanel")
        app.processEvents()
        clear_btn = edit_win.findChild(QObject, "editClearAllMultiBtn")
        assert clear_btn is not None and bool(clear_btn.property("enabled")) is True
        QMetaObject.invokeMethod(clear_btn, "clicked")
        app.processEvents()
        assert ctrl.structureOpCount == 0
    finally:
        win.setProperty("quitting", True)
        ctrl.shutdown()
        del engine
        app.processEvents()


if __name__ == "__main__":
    tests = [
        fn for name, fn in list(globals().items())
        if name.startswith("test_") and callable(fn)
    ]
    for fn in tests:
        print(f"RUN {fn.__name__} ...")
        fn()
        print(f"OK  {fn.__name__}")
    print(f"All {len(tests)} tests passed.")
