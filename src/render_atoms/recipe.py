"""Editable Scene Recipe Tape engine for render_atoms.

Provides:
- Strict allowlisted scene-patch validation (validate_recipe_patch)
- Local deterministic NL-to-patch compiler + external CLI/API fallback (compile_recipe_instruction)
- Pure deterministic recipe evaluator (evaluate_recipe)
- Human-readable patch summary formatting (format_patch_summary)
- YAML/JSON recipe tape persistence (save_recipe_file / load_recipe_file)
"""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import Any, Optional

ALLOWED_RENDER_CONFIG_KEYS: frozenset[str] = frozenset({
    "representation",
    "color_scheme",
    "material",
    "bg_color",
    "atom_color",
    "projection",
    "zoom",
    "rx",
    "ry",
    "rz",
    "translate",
    "view_dir",
    "unit_cell",
    "boundary",
    "bond_scale",
    "repeat",
    "light_preset",
    "light_energy",
    "light_azimuth",
    "light_elevation",
    "light_size",
    "exposure",
    "env_strength",
    "shadows",
    "width",
    "height",
    "samples",
    "output",
    "svg_out",
    "svg_only",
    "frame",
    "fps",
    "save_frames",
})

ALLOWED_CONVENIENCE_KEYS: frozenset[str] = frozenset({
    "preset",
    "orientation",
    "selections_append",
    "selections_clear",
    "structure_ops_append",
    "structure_ops_clear",
})

ALLOWED_PATCH_KEYS: frozenset[str] = ALLOWED_RENDER_CONFIG_KEYS | ALLOWED_CONVENIENCE_KEYS

_TUPLE3_KEYS = ("translate", "view_dir", "repeat")

_RECIPE_STEP_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "intent": {"type": "string"},
        "patch": {"type": "object"},
    },
    "required": ["patch"],
}

_PRESET_NAMES_RE = (
    r"publication-4k|publication|pub-4k|pub|print-4k|print|paper|journal|"
    r"screen-4k|screen|4k|uhd|display|slides?|cover-4k|cover|dramatic|minimal|clean"
)

_LIGHT_PRESET_NAMES_RE = (
    r"studio|dramatic|soft|diffuse|even|screen|publication|pub|paper|rim|flat|bright|overhead|vesta|matte|matt|contrast"
)


def _to_tuple3(val: Any, key: str, cast: type = float) -> tuple[Any, Any, Any]:
    if isinstance(val, (list, tuple)) and len(val) == 3:
        try:
            return (cast(val[0]), cast(val[1]), cast(val[2]))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Patch field {key!r} must contain 3 numeric values.") from exc
    raise ValueError(f"Patch field {key!r} must be a 3-element list or tuple.")


def _validate_selection_rule(raw_rule: Any) -> dict[str, Any]:
    from render_atoms import core

    if not isinstance(raw_rule, dict):
        raise ValueError(f"selections_append entries must be dicts, got {type(raw_rule).__name__}.")
    rule = core.SelectionRule.model_validate(raw_rule)
    return rule.model_dump(exclude_none=True)


def validate_recipe_patch(patch: Any) -> dict[str, Any]:
    """Validate and normalize a single scene recipe patch dict.

    Leaves ``"orientation"`` unexpanded so :func:`evaluate_recipe` computes
    cell-aware Euler angles whenever a structure unit cell is available.
    """
    from render_atoms import core

    if not isinstance(patch, dict):
        raise ValueError(f"Recipe patch must be a JSON object/dict, got {type(patch).__name__}.")

    unknown = sorted(set(patch.keys()) - ALLOWED_PATCH_KEYS)
    if unknown:
        raise ValueError(
            f"Unsupported recipe patch key(s): {', '.join(unknown)}. "
            f"Allowed keys: {', '.join(sorted(ALLOWED_PATCH_KEYS))}."
        )

    cleaned: dict[str, Any] = {}
    probe: dict[str, Any] = {}

    # Convenience keys first (preset expands into probe only for validation,
    # while keeping preset in cleaned if caller wants preset semantics, OR wait:
    # keeping preset in cleaned lets evaluate_recipe expand it before explicit overrides).
    if "preset" in patch and patch["preset"] is not None:
        preset_key = core._resolve_scene_preset(str(patch["preset"]))
        cleaned["preset"] = preset_key
        probe.update(core.SCENE_PRESETS[preset_key])

    if "orientation" in patch and patch["orientation"] is not None:
        orient_key = core._resolve_orientation(str(patch["orientation"]))
        cleaned["orientation"] = orient_key
        # Deliberately omit "orientation" from probe so RenderConfig validates
        # without freezing Cartesian Euler angles.

    if "selections_clear" in patch and patch["selections_clear"] is not None:
        if not isinstance(patch["selections_clear"], bool):
            raise ValueError("Patch field 'selections_clear' must be a boolean.")
        cleaned["selections_clear"] = patch["selections_clear"]

    if "selections_append" in patch and patch["selections_append"] is not None:
        raw_sels = patch["selections_append"]
        if not isinstance(raw_sels, list):
            raise ValueError("Patch field 'selections_append' must be a list of rule dicts.")
        cleaned["selections_append"] = [_validate_selection_rule(r) for r in raw_sels]

    if "structure_ops_clear" in patch and patch["structure_ops_clear"] is not None:
        if not isinstance(patch["structure_ops_clear"], bool):
            raise ValueError("Patch field 'structure_ops_clear' must be a boolean.")
        cleaned["structure_ops_clear"] = patch["structure_ops_clear"]

    if "structure_ops_append" in patch and patch["structure_ops_append"] is not None:
        raw_ops = patch["structure_ops_append"]
        if not isinstance(raw_ops, list):
            raise ValueError("Patch field 'structure_ops_append' must be a list of StructureOp dicts.")
        validated_ops: list[dict[str, Any]] = []
        for raw_op in raw_ops:
            if not isinstance(raw_op, dict):
                raise ValueError(
                    f"structure_ops_append entries must be dicts, got {type(raw_op).__name__}."
                )
            op_obj = core.StructureOp.model_validate(raw_op)
            validated_ops.append(op_obj.model_dump(mode="json", exclude_none=True))
        cleaned["structure_ops_append"] = validated_ops

    # RenderConfig keys
    for key, val in patch.items():
        if key in ALLOWED_CONVENIENCE_KEYS:
            continue
        if key in _TUPLE3_KEYS:
            if val is None and key == "repeat":
                cleaned[key] = None
                probe[key] = None
            else:
                cast = int if key == "repeat" else float
                tup = _to_tuple3(val, key, cast=cast)
                cleaned[key] = list(tup)
                probe[key] = tup
        elif key == "atom_color":
            if not isinstance(val, dict):
                raise ValueError("Patch field 'atom_color' must be a dict mapping element -> color.")
            norm_colors = {str(k).strip().capitalize(): str(v).strip() for k, v in val.items()}
            cleaned[key] = norm_colors
            probe[key] = norm_colors
        else:
            cleaned[key] = val
            probe[key] = val

    # Validate field types/values via a probe RenderConfig (without orientation)
    core.RenderConfig.model_validate(probe)
    return cleaned


def _split_instruction_clauses(instruction: str) -> list[str]:
    """Split a multi-clause instruction on ';', ',', and 'and then' without breaking numbers/coords."""
    parts = re.split(
        r"\s*(?:;|\band\s+then\b|(?<![\d.])\s*,|,(?!\s*[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?(?!(?:\d|\.\d|/\d|[eE][+-]?\d|\s*(?:samples?|spp)\b|[kpKP]\b|\s*[x×]\s*\d))))\s*",
        instruction.strip(),
        flags=re.IGNORECASE,
    )
    return [p.strip() for p in parts if p.strip()]


def _parse_local_recipe_clause(
    clause: str,
    base_translate: tuple[float, float, float],
) -> tuple[dict[str, Any], tuple[float, float, float]]:
    """Parse one deterministic clause into (patch_fragment, updated_translate).

    Raises ``ValueError`` if the clause is not recognized locally.
    """
    from render_atoms import core

    text = clause.strip()
    low = text.lower()
    # Strip trailing punctuation
    low_clean = re.sub(r"[.!]+$", "", low).strip()

    # 1. Reset translation
    if re.fullmatch(r"(?:reset|clear|zero)\s+translat(?:e|ion)|center\s+(?:view|camera|structure)", low_clean):
        return ({"translate": [0.0, 0.0, 0.0]}, (0.0, 0.0, 0.0))

    # 2. Explicit absolute translate TX TY TZ
    m = re.fullmatch(
        r"translate\s+(?:to\s+)?(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)",
        low_clean,
    )
    if m:
        t = (float(m.group(1)), float(m.group(2)), float(m.group(3)))
        return ({"translate": list(t)}, t)

    # 3. Relative directional shift/move
    m = re.fullmatch(
        r"(?:shift|move|pan|nudge)\s+(left|right|up|down|in|closer|out|back|away)\s+(?:by\s+)?(-?\d+(?:\.\d+)?)",
        low_clean,
    )
    if m:
        direction = m.group(1)
        amt = float(m.group(2))
        dx, dy, dz = 0.0, 0.0, 0.0
        if direction == "right":
            dx = amt
        elif direction == "left":
            dx = -amt
        elif direction == "up":
            dy = amt
        elif direction == "down":
            dy = -amt
        elif direction in ("in", "closer"):
            dz = amt
        elif direction in ("out", "back", "away"):
            dz = -amt
        new_t = (
            round(base_translate[0] + dx, 6),
            round(base_translate[1] + dy, 6),
            round(base_translate[2] + dz, 6),
        )
        return ({"translate": list(new_t)}, new_t)

    # 4. Orientation along crystallographic axes
    m = re.fullmatch(
        r"(?:look\s+(?:down|along)|view\s+(?:down|along)|orient(?:ation)?(?:\s+along)?|along)\s+(?:the\s+)?(a\*|b\*|c\*|a|b|c|3/4)(?:\s+axis)?",
        low_clean,
    )
    if m:
        orient = core._resolve_orientation(m.group(1))
        return ({"orientation": orient}, base_translate)

    if re.fullmatch(r"(?:standard|default|3/4)\s+(?:view|orientation)", low_clean):
        return ({"orientation": "3/4"}, base_translate)

    # 5. Scene presets
    m = re.fullmatch(rf"(?:set\s+)?(?:scene\s+)?preset\s+({_PRESET_NAMES_RE})", low_clean)
    if m:
        return ({"preset": core._resolve_scene_preset(m.group(1))}, base_translate)
    m = re.fullmatch(rf"({_PRESET_NAMES_RE})\s+(?:scene|preset|mode|look)", low_clean)
    if m:
        return ({"preset": core._resolve_scene_preset(m.group(1))}, base_translate)
    if re.fullmatch(r"4k|uhd", low_clean):
        return ({"width": 3840, "height": 2160}, base_translate)
    if re.fullmatch(r"1080p|full\s*hd", low_clean):
        return ({"width": 1920, "height": 1080}, base_translate)

    # 6. Explicit WxH resolution & samples
    m = re.fullmatch(r"(?:resolution\s+)?(\d{3,5})\s*[x×]\s*(\d{3,5})", low_clean)
    if m:
        return ({"width": int(m.group(1)), "height": int(m.group(2))}, base_translate)

    m = re.fullmatch(r"(\d+)\s*(?:samples?|spp)", low_clean)
    if m:
        return ({"samples": int(m.group(1))}, base_translate)

    # 7. Lighting presets / shadows / exposure
    m = re.fullmatch(rf"({_LIGHT_PRESET_NAMES_RE})\s+lights?(?:ing)?", low_clean)
    if m:
        raw_lp = "soft" if m.group(1) in ("matt", "matte") else m.group(1)
        return ({"light_preset": core._resolve_light_preset(raw_lp)}, base_translate)
    m = re.fullmatch(rf"(?:light(?:ing)?(?:\s+preset)?)\s+({_LIGHT_PRESET_NAMES_RE})", low_clean)
    if m:
        raw_lp = "soft" if m.group(1) in ("matt", "matte") else m.group(1)
        return ({"light_preset": core._resolve_light_preset(raw_lp)}, base_translate)

    m = re.fullmatch(r"shadows?\s+(on|off|true|false|enabled?|disabled?)", low_clean)
    if m:
        on = m.group(1) in ("on", "true", "enable", "enabled")
        return ({"shadows": on}, base_translate)
    if re.fullmatch(r"(?:no|hide|disable)\s+shadows?", low_clean):
        return ({"shadows": False}, base_translate)
    if re.fullmatch(r"(?:show|enable)\s+shadows?", low_clean):
        return ({"shadows": True}, base_translate)

    m = re.fullmatch(r"exposure\s+(-?\d+(?:\.\d+)?)", low_clean)
    if m:
        return ({"exposure": float(m.group(1))}, base_translate)

    # 8. Projection & zoom
    if re.fullmatch(r"(?:ortho|orthographic)(?:\s+(?:camera|projection|view))?", low_clean):
        return ({"projection": "orthographic"}, base_translate)
    if re.fullmatch(r"(?:persp|perspective)(?:\s+(?:camera|projection|view))?", low_clean):
        return ({"projection": "perspective"}, base_translate)
    m = re.fullmatch(r"zoom\s+(?:to\s+)?(\d+(?:\.\d+)?)", low_clean)
    if m:
        return ({"zoom": float(m.group(1))}, base_translate)

    # 9. Unit cell visibility
    if re.fullmatch(r"(?:hide|no|remove|disable)\s+(?:the\s+)?(?:unit\s+)?cell", low_clean):
        return ({"unit_cell": False}, base_translate)
    if re.fullmatch(r"(?:show|enable|display)\s+(?:the\s+)?(?:unit\s+)?cell", low_clean):
        return ({"unit_cell": True}, base_translate)
    m = re.fullmatch(r"(?:unit\s+)?cell\s+(on|off)", low_clean)
    if m:
        return ({"unit_cell": m.group(1) == "on"}, base_translate)

    # 10. Background / representation / color scheme / material
    m = re.fullmatch(
        r"(?:representation|rep|style)\s+(ball\+stick|ball\+wire|stick|licorice|wire|wireframe|cpk|vdw|spacefill|covalent)",
        low_clean,
    )
    if m:
        return ({"representation": core._resolve_representation(m.group(1))}, base_translate)

    m = re.fullmatch(r"(white|black|studio|transparent|#[0-9a-f]{6})\s+(?:bg|background)", low_clean)
    if m:
        return ({"bg_color": m.group(1)}, base_translate)
    m = re.fullmatch(r"(?:bg|background)\s+(white|black|studio|transparent|#[0-9a-f]{6})", low_clean)
    if m:
        return ({"bg_color": m.group(1)}, base_translate)

    m = re.fullmatch(r"(?:colou?r\s+)?scheme\s+(studio|jmol|vesta|cpk|vmd|pymol|pastel)", low_clean)
    if m:
        return ({"color_scheme": m.group(1)}, base_translate)

    m = re.fullmatch(r"material\s+(shiny|matte|satin|plastic|metal|metallic|glass|glossy)", low_clean)
    if m:
        return ({"material": core._resolve_material_preset(m.group(1))}, base_translate)

    # 11. Clear selections
    if re.fullmatch(r"(?:clear|remove|reset|delete)\s+(?:all\s+)?selections?(?:\s+rules?)?", low_clean):
        return ({"selections_clear": True}, base_translate)

    # 11b. Structure editing ops (preserve original case for species/paths)
    text_clean = re.sub(r"[.!]+$", "", text).strip()

    if re.fullmatch(r"(?:clear|reset|remove|delete)\s+(?:all\s+)?(?:structure\s+)?(?:edits?|ops?)", low_clean):
        return ({"structure_ops_clear": True}, base_translate)

    _skip_delete_endings = (
        "unit cell", "cell", "shadows", "shadow",
        "selections", "selection rules", "structure edits", "structure ops",
    )
    if not low_clean.endswith(_skip_delete_endings) and not any(
        tok in low_clean for tok in ("polyhedr", "octahedr", "tetrahedr")
    ):
        m = re.fullmatch(r"(?:delete|remove)\s+(?:atoms?\s+(?!\d))?(.+)", text_clean, re.IGNORECASE)
        if m:
            q_str = m.group(1).strip()
            return ({"structure_ops_append": [{"op": "delete", "query": q_str}]}, base_translate)

    m = re.fullmatch(
        r"(?:substitute|replace|transform|transmute)\s+(.+?)\s+(?:with|to|into|->)\s+([A-Za-z0-9_\-]+)",
        text_clean,
        re.IGNORECASE,
    )
    if m:
        from render_atoms.structure_edit import (
            _GROUP_ALIASES,
            BUILTIN_FUNCTIONAL_GROUPS,
            resolve_element_or_name,
            resolve_functional_group,
        )

        q_str = m.group(1).strip()
        raw_target = m.group(2).strip()
        if raw_target.startswith("-"):
            canon = resolve_functional_group(raw_target)
            if canon is None:
                raise ValueError(f"Unknown functional group: {raw_target!r}")
            return (
                {"structure_ops_append": [{"op": "replace_group", "query": q_str, "group": canon}]},
                base_translate,
            )
        if raw_target == "Cn":
            return (
                {"structure_ops_append": [{"op": "substitute", "query": q_str, "element": "Cn"}]},
                base_translate,
            )
        canon = resolve_functional_group(raw_target)
        if canon is not None and (
            len(BUILTIN_FUNCTIONAL_GROUPS[canon]) > 1
            or raw_target.lower() in _GROUP_ALIASES
        ):
            return (
                {"structure_ops_append": [{"op": "replace_group", "query": q_str, "group": canon}]},
                base_translate,
            )
        el_norm = resolve_element_or_name(raw_target)
        if el_norm is not None:
            return (
                {"structure_ops_append": [{"op": "substitute", "query": q_str, "element": el_norm}]},
                base_translate,
            )
        raise ValueError(f"Unrecognized replacement element or functional group: {raw_target!r}")

    _fnum = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
    m = re.fullmatch(
        rf"add\s+(?:(atom|molecule|mol)\s+)?([A-Za-z0-9._/\-]+)(\s+(?:atom|molecule|mol))?\s+at\s+"
        rf"({_fnum})\s*,?\s*({_fnum})\s*,?\s*({_fnum})"
        rf"(?:\s+(frac|fractional|cart|cartesian))?",
        text_clean,
        re.IGNORECASE,
    )
    if m:
        explicit_kind = (m.group(1) or "").lower()
        token = m.group(2)
        trailing_kind = (m.group(3) or "").strip().lower()
        pos = [float(m.group(4)), float(m.group(5)), float(m.group(6))]
        mode_raw = (m.group(7) or "").lower()
        coord_mode = "fractional" if mode_raw.startswith("frac") else "cartesian"

        if explicit_kind == "atom" or trailing_kind == "atom":
            is_atom = True
        elif explicit_kind in ("molecule", "mol") or trailing_kind in ("molecule", "mol"):
            is_atom = False
        else:
            from ase.data import atomic_numbers

            # Exact-case check: Co -> atom, CO/NO/HF/CS/H2O -> molecule
            is_atom = token in atomic_numbers and int(atomic_numbers[token]) > 0

        if is_atom:
            from render_atoms.structure_edit import validate_element_symbol

            el_norm = validate_element_symbol(token)
            return (
                {"structure_ops_append": [{"op": "add_atom", "element": el_norm, "position": pos, "coord_mode": coord_mode}]},
                base_translate,
            )
        return (
            {"structure_ops_append": [{"op": "add_molecule", "molecule": token, "position": pos, "coord_mode": coord_mode}]},
            base_translate,
        )

    # 12. Fallback to local selection NL parser -> selections_append
    from render_atoms.selections import _parse_local_nl

    rules = _parse_local_nl(text)
    if rules:
        return ({"selections_append": rules}, base_translate)

    raise ValueError(f"Unrecognized recipe clause: {text!r}")


def _compile_local_recipe(
    instruction: str,
    current_cfg: Any,
) -> dict[str, Any]:
    """Deterministically compile all clauses of an instruction into a single patch."""
    clauses = _split_instruction_clauses(instruction)
    if not clauses:
        raise ValueError("Recipe instruction is empty.")

    merged: dict[str, Any] = {}
    running_translate = tuple(float(v) for v in current_cfg.translate)

    for clause in clauses:
        frag, running_translate = _parse_local_recipe_clause(clause, running_translate)
        for key, val in frag.items():
            if key == "selections_append":
                existing = list(merged.get("selections_append", []))
                existing.extend(val)
                merged["selections_append"] = existing
            elif key == "structure_ops_clear" and val:
                merged.pop("structure_ops_append", None)
                merged["structure_ops_clear"] = True
            elif key == "structure_ops_append":
                existing_ops = list(merged.get("structure_ops_append", []))
                existing_ops.extend(val)
                merged["structure_ops_append"] = existing_ops
            elif key == "atom_color":
                existing_ac = dict(merged.get("atom_color", {}))
                existing_ac.update(val)
                merged["atom_color"] = existing_ac
            else:
                merged[key] = val

    return validate_recipe_patch(merged)


def _build_recipe_llm_prompt(
    instruction: str,
    current_cfg: Any,
    ctx: Any = None,
    atoms: Any = None,
    bond_scale: float = 1.20,
) -> str:
    cfg_summary = {
        "representation": current_cfg.representation,
        "color_scheme": current_cfg.color_scheme,
        "material": current_cfg.material,
        "bg_color": current_cfg.bg_color,
        "projection": current_cfg.projection,
        "zoom": current_cfg.zoom,
        "translate": list(current_cfg.translate),
        "unit_cell": current_cfg.unit_cell,
        "light_preset": current_cfg.light_preset,
        "shadows": current_cfg.shadows,
        "width": current_cfg.width,
        "height": current_cfg.height,
        "samples": current_cfg.samples,
    }
    ctx_line = ""
    if atoms is not None:
        from render_atoms.structure_edit import build_structure_topology_summary

        ctx_line = f"Structure topology:\n{build_structure_topology_summary(atoms, ctx=ctx, bond_scale=bond_scale)}\n"
    elif ctx is not None:
        try:
            els = ", ".join(ctx.unique_elements())
            forms = ", ".join(f"{f} (x{c})" for f, c in sorted(ctx.unique_formulas().items())[:20])
            ctx_line = f"Structure context: atoms={ctx.n_atoms} (home={ctx.n_home}); elements={els}; formulas={forms}.\n"
        except Exception:
            pass
    return (
        "Convert the following render_atoms scene editing instruction into ONE JSON object "
        "matching this exact shape: {\"intent\": \"short label\", \"patch\": { ... }}.\n"
        f"Allowed patch keys ONLY: {', '.join(sorted(ALLOWED_PATCH_KEYS))}.\n"
        "Use \"orientation\" for crystal axes (3/4, a, b, c, a*, b*, c*).\n"
        "Use \"preset\" for scene presets (screen, screen-4k, publication, publication-4k, cover, minimal).\n"
        "Use \"selections_append\" (list of SelectionRule objects with \"query\") for per-group styling or MOF polyhedra.\n"
        "Use \"selections_clear\": true to clear existing selection rules before appending.\n"
        "Use \"structure_ops_append\" (list of StructureOp objects with \"op\" in delete|substitute|replace_group|add_atom|add_molecule) for home-cell structure edits.\n"
        "For replace_group: {\"op\": \"replace_group\", \"query\": \"<DSL>\", \"group\": \"NH2|OH|CH3|NO2|COOH|CN|CHO|OCH3|CF3|SH|SO3H|F|Cl|Br|I\", \"dihedral_deg\": 0.0} (terminal CN=1 atom only).\n"
        "Use \"structure_ops_clear\": true to clear existing structure edit ops before appending.\n"
        "Use \"translate\": [tx, ty, tz] as absolute coordinates (right=+X, left=-X, up=+Y, down=-Y, in=+Z, out=-Z).\n"
        f"Current config: {json.dumps(cfg_summary)}\n"
        f"{ctx_line}"
        f"Instruction: {instruction}\n"
        "Return ONLY valid JSON."
    )


def _invoke_recipe_external_backend(
    instruction: str,
    current_cfg: Any,
    ctx: Any = None,
    backend: Optional[str] = None,
    atoms: Any = None,
    runtime_creds: dict[str, str] | None = None,
) -> tuple[dict[str, Any], str, str]:
    from render_atoms import selections

    norm_backend = selections._normalize_backend_name(backend, runtime_creds=runtime_creds)
    prompt = _build_recipe_llm_prompt(
        instruction,
        current_cfg,
        ctx=ctx,
        atoms=atoms,
        bond_scale=float(getattr(current_cfg, "bond_scale", 1.20)),
    )

    candidates: list[str]
    call_creds: dict[str, str] | None
    if norm_backend == "auto":
        detected = [
            b["id"]
            for b in selections.detect_agent_backends()
            if b.get("available") and b.get("id") not in ("auto", "local")
        ]
        if not detected:
            hint = ""
            if ((runtime_creds or {}).get("api_key") or "").strip():
                hint = (
                    " Select a provider backend (e.g. anthropic-api, openai-api, gemini-api) "
                    "to use your in-memory API key."
                )
            raise ValueError(f"No external agent/LLM backend detected.{hint}")
        candidates = detected
        call_creds = None
    elif norm_backend == "local":
        raise ValueError("External backend disabled (backend='local').")
    else:
        candidates = [norm_backend]
        call_creds = runtime_creds

    last_err: Exception | None = None
    for cand in candidates:
        try:
            if cand in ("agy", "gemini-cli", "claude-cli", "codex-cli", "custom-cmd"):
                raw_obj = selections._call_cli_agent(
                    cand,
                    prompt,
                    json_schema=_RECIPE_STEP_JSON_SCHEMA,
                    expected_key="patch",
                    runtime_creds=call_creds,
                )
            else:
                raw_obj = selections._call_api_backend(
                    cand,
                    prompt,
                    expected_key="patch",
                    runtime_creds=call_creds,
                )
            patch = validate_recipe_patch(raw_obj["patch"])
            intent = str(raw_obj.get("intent") or instruction).strip()
            return (patch, intent, cand)
        except Exception as exc:
            last_err = exc
    raise ValueError(f"Recipe agent backend failed: {last_err}")


def compile_recipe_instruction(
    instruction: str,
    current_cfg: Any,
    ctx: Any = None,
    backend: Optional[str] = None,
    allow_llm: bool = True,
    atoms: Any = None,
    runtime_creds: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Compile a natural-language instruction into a validated recipe step.

    Tries deterministic local parsing first (all-or-nothing across clauses).
    If local parsing fails and ``allow_llm=True``, falls back on the whole
    instruction to the selected external CLI/API backend.
    """
    from render_atoms import selections

    text = str(instruction).strip()
    if not text:
        raise ValueError("Recipe instruction is empty.")

    chosen = selections._normalize_backend_name(backend, runtime_creds=runtime_creds)
    if chosen in ("auto", "local"):
        try:
            patch = _compile_local_recipe(text, current_cfg)
            step = {
                "id": f"s{uuid.uuid4().hex[:6]}",
                "intent": text,
                "enabled": True,
                "source": "local",
                "patch": patch,
            }
            return {"step": step, "source": "local"}
        except ValueError as local_err:
            if chosen == "local" or not allow_llm:
                raise local_err

    if not allow_llm:
        raise ValueError(f"External agent backend {chosen!r} disabled (allow_llm=False).")

    patch, intent, used_backend = _invoke_recipe_external_backend(
        text,
        current_cfg,
        ctx=ctx,
        backend=chosen,
        atoms=atoms,
        runtime_creds=runtime_creds,
    )
    step = {
        "id": f"s{uuid.uuid4().hex[:6]}",
        "intent": intent,
        "enabled": True,
        "source": used_backend,
        "patch": patch,
    }
    return {"step": step, "source": used_backend}


def evaluate_recipe(
    base_cfg: Any,
    steps: list[dict[str, Any]],
    cell: Any = None,
) -> Any:
    """Purely fold enabled recipe steps onto ``base_cfg`` and return a new RenderConfig."""
    from render_atoms import core

    state: dict[str, Any] = base_cfg.model_dump()

    for raw_step in steps:
        if not isinstance(raw_step, dict):
            continue
        if not raw_step.get("enabled", True):
            continue
        patch = validate_recipe_patch(raw_step.get("patch", {}))

        # 1. Expand preset first so explicit keys in same patch override it
        if "preset" in patch:
            preset_vals = core.SCENE_PRESETS[patch["preset"]]
            state.update(preset_vals)

        # 2. Apply orientation via cell-aware Euler angles (resetting rotate & view_dir)
        if "orientation" in patch:
            orient_key = patch["orientation"]
            rx, ry, rz = core._compute_orientation_euler(cell, orient_key)
            state["rx"] = rx
            state["ry"] = ry
            state["rz"] = rz
            state["rotate"] = (0.0, 0.0, 0.0)
            state["view_dir"] = (0.0, 0.0, 1.0)

        # 3. Apply regular RenderConfig keys
        for key, val in patch.items():
            if key in ALLOWED_CONVENIENCE_KEYS:
                continue
            if key == "atom_color":
                merged_ac = dict(state.get("atom_color") or {})
                merged_ac.update(val)
                state["atom_color"] = merged_ac
            elif key in _TUPLE3_KEYS and val is not None:
                cast = int if key == "repeat" else float
                state[key] = _to_tuple3(val, key, cast=cast)
            else:
                state[key] = val

        # 4. Apply selections_clear BEFORE selections_append
        if patch.get("selections_clear"):
            state["selections"] = []
        if "selections_append" in patch:
            existing_sels = list(state.get("selections") or [])
            existing_sels.extend(patch["selections_append"])
            state["selections"] = existing_sels

        # 5. Apply structure_ops_clear BEFORE structure_ops_append
        if patch.get("structure_ops_clear"):
            state["structure_ops"] = []
        if "structure_ops_append" in patch:
            existing_ops = list(state.get("structure_ops") or [])
            existing_ops.extend(patch["structure_ops_append"])
            state["structure_ops"] = existing_ops

    return core.RenderConfig.model_validate(state)


def format_patch_summary(patch: dict[str, Any]) -> str:
    """Format a compact single-line summary of a recipe patch dict."""
    if not isinstance(patch, dict) or not patch:
        return "(empty patch)"
    parts: list[str] = []
    if "preset" in patch:
        parts.append(f"preset={patch['preset']}")
    if "orientation" in patch:
        parts.append(f"view={patch['orientation']}")
    if "translate" in patch and patch["translate"] is not None:
        tx, ty, tz = patch["translate"]
        parts.append(f"shift=({tx:g},{ty:g},{tz:g})")
    if "light_preset" in patch:
        parts.append(f"light={patch['light_preset']}")
    if "shadows" in patch:
        parts.append(f"shadows={'on' if patch['shadows'] else 'off'}")
    if "width" in patch and "height" in patch:
        parts.append(f"{patch['width']}×{patch['height']}")
    if "samples" in patch:
        parts.append(f"{patch['samples']}spp")
    if "projection" in patch:
        parts.append(str(patch["projection"]))
    if "unit_cell" in patch:
        parts.append(f"cell={'on' if patch['unit_cell'] else 'off'}")
    if patch.get("selections_clear"):
        parts.append("clear-sel")
    if "selections_append" in patch:
        n = len(patch["selections_append"])
        parts.append(f"+{n} rule{'s' if n != 1 else ''}")
    if patch.get("structure_ops_clear"):
        parts.append("clear-edits")
    if "structure_ops_append" in patch:
        n = len(patch["structure_ops_append"])
        parts.append(f"+{n} edit{'s' if n != 1 else ''}")
    shown = {
        "preset", "orientation", "translate", "light_preset", "shadows",
        "width", "height", "samples", "projection", "unit_cell",
        "selections_clear", "selections_append",
        "structure_ops_clear", "structure_ops_append",
    }
    for key, val in patch.items():
        if key not in shown:
            parts.append(f"{key}={val}")
    return " · ".join(parts)


def save_recipe_file(
    steps: list[dict[str, Any]],
    path: str | Path,
    base_config: Optional[dict[str, Any]] = None,
) -> Path:
    """Save a recipe tape to YAML (.yaml/.yml) or JSON (.json)."""
    from render_atoms import core

    dest = Path(path)
    payload: dict[str, Any] = {
        "version": 1,
        "steps": steps,
    }
    if base_config is not None:
        payload["base_config"] = base_config

    dest.parent.mkdir(parents=True, exist_ok=True)
    suffix = dest.suffix.lower()
    if suffix in (".yaml", ".yml"):
        if core.yaml is None:
            raise RuntimeError("PyYAML is required to save YAML recipe files.")
        dest.write_text(core.yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    elif suffix == ".json":
        dest.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    else:
        raise ValueError(f"Unsupported recipe file extension {suffix!r}. Use .yaml, .yml, or .json.")
    return dest


def load_recipe_file(path: str | Path) -> dict[str, Any]:
    """Load a recipe tape from YAML or JSON.

    Accepts either ``{"version": 1, "base_config": ..., "steps": [...]}``
    or a bare JSON/YAML list of step dicts.
    """
    from render_atoms import core

    src = Path(path)
    if not src.exists():
        raise FileNotFoundError(f"Recipe file not found: {src}")

    raw_text = src.read_text(encoding="utf-8")
    suffix = src.suffix.lower()
    if suffix in (".yaml", ".yml"):
        if core.yaml is None:
            raise RuntimeError("PyYAML is required to load YAML recipe files.")
        data = core.yaml.safe_load(raw_text)
    elif suffix == ".json":
        data = json.loads(raw_text)
    else:
        raise ValueError(f"Unsupported recipe file extension {suffix!r}. Use .yaml, .yml, or .json.")

    base_config: Optional[dict[str, Any]] = None
    if isinstance(data, list):
        raw_steps = data
    elif isinstance(data, dict):
        base_config = data.get("base_config")
        if base_config is not None and not isinstance(base_config, dict):
            raise ValueError("Recipe 'base_config' must be a dict.")
        raw_steps = data.get("steps", [])
    else:
        raise ValueError("Recipe file must contain a mapping with 'steps' or a list of step dicts.")

    if not isinstance(raw_steps, list):
        raise ValueError("Recipe 'steps' must be a list.")

    steps: list[dict[str, Any]] = []
    for idx, rs in enumerate(raw_steps):
        if not isinstance(rs, dict):
            raise ValueError(f"Recipe step #{idx + 1} must be a dict.")
        patch = validate_recipe_patch(rs.get("patch", {}))
        steps.append({
            "id": str(rs.get("id") or f"s{uuid.uuid4().hex[:6]}"),
            "intent": str(rs.get("intent") or format_patch_summary(patch)),
            "enabled": bool(rs.get("enabled", True)),
            "source": str(rs.get("source") or "file"),
            "patch": patch,
        })

    return {"base_config": base_config, "steps": steps}
