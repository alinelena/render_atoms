"""Atom selection DSL, chemical-group detection, NL/LLM parser, and per-group style resolution."""

from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass, field
import json
import math
import os
import re
import shlex
import shutil
import subprocess
from typing import Any
from urllib import error as urllib_error
from urllib import request as urllib_request

# ---------------------------------------------------------------------------
# Constants & aliases
# ---------------------------------------------------------------------------

SELECTION_REPRESENTATION_ALIASES: dict[str, str] = {
    "ball+stick": "ball+stick",
    "ball-and-stick": "ball+stick",
    "ball_and_stick": "ball+stick",
    "ball and stick": "ball+stick",
    "ball_stick": "ball+stick",
    "ballstick": "ball+stick",
    "bs": "ball+stick",
    "stick": "stick",
    "sticks": "stick",
    "licorice": "stick",
    "tube": "stick",
    "tubes": "stick",
    "wire": "wire",
    "wireframe": "wire",
    "line": "wire",
    "lines": "wire",
    "cpk": "cpk",
    "vdw": "cpk",
    "spacefill": "cpk",
    "space-filling": "cpk",
    "space_filling": "cpk",
    "space filling": "cpk",
    "spheres": "cpk",
    "covalent": "covalent",
    "cov": "covalent",
    "balls": "covalent",
    "ball+wire": "ball+wire",
    "ball-wire": "ball+wire",
    "ball_wire": "ball+wire",
    "ball and wire": "ball+wire",
    "hidden": "hidden",
    "hide": "hidden",
    "invisible": "hidden",
    "none": "hidden",
    "off": "hidden",
}

NAMED_MOLECULE_FORMULAS: dict[str, str] = {
    "water": "H2O",
    "waters": "H2O",
    "aqua": "H2O",
    "h2o": "H2O",
    "co2": "CO2",
    "carbon dioxide": "CO2",
    "methane": "CH4",
    "ch4": "CH4",
    "ammonia": "NH3",
    "nh3": "NH3",
    "methanol": "CH4O",
    "meoh": "CH4O",
    "ethanol": "C2H6O",
    "etoh": "C2H6O",
    "benzene": "C6H6",
    "paracetamol": "C8H9NO2",
    "acetaminophen": "C8H9NO2",
    "dmf": "C3H7NO",
    "n2": "N2",
    "nitrogen": "N2",
    "o2": "O2",
    "oxygen": "O2",
    "h2": "H2",
    "hydrogen": "H2",
    "co": "CO",
}

_BUILTIN_GROUPS: dict[str, str] = {
    "water": "water",
    "waters": "water",
    "aqua": "water",
    "h2o": "water",
    "hydroxyl": "hydroxyl",
    "hydroxyls": "hydroxyl",
    "oh": "hydroxyl",
    "metal": "metals",
    "metals": "metals",
    "nonmetal": "nonmetals",
    "nonmetals": "nonmetals",
    "non-metal": "nonmetals",
    "non-metals": "nonmetals",
    "hydrogen": "hydrogens",
    "hydrogens": "hydrogens",
    "heavy": "heavy",
    "guest": "guests",
    "guests": "guests",
    "solvent": "guests",
    "solvents": "guests",
    "framework": "framework",
    "host": "framework",
    "organic": "organic",
    "linker": "linkers",
    "linkers": "linkers",
    "ligand": "linkers",
    "ligands": "linkers",
    "home": "home",
    "boundary": "boundary",
}

# Short lowercase words that collide with chemical element symbols when unprefixed
_AMBIGUOUS_ELEMENT_WORDS = frozenset({
    "in", "as", "at", "no", "he", "be", "am", "is", "it", "or", "an", "on", "of",
    "to", "by", "do", "go", "so", "us", "we", "me", "my", "up", "hi", "oh", "co",
    "all", "not", "and", "mol", "off", "the", "are", "for", "but", "can", "was",
    "one", "two", "set", "use", "get", "put", "add", "red", "tan",
})

_ELEMENT_SYMBOLS_SET: set[str] | None = None


def _get_element_symbols() -> set[str]:
    global _ELEMENT_SYMBOLS_SET
    if _ELEMENT_SYMBOLS_SET is None:
        try:
            from ase.data import chemical_symbols

            _ELEMENT_SYMBOLS_SET = {s for s in chemical_symbols if s and s != "X"}
        except Exception:
            _ELEMENT_SYMBOLS_SET = {
                "H", "He", "Li", "Be", "B", "C", "N", "O", "F", "Ne",
                "Na", "Mg", "Al", "Si", "P", "S", "Cl", "Ar", "K", "Ca",
                "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn",
                "Ga", "Ge", "As", "Se", "Br", "Kr", "Rb", "Sr", "Y", "Zr",
                "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd", "In", "Sn",
                "Sb", "Te", "I", "Xe", "Cs", "Ba", "La", "Ce", "Pr", "Nd",
                "Pm", "Sm", "Eu", "Gd", "Tb", "Dy", "Ho", "Er", "Tm", "Yb",
                "Lu", "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg",
                "Tl", "Pb", "Bi", "Po", "At", "Rn", "Fr", "Ra", "Ac", "Th",
                "Pa", "U", "Np", "Pu",
            }
    return _ELEMENT_SYMBOLS_SET


# ---------------------------------------------------------------------------
# Chemical graph / selection context
# ---------------------------------------------------------------------------

def _hill_formula(symbols: list[str]) -> str:
    """Format a chemical formula in standard Hill system order."""
    counts = Counter(symbols)
    if not counts:
        return ""
    if "C" in counts:
        order = ["C"]
        if "H" in counts:
            order.append("H")
        order.extend(sorted(k for k in counts if k not in ("C", "H")))
    else:
        order = sorted(counts)
    parts = []
    for sym in order:
        n = counts[sym]
        parts.append(sym if n == 1 else f"{sym}{n}")
    return "".join(parts)


@dataclass
class SelectionContext:
    symbols: list[str]
    positions: Any  # np.ndarray shape (N, 3)
    home_indices: list[int]
    n_home: int
    adj: list[set[int]]
    non_metals: set[str]
    mol_ids: list[int] = field(default_factory=list)  # 1-based component ID per atom
    mol_members: dict[int, set[int]] = field(default_factory=dict)
    mol_formulas: dict[int, str] = field(default_factory=dict)
    groups: dict[str, set[int]] = field(default_factory=dict)
    _kdtree: Any = field(default=None, repr=False)

    @property
    def n_atoms(self) -> int:
        return len(self.symbols)

    @property
    def all_indices(self) -> set[int]:
        return set(range(len(self.symbols)))

    def unique_elements(self) -> list[str]:
        return sorted(set(self.symbols))

    def unique_formulas(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for formula in self.mol_formulas.values():
            counts[formula] = counts.get(formula, 0) + 1
        return counts


def build_selection_context(
    symbols: list[str],
    positions: Any,
    home_indices: list[int],
    bonds: list[dict[str, Any]],
    n_home: int,
    non_metals: set[str] | frozenset[str],
) -> SelectionContext:
    """Build adjacency, connected components, Hill formulas, and chemical group sets."""
    import numpy as np

    n = len(symbols)
    pos_arr = np.asarray(positions, dtype=float).reshape(n, 3) if n else np.zeros((0, 3), dtype=float)
    nm_set = set(non_metals)

    adj: list[set[int]] = [set() for _ in range(n)]
    for b in bonds:
        i = int(b["i"])
        j = int(b["j"])
        if 0 <= i < n and 0 <= j < n and i != j:
            adj[i].add(j)
            adj[j].add(i)

    # Connected components ordered by smallest home_index (1-based mol_id)
    visited = [False] * n
    raw_comps: list[tuple[int, set[int]]] = []
    for start in range(n):
        if visited[start]:
            continue
        comp: set[int] = set()
        q = deque([start])
        visited[start] = True
        min_home = home_indices[start] if start < len(home_indices) else start
        while q:
            u = q.popleft()
            comp.add(u)
            h_idx = home_indices[u] if u < len(home_indices) else u
            if h_idx < min_home:
                min_home = h_idx
            for v in adj[u]:
                if not visited[v]:
                    visited[v] = True
                    q.append(v)
        raw_comps.append((min_home, comp))

    raw_comps.sort(key=lambda item: (item[0], min(item[1])))
    mol_ids = [0] * n
    mol_members: dict[int, set[int]] = {}
    mol_formulas: dict[int, str] = {}
    for mid, (_, comp) in enumerate(raw_comps, start=1):
        mol_members[mid] = comp
        mol_formulas[mid] = _hill_formula([symbols[i] for i in comp])
        for i in comp:
            mol_ids[i] = mid

    metals = {i for i, s in enumerate(symbols) if s not in nm_set}
    nonmetals = {i for i, s in enumerate(symbols) if s in nm_set}
    hydrogens = {i for i, s in enumerate(symbols) if s == "H"}
    heavy = {i for i, s in enumerate(symbols) if s != "H"}
    home = {i for i in range(n) if i < n_home}
    boundary = {i for i in range(n) if i >= n_home}

    # Water: standalone H2O components + metal-coordinated aqua ligands (O + 2 terminal H + metal(s))
    water: set[int] = set()
    for mid, comp in mol_members.items():
        if mol_formulas[mid] == "H2O":
            water.update(comp)
    for i, s in enumerate(symbols):
        if s != "O":
            continue
        nbrs = adj[i]
        h_nbrs = [v for v in nbrs if symbols[v] == "H"]
        m_nbrs = [v for v in nbrs if v in metals]
        other_nbrs = [v for v in nbrs if symbols[v] != "H" and v not in metals]
        if len(h_nbrs) == 2 and len(m_nbrs) >= 1 and len(other_nbrs) == 0:
            if all(len(adj[h]) == 1 for h in h_nbrs):
                water.add(i)
                water.update(h_nbrs)

    # Hydroxyl: standalone OH + metal-coordinated OH (O + 1 terminal H + no non-metal non-H neighbors)
    hydroxyl: set[int] = set()
    for mid, comp in mol_members.items():
        if mol_formulas[mid] == "HO":
            hydroxyl.update(comp)
    for i, s in enumerate(symbols):
        if s != "O" or i in water:
            continue
        nbrs = adj[i]
        h_nbrs = [v for v in nbrs if symbols[v] == "H"]
        other_nm = [v for v in nbrs if symbols[v] != "H" and v in nonmetals]
        if len(h_nbrs) == 1 and len(other_nm) == 0 and len(adj[h_nbrs[0]]) == 1:
            hydroxyl.add(i)
            hydroxyl.add(h_nbrs[0])

    # Guests/solvents: finite non-metal components with size <= 60 (and no metals)
    guests: set[int] = set()
    for mid, comp in mol_members.items():
        if len(comp) <= 60 and not (comp & metals):
            guests.update(comp)
    framework = set(range(n)) - guests

    # Organic / linkers: non-metal atoms (not water/hydroxyl) reachable from C via non-metal bonds
    c_seeds = [i for i, s in enumerate(symbols) if s == "C"]
    organic: set[int] = set()
    q_org = deque(c_seeds)
    for i in c_seeds:
        organic.add(i)
    while q_org:
        u = q_org.popleft()
        for v in adj[u]:
            if v in nonmetals and v not in organic and v not in water and v not in hydroxyl:
                organic.add(v)
                q_org.append(v)
    linkers = (organic & framework) if metals else set(organic)

    groups: dict[str, set[int]] = {
        "water": water,
        "hydroxyl": hydroxyl,
        "metals": metals,
        "nonmetals": nonmetals,
        "hydrogens": hydrogens,
        "heavy": heavy,
        "guests": guests,
        "framework": framework,
        "organic": organic,
        "linkers": linkers,
        "home": home,
        "boundary": boundary,
    }

    return SelectionContext(
        symbols=list(symbols),
        positions=pos_arr,
        home_indices=list(home_indices),
        n_home=int(n_home),
        adj=adj,
        non_metals=nm_set,
        mol_ids=mol_ids,
        mol_members=mol_members,
        mol_formulas=mol_formulas,
        groups=groups,
    )


# ---------------------------------------------------------------------------
# Selection DSL tokenizer, recursive-descent parser & evaluator
# ---------------------------------------------------------------------------

_TOKEN_RE = re.compile(
    r"""
    \s*(?:
        (?P<LPAREN>\()
      | (?P<RPAREN>\))
      | (?P<OP>&&|\|\||<=|>=|[&|!<>])
      | (?P<RANGE>\d+\s*[-:]\s*\d+)
      | (?P<NUM>\d+(?:\.\d+)?)
      | (?P<COMMA>,)
      | (?P<STAR>\*)
      | (?P<WORD>[A-Za-z][A-Za-z0-9_\-]*)
    )
    """,
    re.VERBOSE,
)

_KEYWORD_WORDS = frozenset({
    "and", "or", "not", "all", "none",
    "index", "indices", "atom", "atoms", "id", "ids", "raw_index",
    "element", "elements", "el", "symbol", "symbols",
    "formula", "molecule", "mol", "mols",
    "within", "of", "bonded", "to", "bymol",
    "x", "y", "z",
    "a", "ang", "angstrom", "angstroms",
})


def _tokenize(query: str) -> list[tuple[str, str]]:
    tokens: list[tuple[str, str]] = []
    pos = 0
    s = query.strip()
    if not s:
        raise ValueError("Selection query cannot be empty.")
    while pos < len(s):
        if s[pos].isspace():
            pos += 1
            continue
        m = _TOKEN_RE.match(s, pos)
        if not m:
            raise ValueError(f"Unexpected character {s[pos]!r} in selection query {query!r} at position {pos}.")
        kind = m.lastgroup or "WORD"
        val = m.group(kind)
        tokens.append((kind, val))
        pos = m.end()
    return tokens


def _parse_int_ranges(items: list[str], label: str) -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []
    for raw in items:
        s = raw.replace(" ", "")
        if "-" in s or ":" in s:
            sep = "-" if "-" in s else ":"
            parts = s.split(sep)
            if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
                raise ValueError(f"Invalid {label} range {raw!r}.")
            lo, hi = int(parts[0]), int(parts[1])
            if lo <= 0 or hi <= 0:
                raise ValueError(f"{label.capitalize()} values are 1-based positive integers (got {raw!r}).")
            if lo > hi:
                lo, hi = hi, lo
            ranges.append((lo, hi))
        elif s.isdigit():
            v = int(s)
            if v <= 0:
                raise ValueError(f"{label.capitalize()} values are 1-based positive integers (got {raw!r}).")
            ranges.append((v, v))
        else:
            raise ValueError(f"Invalid {label} value {raw!r}.")
    if not ranges:
        raise ValueError(f"Expected at least one {label} value.")
    return ranges


def _normalize_element_token(tok: str) -> str:
    return tok.strip().capitalize()


def _parse_formula_canonical(raw: str) -> str:
    """Canonicalize a chemical formula string (e.g. 'h2o' -> 'H2O', 'O H2' -> 'H2O')."""
    pairs = re.findall(r"([A-Za-z]{1,2})(\d*)", raw)
    if not pairs:
        return raw.upper()
    rebuilt = "".join(sym + num for sym, num in pairs)
    if rebuilt.lower() != raw.replace(" ", "").lower():
        return raw.upper()
    symbols: list[str] = []
    for sym, num in pairs:
        el = sym.capitalize()
        count = int(num) if num else 1
        symbols.extend([el] * count)
    return _hill_formula(symbols)


def _match_ranges(val: int, ranges: list[tuple[int, int]]) -> bool:
    for lo, hi in ranges:
        if lo <= val <= hi:
            return True
    return False


class _DSLParser:
    def __init__(self, tokens: list[tuple[str, str]], original: str) -> None:
        self.tokens = tokens
        self.original = original
        self.pos = 0

    def _peek(self, offset: int = 0) -> tuple[str, str] | None:
        idx = self.pos + offset
        if 0 <= idx < len(self.tokens):
            return self.tokens[idx]
        return None

    def _consume(self) -> tuple[str, str]:
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def _peek_lower(self, offset: int = 0) -> str | None:
        tok = self._peek(offset)
        return tok[1].lower() if tok is not None else None

    def parse(self) -> tuple[Any, ...]:
        node = self._parse_or()
        if self.pos < len(self.tokens):
            tok = self.tokens[self.pos]
            raise ValueError(
                f"Unexpected token {tok[1]!r} in selection query {self.original!r}."
            )
        return node

    def _parse_or(self) -> tuple[Any, ...]:
        node = self._parse_and()
        while True:
            nxt = self._peek()
            if nxt is None:
                break
            if nxt[0] == "OP" and nxt[1] in ("|", "||"):
                self._consume()
                node = ("or", node, self._parse_and())
            elif nxt[0] == "WORD" and nxt[1].lower() == "or":
                self._consume()
                node = ("or", node, self._parse_and())
            else:
                break
        return node

    def _parse_and(self) -> tuple[Any, ...]:
        node = self._parse_not()
        while True:
            nxt = self._peek()
            if nxt is None:
                break
            if nxt[0] == "OP" and nxt[1] in ("&", "&&"):
                self._consume()
                node = ("and", node, self._parse_not())
            elif nxt[0] == "WORD" and nxt[1].lower() == "and":
                self._consume()
                node = ("and", node, self._parse_not())
            else:
                break
        return node

    def _parse_not(self) -> tuple[Any, ...]:
        nxt = self._peek()
        if nxt is not None and (
            (nxt[0] == "OP" and nxt[1] == "!")
            or (nxt[0] == "WORD" and nxt[1].lower() == "not")
        ):
            self._consume()
            return ("not", self._parse_not())
        return self._parse_primary()

    def _collect_range_tokens(self) -> list[str]:
        items: list[str] = []
        while True:
            nxt = self._peek()
            if nxt is None:
                break
            kind, val = nxt
            if kind in ("RANGE", "NUM"):
                if "." in val:
                    raise ValueError(f"Expected integer index/range, got {val!r}.")
                items.append(val)
                self._consume()
                if self._peek() is not None and self._peek()[0] == "COMMA":  # type: ignore[index]
                    self._consume()
                    continue
            else:
                break
        return items

    def _collect_element_tokens(self) -> list[str]:
        valid_syms = _get_element_symbols()
        items: list[str] = []
        while True:
            nxt = self._peek()
            if nxt is None:
                break
            kind, val = nxt
            low = val.lower()
            if kind == "WORD" and (low not in ("and", "or", "not", "of", "to")):
                norm = _normalize_element_token(val)
                if norm not in valid_syms:
                    if not items:
                        raise ValueError(f"Unknown element symbol {val!r}.")
                    break
                items.append(norm)
                self._consume()
                if self._peek() is not None and self._peek()[0] == "COMMA":  # type: ignore[index]
                    self._consume()
                    continue
            else:
                break
        if not items:
            raise ValueError(f"Expected element symbol(s) in query {self.original!r}.")
        return items

    def _parse_primary(self) -> tuple[Any, ...]:
        nxt = self._peek()
        if nxt is None:
            raise ValueError(f"Unexpected end of selection query {self.original!r}.")

        kind, val = nxt
        low = val.lower()

        # Parenthesized expression
        if kind == "LPAREN":
            self._consume()
            node = self._parse_or()
            closing = self._peek()
            if closing is None or closing[0] != "RPAREN":
                raise ValueError(f"Unclosed '(' in selection query {self.original!r}.")
            self._consume()
            return node

        # Wildcard all
        if kind == "STAR":
            self._consume()
            return ("all",)

        # Bare integer range(s): e.g. "1-20" or "1, 3, 5-10"
        if kind in ("RANGE", "NUM"):
            items = self._collect_range_tokens()
            return ("index", _parse_int_ranges(items, "index"))

        if kind != "WORD":
            raise ValueError(f"Unexpected token {val!r} in selection query {self.original!r}.")

        # all / none
        if low == "all":
            self._consume()
            return ("all",)
        if low == "none":
            self._consume()
            return ("none",)

        # within <float> [a|ang|angstrom|angstroms] of <primary>
        if low == "within":
            self._consume()
            dist_tok = self._peek()
            if dist_tok is None or dist_tok[0] != "NUM":
                raise ValueError(f"Expected distance number after 'within' in {self.original!r}.")
            dist = float(self._consume()[1])
            if dist < 0.0:
                raise ValueError("Distance in 'within' must be non-negative.")
            unit_tok = self._peek()
            if unit_tok is not None and unit_tok[0] == "WORD" and unit_tok[1].lower() in ("a", "ang", "angstrom", "angstroms"):
                self._consume()
            of_tok = self._peek()
            if of_tok is None or of_tok[0] != "WORD" or of_tok[1].lower() != "of":
                raise ValueError(f"Expected 'of' in 'within <dist> of <sel>' ({self.original!r}).")
            self._consume()
            target = self._parse_primary()
            return ("within", dist, target)

        # bonded to <primary>
        if low == "bonded":
            self._consume()
            to_tok = self._peek()
            if to_tok is not None and to_tok[0] == "WORD" and to_tok[1].lower() == "to":
                self._consume()
            target = self._parse_primary()
            return ("bonded", target)

        # bymol <primary>
        if low == "bymol":
            self._consume()
            target = self._parse_primary()
            return ("bymol", target)

        # (index|indices|atom|atoms|id|ids) <ranges>
        if low in ("index", "indices", "atom", "atoms", "id", "ids"):
            self._consume()
            items = self._collect_range_tokens()
            return ("index", _parse_int_ranges(items, "index"))

        # raw_index <ranges>
        if low == "raw_index":
            self._consume()
            items = self._collect_range_tokens()
            return ("raw_index", _parse_int_ranges(items, "raw_index"))

        # (element|elements|el|symbol|symbols) <syms>
        if low in ("element", "elements", "el", "symbol", "symbols"):
            self._consume()
            syms = self._collect_element_tokens()
            return ("elements", tuple(syms))

        # (formula|molecule) <FORMULA>
        if low in ("formula", "molecule"):
            self._consume()
            ftok = self._peek()
            if ftok is None or ftok[0] != "WORD":
                raise ValueError(f"Expected chemical formula after {val!r} in {self.original!r}.")
            formula_raw = self._consume()[1]
            # Handle molecule names like "formula water"
            if formula_raw.lower() in NAMED_MOLECULE_FORMULAS:
                canon = NAMED_MOLECULE_FORMULAS[formula_raw.lower()]
            else:
                canon = _parse_formula_canonical(formula_raw)
            return ("formula", canon)

        # mol <ranges>
        if low in ("mol", "mols"):
            self._consume()
            items = self._collect_range_tokens()
            return ("mol", _parse_int_ranges(items, "mol"))

        # Coordinate predicate: (x|y|z) (<|<=|>|>=) <float>
        if low in ("x", "y", "z"):
            op_tok = self._peek(1)
            if op_tok is not None and op_tok[0] == "OP" and op_tok[1] in ("<", "<=", ">", ">="):
                self._consume()
                op = self._consume()[1]
                sign = 1.0
                if self._peek() is not None and self._peek()[0] == "WORD":  # type: ignore[index]
                    raise ValueError(f"Expected number after {val} {op} in {self.original!r}.")
                num_tok = self._peek()
                if num_tok is None or num_tok[0] != "NUM":
                    raise ValueError(f"Expected number after {val} {op} in {self.original!r}.")
                coord_val = sign * float(self._consume()[1])
                axis = {"x": 0, "y": 1, "z": 2}[low]
                return ("coord", axis, op, coord_val)

        # Built-in group names
        if low in _BUILTIN_GROUPS:
            self._consume()
            return ("group", _BUILTIN_GROUPS[low])

        # Named molecules mapped to Hill formula
        if low in NAMED_MOLECULE_FORMULAS:
            self._consume()
            return ("formula", NAMED_MOLECULE_FORMULAS[low])

        # Standalone chemical element symbol (guard short ambiguous words)
        norm_el = _normalize_element_token(val)
        if norm_el in _get_element_symbols() and (low not in _AMBIGUOUS_ELEMENT_WORDS or val[0].isupper()):
            self._consume()
            return ("elements", (norm_el,))

        raise ValueError(
            f"Unknown selection term {val!r} in query {self.original!r}. "
            "Examples: 'water', 'guests', 'metals', 'index 1-20', 'element Zr', "
            "'formula H2O', 'within 3.5 of element Zr', 'not water'."
        )


def _parse_dsl_ast(query: str) -> tuple[Any, ...]:
    # Support negative numbers inside coordinate comparisons
    s = query.strip()
    if not s:
        raise ValueError("Selection query cannot be empty.")

    tokens: list[tuple[str, str]] = []
    pos = 0
    while pos < len(s):
        if s[pos].isspace():
            pos += 1
            continue
        # Handle negative float literal right after a comparison operator
        if s[pos] == "-" and tokens and tokens[-1][0] == "OP" and tokens[-1][1] in ("<", "<=", ">", ">="):
            m_neg = re.match(r"-\s*(\d+(?:\.\d+)?)", s[pos:])
            if m_neg:
                tokens.append(("NUM", "-" + m_neg.group(1)))
                pos += m_neg.end()
                continue
        m = _TOKEN_RE.match(s, pos)
        if not m:
            raise ValueError(f"Unexpected character {s[pos]!r} in selection query {query!r} at position {pos}.")
        kind = m.lastgroup or "WORD"
        val = m.group(kind)
        tokens.append((kind, val))
        pos = m.end()

    # Patch _DSLParser NUM check for negative numbers (already starts with '-')
    return _DSLParser(tokens, query).parse()


def validate_query(query: str) -> str:
    """Validate selection DSL syntax and return the trimmed query string."""
    s = str(query).strip()
    _parse_dsl_ast(s)
    return s


def _eval_ast(node: tuple[Any, ...], ctx: SelectionContext) -> set[int]:
    import numpy as np

    op = node[0]
    if op == "all":
        return ctx.all_indices
    if op == "none":
        return set()
    if op == "or":
        return _eval_ast(node[1], ctx) | _eval_ast(node[2], ctx)
    if op == "and":
        return _eval_ast(node[1], ctx) & _eval_ast(node[2], ctx)
    if op == "not":
        return ctx.all_indices - _eval_ast(node[1], ctx)
    if op == "group":
        return set(ctx.groups.get(node[1], set()))
    if op == "elements":
        wanted = set(node[1])
        return {i for i, sym in enumerate(ctx.symbols) if sym in wanted}
    if op == "formula":
        target = node[1]
        out: set[int] = set()
        for mid, form in ctx.mol_formulas.items():
            if form == target:
                out.update(ctx.mol_members[mid])
        return out
    if op == "mol":
        ranges = node[1]
        out = set()
        for mid, members in ctx.mol_members.items():
            if _match_ranges(mid, ranges):
                out.update(members)
        return out
    if op == "index":
        ranges = node[1]
        return {
            i for i, h_idx in enumerate(ctx.home_indices)
            if _match_ranges(h_idx + 1, ranges)
        }
    if op == "raw_index":
        ranges = node[1]
        return {i for i in range(ctx.n_atoms) if _match_ranges(i + 1, ranges)}
    if op == "coord":
        _, axis, cmp_op, threshold = node
        if ctx.n_atoms == 0:
            return set()
        vals = ctx.positions[:, axis]
        if cmp_op == "<":
            mask = vals < threshold
        elif cmp_op == "<=":
            mask = vals <= threshold
        elif cmp_op == ">":
            mask = vals > threshold
        else:
            mask = vals >= threshold
        return set(int(i) for i in np.where(mask)[0])
    if op == "bonded":
        seeds = _eval_ast(node[1], ctx)
        out = set()
        for u in seeds:
            out.update(ctx.adj[u])
        return out
    if op == "bymol":
        seeds = _eval_ast(node[1], ctx)
        out = set()
        for u in seeds:
            mid = ctx.mol_ids[u]
            out.update(ctx.mol_members.get(mid, ()))
        return out
    if op == "within":
        _, dist, target_node = node
        seeds = _eval_ast(target_node, ctx)
        if not seeds or ctx.n_atoms == 0:
            return set()
        seed_pts = ctx.positions[sorted(seeds)]
        try:
            from scipy.spatial import cKDTree

            if ctx._kdtree is None:
                ctx._kdtree = cKDTree(ctx.positions)
            hits = ctx._kdtree.query_ball_point(seed_pts, r=float(dist))
            out = set()
            for row in hits:
                out.update(int(idx) for idx in row)
            return out
        except Exception:
            diffs = ctx.positions[:, None, :] - seed_pts[None, :, :]
            dists = np.linalg.norm(diffs, axis=-1)
            mask = np.any(dists <= float(dist), axis=1)
            return set(int(i) for i in np.where(mask)[0])
    raise ValueError(f"Unsupported AST node: {node!r}")


def evaluate_selection(query: str, ctx: SelectionContext) -> set[int]:
    """Parse and evaluate a selection DSL query against a SelectionContext."""
    ast = _parse_dsl_ast(query)
    return _eval_ast(ast, ctx)


# ---------------------------------------------------------------------------
# CLI --select parser
# ---------------------------------------------------------------------------

def _resolve_sel_rep(value: str) -> str:
    key = value.strip().lower()
    if key in SELECTION_REPRESENTATION_ALIASES:
        return SELECTION_REPRESENTATION_ALIASES[key]
    raise ValueError(
        f"Unknown representation {value!r}. Choose from: "
        "ball+stick, stick, wire, cpk, covalent, ball+wire, hidden."
    )


def _split_top_level_commas(text: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch == "," and depth == 0:
            part = "".join(buf).strip()
            if part:
                parts.append(part)
            buf = []
            continue
        buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def parse_cli_select_spec(spec: str) -> dict[str, Any]:
    """Parse 'QUERY: key=val, key=val' into a SelectionRule dict."""
    if ":" not in spec:
        raise ValueError(
            f"Invalid --select entry {spec!r}; expected 'QUERY: key=val, ...' "
            "(e.g. \"water: rep=wire, color=blue, opacity=0.6\")."
        )
    # Split on first ':' that is not inside an index range like 'index 1:20'
    split_idx = -1
    for m in re.finditer(r":", spec):
        pos = m.start()
        left_is_digit = pos > 0 and spec[pos - 1].isdigit()
        right_is_digit = pos + 1 < len(spec) and spec[pos + 1].isdigit()
        if left_is_digit and right_is_digit:
            continue
        split_idx = pos
        break
    if split_idx < 0:
        raise ValueError(f"Invalid --select entry {spec!r}; missing ':' separating query and styles.")

    query = validate_query(spec[:split_idx].strip())
    rest = spec[split_idx + 1:].strip()
    rule: dict[str, Any] = {"query": query}
    if not rest:
        return rule

    for item in _split_top_level_commas(rest):
        if "=" not in item:
            # Allow bare representation shorthand like "water: wire" or "h: hidden"
            low = item.strip().lower()
            if low in SELECTION_REPRESENTATION_ALIASES:
                rule["representation"] = SELECTION_REPRESENTATION_ALIASES[low]
                continue
            if low in ("polyhedron", "polyhedra", "poly"):
                rule["polyhedron"] = True
                continue
            raise ValueError(f"Invalid style override {item!r} in --select {spec!r}; expected key=value.")
        k_raw, v_raw = item.split("=", 1)
        key = k_raw.strip().lower().replace("-", "_")
        val = v_raw.strip()
        if key in ("rep", "representation", "style"):
            rule["representation"] = _resolve_sel_rep(val)
        elif key in ("mat", "material"):
            rule["material"] = val.lower()
        elif key == "color":
            rule["color"] = val
        elif key in ("scheme", "color_scheme"):
            rule["color_scheme"] = val.lower()
        elif key in ("atom_scale", "scale"):
            rule["atom_scale"] = float(val)
        elif key == "bond_scale":
            rule["bond_scale"] = float(val)
        elif key in ("opacity", "alpha"):
            rule["opacity"] = float(val)
        elif key in ("polyhedron", "polyhedra", "poly"):
            rule["polyhedron"] = val.lower() not in ("0", "false", "no", "off")
        elif key in ("polyhedron_opacity", "poly_opacity"):
            rule["polyhedron_opacity"] = float(val)
        elif key in ("polyhedron_edges", "poly_edges"):
            rule["polyhedron_edges"] = val.lower() not in ("0", "false", "no", "off")
        elif key == "name":
            rule["name"] = val
        elif key == "enabled":
            rule["enabled"] = val.lower() not in ("0", "false", "no", "off")
        else:
            raise ValueError(
                f"Unknown --select option {k_raw!r}. Supported: "
                "rep, material, color, scheme, atom_scale, bond_scale, opacity, "
                "polyhedron, polyhedron_opacity, polyhedron_edges, name, enabled."
            )
    return rule


def format_cli_select_spec(rule: dict[str, Any]) -> str:
    """Format a SelectionRule dict back into a canonical --select CLI string."""
    parts: list[str] = []
    if rule.get("representation"):
        parts.append(f"rep={rule['representation']}")
    if rule.get("material"):
        parts.append(f"material={rule['material']}")
    if rule.get("color"):
        parts.append(f"color={rule['color']}")
    if rule.get("color_scheme"):
        parts.append(f"scheme={rule['color_scheme']}")
    if rule.get("atom_scale") is not None:
        parts.append(f"atom_scale={float(rule['atom_scale']):g}")
    if rule.get("bond_scale") is not None:
        parts.append(f"bond_scale={float(rule['bond_scale']):g}")
    if rule.get("opacity") is not None:
        parts.append(f"opacity={float(rule['opacity']):g}")
    if rule.get("polyhedron") is True:
        parts.append("polyhedron=true")
    elif rule.get("polyhedron") is False:
        parts.append("polyhedron=false")
    if rule.get("polyhedron_opacity") is not None:
        parts.append(f"polyhedron_opacity={float(rule['polyhedron_opacity']):g}")
    if rule.get("polyhedron_edges") is False:
        parts.append("polyhedron_edges=false")
    if not parts:
        return f"{rule.get('query', 'all')}:"
    return f"{rule.get('query', 'all')}: " + ", ".join(parts)


# ---------------------------------------------------------------------------
# 2-tier natural language + optional LLM parser
# ---------------------------------------------------------------------------

_NL_CLAUSE_SPLIT_RE = re.compile(
    r";|\b(?:and\s+the\s+rest|while\s+the\s+rest|whereas|and\s+make|and\s+render|and\s+hide|and\s+show|and\s+color|and\s+colour|and\s+select)\b",
    re.IGNORECASE,
)

_NL_COLOR_NAMES = (
    "white", "black", "gray", "grey", "lightgray", "lightgrey", "darkgray", "darkgrey",
    "silver", "cream", "ivory", "navy", "slate", "blue", "red", "green", "yellow",
    "orange", "purple", "cyan", "pink", "gold",
)

_NL_MATERIAL_WORDS = {
    "shiny": "shiny",
    "glossy": "glossy",
    "plastic": "glossy",
    "satin": "satin",
    "ceramic": "satin",
    "matte": "matte",
    "chalk": "matte",
    "clay": "matte",
    "metallic": "metallic",
    "metal": "metallic",
    "glass": "glass",
    "glassy": "glass",
    "crystal": "glass",
}

_NL_SCHEME_WORDS = ("studio", "jmol", "vesta", "cpk", "vmd", "pymol", "pastel")


def _split_nl_clauses(instruction: str) -> list[str]:
    """Split a natural-language instruction into ordered clause strings preserving joiners."""
    s = instruction.strip()
    if not s:
        return []
    clauses: list[str] = []
    start = 0
    for m in _NL_CLAUSE_SPLIT_RE.finditer(s):
        before = s[start:m.start()].strip(" ,.")
        if before:
            clauses.append(before)
        sep = m.group(0).strip().lower()
        if sep == ";":
            start = m.end()
        elif "the rest" in sep:
            # Keep "the rest" prefix with the following text
            start = m.start() + len("and ") if sep.startswith("and ") else m.start() + len("while ") if sep.startswith("while ") else m.start()
        elif sep == "whereas":
            start = m.end()
        else:
            # Strip leading "and "
            start = m.start() + (4 if sep.startswith("and ") else 0)
    tail = s[start:].strip(" ,.")
    if tail:
        clauses.append(tail)

    # Secondary split on commas that start a new rest/action clause (not inside index/element lists)
    expanded: list[str] = []
    for cl in clauses:
        subparts = re.split(
            r",\s+(?=(?:the\s+rest|everything\s+else|all\s+other|other\s+atoms|others?|rest\b|make\b|render\b|hide\b|show\b|select\b|color\b|colour\b))",
            cl,
            flags=re.IGNORECASE,
        )
        for sp in subparts:
            t = sp.strip(" ,.")
            if not t:
                continue
            # Merge back continuation phrases referring to the previous clause's selection
            if expanded and re.match(
                r"^(?:render|make|draw|display|style|color|colour|set|show|hide)\s+(?:them|it|those|these)\b",
                t,
                re.IGNORECASE,
            ):
                expanded[-1] = f"{expanded[-1]} and {t}"
            else:
                expanded.append(t)
    # Merge back continuation phrases referring to the previous clause's selection
    # and split compound "X <style> and <group> <style>" clauses.
    group_lead_re = re.compile(
        r"\s+\band\s+(?=(?:the\s+rest|guests?|solvents?|waters?|h2o|hydroxyls?|metals?|non-?metals?|hydrogens?|linkers?|ligands?|frameworks?|heavy|atoms?\s+\d|indices\s+\d|index\s+\d|elements?\s+[A-Za-z]|(?:wire|wireframe|stick|sticks|cpk|covalent|polyhedr(?:a|ons?)|ball\s*\+\s*stick|ball\s+and\s+stick)\s+(?:on|for)\b))",
        re.IGNORECASE,
    )
    final_clauses: list[str] = []
    for cl in expanded:
        parts = [p.strip(" ,.") for p in group_lead_re.split(cl) if p.strip(" ,.")]
        if len(parts) > 1 and _extract_nl_styles(parts[0])[0]:
            final_clauses.extend(parts)
        else:
            final_clauses.append(cl)
    return final_clauses


def _extract_nl_styles(clause: str) -> tuple[dict[str, Any], str]:
    """Extract style overrides from an NL clause, returning (overrides_dict, remaining_text)."""
    low = clause.lower()
    overrides: dict[str, Any] = {}

    # Hide / show verb (skip "hide polyhedra" / "hide edges" which are handled below)
    has_poly_neg = bool(
        re.search(
            r"\b(?:no|without|hide|remove)\s+(?:coordination\s+)?(?:polyhedr(?:a|ons?)|octahedr(?:a|ons?)|tetrahedr(?:a|ons?))\b",
            low,
        )
    )
    has_edges_neg = bool(re.search(r"\b(?:no|without|hide)\s+(?:polyhedr\w*\s+)?edges?\b", low))
    has_poly_pos = (not has_poly_neg) and bool(
        re.search(
            r"\b(?:coordination\s+)?(?:polyhedr(?:a|ons?)|octahedr(?:a|ons?)|tetrahedr(?:a|ons?))\b",
            low,
        )
    )
    if has_poly_neg:
        overrides["polyhedron"] = False
    elif has_poly_pos:
        overrides["polyhedron"] = True
    if has_edges_neg:
        overrides["polyhedron_edges"] = False

    if (
        (not has_poly_neg and not has_edges_neg and re.search(r"^\s*(?:hide|remove|invisible)\b", low))
        or re.search(r"\b(?:hidden|invisible)\b", low)
    ):
        overrides["representation"] = "hidden"

    # Representation phrases (longest first)
    rep_patterns = [
        (r"\bball\s*(?:\+|and|-|_)\s*stick\b", "ball+stick"),
        (r"\bball\s*(?:\+|and|-|_)\s*wire\b", "ball+wire"),
        (r"\bspace\s*[-_]?\s*fill(?:ing)?\b", "cpk"),
        (r"\bwire\s*frame\b", "wire"),
        (r"\bwire\b|\blines?\b", "wire"),
        (r"\blicorice\b|\btubes?\b|\bsticks?\b", "stick"),
        (r"\bcpk\b|\bvdw\b|\bspheres?\b", "cpk"),
        (r"\bcovalent\b|\bballs?\b", "covalent"),
        (r"\bhidden\b|\binvisible\b", "hidden"),
    ]
    for pat, rep_val in rep_patterns:
        if re.search(pat, low):
            if "representation" not in overrides:
                overrides["representation"] = rep_val
            break

    # Color scheme (check before single colors/cpk collision: only when preceded by 'scheme'/'colors'/'palette' or unique names)
    m_scheme = re.search(r"\b(" + "|".join(_NL_SCHEME_WORDS) + r")\s+(?:color\s+)?(?:scheme|palette|colors?)\b", low)
    if m_scheme:
        overrides["color_scheme"] = m_scheme.group(1)
    else:
        for sc in ("vesta", "jmol", "vmd", "pymol", "pastel"):
            if re.search(rf"\b{sc}\b", low):
                overrides["color_scheme"] = sc
                break

    # Hex color
    m_hex = re.search(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b", clause)
    if m_hex:
        overrides["color"] = m_hex.group(0).lower()
    else:
        for cname in _NL_COLOR_NAMES:
            if re.search(rf"\b{re.escape(cname)}\b", low):
                overrides["color"] = cname
                break

    # Opacity / transparency
    m_poly_opa = re.search(r"\b(?:polyhedron|polyhedra|poly)[\s_]*opacity\s*(?:=|of|to)?\s*(\d+(?:\.\d+)?)\b", low)
    m_pct_trans = re.search(r"(\d+(?:\.\d+)?)\s*%\s*transparent\b", low)
    m_pct_opa = re.search(r"(\d+(?:\.\d+)?)\s*%\s*opaque\b", low)
    m_opa_val = re.search(r"\b(?:opacity|alpha)\s*(?:=|of|to)?\s*(\d+(?:\.\d+)?)\b", low)
    if m_poly_opa:
        overrides["polyhedron_opacity"] = round(max(0.0, min(1.0, float(m_poly_opa.group(1)))), 3)
    if m_pct_trans:
        pct = float(m_pct_trans.group(1))
        overrides["opacity"] = round(max(0.0, min(1.0, 1.0 - pct / 100.0)), 3)
    elif m_pct_opa:
        pct = float(m_pct_opa.group(1))
        overrides["opacity"] = round(max(0.0, min(1.0, pct / 100.0)), 3)
    elif m_opa_val and not m_poly_opa:
        overrides["opacity"] = round(max(0.0, min(1.0, float(m_opa_val.group(1)))), 3)
    elif re.search(r"\bsemi[- ]?transparent\b", low):
        overrides["opacity"] = 0.45
    elif re.search(r"\btranslucent\b", low):
        overrides["opacity"] = 0.55
    elif re.search(r"\btransparent\b", low):
        overrides["opacity"] = 0.30
    elif re.search(r"\bopaque\b", low):
        overrides["opacity"] = 1.0

    # If polyhedron is enabled and opacity/transparency was given without explicit polyhedron_opacity,
    # route it to polyhedron_opacity so the central metal atom stays solid.
    if overrides.get("polyhedron") is True and "opacity" in overrides and "polyhedron_opacity" not in overrides:
        overrides["polyhedron_opacity"] = overrides.pop("opacity")

    # Material presets (skip bare "metal" if it's clearly the selector "metals"/"metal atoms",
    # and skip "metallic"/"metalic" when it modifies nodes/centers/clusters/sites/atoms).
    for mword, mval in _NL_MATERIAL_WORDS.items():
        if mword == "metal":
            if re.search(r"\bmetal\s+finish\b|\bmetal\s+material\b", low):
                overrides["material"] = mval
                break
            continue
        if mword == "metallic":
            m_met = re.search(r"\bmetall?ic\b", low)
            if m_met:
                tail = low[m_met.end():]
                if not re.match(r"^\s+(?:nodes?|centers?|centres?|clusters?|sites?|atoms?)\b", tail):
                    overrides["material"] = mval
                    break
            continue
        if re.search(rf"\b{re.escape(mword)}\b", low):
            overrides["material"] = mval
            break

    # Scale factors
    m_atom_sc = re.search(r"\batom[\s_]*scale\s*(?:=|of|to|by)?\s*(\d+(?:\.\d+)?)\b", low)
    m_bond_sc = re.search(r"\bbond[\s_]*scale\s*(?:=|of|to|by)?\s*(\d+(?:\.\d+)?)\b", low)
    m_gen_sc = re.search(r"\bscale\s*(?:=|of|to|by)?\s*(\d+(?:\.\d+)?)\b", low)
    if m_atom_sc:
        overrides["atom_scale"] = float(m_atom_sc.group(1))
    elif m_gen_sc:
        overrides["atom_scale"] = float(m_gen_sc.group(1))
    if m_bond_sc:
        overrides["bond_scale"] = float(m_bond_sc.group(1))

    # Strip style keywords/phrases roughly to inspect selector part
    return overrides, clause


def _extract_nl_query(clause: str) -> tuple[str | None, bool]:
    """Extract a DSL query string from a natural-language clause.

    Returns (query_or_none, is_rest_rule).
    """
    low = clause.lower().strip()

    # Check "the rest" / "everything else" / "other atoms"
    if re.search(r"\b(?:the\s+rest|everything\s+else|all\s+other|other\s+atoms|others|rest\s+in|rest\s+as|rest\s+with|^rest$)\b", low):
        return "all", True

    # Direct "within X [A/angstrom(s)] of Y"
    m_within = re.search(
        r"\bwithin\s+(\d+(?:\.\d+)?)\s*(?:a|ang|angstroms?|Å)?\s+of\s+(?:element\s+|atoms?\s+)?([A-Za-z0-9\-]+)",
        clause,
        re.IGNORECASE,
    )
    if m_within:
        dist = m_within.group(1)
        tgt = m_within.group(2)
        if tgt.lower() in _BUILTIN_GROUPS:
            q = f"within {dist} of {_BUILTIN_GROUPS[tgt.lower()]}"
        elif tgt.capitalize() in _get_element_symbols():
            q = f"within {dist} of element {tgt.capitalize()}"
        else:
            q = f"within {dist} of {tgt}"
        return validate_query(q), False

    # Explicit atom indices: "atoms 1-20", "atom 5", "index 1-10, 15"
    m_idx = re.search(
        r"\b(?:atoms?|indices|index|ids?)\s+(\d+(?:\s*[-:]\s*\d+)?(?:\s*,\s*\d+(?:\s*[-:]\s*\d+)?)*)\b",
        clause,
        re.IGNORECASE,
    )
    if m_idx:
        raw_list = re.sub(r"\s*([-:])\s*", r"\1", m_idx.group(1))
        raw_list = re.sub(r"\s*,\s*", ", ", raw_list)
        return validate_query(f"index {raw_list}"), False

    # Bare range e.g. "1-20"
    m_bare_idx = re.search(r"(?<![#\w])(\d+\s*[-:]\s*\d+)(?![\w])", clause)
    if m_bare_idx:
        raw_rng = re.sub(r"\s*", "", m_bare_idx.group(1))
        return validate_query(f"index {raw_rng}"), False

    # Formula match e.g. "formula H2O" / "molecule CO2"
    m_form = re.search(r"\b(?:formula|molecule)\s+([A-Za-z0-9]+)\b", clause, re.IGNORECASE)
    if m_form:
        tok = m_form.group(1)
        return validate_query(f"formula {tok}"), False

    # Negation e.g. "not water", "non-water", "except H"
    m_neg = re.search(r"\b(?:not|except|excluding)\s+([A-Za-z0-9]+)\b", clause, re.IGNORECASE)
    if m_neg:
        tok = m_neg.group(1)
        if tok.lower() in _BUILTIN_GROUPS:
            return validate_query(f"not {_BUILTIN_GROUPS[tok.lower()]}"), False
        if tok.capitalize() in _get_element_symbols():
            return validate_query(f"not element {tok.capitalize()}"), False

    # Built-in chemical groups
    group_patterns = [
        (r"\b(?:metall?ic\s+(?:nodes?|centers?|centres?|clusters?|sites?|atoms?)|metal\s+(?:nodes?|centers?|centres?|clusters?|sites?|atoms?)|mof\s+nodes?)\b", "metals"),
        (r"\b(?:water|waters|h2o|aqua)(?:\s+molecules?)?\b", "water"),
        (r"\b(?:hydroxyls?|oh\s+groups?)\b", "hydroxyl"),
        (r"\b(?:guests?|solvents?)(?:\s+molecules?)?\b", "guests"),
        (r"\b(?:frameworks?|host)\b", "framework"),
        (r"\b(?:linkers?|ligands?|organic)\b", "linkers"),
        (r"\b(?:non-?metals?)\b", "nonmetals"),
        (r"\b(?:metals?|metal\s+atoms?)\b", "metals"),
        (r"\b(?:hydrogens?)\b", "hydrogens"),
        (r"\b(?:heavy\s+atoms?|heavy)\b", "heavy"),
        (r"\b(?:home\s+atoms?|home\s+cell)\b", "home"),
        (r"\b(?:boundary\s+atoms?|boundary)\b", "boundary"),
    ]
    for pat, grp in group_patterns:
        if re.search(pat, low):
            return grp, False

    # Named molecules
    for name in sorted(NAMED_MOLECULE_FORMULAS, key=len, reverse=True):
        if len(name) >= 3 and re.search(rf"\b{re.escape(name)}\b", low):
            return f"formula {NAMED_MOLECULE_FORMULAS[name]}", False

    # Explicit "element Zr" or "elements C, N, O"
    m_el = re.search(
        r"\belements?\s+([A-Za-z]{1,2}(?:\s*,\s*[A-Za-z]{1,2})*)\b",
        clause,
        re.IGNORECASE,
    )
    if m_el:
        els = [e.strip().capitalize() for e in m_el.group(1).split(",") if e.strip().capitalize() in _get_element_symbols()]
        if els:
            return validate_query("element " + ", ".join(els)), False

    # Capitalized chemical element symbol directly in original text (e.g. "Zr", "Fe", "O", "H")
    valid_syms = _get_element_symbols()
    # Skip words that are style/verb keywords
    skip_cap = {
        "All", "Rest", "The", "Make", "Render", "Hide", "Show", "Select", "Color", "Colour",
        "Set", "Style", "With", "And", "In", "As", "Wire", "Stick", "Sticks", "Cpk", "Vdw",
        "Ball", "Glass", "Shiny", "Glossy", "Satin", "Matte", "Metallic", "Blue", "Red",
        "Green", "Yellow", "Orange", "Purple", "Cyan", "Pink", "Gold", "White", "Black",
        "Gray", "Grey", "Silver", "Navy", "Slate", "Scale", "Opacity", "Transparent",
        "Polyhedron", "Polyhedra", "Polyhedrons", "Octahedron", "Octahedra",
        "Tetrahedron", "Tetrahedra", "Edges", "Mof",
    }
    found_els: list[str] = []
    for m_tok in re.finditer(r"\b([A-Z][a-z]?)\b", clause):
        tok = m_tok.group(1)
        if tok in skip_cap:
            continue
        if tok in valid_syms and tok not in found_els:
            found_els.append(tok)
    if found_els:
        return validate_query("element " + ", ".join(found_els)), False

    # "all atoms" / "everything"
    if re.search(r"\b(?:all\s+atoms|everything)\b", low):
        return "all", False

    # Direct DSL fallback (if user typed valid DSL like "C and x > 0")
    try:
        return validate_query(clause), False
    except ValueError:
        return None, False


def _parse_local_nl(instruction: str) -> list[dict[str, Any]]:
    clauses = _split_nl_clauses(instruction)
    if not clauses:
        raise ValueError("Instruction cannot be empty.")

    rest_rules: list[dict[str, Any]] = []
    specific_rules: list[dict[str, Any]] = []

    for clause in clauses:
        overrides, _ = _extract_nl_styles(clause)
        query, is_rest = _extract_nl_query(clause)
        if query is None:
            raise ValueError(f"Could not understand selector in clause: {clause!r}")
        if not overrides and not is_rest:
            raise ValueError(f"No style override found in clause: {clause!r}")
        rule: dict[str, Any] = {"query": query, "enabled": True}
        rule.update(overrides)
        if is_rest:
            rule["name"] = "Rest"
            rest_rules.append(rule)
        else:
            specific_rules.append(rule)

    # Put "the rest" rule FIRST so specific rules applied after it override it
    return rest_rules + specific_rules


_AGENT_OUTPUT_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "rules": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "representation": {
                        "type": "string",
                        "enum": ["ball+stick", "stick", "wire", "cpk", "covalent", "ball+wire", "hidden"],
                    },
                    "material": {
                        "type": "string",
                        "enum": ["shiny", "glossy", "satin", "matte", "metallic", "glass"],
                    },
                    "color": {"type": "string"},
                    "color_scheme": {
                        "type": "string",
                        "enum": ["studio", "jmol", "vesta", "cpk", "vmd", "pymol", "pastel"],
                    },
                    "atom_scale": {"type": "number"},
                    "bond_scale": {"type": "number"},
                    "opacity": {"type": "number"},
                    "polyhedron": {"type": "boolean"},
                    "polyhedron_opacity": {"type": "number"},
                    "polyhedron_edges": {"type": "boolean"},
                    "enabled": {"type": "boolean"},
                    "name": {"type": "string"},
                },
                "required": ["query"],
            },
        }
    },
    "required": ["rules"],
}


def _find_cli_binary(env_var: str, default_name: str) -> str | None:
    override = os.environ.get(env_var, "").strip()
    if override:
        if os.path.isfile(override) and os.access(override, os.X_OK):
            return override
        found = shutil.which(override)
        return found
    return shutil.which(default_name)


def detect_agent_backends() -> list[dict[str, Any]]:
    """Return all known selection-agent backends with availability metadata."""
    agy_bin = _find_cli_binary("RENDER_ATOMS_AGY_BIN", "agy")
    gemini_bin = _find_cli_binary("RENDER_ATOMS_GEMINI_CLI_BIN", "gemini")
    claude_bin = _find_cli_binary("RENDER_ATOMS_CLAUDE_CLI_BIN", "claude")
    codex_bin = _find_cli_binary("RENDER_ATOMS_CODEX_CLI_BIN", "codex")
    custom_cmd = os.environ.get("RENDER_ATOMS_AGENT_CMD", "").strip()
    custom_url = os.environ.get("RENDER_ATOMS_LLM_URL", "").strip()
    gemini_key = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
    anthropic_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()
    ollama_host = os.environ.get("OLLAMA_HOST", "").strip()

    return [
        {"id": "auto", "label": "Auto (local -> agent)", "available": True, "kind": "builtin", "detail": "Local parser with fallback"},
        {"id": "local", "label": "Local parser", "available": True, "kind": "builtin", "detail": "Offline rule-based parser"},
        {"id": "agy", "label": "Antigravity CLI (agy)", "available": bool(agy_bin), "kind": "cli", "detail": agy_bin or "not found"},
        {"id": "gemini-cli", "label": "Gemini CLI", "available": bool(gemini_bin), "kind": "cli", "detail": gemini_bin or "not found"},
        {"id": "claude-cli", "label": "Claude CLI", "available": bool(claude_bin), "kind": "cli", "detail": claude_bin or "not found"},
        {"id": "codex-cli", "label": "Codex CLI", "available": bool(codex_bin), "kind": "cli", "detail": codex_bin or "not found"},
        {"id": "custom-cmd", "label": "Custom agent command", "available": bool(custom_cmd), "kind": "cli", "detail": "RENDER_ATOMS_AGENT_CMD" if custom_cmd else "unset"},
        {"id": "custom-url", "label": "Custom LLM URL", "available": bool(custom_url), "kind": "api", "detail": "RENDER_ATOMS_LLM_URL" if custom_url else "unset"},
        {"id": "gemini-api", "label": "Gemini API", "available": bool(gemini_key), "kind": "api", "detail": "GEMINI_API_KEY" if gemini_key else "unset"},
        {"id": "anthropic-api", "label": "Anthropic Claude API", "available": bool(anthropic_key), "kind": "api", "detail": "ANTHROPIC_API_KEY" if anthropic_key else "unset"},
        {"id": "openai-api", "label": "OpenAI API", "available": bool(openai_key), "kind": "api", "detail": "OPENAI_API_KEY" if openai_key else "unset"},
        {"id": "ollama", "label": "Ollama", "available": bool(ollama_host), "kind": "api", "detail": ollama_host or "unset"},
    ]


def _build_llm_prompt(instruction: str, ctx: SelectionContext | None) -> str:
    ctx_desc = "No structure currently loaded."
    if ctx is not None:
        els = ", ".join(ctx.unique_elements())
        forms = ", ".join(f"{f} (x{c})" for f, c in sorted(ctx.unique_formulas().items())[:25])
        ctx_desc = f"Atoms: {ctx.n_atoms} (home: {ctx.n_home}). Elements: {els}. Component formulas: {forms}."
    return (
        "Convert the user's atom-selection and styling request into strict JSON.\n"
        f"Structure context: {ctx_desc}\n"
        "DSL syntax for query (1-based inclusive indices):\n"
        "- groups: all, water, hydroxyl, metals, nonmetals, hydrogens, heavy, guests, solvents, framework, host, organic, linkers, home, boundary\n"
        "- selectors: index 1-20, element Zr, formula H2O, mol 1-3, within 3.5 of element Zr, bonded to metals, bymol (element O), x > 0\n"
        "- boolean: and, or, not, parentheses\n"
        "Allowed rule fields:\n"
        "- query (string, required)\n"
        "- representation: ball+stick | stick | wire | cpk | covalent | ball+wire | hidden\n"
        "- material: shiny | glossy | satin | matte | metallic | glass\n"
        "- color: named color or #RRGGBB\n"
        "- color_scheme: studio | jmol | vesta | cpk | vmd | pymol | pastel\n"
        "- atom_scale (float > 0), bond_scale (float > 0), opacity (0.0..1.0)\n"
        "- polyhedron (bool): render translucent coordination polyhedron around matched centers (CN >= 4)\n"
        "- polyhedron_opacity (float 0.0..1.0), polyhedron_edges (bool)\n"
        "- name (optional short string)\n"
        "Order rules so any 'the rest' / 'all' base rule comes FIRST, followed by specific overrides.\n"
        'Do not call any tools or edit files; return ONLY valid JSON matching: {"rules": [{...}]}\n'
        f"Request: {instruction}"
    )


def _extract_json_object(text: str) -> dict[str, Any]:
    s = text.strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    start = s.find("{")
    end = s.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("Agent/LLM response did not contain a JSON object.")
    return json.loads(s[start : end + 1])


def _redact_text(text: str, secrets: tuple[str, ...] | list[str]) -> str:
    out = re.sub(r"\?key=[^\s&>\"']*", "", str(text), flags=re.IGNORECASE)
    for sec in secrets:
        s = str(sec or "").strip()
        if s:
            out = out.replace(s, "[REDACTED]")
    return out


def _http_post_json(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    timeout: float = 20.0,
    redact_secrets: tuple[str, ...] = (),
) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib_request.Request(url, data=data, headers={"Content-Type": "application/json", **headers}, method="POST")
    try:
        with urllib_request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib_error.HTTPError as exc:
        safe_url = _redact_text(url.split("?", 1)[0], redact_secrets)
        detail = _redact_text(str(exc), redact_secrets)
        raise ValueError(f"LLM request to {safe_url} failed: {detail}") from None
    except urllib_error.URLError as exc:
        safe_url = _redact_text(url.split("?", 1)[0], redact_secrets)
        detail = _redact_text(str(exc), redact_secrets)
        raise ValueError(f"LLM request to {safe_url} failed: {detail}") from None


def _parse_cli_json_envelope(stdout: str, expected_key: str = "rules") -> dict[str, Any]:
    raw = stdout.strip()
    if not raw:
        raise ValueError("CLI agent returned empty output.")
    try:
        env = json.loads(raw)
    except json.JSONDecodeError:
        obj = _extract_json_object(raw)
        if expected_key not in obj:
            raise ValueError(f"CLI agent response missing required key {expected_key!r}.")
        return obj
    if isinstance(env, dict):
        if isinstance(env.get("structured_output"), dict) and expected_key in env["structured_output"]:
            return env["structured_output"]
        if expected_key in env:
            return env
        for field_name in ("response", "result", "output", "content"):
            val = env.get(field_name)
            if isinstance(val, dict) and expected_key in val:
                return val
            if isinstance(val, str) and val.strip():
                obj = _extract_json_object(val)
                if expected_key not in obj:
                    raise ValueError(f"CLI agent response missing required key {expected_key!r}.")
                return obj
    obj = _extract_json_object(raw)
    if expected_key not in obj:
        raise ValueError(f"CLI agent response missing required key {expected_key!r}.")
    return obj


def _call_cli_agent(
    backend: str,
    prompt: str,
    json_schema: dict[str, Any] | None = None,
    expected_key: str = "rules",
    runtime_creds: dict[str, str] | None = None,
) -> dict[str, Any]:
    model = ((runtime_creds or {}).get("model") or os.environ.get("RENDER_ATOMS_LLM_MODEL") or "").strip()
    stdin_input: str | None = None

    if backend == "agy":
        bin_path = _find_cli_binary("RENDER_ATOMS_AGY_BIN", "agy")
        if not bin_path:
            raise ValueError("agy CLI not found on PATH (or set RENDER_ATOMS_AGY_BIN).")
        schema_obj = json_schema if json_schema is not None else _AGENT_OUTPUT_JSON_SCHEMA
        argv = [
            bin_path,
            "-p",
            prompt,
            "--output-format",
            "json",
            "--json-schema",
            json.dumps(schema_obj),
            "--disable-slash-commands",
            "--effort",
            "low",
            "--mode",
            "plan",
            "--print-timeout",
            "45s",
        ]
        if model:
            argv.extend(["--model", model])
    elif backend == "gemini-cli":
        bin_path = _find_cli_binary("RENDER_ATOMS_GEMINI_CLI_BIN", "gemini")
        if not bin_path:
            raise ValueError("gemini CLI not found on PATH (or set RENDER_ATOMS_GEMINI_CLI_BIN).")
        argv = [bin_path, "-p", prompt, "-o", "json"]
        if model:
            argv.extend(["-m", model])
    elif backend == "claude-cli":
        bin_path = _find_cli_binary("RENDER_ATOMS_CLAUDE_CLI_BIN", "claude")
        if not bin_path:
            raise ValueError("claude CLI not found on PATH (or set RENDER_ATOMS_CLAUDE_CLI_BIN).")
        argv = [bin_path, "-p", prompt, "--output-format", "json"]
        if model:
            argv.extend(["--model", model])
    elif backend == "codex-cli":
        bin_path = _find_cli_binary("RENDER_ATOMS_CODEX_CLI_BIN", "codex")
        if not bin_path:
            raise ValueError("codex CLI not found on PATH (or set RENDER_ATOMS_CODEX_CLI_BIN).")
        argv = [bin_path, "exec", prompt]
    elif backend == "custom-cmd":
        raw_cmd = os.environ.get("RENDER_ATOMS_AGENT_CMD", "").strip()
        if not raw_cmd:
            raise ValueError("RENDER_ATOMS_AGENT_CMD is not set.")
        tokens = shlex.split(raw_cmd)
        if not tokens:
            raise ValueError("RENDER_ATOMS_AGENT_CMD is empty.")
        if any("{prompt}" in tok for tok in tokens):
            argv = [tok.replace("{prompt}", prompt) for tok in tokens]
        else:
            argv = tokens
            stdin_input = prompt
    else:
        raise ValueError(f"Unknown CLI agent backend {backend!r}.")

    try:
        proc = subprocess.run(
            argv,
            input=stdin_input,
            capture_output=True,
            text=True,
            timeout=50,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"{backend} timed out after 50s.") from exc
    except OSError as exc:
        raise ValueError(f"{backend} failed to execute: {exc}") from exc

    if proc.returncode != 0:
        err_snip = (proc.stderr or proc.stdout or "").strip().replace("\n", " ")[:240]
        raise ValueError(f"{backend} failed (exit {proc.returncode}): {err_snip}")

    return _parse_cli_json_envelope(proc.stdout, expected_key=expected_key)


def _call_api_backend(
    backend: str,
    prompt: str,
    expected_key: str = "rules",
    runtime_creds: dict[str, str] | None = None,
) -> dict[str, Any]:
    creds = runtime_creds or {}
    raw_text = ""
    if backend == "custom-url":
        custom_url = (creds.get("base_url") or os.environ.get("RENDER_ATOMS_LLM_URL") or "").strip()
        if not custom_url:
            raise ValueError("RENDER_ATOMS_LLM_URL is not set.")
        model = (creds.get("model") or os.environ.get("RENDER_ATOMS_LLM_MODEL") or "default").strip()
        api_key = (creds.get("api_key") or os.environ.get("RENDER_ATOMS_LLM_KEY") or "").strip()
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        body = _http_post_json(
            custom_url,
            {"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0},
            headers,
            redact_secrets=(api_key,) if api_key else (),
        )
        if expected_key in body:
            return body
        if "choices" in body:
            raw_text = body["choices"][0]["message"]["content"]
        elif "response" in body:
            raw_text = body["response"]
        else:
            raw_text = json.dumps(body)
    elif backend == "gemini-api":
        gemini_key = (
            creds.get("api_key")
            or os.environ.get("GEMINI_API_KEY")
            or os.environ.get("GOOGLE_API_KEY")
            or ""
        ).strip()
        if not gemini_key:
            raise ValueError("GEMINI_API_KEY / GOOGLE_API_KEY is not set.")
        model = (creds.get("model") or os.environ.get("RENDER_ATOMS_LLM_MODEL") or "gemini-2.0-flash").strip()
        base_url = (creds.get("base_url") or "https://generativelanguage.googleapis.com").strip().rstrip("/")
        url = f"{base_url}/v1beta/models/{model}:generateContent?key={gemini_key}"
        body = _http_post_json(
            url,
            {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0},
            },
            {},
            redact_secrets=(gemini_key,),
        )
        raw_text = body["candidates"][0]["content"]["parts"][0]["text"]
    elif backend == "anthropic-api":
        anthropic_key = (creds.get("api_key") or os.environ.get("ANTHROPIC_API_KEY") or "").strip()
        if not anthropic_key:
            raise ValueError("ANTHROPIC_API_KEY is not set.")
        model = (
            creds.get("model")
            or os.environ.get("RENDER_ATOMS_LLM_MODEL")
            or "claude-sonnet-4-20250514"
        ).strip()
        base_url = (
            creds.get("base_url")
            or os.environ.get("ANTHROPIC_BASE_URL")
            or "https://api.anthropic.com"
        ).strip().rstrip("/")
        url = f"{base_url}/v1/messages"
        body = _http_post_json(
            url,
            {
                "model": model,
                "max_tokens": 1024,
                "temperature": 0,
                "messages": [{"role": "user", "content": prompt}],
            },
            {
                "x-api-key": anthropic_key,
                "anthropic-version": "2023-06-01",
            },
            redact_secrets=(anthropic_key,),
        )
        if isinstance(body, dict) and body.get("error"):
            err_msg = _redact_text(str(body["error"]), (anthropic_key,))
            raise ValueError(f"Anthropic API error: {err_msg}")
        blocks = body.get("content") if isinstance(body, dict) else None
        if not isinstance(blocks, list) or not blocks:
            raise ValueError("Anthropic API returned an empty content payload.")
        raw_text = "".join(
            str(b.get("text", ""))
            for b in blocks
            if isinstance(b, dict) and b.get("type") == "text"
        ).strip()
        if not raw_text:
            raise ValueError("Anthropic API response contained no text blocks.")
    elif backend == "openai-api":
        openai_key = (creds.get("api_key") or os.environ.get("OPENAI_API_KEY") or "").strip()
        if not openai_key:
            raise ValueError("OPENAI_API_KEY is not set.")
        model = (creds.get("model") or os.environ.get("RENDER_ATOMS_LLM_MODEL") or "gpt-4o-mini").strip()
        base_url = (
            creds.get("base_url")
            or os.environ.get("OPENAI_BASE_URL")
            or "https://api.openai.com/v1"
        ).strip().rstrip("/")
        url = f"{base_url}/chat/completions"
        body = _http_post_json(
            url,
            {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "response_format": {"type": "json_object"},
                "temperature": 0,
            },
            {"Authorization": f"Bearer {openai_key}"},
            redact_secrets=(openai_key,),
        )
        raw_text = body["choices"][0]["message"]["content"]
    elif backend == "ollama":
        ollama_host = (creds.get("base_url") or os.environ.get("OLLAMA_HOST") or "").strip()
        if not ollama_host:
            raise ValueError("OLLAMA_HOST is not set.")
        model = (creds.get("model") or os.environ.get("RENDER_ATOMS_LLM_MODEL") or "llama3.2").strip()
        host = ollama_host if ollama_host.startswith("http") else f"http://{ollama_host}"
        url = host.rstrip("/") + "/api/generate"
        body = _http_post_json(
            url,
            {"model": model, "prompt": prompt, "stream": False, "format": "json"},
            {},
        )
        raw_text = body["response"]
    else:
        raise ValueError(f"Unknown API backend {backend!r}.")

    return _extract_json_object(raw_text)


def _validate_agent_rules(parsed: dict[str, Any]) -> list[dict[str, Any]]:
    rules = parsed.get("rules")
    if not isinstance(rules, list) or not rules:
        raise ValueError("Agent/LLM response did not return a non-empty 'rules' list.")

    cleaned: list[dict[str, Any]] = []
    allowed_keys = {
        "query", "representation", "material", "color", "color_scheme",
        "atom_scale", "bond_scale", "opacity",
        "polyhedron", "polyhedron_opacity", "polyhedron_edges",
        "enabled", "name",
    }
    for raw_r in rules:
        if not isinstance(raw_r, dict) or "query" not in raw_r:
            raise ValueError(f"Invalid rule returned by agent: {raw_r!r}")
        r: dict[str, Any] = {k: v for k, v in raw_r.items() if k in allowed_keys and v is not None}
        r["query"] = validate_query(str(r["query"]))
        if "representation" in r:
            r["representation"] = _resolve_sel_rep(str(r["representation"]))
        for fkey in ("atom_scale", "bond_scale", "opacity", "polyhedron_opacity"):
            if fkey in r:
                r[fkey] = float(r[fkey])
        for bkey in ("polyhedron", "polyhedron_edges", "enabled"):
            if bkey in r:
                val = r[bkey]
                if isinstance(val, str):
                    r[bkey] = val.strip().lower() not in ("0", "false", "no", "off")
                else:
                    r[bkey] = bool(val)
        r.setdefault("enabled", True)
        cleaned.append(r)
    return cleaned


def _invoke_external_backend(
    backend: str,
    prompt: str,
    runtime_creds: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    if backend in ("agy", "gemini-cli", "claude-cli", "codex-cli", "custom-cmd"):
        parsed = _call_cli_agent(backend, prompt, runtime_creds=runtime_creds)
    elif backend in ("custom-url", "gemini-api", "anthropic-api", "openai-api", "ollama"):
        parsed = _call_api_backend(backend, prompt, runtime_creds=runtime_creds)
    else:
        raise ValueError(
            f"Unknown agent backend {backend!r}. Choose from: auto, local, "
            "agy, gemini-cli, claude-cli, codex-cli, custom-cmd, custom-url, "
            "gemini-api, anthropic-api, openai-api, ollama."
        )
    return _validate_agent_rules(parsed)


def _normalize_backend_name(
    backend: str | None,
    runtime_creds: dict[str, str] | None = None,
) -> str:
    chosen = (backend or os.environ.get("RENDER_ATOMS_AGENT_BACKEND") or "auto").strip().lower()
    if not chosen:
        return "auto"
    if chosen == "anthropic":
        return "anthropic-api"
    if chosen == "openai":
        return "openai-api"
    creds_prov = str((runtime_creds or {}).get("provider") or "").strip().lower()
    if chosen == "gemini":
        has_cli = bool(_find_cli_binary("RENDER_ATOMS_GEMINI_CLI_BIN", "gemini"))
        rt_key = (
            (runtime_creds or {}).get("api_key")
            if creds_prov in ("gemini-api", "gemini")
            else ""
        )
        has_key = bool(
            (
                rt_key
                or os.environ.get("GEMINI_API_KEY")
                or os.environ.get("GOOGLE_API_KEY")
                or ""
            ).strip()
        )
        if has_cli and not has_key:
            return "gemini-cli"
        return "gemini-api"
    if chosen == "claude":
        has_cli = bool(_find_cli_binary("RENDER_ATOMS_CLAUDE_CLI_BIN", "claude"))
        rt_key = (
            (runtime_creds or {}).get("api_key")
            if creds_prov in ("anthropic-api", "anthropic", "claude")
            else ""
        )
        has_key = bool(
            (rt_key or os.environ.get("ANTHROPIC_API_KEY") or "").strip()
        )
        if has_cli and not has_key:
            return "claude-cli"
        if has_key:
            return "anthropic-api"
        return "claude-cli"
    if chosen == "codex":
        return "codex-cli"
    return chosen


def parse_agent_instruction(
    instruction: str,
    ctx: SelectionContext | None = None,
    allow_llm: bool = True,
    backend: str | None = None,
    runtime_creds: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Parse a natural-language selection/styling instruction into validated rules."""
    text = str(instruction).strip()
    if not text:
        raise ValueError("Please enter a selection instruction.")

    chosen = _normalize_backend_name(backend, runtime_creds=runtime_creds)

    if chosen == "local":
        return {"rules": _parse_local_nl(text), "source": "local"}

    if chosen != "auto":
        prompt = _build_llm_prompt(text, ctx)
        return {
            "rules": _invoke_external_backend(chosen, prompt, runtime_creds=runtime_creds),
            "source": chosen,
        }

    local_err: Exception | None = None
    try:
        rules = _parse_local_nl(text)
        return {"rules": rules, "source": "local"}
    except ValueError as exc:
        local_err = exc

    if not allow_llm:
        raise ValueError(str(local_err))

    # Try available CLI / API backends in priority order (env-only; never forward runtime_creds in auto)
    available_map = {b["id"]: b["available"] for b in detect_agent_backends()}
    fallback_order = [
        "custom-cmd", "custom-url", "agy", "gemini-cli", "claude-cli",
        "codex-cli", "gemini-api", "anthropic-api", "openai-api", "ollama",
    ]
    candidates = [cid for cid in fallback_order if available_map.get(cid)]
    if not candidates:
        hint = ""
        if ((runtime_creds or {}).get("api_key") or "").strip():
            hint = " Select a provider backend (e.g. anthropic-api, openai-api, gemini-api) to use your in-memory API key."
        raise ValueError(
            f"{local_err} (No CLI agent or LLM API backend is configured. Install agy/gemini/claude/codex "
            "or set RENDER_ATOMS_AGENT_CMD, RENDER_ATOMS_LLM_URL, GEMINI_API_KEY, GOOGLE_API_KEY, "
            f"ANTHROPIC_API_KEY, OPENAI_API_KEY, or OLLAMA_HOST.){hint}"
        )

    prompt = _build_llm_prompt(text, ctx)
    errors: list[str] = []
    for cand in candidates:
        try:
            rules = _invoke_external_backend(cand, prompt, runtime_creds=None)
            return {"rules": rules, "source": cand}
        except Exception as exc:
            errors.append(f"{cand}: {exc}")

    raise ValueError(
        f"{local_err} External agent fallbacks failed ({'; '.join(errors)})."
    )


# ---------------------------------------------------------------------------
# Per-frame style resolution
# ---------------------------------------------------------------------------

def _build_polyhedron_mesh_data(
    center_pos: Any,
    ligand_positions: Any,
    dihedral_deg: float = 12.0,
) -> dict[str, Any] | None:
    """Build outward-oriented triangular faces and sharp dihedral edges for a coordination polyhedron."""
    import numpy as np

    pts = np.asarray(ligand_positions, dtype=float)
    center = np.asarray(center_pos, dtype=float).reshape(3)
    if pts.ndim != 2 or pts.shape[0] < 4 or pts.shape[1] != 3:
        return None

    cos_thresh = math.cos(math.radians(float(dihedral_deg)))
    try:
        from scipy.spatial import ConvexHull, QhullError

        try:
            hull = ConvexHull(pts)
        except (QhullError, ValueError):
            hull = None
    except Exception:
        hull = None

    if hull is not None and len(hull.simplices) > 0:
        used_orig: dict[int, int] = {}
        verts: list[list[float]] = []

        def _remap(orig_idx: int) -> int:
            ni = used_orig.get(orig_idx)
            if ni is None:
                ni = len(verts)
                used_orig[orig_idx] = ni
                verts.append([float(pts[orig_idx, 0]), float(pts[orig_idx, 1]), float(pts[orig_idx, 2])])
            return ni

        tris: list[list[int]] = []
        normals: list[Any] = []
        for simp in hull.simplices:
            i0, i1, i2 = int(simp[0]), int(simp[1]), int(simp[2])
            p0, p1, p2 = pts[i0], pts[i1], pts[i2]
            n = np.cross(p1 - p0, p2 - p0)
            nn = float(np.linalg.norm(n))
            if nn < 1e-9:
                continue
            fc = (p0 + p1 + p2) / 3.0
            if float(np.dot(n, fc - center)) < 0.0:
                i1, i2 = i2, i1
                n = -n
            normals.append(n / nn)
            tris.append([_remap(i0), _remap(i1), _remap(i2)])

        if not tris:
            return None

        edge_faces: dict[tuple[int, int], list[int]] = {}
        for fi, (a, b, c) in enumerate(tris):
            for u, v in ((a, b), (b, c), (c, a)):
                ek = (u, v) if u < v else (v, u)
                edge_faces.setdefault(ek, []).append(fi)

        edges: list[list[int]] = []
        for (u, v), fis in sorted(edge_faces.items()):
            if len(fis) < 2:
                edges.append([u, v])
            else:
                dot = float(np.clip(np.dot(normals[fis[0]], normals[fis[1]]), -1.0, 1.0))
                if dot < cos_thresh:
                    edges.append([u, v])
        return {"vertices": verts, "faces": tris, "edges": edges}

    # Coplanar fallback (e.g. square-planar CuO4 / PtCl4)
    centroid = pts.mean(axis=0)
    rel = pts - centroid
    try:
        _, _, vt = np.linalg.svd(rel, full_matrices=False)
    except np.linalg.LinAlgError:
        return None
    u_ax, v_ax = vt[0], vt[1]
    angles = np.arctan2(rel @ v_ax, rel @ u_ax)
    order = np.argsort(angles).tolist()
    if len(order) < 4:
        return None
    ordered_pts = pts[order]
    verts = [[float(p[0]), float(p[1]), float(p[2])] for p in ordered_pts]
    k_cnt = len(verts)
    tris = [[0, k, k + 1] for k in range(1, k_cnt - 1)]
    edges = [[k, (k + 1) % k_cnt] for k in range(k_cnt)]
    return {"vertices": verts, "faces": tris, "edges": edges}


def _rule_to_dict(rule: Any) -> dict[str, Any]:
    if isinstance(rule, dict):
        return rule
    if hasattr(rule, "model_dump"):
        return rule.model_dump()
    return dict(vars(rule))


def resolve_frame_styles(
    atoms: list[dict[str, Any]],
    bonds: list[dict[str, Any]],
    home_indices: list[int],
    n_home: int,
    base_color_scheme: str,
    base_material: str,
    base_representation: str,
    base_atom_color_overrides: dict[str, tuple[float, float, float]] | None,
    selections: list[Any],
    non_metals: set[str] | frozenset[str],
    ctx: SelectionContext | None = None,
    is_boundary: list[bool] | None = None,
) -> dict[str, Any]:
    """Apply enabled selection rules in order and return deduplicated style_table + geometry."""
    from render_atoms import core as rm

    n_atoms = len(atoms)
    is_boundary_arr = (
        [bool(v) for v in is_boundary]
        if is_boundary is not None and len(is_boundary) == n_atoms
        else [i >= n_home for i in range(n_atoms)]
    )
    symbols = [a["symbol"] for a in atoms]
    if ctx is None:
        positions = [a["pos"] for a in atoms]
        ctx = build_selection_context(symbols, positions, home_indices, bonds, n_home, non_metals)

    base_rep = rm._resolve_representation(base_representation)
    base_mat = rm._resolve_material_preset(base_material)
    base_overrides = dict(base_atom_color_overrides or {})

    # Per-atom resolved style state
    per_atom: list[dict[str, Any]] = [
        {
            "rep": base_rep,
            "mat": base_mat,
            "scheme": base_color_scheme,
            "color": None,  # explicit single color string overriding scheme/atom_color
            "atom_scale": 1.0,
            "bond_scale": 1.0,
            "opacity": 1.0,
            "polyhedron": False,
            "polyhedron_opacity": None,
            "polyhedron_edges": True,
        }
        for _ in range(n_atoms)
    ]

    rule_counts: list[int] = []
    for raw_rule in selections:
        r = _rule_to_dict(raw_rule)
        if not r.get("enabled", True):
            rule_counts.append(0)
            continue
        matched = evaluate_selection(str(r["query"]), ctx)
        rule_counts.append(len(matched))
        for idx in matched:
            st = per_atom[idx]
            if r.get("representation") is not None:
                st["rep"] = _resolve_sel_rep(str(r["representation"]))
            if r.get("material") is not None:
                st["mat"] = rm._resolve_material_preset(str(r["material"]))
            if r.get("color_scheme") is not None:
                st["scheme"] = str(r["color_scheme"]).strip().lower()
                st["color"] = None
            if r.get("color") is not None:
                st["color"] = str(r["color"]).strip()
            if r.get("atom_scale") is not None:
                st["atom_scale"] = float(r["atom_scale"])
            if r.get("bond_scale") is not None:
                st["bond_scale"] = float(r["bond_scale"])
            if r.get("opacity") is not None:
                st["opacity"] = max(0.0, min(1.0, float(r["opacity"])))
            if r.get("polyhedron") is not None:
                st["polyhedron"] = bool(r["polyhedron"])
            if r.get("polyhedron_opacity") is not None:
                st["polyhedron_opacity"] = max(0.0, min(1.0, float(r["polyhedron_opacity"])))
            if r.get("polyhedron_edges") is not None:
                st["polyhedron_edges"] = bool(r["polyhedron_edges"])

    # Cache element style lookups for (sym, scheme, mat, rep, color)
    el_style_cache: dict[tuple[Any, ...], dict[str, Any]] = {}
    style_table: dict[str, dict[str, Any]] = {}
    style_key_to_id: dict[tuple[Any, ...], str] = {}

    atom_style_ids: list[str | None] = [None] * n_atoms
    atom_bond_radii: list[float] = [0.0] * n_atoms
    visible_old_to_new: dict[int, int] = {}
    visible_atoms: list[dict[str, Any]] = []
    max_radius = 0.5
    has_transparency = False

    for i, a in enumerate(atoms):
        st = per_atom[i]
        rep = st["rep"]
        if rep == "hidden":
            continue

        sym = a["symbol"]
        scheme = st["scheme"]
        mat = st["mat"]
        color_spec = st["color"]
        atom_scale = float(st["atom_scale"])
        bond_scale = float(st["bond_scale"])
        opacity = float(st["opacity"])

        cache_k = (sym, scheme, mat, rep, color_spec)
        if cache_k not in el_style_cache:
            overrides = dict(base_overrides)
            if color_spec is not None:
                r_rgb, g_rgb, b_rgb = rm._parse_rgb_color(color_spec)
                overrides[sym] = (
                    rm._srgb_to_linear(r_rgb / 255.0),
                    rm._srgb_to_linear(g_rgb / 255.0),
                    rm._srgb_to_linear(b_rgb / 255.0),
                )
            built = rm._build_element_styles(
                [sym],
                color_scheme=scheme,
                material_preset=mat,
                atom_color_overrides=overrides,
                representation=rep,
            )
            el_style_cache[cache_k] = built[sym]

        base_entry = el_style_cache[cache_k]
        radius = float(base_entry["radius"]) * atom_scale
        bond_rad = rm._representation_bond_radius(rep) * bond_scale
        if opacity < 0.999 or base_entry.get("shader") == "glass":
            has_transparency = True
        if radius > max_radius:
            max_radius = radius

        style_key = (sym, scheme, mat, rep, color_spec, round(atom_scale, 4), round(opacity, 4))
        sid = style_key_to_id.get(style_key)
        if sid is None:
            sid = f"s{len(style_table)}"
            style_key_to_id[style_key] = sid
            entry = dict(base_entry)
            entry["symbol"] = sym
            entry["radius"] = radius
            entry["opacity"] = opacity
            entry["material_preset"] = mat
            entry["representation"] = rep
            entry["base_color"] = list(entry["base_color"])
            entry["svg_color"] = list(entry["svg_color"])
            style_table[sid] = entry

        new_idx = len(visible_atoms)
        visible_old_to_new[i] = new_idx
        atom_style_ids[i] = sid
        atom_bond_radii[i] = bond_rad
        visible_atoms.append({
            "symbol": sym,
            "pos": list(a["pos"]),
            "style_id": sid,
            "home_index": int(home_indices[i]),
            "is_boundary": bool(is_boundary_arr[i]),
        })

    visible_bonds: list[dict[str, Any]] = []
    for b in bonds:
        oi = int(b["i"])
        oj = int(b["j"])
        ni = visible_old_to_new.get(oi)
        nj = visible_old_to_new.get(oj)
        if ni is None or nj is None:
            continue
        ri = atom_bond_radii[oi]
        rj = atom_bond_radii[oj]
        if ri <= 0.0 and rj <= 0.0:
            continue
        visible_bonds.append({
            "i": ni,
            "j": nj,
            "sym_i": b["sym_i"],
            "sym_j": b["sym_j"],
            "style_i": atom_style_ids[oi],
            "style_j": atom_style_ids[oj],
            "rad_i": float(ri),
            "rad_j": float(rj),
        })

    # Build coordination polyhedra around matched central atoms (CN >= 4)
    polyhedra: list[dict[str, Any]] = []
    for i in range(n_atoms):
        st = per_atom[i]
        if not st["polyhedron"]:
            continue
        sym = ctx.symbols[i]
        if sym not in ctx.non_metals:
            ligs = sorted(v for v in ctx.adj[i] if ctx.symbols[v] in ctx.non_metals)
        else:
            ligs = sorted(ctx.adj[i])
        if len(ligs) < 4:
            continue
        mesh = _build_polyhedron_mesh_data(ctx.positions[i], ctx.positions[ligs])
        if mesh is None:
            continue
        if st["polyhedron_opacity"] is not None:
            poly_opacity = float(st["polyhedron_opacity"])
        elif float(st["opacity"]) < 0.999:
            poly_opacity = float(st["opacity"])
        else:
            poly_opacity = 0.45

        scheme = st["scheme"]
        mat = st["mat"]
        color_spec = st["color"]
        cache_k = (sym, scheme, mat, "ball+stick", color_spec)
        if cache_k not in el_style_cache:
            overrides = dict(base_overrides)
            if color_spec is not None:
                r_rgb, g_rgb, b_rgb = rm._parse_rgb_color(color_spec)
                overrides[sym] = (
                    rm._srgb_to_linear(r_rgb / 255.0),
                    rm._srgb_to_linear(g_rgb / 255.0),
                    rm._srgb_to_linear(b_rgb / 255.0),
                )
            built = rm._build_element_styles(
                [sym],
                color_scheme=scheme,
                material_preset=mat,
                atom_color_overrides=overrides,
                representation="ball+stick",
            )
            el_style_cache[cache_k] = built[sym]

        base_entry = el_style_cache[cache_k]
        if poly_opacity < 0.999 or base_entry.get("shader") == "glass":
            has_transparency = True

        poly_key = (sym, scheme, mat, "polyhedron", color_spec, 1.0, round(poly_opacity, 4))
        poly_sid = style_key_to_id.get(poly_key)
        if poly_sid is None:
            poly_sid = f"s{len(style_table)}"
            style_key_to_id[poly_key] = poly_sid
            entry = dict(base_entry)
            entry["symbol"] = sym
            entry["opacity"] = poly_opacity
            entry["material_preset"] = mat
            entry["representation"] = "polyhedron"
            entry["base_color"] = list(entry["base_color"])
            entry["svg_color"] = list(entry["svg_color"])
            style_table[poly_sid] = entry

        show_edges = bool(st["polyhedron_edges"])
        polyhedra.append({
            "center_index": i,
            "symbol": sym,
            "style_id": poly_sid,
            "vertices": mesh["vertices"],
            "faces": mesh["faces"],
            "edges": mesh["edges"] if show_edges else [],
            "opacity": float(poly_opacity),
            "show_edges": show_edges,
        })

    return {
        "style_table": style_table,
        "atoms": visible_atoms,
        "bonds": visible_bonds,
        "polyhedra": polyhedra,
        "max_radius": float(max_radius),
        "has_transparency": has_transparency,
        "rule_counts": rule_counts,
        "context": ctx,
    }
