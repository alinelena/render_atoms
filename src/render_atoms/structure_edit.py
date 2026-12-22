"""Non-destructive home-cell structure editing engine for render_atoms.

Provides:
- Element and built-in ASE / external fragment template validation & loading
- Shared home-cell PBC-aware SelectionContext construction
- Sequential StructureOp evaluation (delete, substitute, add_atom, add_molecule)
  with Ghost-Layer diff metadata (vacancy ghosts, atom statuses, minimum-image
  steric clashes, Hill stoichiometry deltas)
- Safe canonical home-cell export via ase.io.write (refuses in-place overwrite)
- Lossless CLI --edit spec parsing and formatting (canonical ';'-delimited + shorthand)
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any, Optional

_FLOAT_RE = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
_TRIPLE_RE = re.compile(rf"^\s*({_FLOAT_RE})\s*,\s*({_FLOAT_RE})\s*,\s*({_FLOAT_RE})\s*$")
_LEADING_TRIPLE_RE = re.compile(
    rf"^\s*({_FLOAT_RE})\s*,\s*({_FLOAT_RE})\s*,\s*({_FLOAT_RE})(.*)$"
)

_CURATED_MOLECULES = (
    "H2O",
    "CO2",
    "CO",
    "CH4",
    "NH3",
    "N2",
    "O2",
    "H2",
    "CH3OH",
    "C2H5OH",
    "C6H6",
    "SO2",
    "NO2",
    "H2S",
    "HCN",
)

_MODE_ALIASES = {
    "cart": "cartesian",
    "cartesian": "cartesian",
    "frac": "fractional",
    "fractional": "fractional",
    "rel": "relative",
    "relative": "relative",
}

_MODE_TAGS = {
    "cartesian": "cart",
    "fractional": "frac",
}


def _op_to_dict(op: Any) -> dict[str, Any]:
    if hasattr(op, "model_dump"):
        return op.model_dump()
    if isinstance(op, dict):
        return dict(op)
    raise ValueError(f"Unsupported StructureOp object: {type(op).__name__}")


def validate_element_symbol(sym: str) -> str:
    """Validate and normalize a chemical element symbol via ase.data.atomic_numbers."""
    from ase.data import atomic_numbers

    raw = str(sym or "").strip()
    if not raw or not raw.isalpha():
        raise ValueError(f"Invalid chemical element symbol: {sym!r}.")
    norm = raw[0].upper() + raw[1:].lower()
    z = atomic_numbers.get(norm, 0)
    if z <= 0:
        raise ValueError(f"Unknown chemical element symbol: {sym!r}.")
    return norm


def list_builtin_molecules() -> list[str]:
    """Return curated common molecules followed by remaining ASE g2 collection names."""
    from ase.collections import g2

    g2_names = list(g2.names)
    g2_set = set(g2_names)
    common = [name for name in _CURATED_MOLECULES if name in g2_set]
    common_set = set(common)
    rest = sorted(name for name in g2_names if name not in common_set)
    return common + rest


def load_molecule_template(molecule: str, source: str = "auto") -> Any:
    """Load an ASE molecule template (built-in or file) centered at its geometric mean."""
    import numpy as np
    from ase.build import molecule as ase_molecule
    from ase.collections import g2
    from ase.io import read as ase_read

    name = str(molecule or "").strip()
    if not name:
        raise ValueError("Molecule name or file path must not be empty.")
    src = str(source or "auto").strip().lower()
    if src not in ("auto", "ase", "file"):
        raise ValueError(f"Invalid molecule_source {source!r}; expected 'auto', 'ase', or 'file'.")

    if src == "auto":
        src = "file" if Path(name).expanduser().is_file() else "ase"

    if src == "file":
        p = Path(name).expanduser()
        if not p.is_file():
            raise FileNotFoundError(f"Molecule fragment file not found: {p}")
        loaded = ase_read(str(p), index=0)
        atoms = loaded[0] if isinstance(loaded, list) else loaded
        atoms = atoms.copy()
        atoms.set_pbc(False)
        if len(atoms) == 0:
            raise ValueError(f"Molecule fragment file {p} contains zero atoms.")
    else:
        g2_names = list(g2.names)
        matched: Optional[str] = None
        if name in g2_names:
            matched = name
        else:
            low = name.lower()
            for cand in g2_names:
                if cand.lower() == low:
                    matched = cand
                    break
        try:
            atoms = ase_molecule(matched if matched is not None else name)
        except (KeyError, ValueError) as exc:
            raise ValueError(
                f"Unknown built-in ASE molecule {name!r}. "
                "Common examples: H2O, CO2, CH4, NH3, C6H6."
            ) from exc
        if len(atoms) == 0:
            raise ValueError(f"ASE molecule template {name!r} contains zero atoms.")

    pos = np.array(atoms.get_positions(), dtype=float)
    atoms.set_positions(pos - pos.mean(axis=0))
    return atoms


def build_home_selection_context(atoms: Any, bond_scale: float = 1.20) -> Any:
    """Build a PBC-aware home-cell SelectionContext matching apply_structure_ops."""
    import numpy as np
    from ase.data import covalent_radii
    from ase.neighborlist import neighbor_list

    from render_atoms import core, selections

    symbols = atoms.get_chemical_symbols()
    numbers = atoms.get_atomic_numbers()
    positions = np.array(atoms.get_positions(), dtype=float)
    n_atoms = len(atoms)
    bonds: list[dict[str, Any]] = []

    if n_atoms > 1:
        per_atom_cutoffs = np.array(
            [float(bond_scale) * max(float(covalent_radii[z]), 0.30) for z in numbers],
            dtype=float,
        )
        idx_i, idx_j, dists = neighbor_list("ijd", atoms, per_atom_cutoffs)
        metal_has_ligand: set[int] = set()
        raw_pairs: list[tuple[int, int]] = []
        seen_pairs: set[tuple[int, int]] = set()
        for a, b, d in zip(idx_i.tolist(), idx_j.tolist(), dists.tolist()):
            if a == b or d <= 1e-4:
                continue
            if symbols[a] not in core.NON_METALS and symbols[b] in core.NON_METALS:
                metal_has_ligand.add(a)
            if symbols[b] not in core.NON_METALS and symbols[a] in core.NON_METALS:
                metal_has_ligand.add(b)
            pair = (a, b) if a < b else (b, a)
            if pair not in seen_pairs:
                seen_pairs.add(pair)
                raw_pairs.append(pair)

        for a, b in raw_pairs:
            if symbols[a] not in core.NON_METALS and symbols[b] not in core.NON_METALS:
                if a in metal_has_ligand or b in metal_has_ligand:
                    continue
            bonds.append({"i": a, "j": b, "sym_i": symbols[a], "sym_j": symbols[b]})

    return selections.build_selection_context(
        symbols=symbols,
        positions=positions,
        home_indices=list(range(n_atoms)),
        bonds=bonds,
        n_home=n_atoms,
        non_metals=core.NON_METALS,
    )


def format_op_summary(op: Any) -> str:
    """Format a compact human-readable label for a StructureOp or dict."""
    d = _op_to_dict(op)
    kind = str(d.get("op", ""))
    query = str(d.get("query") or "")
    element = str(d.get("element") or "")
    molecule = str(d.get("molecule") or "")
    mode = str(d.get("coord_mode") or "cartesian")
    mode_tag = f"rel:{query}" if mode == "relative" else _MODE_TAGS.get(mode, mode)
    pos = d.get("position") or (0.0, 0.0, 0.0)
    x, y, z = float(pos[0]), float(pos[1]), float(pos[2])

    if kind == "delete":
        return f"Delete {query}"
    if kind == "substitute":
        return f"Substitute {query} -> {element}"
    if kind == "add_atom":
        return f"Add {element} @ ({x:g}, {y:g}, {z:g}) {mode_tag}"
    if kind == "add_molecule":
        rot = d.get("rotation_deg") or (0.0, 0.0, 0.0)
        rx, ry, rz = float(rot[0]), float(rot[1]), float(rot[2])
        suffix = f" rot=({rx:g},{ry:g},{rz:g})" if any(abs(v) > 1e-9 for v in (rx, ry, rz)) else ""
        return f"Add {molecule} @ ({x:g}, {y:g}, {z:g}) {mode_tag}{suffix}"
    return f"{kind}: {query or element or molecule}"


def _element_counts(symbols: list[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for s in symbols:
        counts[s] = counts.get(s, 0) + 1
    return counts


def _build_delta_summary(
    formula_before: str,
    formula_after: str,
    base_counts: dict[str, int],
    edited_counts: dict[str, int],
) -> str:
    all_els = sorted(set(base_counts) | set(edited_counts))
    deltas: list[str] = []
    for el in all_els:
        diff = edited_counts.get(el, 0) - base_counts.get(el, 0)
        if diff < 0:
            deltas.append(f"{diff} {el}")
        elif diff > 0:
            deltas.append(f"+{diff} {el}")
    if deltas:
        return f"{formula_before} -> {formula_after} ({', '.join(deltas)})"
    return f"{formula_after} (no net formula change)"


def apply_structure_ops(
    base_atoms: Any,
    ops: list[Any],
    bond_scale: float = 1.20,
    clash_scale: float = 0.65,
) -> dict[str, Any]:
    """Sequentially apply enabled StructureOps to a canonical home-cell ASE Atoms."""
    import numpy as np
    from ase import Atoms
    from ase.data import covalent_radii
    from ase.neighborlist import neighbor_list

    from render_atoms import core, selections

    atoms = base_atoms.copy()
    base_symbols = atoms.get_chemical_symbols()
    base_counts = _element_counts(base_symbols)
    formula_before = atoms.get_chemical_formula(mode="hill")

    raw_positions = np.array(atoms.get_positions(), dtype=float)
    atom_meta: list[dict[str, Any]] = [
        {
            "orig_index": i,
            "orig_symbol": base_symbols[i],
            "orig_pos": [float(c) for c in raw_positions[i]],
            "status": "unchanged",
        }
        for i in range(len(atoms))
    ]
    deleted_ghosts: list[dict[str, Any]] = []

    cell = np.array(atoms.get_cell(), dtype=float)
    pbc = np.array(atoms.pbc, dtype=bool)
    has_cell = bool(np.any(pbc)) and abs(float(np.linalg.det(cell))) > 1e-6

    enabled_ops: list[dict[str, Any]] = []
    for raw_op in ops or []:
        d = _op_to_dict(raw_op)
        if d.get("enabled", True):
            enabled_ops.append(d)

    for d in enabled_ops:
        op_kind = str(d.get("op", ""))

        if op_kind == "delete":
            query = str(d.get("query") or "").strip()
            if not query:
                raise ValueError("Delete operation requires a non-empty query.")
            ctx = build_home_selection_context(atoms, bond_scale=bond_scale)
            matched = sorted(selections.evaluate_selection(query, ctx))
            if not matched:
                raise ValueError(f"Delete query matched 0 atoms: {query!r}.")
            if len(matched) >= len(atoms):
                raise ValueError("Cannot delete all atoms in the structure.")
            for idx in matched:
                meta = atom_meta[idx]
                if meta["orig_index"] is not None:
                    deleted_ghosts.append({
                        "symbol": meta["orig_symbol"],
                        "pos": list(meta["orig_pos"]),
                        "orig_index": int(meta["orig_index"]),
                    })
            matched_set = set(matched)
            keep_indices = [i for i in range(len(atoms)) if i not in matched_set]
            atoms = atoms[keep_indices]
            atom_meta = [atom_meta[i] for i in keep_indices]

        elif op_kind == "substitute":
            query = str(d.get("query") or "").strip()
            if not query:
                raise ValueError("Substitute operation requires a non-empty query.")
            el = validate_element_symbol(str(d.get("element") or ""))
            ctx = build_home_selection_context(atoms, bond_scale=bond_scale)
            matched = sorted(selections.evaluate_selection(query, ctx))
            if not matched:
                raise ValueError(f"Substitute query matched 0 atoms: {query!r}.")
            syms = atoms.get_chemical_symbols()
            for idx in matched:
                syms[idx] = el
                meta = atom_meta[idx]
                if meta["orig_index"] is None:
                    meta["status"] = "added"
                elif el == meta["orig_symbol"]:
                    meta["status"] = "unchanged"
                else:
                    meta["status"] = "substituted"
            atoms.set_chemical_symbols(syms)

        elif op_kind in ("add_atom", "add_molecule"):
            raw_pos = d.get("position")
            if raw_pos is None or len(raw_pos) != 3:
                raise ValueError(f"{op_kind} requires a 3-element position.")
            pos_vec = np.array([float(raw_pos[0]), float(raw_pos[1]), float(raw_pos[2])], dtype=float)
            if not np.all(np.isfinite(pos_vec)):
                raise ValueError(f"{op_kind} position must contain finite numbers.")

            coord_mode = str(d.get("coord_mode") or "cartesian").strip().lower()
            if coord_mode == "cartesian":
                target = pos_vec
            elif coord_mode == "fractional":
                if not has_cell:
                    raise ValueError(f"Cannot use fractional coordinates for {op_kind} on a non-periodic structure.")
                target = pos_vec @ cell
            elif coord_mode == "relative":
                query = str(d.get("query") or "").strip()
                if not query:
                    raise ValueError(f"{op_kind} with coord_mode='relative' requires a query anchor.")
                ctx = build_home_selection_context(atoms, bond_scale=bond_scale)
                matched = sorted(selections.evaluate_selection(query, ctx))
                if not matched:
                    raise ValueError(f"Relative anchor query matched 0 atoms: {query!r}.")
                anchor = np.array(atoms.get_positions(), dtype=float)[matched].mean(axis=0)
                target = anchor + pos_vec
            else:
                raise ValueError(f"Unknown coord_mode: {coord_mode!r}.")

            if op_kind == "add_atom":
                el = validate_element_symbol(str(d.get("element") or ""))
                new_syms = [el]
                new_pos = target[None, :].copy()
            else:
                mol_name = str(d.get("molecule") or "").strip()
                mol_src = str(d.get("molecule_source") or "auto").strip().lower()
                tpl = load_molecule_template(mol_name, source=mol_src)
                tpl_pos = np.array(tpl.get_positions(), dtype=float)
                raw_rot = d.get("rotation_deg") or (0.0, 0.0, 0.0)
                rx, ry, rz = float(raw_rot[0]), float(raw_rot[1]), float(raw_rot[2])
                if not all(math.isfinite(v) for v in (rx, ry, rz)):
                    raise ValueError("add_molecule rotation_deg must contain finite numbers.")
                if any(abs(v) > 1e-12 for v in (rx, ry, rz)):
                    rot_mat = core._rotation_matrix_xyz(rx, ry, rz)
                    tpl_pos = tpl_pos @ rot_mat.T
                new_syms = tpl.get_chemical_symbols()
                new_pos = tpl_pos + target[None, :]

            if bool(d.get("wrap", True)) and has_cell:
                fc = target @ np.linalg.inv(cell)
                shift_vec = np.where(pbc, -np.floor(fc), 0.0) @ cell
                new_pos = new_pos + shift_vec[None, :]

            atoms += Atoms(symbols=new_syms, positions=new_pos)
            for _ in new_syms:
                atom_meta.append({
                    "orig_index": None,
                    "orig_symbol": None,
                    "orig_pos": None,
                    "status": "added",
                })
        else:
            raise ValueError(f"Unsupported structure operation: {op_kind!r}.")

    # Strip stale symmetry/occupancy metadata so P1 exports via ASE produce clean CIF/EXTXYZ
    if enabled_ops:
        atoms.info.pop("spacegroup", None)
        atoms.info.pop("occupancy", None)
        atoms.arrays.pop("spacegroup_kinds", None)

    # Detect minimum-image steric clashes
    edited_symbols = atoms.get_chemical_symbols()
    edited_numbers = atoms.get_atomic_numbers()
    edited_pos = np.array(atoms.get_positions(), dtype=float)
    n_ed = len(atoms)
    clashes: list[dict[str, Any]] = []

    if n_ed > 0:
        cutoffs = np.array(
            [max(float(clash_scale) * float(covalent_radii[z]), 0.20) for z in edited_numbers],
            dtype=float,
        )
        if has_cell:
            idx_i, idx_j, vec_d = neighbor_list("ijD", atoms, cutoffs)
            for a, b, dv in zip(idx_i.tolist(), idx_j.tolist(), vec_d):
                dx, dy, dz = float(dv[0]), float(dv[1]), float(dv[2])
                dist = math.sqrt(dx * dx + dy * dy + dz * dz)
                min_dist = float(cutoffs[a] + cutoffs[b])
                if dist >= min_dist:
                    continue
                if a < b:
                    keep = True
                elif a == b and dist > 1e-4:
                    keep = (round(dx, 6), round(dy, 6), round(dz, 6)) > (0.0, 0.0, 0.0)
                else:
                    keep = False
                if keep:
                    clashes.append({
                        "i": int(a),
                        "j": int(b),
                        "sym_i": edited_symbols[a],
                        "sym_j": edited_symbols[b],
                        "vec": [dx, dy, dz],
                        "dist": dist,
                        "min_dist": min_dist,
                    })
        elif n_ed > 1:
            from scipy.spatial import cKDTree

            max_cut = float(2.0 * cutoffs.max())
            for a, b in sorted(cKDTree(edited_pos).query_pairs(r=max_cut)):
                dv = edited_pos[b] - edited_pos[a]
                dx, dy, dz = float(dv[0]), float(dv[1]), float(dv[2])
                dist = math.sqrt(dx * dx + dy * dy + dz * dz)
                min_dist = float(cutoffs[a] + cutoffs[b])
                if dist < min_dist:
                    clashes.append({
                        "i": int(a),
                        "j": int(b),
                        "sym_i": edited_symbols[a],
                        "sym_j": edited_symbols[b],
                        "vec": [dx, dy, dz],
                        "dist": dist,
                        "min_dist": min_dist,
                    })

    edited_counts = _element_counts(edited_symbols)
    formula_after = atoms.get_chemical_formula(mode="hill")
    delta_summary = _build_delta_summary(formula_before, formula_after, base_counts, edited_counts)

    return {
        "atoms": atoms,
        "atom_statuses": [m["status"] for m in atom_meta],
        "deleted_ghosts": deleted_ghosts,
        "clashes": clashes,
        "base_counts": base_counts,
        "edited_counts": edited_counts,
        "formula_before": formula_before,
        "formula_after": formula_after,
        "delta_summary": delta_summary,
        "clash_count": len(clashes),
    }


def save_edited_structure(
    input_path: Path,
    output_path: Path,
    ops: list[Any],
    repeat: tuple[int, int, int] | None = None,
    frame_spec: Optional[str] = None,
    bond_scale: float = 1.20,
) -> dict[str, Any]:
    """Evaluate ops on the single-frame home cell and write a clean structure file."""
    from ase.io import read as ase_read
    from ase.io import write as ase_write

    from render_atoms import core

    in_p = Path(input_path).expanduser().resolve()
    out_p = Path(output_path).expanduser().resolve()
    if in_p == out_p:
        raise ValueError("Refusing to overwrite the original input file; choose a new output filename.")
    if not in_p.is_file():
        raise FileNotFoundError(f"Input structure file not found: {in_p}")

    f_idx = core._parse_frame_index(frame_spec)
    loaded = ase_read(str(in_p), index=f_idx)
    if isinstance(loaded, list):
        if len(loaded) > 1:
            raise ValueError(
                "Structure editing currently supports single-frame structures "
                "(pass --frame N to select one frame)."
            )
        if not loaded:
            raise ValueError(f"No structures found in {in_p} for frame={frame_spec!r}.")
        at = loaded[0].copy()
    else:
        at = loaded.copy()

    if len(at) == 0:
        raise ValueError(f"Structure in {in_p} contains zero atoms.")

    if repeat is not None and any(at.pbc):
        at = at.repeat(repeat)

    res = apply_structure_ops(at, ops, bond_scale=bond_scale)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    ase_write(str(out_p), res["atoms"])

    clash_count = int(res["clash_count"])
    warning = "" if clash_count == 0 else f"Warning: {clash_count} steric clash(es) detected."
    return {
        "path": str(out_p),
        "n_atoms": len(res["atoms"]),
        "formula": res["formula_after"],
        "delta_summary": res["delta_summary"],
        "clash_count": clash_count,
        "warning": warning,
    }


def _parse_rot_triple(raw: str) -> list[float]:
    m = _TRIPLE_RE.match(raw)
    if not m:
        raise ValueError(f"Invalid rotation triple {raw!r}; expected rx,ry,rz.")
    return [float(m.group(1)), float(m.group(2)), float(m.group(3))]


def _normalize_mode(raw: str) -> str:
    key = raw.strip().lower()
    if key not in _MODE_ALIASES:
        raise ValueError(f"Invalid coord_mode {raw!r}; expected cart, frac, or relative.")
    return _MODE_ALIASES[key]


def parse_cli_edit_spec(spec: str) -> dict[str, Any]:
    """Parse a CLI --edit SPEC string into a validated JSON-safe StructureOp dict."""
    from render_atoms import core

    text = str(spec or "").strip()
    if not text or ":" not in text:
        raise ValueError(
            f"Invalid --edit spec {spec!r}; expected 'delete: ...', 'substitute: ... -> El', "
            "'add-atom: El @ x,y,z ...', or 'add-mol: name_or_path @ x,y,z ...'."
        )
    verb_raw, body = text.split(":", 1)
    verb = verb_raw.strip().lower()
    body = body.strip()

    op_dict: dict[str, Any]
    if verb == "delete":
        op_dict = {"op": "delete", "query": body}
    elif verb == "substitute":
        if "->" not in body:
            raise ValueError(f"Invalid substitute spec {spec!r}; expected 'substitute: <query> -> <Element>'.")
        q_part, el_part = body.rsplit("->", 1)
        op_dict = {
            "op": "substitute",
            "query": q_part.strip(),
            "element": validate_element_symbol(el_part.strip()),
        }
    elif verb in ("add-atom", "add-mol"):
        if "@" not in body:
            raise ValueError(f"Invalid {verb} spec {spec!r}; expected '{verb}: <target> @ x,y,z ...'.")
        head, rest = body.rsplit("@", 1)
        target_name = head.strip()
        m_pos = _LEADING_TRIPLE_RE.match(rest)
        if not m_pos:
            raise ValueError(f"Invalid coordinates in {verb} spec {spec!r}; expected x,y,z.")
        position = [float(m_pos.group(1)), float(m_pos.group(2)), float(m_pos.group(3))]
        tail = m_pos.group(4).strip()

        coord_mode = "cartesian"
        query: Optional[str] = None
        rotation_deg = [0.0, 0.0, 0.0]
        molecule_source = "auto"
        wrap = True

        if tail:
            if ";" in tail or any(
                tail.lower().startswith(pref)
                for pref in ("mode=", "query=", "rot=", "source=")
            ):
                for part in tail.split(";"):
                    tok = part.strip()
                    if not tok:
                        continue
                    low_tok = tok.lower()
                    if low_tok == "nowrap":
                        wrap = False
                    elif low_tok.startswith("mode="):
                        coord_mode = _normalize_mode(tok.split("=", 1)[1])
                    elif low_tok.startswith("query="):
                        query = tok.split("=", 1)[1].strip()
                    elif low_tok.startswith("rot="):
                        rotation_deg = _parse_rot_triple(tok.split("=", 1)[1])
                    elif low_tok.startswith("source="):
                        src_val = tok.split("=", 1)[1].strip().lower()
                        if src_val not in ("auto", "ase", "file"):
                            raise ValueError(f"Invalid source={src_val!r} in {spec!r}.")
                        molecule_source = src_val
                    else:
                        raise ValueError(f"Unrecognized option {tok!r} in --edit spec {spec!r}.")
            else:
                # Whitespace shorthand: strip trailing nowrap / source=... / rot=rx, ry, rz
                rem = tail
                while rem:
                    m_nowrap = re.search(r"\s*\bnowrap\s*$", rem, re.IGNORECASE)
                    if m_nowrap and (m_nowrap.start() == 0 or rem[m_nowrap.start() - 1].isspace() or m_nowrap.group(0).startswith(" ")):
                        wrap = False
                        rem = rem[: m_nowrap.start()].strip()
                        continue
                    m_src = re.search(r"(?:^|\s)source=(auto|ase|file)\s*$", rem, re.IGNORECASE)
                    if m_src:
                        molecule_source = m_src.group(1).lower()
                        rem = rem[: m_src.start()].strip()
                        continue
                    m_rot = re.search(
                        rf"(?:^|\s)rot=\s*({_FLOAT_RE}\s*,\s*{_FLOAT_RE}\s*,\s*{_FLOAT_RE})\s*$",
                        rem,
                        re.IGNORECASE,
                    )
                    if m_rot:
                        rotation_deg = _parse_rot_triple(m_rot.group(1))
                        rem = rem[: m_rot.start()].strip()
                        continue
                    break
                if rem:
                    low_rem = rem.lower()
                    if low_rem in ("cart", "cartesian", "frac", "fractional"):
                        coord_mode = _normalize_mode(low_rem)
                    elif low_rem.startswith("rel:"):
                        coord_mode = "relative"
                        query = rem[4:].strip()
                    else:
                        raise ValueError(f"Unrecognized trailing mode {rem!r} in --edit spec {spec!r}.")

        if verb == "add-atom":
            op_dict = {
                "op": "add_atom",
                "element": validate_element_symbol(target_name),
                "position": position,
                "coord_mode": coord_mode,
                "query": query,
                "wrap": wrap,
            }
        else:
            op_dict = {
                "op": "add_molecule",
                "molecule": target_name,
                "molecule_source": molecule_source,
                "position": position,
                "coord_mode": coord_mode,
                "query": query,
                "rotation_deg": rotation_deg,
                "wrap": wrap,
            }
    else:
        raise ValueError(
            f"Unknown --edit verb {verb!r}; expected delete, substitute, add-atom, or add-mol."
        )

    validated = core.StructureOp.model_validate(op_dict)
    return validated.model_dump(mode="json")


def format_cli_edit_spec(op: Any) -> str:
    """Format a StructureOp or dict into canonical lossless ';'-delimited CLI syntax."""
    d = _op_to_dict(op)
    kind = str(d.get("op", ""))
    if kind == "delete":
        return f"delete: {d.get('query', '')}"
    if kind == "substitute":
        return f"substitute: {d.get('query', '')} -> {d.get('element', '')}"
    if kind in ("add_atom", "add_molecule"):
        pos = d.get("position") or (0.0, 0.0, 0.0)
        pos_str = f"{float(pos[0]):.12g},{float(pos[1]):.12g},{float(pos[2]):.12g}"
        if kind == "add_atom":
            parts = [f"add-atom: {d.get('element', '')} @ {pos_str}"]
        else:
            parts = [f"add-mol: {d.get('molecule', '')} @ {pos_str}"]
        mode = str(d.get("coord_mode") or "cartesian")
        if mode == "fractional":
            parts.append("mode=frac")
        elif mode == "relative":
            parts.append("mode=relative")
            parts.append(f"query={d.get('query', '')}")
        if kind == "add_molecule":
            rot = d.get("rotation_deg") or (0.0, 0.0, 0.0)
            rx, ry, rz = float(rot[0]), float(rot[1]), float(rot[2])
            if any(abs(v) > 1e-12 for v in (rx, ry, rz)):
                parts.append(f"rot={rx:.12g},{ry:.12g},{rz:.12g}")
            src = str(d.get("molecule_source") or "auto")
            if src != "auto":
                parts.append(f"source={src}")
        if not bool(d.get("wrap", True)):
            parts.append("nowrap")
        return "; ".join(parts)
    raise ValueError(f"Unsupported structure op for CLI formatting: {kind!r}")
