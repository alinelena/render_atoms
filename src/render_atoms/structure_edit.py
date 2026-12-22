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


_CURATED_GROUPS = (
    "NH2",
    "OH",
    "CH3",
    "NO2",
    "COOH",
    "CN",
    "CHO",
    "OCH3",
    "CF3",
    "SH",
    "SO3H",
    "F",
    "Cl",
    "Br",
    "I",
)

# Canonical 3D functional-group templates:
# - atom 0 is always the attachment atom at (0, 0, 0)
# - substituent extends along +z
# - planar groups lie in the x-z plane so dihedral_deg=0 aligns with an anchor ring plane
BUILTIN_FUNCTIONAL_GROUPS: dict[str, list[tuple[str, tuple[float, float, float]]]] = {
    "NH2": [
        ("N", (0.0, 0.0, 0.0)),
        ("H", (0.87, 0.0, 0.50)),
        ("H", (-0.87, 0.0, 0.50)),
    ],
    "OH": [
        ("O", (0.0, 0.0, 0.0)),
        ("H", (0.91, 0.0, 0.31)),
    ],
    "CH3": [
        ("C", (0.0, 0.0, 0.0)),
        ("H", (1.03, 0.0, 0.36)),
        ("H", (-0.515, 0.892, 0.36)),
        ("H", (-0.515, -0.892, 0.36)),
    ],
    "NO2": [
        ("N", (0.0, 0.0, 0.0)),
        ("O", (1.08, 0.0, 0.58)),
        ("O", (-1.08, 0.0, 0.58)),
    ],
    "COOH": [
        ("C", (0.0, 0.0, 0.0)),
        ("O", (1.04, 0.0, 0.60)),
        ("O", (-1.18, 0.0, 0.68)),
        ("H", (-1.06, 0.0, 1.64)),
    ],
    "CN": [
        ("C", (0.0, 0.0, 0.0)),
        ("N", (0.0, 0.0, 1.16)),
    ],
    "CHO": [
        ("C", (0.0, 0.0, 0.0)),
        ("O", (1.05, 0.0, 0.61)),
        ("H", (-0.94, 0.0, 0.54)),
    ],
    "OCH3": [
        ("O", (0.0, 0.0, 0.0)),
        ("C", (1.35, 0.0, 0.45)),
        ("H", (1.35, 0.0, 1.54)),
        ("H", (1.86, 0.89, 0.09)),
        ("H", (1.86, -0.89, 0.09)),
    ],
    "CF3": [
        ("C", (0.0, 0.0, 0.0)),
        ("F", (1.27, 0.0, 0.45)),
        ("F", (-0.635, 1.10, 0.45)),
        ("F", (-0.635, -1.10, 0.45)),
    ],
    "SH": [
        ("S", (0.0, 0.0, 0.0)),
        ("H", (1.33, 0.0, 0.14)),
    ],
    "SO3H": [
        ("S", (0.0, 0.0, 0.0)),
        ("O", (1.37, 0.0, 0.48)),
        ("O", (-0.685, 1.186, 0.48)),
        ("O", (-0.75, -1.30, 0.53)),
        ("H", (-0.50, -1.65, 1.40)),
    ],
    "F": [("F", (0.0, 0.0, 0.0))],
    "Cl": [("Cl", (0.0, 0.0, 0.0))],
    "Br": [("Br", (0.0, 0.0, 0.0))],
    "I": [("I", (0.0, 0.0, 0.0))],
}

_GROUP_ALIASES: dict[str, str] = {
    "amino": "NH2",
    "amine": "NH2",
    "hydroxyl": "OH",
    "hydroxy": "OH",
    "methyl": "CH3",
    "nitro": "NO2",
    "carboxyl": "COOH",
    "carboxylic": "COOH",
    "cyano": "CN",
    "nitrile": "CN",
    "formyl": "CHO",
    "aldehyde": "CHO",
    "methoxy": "OCH3",
    "trifluoromethyl": "CF3",
    "thiol": "SH",
    "mercapto": "SH",
    "sulfonic": "SO3H",
    "sulphonic": "SO3H",
    "fluoro": "F",
    "chloro": "Cl",
    "bromo": "Br",
    "iodo": "I",
}

ELEMENT_NAME_TO_SYMBOL: dict[str, str] = {
    "hydrogen": "H", "helium": "He", "lithium": "Li", "beryllium": "Be",
    "boron": "B", "carbon": "C", "nitrogen": "N", "oxygen": "O",
    "fluorine": "F", "neon": "Ne", "sodium": "Na", "magnesium": "Mg",
    "aluminum": "Al", "aluminium": "Al", "silicon": "Si", "phosphorus": "P",
    "sulfur": "S", "sulphur": "S", "chlorine": "Cl", "argon": "Ar",
    "potassium": "K", "calcium": "Ca", "scandium": "Sc", "titanium": "Ti",
    "vanadium": "V", "chromium": "Cr", "manganese": "Mn", "iron": "Fe",
    "cobalt": "Co", "nickel": "Ni", "copper": "Cu", "zinc": "Zn",
    "gallium": "Ga", "germanium": "Ge", "arsenic": "As", "selenium": "Se",
    "bromine": "Br", "krypton": "Kr", "rubidium": "Rb", "strontium": "Sr",
    "yttrium": "Y", "zirconium": "Zr", "niobium": "Nb", "molybdenum": "Mo",
    "technetium": "Tc", "ruthenium": "Ru", "rhodium": "Rh", "palladium": "Pd",
    "silver": "Ag", "cadmium": "Cd", "indium": "In", "tin": "Sn",
    "antimony": "Sb", "tellurium": "Te", "iodine": "I", "xenon": "Xe",
    "cesium": "Cs", "caesium": "Cs", "barium": "Ba", "lanthanum": "La",
    "cerium": "Ce", "praseodymium": "Pr", "neodymium": "Nd", "promethium": "Pm",
    "samarium": "Sm", "europium": "Eu", "gadolinium": "Gd", "terbium": "Tb",
    "dysprosium": "Dy", "holmium": "Ho", "erbium": "Er", "thulium": "Tm",
    "ytterbium": "Yb", "lutetium": "Lu", "hafnium": "Hf", "tantalum": "Ta",
    "tungsten": "W", "rhenium": "Re", "osmium": "Os", "iridium": "Ir",
    "platinum": "Pt", "gold": "Au", "mercury": "Hg", "thallium": "Tl",
    "lead": "Pb", "bismuth": "Bi", "polonium": "Po", "astatine": "At",
    "radon": "Rn", "francium": "Fr", "radium": "Ra", "actinium": "Ac",
    "thorium": "Th", "protactinium": "Pa", "uranium": "U", "neptunium": "Np",
    "plutonium": "Pu", "americium": "Am", "curium": "Cm", "berkelium": "Bk",
    "californium": "Cf", "copernicium": "Cn",
}

_EDIT_SELECT_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "query": {"type": "string"},
        "explanation": {"type": "string"},
    },
    "required": ["query"],
}

_EDIT_OPS_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "ops": {"type": "array", "items": {"type": "object"}},
        "clear_ops": {"type": "boolean"},
        "explanation": {"type": "string"},
    },
    "required": ["ops"],
}


def list_builtin_functional_groups() -> list[str]:
    """Return canonical built-in functional group names in curated order."""
    return list(_CURATED_GROUPS)


def resolve_functional_group(name: str) -> str | None:
    """Resolve a functional-group formula or alias (optional leading '-') to its canonical key."""
    raw = str(name or "").strip().lstrip("-").strip()
    if not raw:
        return None
    low = raw.lower()
    if low in _GROUP_ALIASES:
        return _GROUP_ALIASES[low]
    for key in BUILTIN_FUNCTIONAL_GROUPS:
        if key.lower() == low:
            return key
    return None


def resolve_element_or_name(token: str) -> str | None:
    """Resolve a 1-2 letter element symbol or common English element name to a symbol."""
    raw = str(token or "").strip()
    if not raw or not raw.isalpha():
        return None
    low = raw.lower()
    if low in ELEMENT_NAME_TO_SYMBOL:
        return ELEMENT_NAME_TO_SYMBOL[low]
    if len(raw) <= 2:
        try:
            return validate_element_symbol(raw)
        except ValueError:
            return None
    return None


def load_functional_group_template(group: str, source: str = "auto") -> tuple[list[str], Any]:
    """Load a functional-group template with atom 0 at origin and substituent along +z."""
    import numpy as np
    from ase.io import read as ase_read

    name = str(group or "").strip()
    if not name:
        raise ValueError("Functional group name or file path must not be empty.")
    src = str(source or "auto").strip().lower()
    if src not in ("auto", "builtin", "file"):
        raise ValueError(f"Invalid group_source {source!r}; expected 'auto', 'builtin', or 'file'.")

    if src == "auto":
        src = "file" if Path(name).expanduser().is_file() else "builtin"

    if src == "builtin":
        canon = resolve_functional_group(name)
        if canon is None:
            raise ValueError(
                f"Unknown built-in functional group {name!r}. "
                f"Available: {', '.join(_CURATED_GROUPS)}."
            )
        tpl = BUILTIN_FUNCTIONAL_GROUPS[canon]
        syms = [el for el, _ in tpl]
        pos = np.array([coords for _, coords in tpl], dtype=float)
        return syms, pos

    p = Path(name).expanduser()
    if not p.is_file():
        raise FileNotFoundError(f"Functional group fragment file not found: {p}")
    loaded = ase_read(str(p), index=0)
    atoms = loaded[0] if isinstance(loaded, list) else loaded
    if len(atoms) == 0:
        raise ValueError(f"Functional group file {p} contains zero atoms.")
    syms = atoms.get_chemical_symbols()
    pos = np.array(atoms.get_positions(), dtype=float)
    pos = pos - pos[0][None, :]
    if len(pos) > 1:
        mean_vec = np.mean(pos[1:], axis=0)
        v_norm = float(np.linalg.norm(mean_vec))
        if v_norm > 1e-6:
            src_u = mean_vec / v_norm
            dst_u = np.array([0.0, 0.0, 1.0], dtype=float)
            dot = float(np.clip(np.dot(src_u, dst_u), -1.0, 1.0))
            if dot < -1.0 + 1e-7:
                # 180-degree rotation around [1, 0, 0]
                pos[:, 1] = -pos[:, 1]
                pos[:, 2] = -pos[:, 2]
            elif dot < 1.0 - 1e-7:
                axis = np.cross(src_u, dst_u)
                axis_n = float(np.linalg.norm(axis))
                if axis_n > 1e-8:
                    k = axis / axis_n
                    sin_t = axis_n
                    cos_t = dot
                    kx = np.array([
                        [0.0, -k[2], k[1]],
                        [k[2], 0.0, -k[0]],
                        [-k[1], k[0], 0.0],
                    ], dtype=float)
                    rot = np.eye(3) + sin_t * kx + (1.0 - cos_t) * (kx @ kx)
                    pos = pos @ rot.T
    return syms, pos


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
    if kind == "replace_group":
        grp = str(d.get("group") or "")
        dih = float(d.get("dihedral_deg") or 0.0)
        suffix = f" (dihedral={dih:g}°)" if abs(dih) > 1e-9 else ""
        return f"Replace {query} -> {grp}{suffix}"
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

        elif op_kind == "replace_group":
            query = str(d.get("query") or "").strip()
            if not query:
                raise ValueError("replace_group operation requires a non-empty query.")
            grp = str(d.get("group") or "").strip()
            grp_src = str(d.get("group_source") or "auto").strip().lower()
            dihedral_deg = float(d.get("dihedral_deg") or 0.0)
            if not math.isfinite(dihedral_deg):
                raise ValueError("replace_group dihedral_deg must be a finite number.")
            tpl_syms, tpl_local_pos = load_functional_group_template(grp, source=grp_src)
            ctx = build_home_selection_context(atoms, bond_scale=bond_scale)
            matched = sorted(selections.evaluate_selection(query, ctx))
            if not matched:
                raise ValueError(f"replace_group query matched 0 atoms: {query!r}.")
            if len(matched) >= len(atoms):
                raise ValueError("Cannot replace all atoms in the structure with replace_group.")

            matched_set = set(matched)
            cur_pos = np.array(atoms.get_positions(), dtype=float)
            cur_z = atoms.get_atomic_numbers()
            inv_cell = np.linalg.inv(cell) if has_cell else None

            def _min_image_vec(a_idx: int, b_idx: int) -> np.ndarray:
                dv = cur_pos[b_idx] - cur_pos[a_idx]
                if has_cell and inv_cell is not None:
                    df = dv @ inv_cell
                    df = df - np.where(pbc, np.round(df), 0.0)
                    dv = df @ cell
                return dv

            z_attach = int(Atoms([tpl_syms[0]]).get_atomic_numbers()[0])
            dih_rad = math.radians(dihedral_deg)
            cos_d = math.cos(dih_rad)
            sin_d = math.sin(dih_rad)
            do_wrap = bool(d.get("wrap", True)) and has_cell and inv_cell is not None

            placed_syms: list[str] = []
            placed_pos_blocks: list[np.ndarray] = []

            for idx in matched:
                nbrs = ctx.adj[idx]
                if len(nbrs) != 1:
                    raise ValueError(
                        f"replace_group requires terminal atoms (CN=1); atom #{idx + 1} "
                        f"({ctx.symbols[idx]}) has coordination number {len(nbrs)}."
                    )
                anchor = next(iter(nbrs))
                if anchor in matched_set:
                    raise ValueError(
                        f"replace_group cannot replace atom #{idx + 1} and its anchor #{anchor + 1} simultaneously."
                    )
                vec = _min_image_vec(anchor, idx)
                v_len = float(np.linalg.norm(vec))
                if v_len <= 1e-6:
                    raise ValueError(
                        f"Degenerate bond vector between anchor #{anchor + 1} and atom #{idx + 1}."
                    )
                u_axis = vec / v_len

                other = sorted(n for n in ctx.adj[anchor] if n != idx)
                e2: np.ndarray | None = None
                if len(other) >= 2:
                    v1 = _min_image_vec(anchor, other[0])
                    v2 = _min_image_vec(anchor, other[1])
                    n_plane = np.cross(v1, v2)
                    n_proj = n_plane - float(np.dot(n_plane, u_axis)) * u_axis
                    n_norm = float(np.linalg.norm(n_proj))
                    if n_norm > 1e-4:
                        e2 = n_proj / n_norm
                if e2 is None:
                    ref = np.array([1.0, 0.0, 0.0], dtype=float)
                    if abs(float(np.dot(ref, u_axis))) > 0.9:
                        ref = np.array([0.0, 1.0, 0.0], dtype=float)
                    proj = ref - float(np.dot(ref, u_axis)) * u_axis
                    e2 = proj / float(np.linalg.norm(proj))
                e1 = np.cross(e2, u_axis)
                e1 = e1 / float(np.linalg.norm(e1))
                # Ensure right-handed basis (e1 x e2 == u_axis)
                if float(np.dot(np.cross(e1, e2), u_axis)) < 0.0:
                    e1 = -e1
                e1_r = cos_d * e1 + sin_d * e2
                e2_r = -sin_d * e1 + cos_d * e2
                basis = np.vstack([e1_r, e2_r, u_axis])

                d_bond = float(covalent_radii[int(cur_z[anchor])] + covalent_radii[z_attach])
                attach_pos = cur_pos[anchor] + d_bond * u_axis
                placed = attach_pos[None, :] + tpl_local_pos @ basis
                if do_wrap and inv_cell is not None:
                    fc = attach_pos @ inv_cell
                    shift_vec = np.where(pbc, -np.floor(fc), 0.0) @ cell
                    placed = placed + shift_vec[None, :]
                placed_syms.extend(tpl_syms)
                placed_pos_blocks.append(placed)

            for idx in matched:
                meta = atom_meta[idx]
                if meta["orig_index"] is not None:
                    deleted_ghosts.append({
                        "symbol": meta["orig_symbol"],
                        "pos": list(meta["orig_pos"]),
                        "orig_index": int(meta["orig_index"]),
                    })
            keep_indices = [i for i in range(len(atoms)) if i not in matched_set]
            atoms = atoms[keep_indices]
            atom_meta = [atom_meta[i] for i in keep_indices]

            if placed_syms:
                atoms += Atoms(symbols=placed_syms, positions=np.vstack(placed_pos_blocks))
                for _ in placed_syms:
                    atom_meta.append({
                        "orig_index": None,
                        "orig_symbol": None,
                        "orig_pos": None,
                        "status": "added",
                    })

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
    elif verb == "replace-group":
        if "->" not in body:
            raise ValueError(
                f"Invalid replace-group spec {spec!r}; expected "
                "'replace-group: <query> -> <GROUP>[; dihedral=DEG][; source=auto|builtin|file][; nowrap]'."
            )
        q_part, rest = body.rsplit("->", 1)
        parts = [p.strip() for p in rest.split(";") if p.strip()]
        if not parts:
            raise ValueError(f"Missing target group in replace-group spec {spec!r}.")
        group_name = parts[0]
        group_source = "auto"
        dihedral_deg = 0.0
        wrap = True
        for tok in parts[1:]:
            low_tok = tok.lower()
            if low_tok == "nowrap":
                wrap = False
            elif low_tok.startswith("dihedral="):
                dihedral_deg = float(tok.split("=", 1)[1].strip())
            elif low_tok.startswith("source="):
                src_val = tok.split("=", 1)[1].strip().lower()
                if src_val not in ("auto", "builtin", "file"):
                    raise ValueError(f"Invalid source={src_val!r} in {spec!r}.")
                group_source = src_val
            else:
                raise ValueError(f"Unrecognized option {tok!r} in --edit spec {spec!r}.")
        op_dict = {
            "op": "replace_group",
            "query": q_part.strip(),
            "group": group_name,
            "group_source": group_source,
            "dihedral_deg": dihedral_deg,
            "wrap": wrap,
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
            f"Unknown --edit verb {verb!r}; expected delete, substitute, replace-group, add-atom, or add-mol."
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
    if kind == "replace_group":
        parts = [f"replace-group: {d.get('query', '')} -> {d.get('group', '')}"]
        dih = float(d.get("dihedral_deg") or 0.0)
        if abs(dih) > 1e-12:
            parts.append(f"dihedral={dih:.12g}")
        src = str(d.get("group_source") or "auto")
        if src != "auto":
            parts.append(f"source={src}")
        if not bool(d.get("wrap", True)):
            parts.append("nowrap")
        return "; ".join(parts)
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


# ---------------------------------------------------------------------------
# Topology summarizer & LLM-assisted edit compiler
# ---------------------------------------------------------------------------

def _is_carboxylate_carbon(idx: int, ring_set: set[int], ctx: Any) -> bool:
    if ctx.symbols[idx] != "C":
        return False
    exo_o = [n for n in ctx.adj[idx] if n not in ring_set and ctx.symbols[n] == "O"]
    return len(exo_o) >= 2


def _describe_substituent(sub_idx: int, ring_vertex: int, ring_set: set[int], ctx: Any) -> tuple[str, bool, bool]:
    """Return (label, is_h, is_carboxylate) for an exocyclic neighbor of a ring vertex."""
    sym = ctx.symbols[sub_idx]
    if sym == "H":
        return (f"H#{sub_idx + 1}", True, False)
    is_cooh_c = _is_carboxylate_carbon(sub_idx, ring_set, ctx)
    sub_nbrs = sorted(n for n in ctx.adj[sub_idx] if n != ring_vertex and n not in ring_set)
    if sub_nbrs:
        tags = ",".join(f"-{ctx.symbols[n]}" for n in sub_nbrs[:3])
        if len(sub_nbrs) > 3:
            tags += ",..."
        extra = " (carboxylate)" if is_cooh_c else ""
        return (f"{sym}#{sub_idx + 1}({tags}){extra}", False, is_cooh_c)
    return (f"{sym}#{sub_idx + 1}", False, is_cooh_c)


def _compact_index_ranges(indices_1based: list[int]) -> str:
    if not indices_1based:
        return ""
    s = sorted(set(indices_1based))
    ranges: list[str] = []
    start = prev = s[0]
    for v in s[1:]:
        if v == prev + 1:
            prev = v
        else:
            ranges.append(f"{start}" if start == prev else f"{start}-{prev}")
            start = prev = v
    ranges.append(f"{start}" if start == prev else f"{start}-{prev}")
    return ",".join(ranges)


def _discover_chordless_rings(
    ctx: Any,
    max_discovered_rings: int = 512,
) -> list[tuple[int, ...]]:
    """Find canonical chordless 5- and 6-membered cycles on non-metal atoms."""
    n_home = int(ctx.n_home)
    eligible = {i for i in range(n_home) if ctx.symbols[i] in ctx.non_metals and len(ctx.adj[i]) >= 2}
    adj_e: dict[int, list[int]] = {
        i: sorted(j for j in ctx.adj[i] if j in eligible)
        for i in eligible
    }
    seen_sets: set[frozenset[int]] = set()
    rings: list[tuple[int, ...]] = []

    def _has_chord(path: list[int]) -> bool:
        k = len(path)
        for a in range(k):
            ua = path[a]
            nbrs_a = ctx.adj[ua]
            for b in range(a + 2, k):
                if a == 0 and b == k - 1:
                    continue
                if path[b] in nbrs_a:
                    return True
        return False

    guest_like = sorted(
        i for i in eligible
        if i not in ctx.groups.get("framework", set())
    )
    framework_like = sorted(
        i for i in eligible
        if i in ctx.groups.get("framework", set())
    )
    ordered_starts = guest_like + framework_like
    start_rank = {v: r for r, v in enumerate(ordered_starts)}
    max_steps_per_start = 4000

    for start in ordered_starts:
        if len(rings) >= max_discovered_rings:
            break
        r_start = start_rank[start]
        # DFS constrained to vertices with higher rank for canonical deduplication
        stack: list[tuple[int, list[int]]] = [(start, [start])]
        steps = 0
        while stack and len(rings) < max_discovered_rings and steps < max_steps_per_start:
            steps += 1
            cur, path = stack.pop()
            depth = len(path)
            for nxt in adj_e[cur]:
                if nxt == start and depth in (5, 6):
                    # Canonical direction: rank[path[1]] < rank[path[-1]]
                    if start_rank[path[1]] < start_rank[path[-1]]:
                        key = frozenset(path)
                        if key not in seen_sets and not _has_chord(path):
                            seen_sets.add(key)
                            rings.append(tuple(path))
                            if len(rings) >= max_discovered_rings:
                                break
                elif start_rank[nxt] > r_start and nxt not in path and depth < 6:
                    stack.append((nxt, path + [nxt]))
    return rings


def build_structure_topology_summary(
    atoms: Any,
    ctx: Any = None,
    bond_scale: float = 1.20,
    max_rings: int = 24,
    max_chars: int = 6000,
    max_discovered_rings: int = 512,
) -> str:
    """Build a compact chemistry/ring topology summary with 1-based atom indices for LLMs."""
    import numpy as np

    ctx = ctx if ctx is not None else build_home_selection_context(atoms, bond_scale=bond_scale)
    n_home = len(atoms)
    syms = atoms.get_chemical_symbols()
    counts = _element_counts(syms)
    formula = atoms.get_chemical_formula(mode="hill")
    cell = np.array(atoms.get_cell(), dtype=float)
    pbc = [bool(v) for v in atoms.pbc]
    has_cell = any(pbc) and abs(float(np.linalg.det(cell))) > 1e-6

    lines: list[str] = [
        f"Formula: {formula} | Home atoms: {n_home} (1-based indices 1..{n_home}) | PBC: {pbc}"
        + (f" | Cell lengths: {np.linalg.norm(cell, axis=1).round(3).tolist()} A" if has_cell else " | Non-periodic"),
        "Elements: " + ", ".join(f"{el}={counts[el]}" for el in sorted(counts)),
    ]

    # Connected components (molecules)
    if ctx.mol_members:
        comp_lines: list[str] = []
        fw_set = ctx.groups.get("framework", set())
        guest_set = ctx.groups.get("guests", set())
        water_set = ctx.groups.get("water", set())
        for mid in sorted(ctx.mol_members):
            members = sorted(ctx.mol_members[mid])
            mform = ctx.mol_formulas.get(mid, "?")
            idx_range = _compact_index_ranges([m + 1 for m in members])
            tags: list[str] = []
            mset = set(members)
            if mset & water_set:
                tags.append("water")
            elif mset & fw_set:
                tags.append("framework")
            elif mset & guest_set:
                tags.append("guest")
            tag_str = f" [{','.join(tags)}]" if tags else ""
            comp_lines.append(f"  mol {mid}: {mform} ({len(members)} atoms, indices {idx_range}){tag_str}")
        lines.append(f"Components ({len(comp_lines)}):")
        lines.extend(comp_lines[:20])
        if len(comp_lines) > 20:
            lines.append(f"  ... ({len(comp_lines) - 20} more components)")

    # Chordless 5- and 6-membered rings
    rings = _discover_chordless_rings(ctx, max_discovered_rings=max_discovered_rings)
    if rings:
        distinct_entries: list[str] = []
        repeated_buckets: dict[tuple[Any, ...], list[tuple[tuple[int, ...], list[int]]]] = {}

        for ring in rings:
            rset = set(ring)
            ring_syms = tuple(ctx.symbols[v] for v in ring)
            vert_descs: list[str] = []
            vertex_subs: list[list[tuple[str, bool, bool]]] = []
            h_indices_1: list[int] = []
            non_h_count = 0
            cooh_count = 0
            cooh_pos: list[int] = []
            for pos_i, v in enumerate(ring):
                exo = sorted(n for n in ctx.adj[v] if n not in rset)
                s_items = [_describe_substituent(e, v, rset, ctx) for e in exo]
                vertex_subs.append(s_items)
                for lbl, is_h, is_cooh in s_items:
                    if is_h:
                        h_indices_1.append(int(lbl.split("#", 1)[1]))
                    else:
                        non_h_count += 1
                        if is_cooh:
                            cooh_count += 1
                            cooh_pos.append(pos_i)
                sub_txt = "/".join(lbl for lbl, _, _ in s_items) if s_items else "none"
                vert_descs.append(f"{ctx.symbols[v]}#{v + 1}[{sub_txt}]")

            is_para_dicooh = (
                cooh_count == 2
                and len(cooh_pos) == 2
                and (cooh_pos[1] - cooh_pos[0]) % 6 == 3
            )
            is_symmetric_bdc = (
                len(ring) == 6
                and all(s == "C" for s in ring_syms)
                and non_h_count == cooh_count
                and (cooh_count == 0 or is_para_dicooh)
            )
            if is_symmetric_bdc:
                sig = (len(ring), ring_syms, non_h_count, cooh_count)
                repeated_buckets.setdefault(sig, []).append((ring, h_indices_1))
                continue

            entry = [f"  {len(ring)}-ring: " + " - ".join(vert_descs)]
            if len(ring) == 6:
                anchors: list[tuple[int, str, bool]] = []
                for pos_i, s_items in enumerate(vertex_subs):
                    for lbl, is_h, is_cooh in s_items:
                        if not is_h and not is_cooh:
                            anchors.append((pos_i, lbl, False))
                if not anchors:
                    for pos_i, s_items in enumerate(vertex_subs):
                        for lbl, is_h, is_cooh in s_items:
                            if is_cooh:
                                anchors.append((pos_i, lbl, True))
                for pos_i, anc_lbl, _ in anchors:
                    def _pos_items(k_idx: int) -> str:
                        items = vertex_subs[k_idx]
                        return "/".join(lbl for lbl, _, _ in items) if items else "none"

                    o1 = (pos_i + 1) % 6
                    o2 = (pos_i + 5) % 6
                    m1 = (pos_i + 2) % 6
                    m2 = (pos_i + 4) % 6
                    p = (pos_i + 3) % 6
                    entry.append(
                        f"    rel to {anc_lbl} (ipso {ctx.symbols[ring[pos_i]]}#{ring[pos_i] + 1}): "
                        f"ortho={_pos_items(o1)}, {_pos_items(o2)}; "
                        f"meta={_pos_items(m1)}, {_pos_items(m2)}; "
                        f"para={_pos_items(p)}"
                    )
            distinct_entries.append("\n".join(entry))

        shown = 0
        lines.append(f"Rings discovered: {len(rings)} (substituted/distinct shown first):")
        for de in distinct_entries:
            if shown >= max_rings:
                break
            lines.append(de)
            shown += 1

        for sig, items in sorted(repeated_buckets.items(), key=lambda kv: -len(kv[1])):
            if shown >= max_rings:
                break
            rlen, rsyms, n_sub, n_cooh = sig
            all_hs = sorted(h for _, hs in items for h in hs)
            kind_lbl = "unsubstituted" if n_sub == 0 else f"symmetric {n_cooh}-carboxylate (no para-H)"
            rep_ring = "-".join(f"{ctx.symbols[v]}#{v + 1}" for v in items[0][0])
            lines.append(
                f"  {len(items)}x repeated {rlen}-ring ({''.join(rsyms)}, {kind_lbl}); "
                f"example: {rep_ring}; H indices: {_compact_index_ranges(all_hs)}"
            )
            shown += 1

    if n_home <= 60:
        lines.append("Atom adjacency (1-based):")
        for i in range(n_home):
            nbrs = [f"{j + 1}{ctx.symbols[j]}" for j in sorted(ctx.adj[i]) if j < n_home]
            lines.append(f"  #{i + 1} {ctx.symbols[i]} bonded=[{', '.join(nbrs)}]")

    text = "\n".join(lines)
    if len(text) > max_chars:
        text = text[: max_chars - 16].rstrip() + "\n... (truncated)"
    return text


def _build_edit_agent_prompt(instruction: str, mode: str, topo_summary: str) -> str:
    groups_str = ", ".join(_CURATED_GROUPS)
    if mode == "select":
        return (
            "Convert the user's atom-selection request into strict JSON matching: "
            '{"query": "<DSL query>", "explanation": "<1 short sentence>"}.\n'
            "Use exact 1-based atom indices from the topology summary below when positional/chemical terms "
            "(ortho, meta, para, ipso, guest ring, linker, substituent) are requested.\n"
            "DSL syntax (1-based inclusive): index 466 | index 466,468 | index 1-10 | element H | "
            "water | metals | linkers | guests | framework | bonded to N | within 3.0 of element N | and/or/not.\n"
            f"Topology summary:\n{topo_summary}\n"
            f"Request: {instruction}\n"
            "Do not call tools or edit files. Return ONLY valid JSON."
        )
    return (
        "Convert the user's chemical structure-editing request into strict JSON matching: "
        '{"ops": [...], "clear_ops": false, "explanation": "<1 short sentence>"}.\n'
        "Allowed op objects:\n"
        '- {"op": "delete", "query": "<DSL>"}\n'
        '- {"op": "substitute", "query": "<DSL>", "element": "<El>"}  (single-atom replacement)\n'
        '- {"op": "replace_group", "query": "<DSL>", "group": "<GROUP>", "dihedral_deg": 0.0}  '
        f"(terminal CN=1 atom ONLY; built-in groups: {groups_str})\n"
        '- {"op": "add_atom", "element": "<El>", "position": [x,y,z], "coord_mode": "cartesian|fractional|relative", "query": "<optional anchor>"}\n'
        '- {"op": "add_molecule", "molecule": "<ASE name>", "position": [x,y,z], "coord_mode": "cartesian|fractional|relative", "rotation_deg": [0,0,0]}\n'
        "Use exact 1-based atom indices from the topology summary below for ortho/meta/para/ring positions. "
        "Note: if replacing a single atom with Nitrogen, use substitute with element \"N\". "
        "If replacing a terminal H with a multi-atom group like NH2, use replace_group with group \"NH2\".\n"
        f"Topology summary:\n{topo_summary}\n"
        f"Request: {instruction}\n"
        "Do not call tools or edit files. Return ONLY valid JSON."
    )


def parse_edit_agent_instruction(
    instruction: str,
    atoms: Any,
    mode: str = "edit",
    bond_scale: float = 1.20,
    backend: str | None = None,
    allow_llm: bool = True,
    runtime_creds: dict[str, str] | None = None,
    base_atoms: Any = None,
) -> dict[str, Any]:
    """Resolve an edit-panel NL request to a validated selection or dry-run-verified StructureOp list."""
    from render_atoms import core, recipe, selections

    text = str(instruction or "").strip()
    if not text:
        raise ValueError("Please enter an editing or selection instruction.")
    mode_norm = str(mode or "edit").strip().lower()
    if mode_norm not in ("select", "edit"):
        raise ValueError(f"Invalid mode {mode!r}; expected 'select' or 'edit'.")

    chosen = selections._normalize_backend_name(backend, runtime_creds=runtime_creds)
    ctx = build_home_selection_context(atoms, bond_scale=bond_scale)

    def _finalize_select(raw_query: str, explanation: str, source: str) -> dict[str, Any]:
        q_valid = selections.validate_query(str(raw_query or "").strip())
        matched = sorted(int(i) for i in selections.evaluate_selection(q_valid, ctx))
        if not matched:
            raise ValueError(f"Selection query matched 0 atoms: {q_valid!r}.")
        return {
            "mode": "select",
            "query": q_valid,
            "indices": matched,
            "count": len(matched),
            "explanation": str(explanation or "").strip(),
            "source": source,
        }

    def _finalize_edit(
        ops_raw: list[Any],
        clear_ops: bool,
        explanation: str,
        source: str,
    ) -> dict[str, Any]:
        if not isinstance(ops_raw, list):
            raise ValueError("Agent response 'ops' must be a list of operation objects.")
        if not clear_ops and not ops_raw:
            raise ValueError("Agent returned no structure edit operations.")
        validated_objs = [core.StructureOp.model_validate(o) for o in ops_raw]
        enabled_objs = [op for op in validated_objs if op.enabled]
        if enabled_objs:
            dry_atoms = base_atoms if (clear_ops and base_atoms is not None) else atoms
            apply_structure_ops(dry_atoms, enabled_objs, bond_scale=bond_scale)
        return {
            "mode": "edit",
            "ops": [op.model_dump(mode="json") for op in validated_objs],
            "clear_ops": bool(clear_ops),
            "explanation": str(explanation or "").strip(),
            "source": source,
        }

    if chosen in ("auto", "local"):
        local_err: Exception | None = None
        try:
            if mode_norm == "select":
                # Strict DSL only (never _extract_nl_query so semantic phrases fall through to LLM)
                return _finalize_select(text, "Direct DSL query.", "local")
            patch = recipe._compile_local_recipe(text, core.RenderConfig())
            allowed_edit_keys = {"structure_ops_append", "structure_ops_clear"}
            extra_keys = set(patch.keys()) - allowed_edit_keys
            if extra_keys:
                raise ValueError(
                    f"Instruction contains non-edit clause(s): {', '.join(sorted(extra_keys))}."
                )
            clear_ops = bool(patch.get("structure_ops_clear", False))
            ops_raw = list(patch.get("structure_ops_append") or [])
            return _finalize_edit(ops_raw, clear_ops, "Parsed locally.", "local")
        except Exception as exc:
            local_err = exc
            if chosen == "local" or not allow_llm:
                raise ValueError(str(local_err)) from exc

    if not allow_llm:
        raise ValueError(f"External agent backend {chosen!r} disabled (allow_llm=False).")

    topo_summary = build_structure_topology_summary(atoms, ctx=ctx, bond_scale=bond_scale)
    prompt = _build_edit_agent_prompt(text, mode_norm, topo_summary)
    schema = _EDIT_SELECT_JSON_SCHEMA if mode_norm == "select" else _EDIT_OPS_JSON_SCHEMA
    expected_key = "query" if mode_norm == "select" else "ops"

    if chosen == "auto":
        available_map = {b["id"]: b["available"] for b in selections.detect_agent_backends()}
        fallback_order = [
            "custom-cmd", "custom-url", "agy", "gemini-cli", "claude-cli",
            "codex-cli", "gemini-api", "anthropic-api", "openai-api", "ollama",
        ]
        candidates = [cid for cid in fallback_order if available_map.get(cid)]
        if not candidates:
            hint = ""
            if ((runtime_creds or {}).get("api_key") or "").strip():
                hint = (
                    " Select a provider backend (e.g. anthropic-api, openai-api, gemini-api) "
                    "to use your in-memory API key."
                )
            raise ValueError(
                "No CLI agent or LLM API backend is configured. Install agy/gemini/claude/codex "
                "or set RENDER_ATOMS_AGENT_CMD, RENDER_ATOMS_LLM_URL, GEMINI_API_KEY, GOOGLE_API_KEY, "
                f"ANTHROPIC_API_KEY, OPENAI_API_KEY, or OLLAMA_HOST.{hint}"
            )
        call_creds: dict[str, str] | None = None
    else:
        candidates = [chosen]
        call_creds = runtime_creds

    errors: list[str] = []
    for cand in candidates:
        try:
            if cand in ("agy", "gemini-cli", "claude-cli", "codex-cli", "custom-cmd"):
                raw_obj = selections._call_cli_agent(
                    cand,
                    prompt,
                    json_schema=schema,
                    expected_key=expected_key,
                    runtime_creds=call_creds,
                )
            elif cand in ("custom-url", "gemini-api", "anthropic-api", "openai-api", "ollama"):
                raw_obj = selections._call_api_backend(
                    cand,
                    prompt,
                    expected_key=expected_key,
                    runtime_creds=call_creds,
                )
            else:
                raise ValueError(f"Unknown agent backend {cand!r}.")

            expl = str(raw_obj.get("explanation") or "").strip()
            if mode_norm == "select":
                return _finalize_select(str(raw_obj.get("query") or ""), expl, cand)
            return _finalize_edit(
                raw_obj.get("ops") or [],
                bool(raw_obj.get("clear_ops", False)),
                expl,
                cand,
            )
        except Exception as exc:
            errors.append(f"{cand}: {exc}")

    raise ValueError(f"Edit agent backend failed ({'; '.join(errors)}).")
