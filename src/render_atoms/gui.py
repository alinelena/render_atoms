#!/usr/bin/env python3
"""Qt 6 / QML desktop GUI for render_atoms.py.

Usage:
  render-atoms-gui [structure_file]
  render-atoms --gui [options]
"""

from __future__ import annotations

import json
import math
import os
import re
import shlex
import signal
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Optional

import numpy as np

try:
    from PySide6.QtCore import Property, QObject, QProcess, QProcessEnvironment, QThread, QTimer, QUrl, Signal, Slot
    from PySide6.QtGui import QColor, QGuiApplication, QPalette
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuickControls2 import QQuickStyle
except ImportError as exc:  # pragma: no cover
    raise SystemExit(
        "The render-atoms GUI needs the optional 'gui' extra (PySide6 + VTK).\n"
        "  In the project:   uv sync --extra gui\n"
        "  As a tool:        uv tool install 'render-atoms[gui]'"
    ) from exc

from . import core as rm
from .vtk_preview import VTK_AVAILABLE, VtkImageProvider, VtkStructureRenderer

PKG_DIR = Path(__file__).resolve().parent
QML_FILE = PKG_DIR / "gui.qml"


def _user_gui_config_path() -> Path:
    override = os.environ.get("RENDER_ATOMS_GUI_CONFIG", "").strip()
    if override:
        return Path(override).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    base = Path(xdg).expanduser() if xdg else (Path.home() / ".config")
    return base / "render_atoms" / "config.json"


def _load_user_gui_config() -> dict[str, Any]:
    path = _user_gui_config_path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save_user_gui_config(updates: dict[str, Any]) -> None:
    path = _user_gui_config_path()
    data = _load_user_gui_config()
    data.update(updates)
    tmp_path: Optional[Path] = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".config_", suffix=".tmp", dir=str(path.parent))
        tmp_path = Path(tmp_name)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
            fh.write("\n")
        os.replace(tmp_path, path)
    except OSError:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass


def _parse_optional_float(value: str, label: str) -> Optional[float]:
    s = value.strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError as exc:
        raise ValueError(f"{label} must be a number (got {value!r}).") from exc


def _parse_atom_colors_text(text: str) -> dict[str, str]:
    s = text.strip()
    if not s:
        return {}
    result: dict[str, str] = {}
    tokens = [tok.strip() for tok in re.split(r"[,;\n]+", s) if tok.strip()]
    for tok in tokens:
        if "=" not in tok:
            raise ValueError(f"Invalid atom color override {tok!r}; expected EL=COLOR (e.g. Zn=#2563eb).")
        el, col = tok.split("=", 1)
        el_clean = el.strip().capitalize()
        col_clean = col.strip()
        if not el_clean or not col_clean:
            raise ValueError(f"Invalid atom color override {tok!r}; expected EL=COLOR.")
        result[el_clean] = col_clean
    return result


def _fmt_num(val: float) -> str:
    return f"{float(val):g}"


def _parse_optional_vec3(value: str, label: str) -> Optional[tuple[float, float, float]]:
    s = value.strip()
    if not s:
        return None
    parts = [p for p in re.split(r"[\s,;]+", s) if p]
    if len(parts) != 3:
        raise ValueError(f"{label} must have 3 numbers 'x, y, z' (got {value!r}).")
    try:
        return (float(parts[0]), float(parts[1]), float(parts[2]))
    except ValueError as exc:
        raise ValueError(f"{label} must contain numeric coordinates (got {value!r}).") from exc


def _fmt_vec3(val: Optional[tuple[float, float, float]]) -> str:
    if val is None:
        return ""
    return ", ".join(_fmt_num(c) for c in val)


def _decompose_xyz_deg(rot_mat: np.ndarray) -> tuple[float, float, float]:
    """Exact inverse of render_atoms._rotation_matrix_xyz (R = Rz @ Ry @ Rx), returning degrees."""
    sy = max(-1.0, min(1.0, -float(rot_mat[2, 0])))
    ry = math.asin(sy)
    cy = math.cos(ry)
    if abs(cy) > 1e-6:
        rx = math.atan2(float(rot_mat[2, 1]), float(rot_mat[2, 2]))
        rz = math.atan2(float(rot_mat[1, 0]), float(rot_mat[0, 0]))
    else:
        rz = 0.0
        rx = math.atan2(-float(rot_mat[1, 2]), float(rot_mat[1, 1]))
    return (
        math.degrees(rx),
        math.degrees(ry),
        math.degrees(rz),
    )


def _axis_angle_matrix(axis: np.ndarray, angle_deg: float) -> np.ndarray:
    a = np.asarray(axis, dtype=float)
    n = float(np.linalg.norm(a))
    if n < 1e-12 or abs(angle_deg) < 1e-12:
        return np.eye(3, dtype=float)
    ux, uy, uz = a / n
    th = math.radians(angle_deg)
    c = math.cos(th)
    s = math.sin(th)
    mc = 1.0 - c
    return np.array(
        [
            [c + ux * ux * mc, ux * uy * mc - uz * s, ux * uz * mc + uy * s],
            [uy * ux * mc + uz * s, c + uy * uy * mc, uy * uz * mc - ux * s],
            [uz * ux * mc - uy * s, uz * uy * mc + ux * s, c + uz * uz * mc],
        ],
        dtype=float,
    )


def _camera_basis(view_dir: tuple[float, float, float]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    v = np.asarray(view_dir, dtype=float)
    n = float(np.linalg.norm(v))
    cam_front = v / n if n > 1e-12 else np.array([0.0, 0.0, 1.0], dtype=float)
    if cam_front[2] > 0.999999:
        return np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0]), cam_front
    if cam_front[2] < -0.999999:
        return np.array([1.0, 0.0, 0.0]), np.array([0.0, -1.0, 0.0]), cam_front
    ref_up = np.array([0.0, 1.0, 0.0], dtype=float)
    if abs(float(np.dot(cam_front, ref_up))) > 0.999:
        ref_up = np.array([0.0, 0.0, 1.0], dtype=float)
    cam_right = np.cross(ref_up, cam_front)
    cam_right /= float(np.linalg.norm(cam_right))
    cam_up = np.cross(cam_front, cam_right)
    cam_up /= float(np.linalg.norm(cam_up))
    return cam_right, cam_up, cam_front


UI_THEMES: dict[str, dict[str, Any]] = {
    "light": {
        "label": "Light",
        "isDark": False,
        "borderWidth": 1,
        "windowBg": "#f8fafc",
        "surfaceBg": "#ffffff",
        "inputBg": "#ffffff",
        "subtleBg": "#f1f5f9",
        "hoverBg": "#e2e8f0",
        "pressedBg": "#cbd5e1",
        "border": "#cbd5e1",
        "divider": "#e2e8f0",
        "textPrimary": "#0f172a",
        "textSecondary": "#334155",
        "textMuted": "#475569",
        "placeholderText": "#64748b",
        "accent": "#2563eb",
        "accentHover": "#1e40af",
        "accentPressed": "#1d4ed8",
        "onAccent": "#ffffff",
        "accentSoftBg": "#dbeafe",
        "accentSoftBorder": "#60a5fa",
        "accentSoftText": "#1e40af",
        "warn": "#b45309",
        "warnHover": "#92400e",
        "warnPressed": "#78350f",
        "onWarn": "#ffffff",
        "warnSoftBg": "#fef3c7",
        "warnSoftBorder": "#f59e0b",
        "warnSoftText": "#92400e",
        "danger": "#dc2626",
        "dangerHover": "#b91c1c",
        "dangerPressed": "#991b1b",
        "onDanger": "#ffffff",
        "dangerSoftBg": "#fef2f2",
        "dangerSoftBorder": "#fecaca",
        "dangerSoftText": "#b91c1c",
        "pillBg": "#d9ffffff",
        "pillStrongBg": "#e6ffffff",
        "busyBackdrop": "#ccffffff",
    },
    "dark": {
        "label": "Dark",
        "isDark": True,
        "borderWidth": 1,
        "windowBg": "#0f172a",
        "surfaceBg": "#1e293b",
        "inputBg": "#0f172a",
        "subtleBg": "#273449",
        "hoverBg": "#334155",
        "pressedBg": "#475569",
        "border": "#475569",
        "divider": "#334155",
        "textPrimary": "#f8fafc",
        "textSecondary": "#e2e8f0",
        "textMuted": "#cbd5e1",
        "placeholderText": "#94a3b8",
        "accent": "#2563eb",
        "accentHover": "#1d4ed8",
        "accentPressed": "#1e40af",
        "onAccent": "#ffffff",
        "accentSoftBg": "#172554",
        "accentSoftBorder": "#60a5fa",
        "accentSoftText": "#93c5fd",
        "warn": "#f59e0b",
        "warnHover": "#d97706",
        "warnPressed": "#b45309",
        "onWarn": "#0f172a",
        "warnSoftBg": "#451a03",
        "warnSoftBorder": "#f59e0b",
        "warnSoftText": "#fcd34d",
        "danger": "#dc2626",
        "dangerHover": "#b91c1c",
        "dangerPressed": "#991b1b",
        "onDanger": "#ffffff",
        "dangerSoftBg": "#450a0a",
        "dangerSoftBorder": "#f87171",
        "dangerSoftText": "#fca5a5",
        "pillBg": "#d91e293b",
        "pillStrongBg": "#eb1e293b",
        "busyBackdrop": "#cc0f172a",
    },
    "high-contrast-light": {
        "label": "High Contrast (Light)",
        "isDark": False,
        "borderWidth": 2,
        "windowBg": "#ffffff",
        "surfaceBg": "#ffffff",
        "inputBg": "#ffffff",
        "subtleBg": "#e8e8e8",
        "hoverBg": "#d4d4d4",
        "pressedBg": "#bdbdbd",
        "border": "#000000",
        "divider": "#000000",
        "textPrimary": "#000000",
        "textSecondary": "#000000",
        "textMuted": "#1a1a1a",
        "placeholderText": "#333333",
        "accent": "#002d8a",
        "accentHover": "#001f66",
        "accentPressed": "#001544",
        "onAccent": "#ffffff",
        "accentSoftBg": "#d6e4ff",
        "accentSoftBorder": "#002d8a",
        "accentSoftText": "#001f66",
        "warn": "#663300",
        "warnHover": "#4d2600",
        "warnPressed": "#331900",
        "onWarn": "#ffffff",
        "warnSoftBg": "#ffe8b3",
        "warnSoftBorder": "#663300",
        "warnSoftText": "#4a2500",
        "danger": "#8c0000",
        "dangerHover": "#660000",
        "dangerPressed": "#440000",
        "onDanger": "#ffffff",
        "dangerSoftBg": "#ffd9d9",
        "dangerSoftBorder": "#8c0000",
        "dangerSoftText": "#660000",
        "pillBg": "#f2ffffff",
        "pillStrongBg": "#ffffffff",
        "busyBackdrop": "#e6ffffff",
    },
    "high-contrast-dark": {
        "label": "High Contrast (Dark)",
        "isDark": True,
        "borderWidth": 2,
        "windowBg": "#000000",
        "surfaceBg": "#000000",
        "inputBg": "#000000",
        "subtleBg": "#1a1a1a",
        "hoverBg": "#303030",
        "pressedBg": "#474747",
        "border": "#ffffff",
        "divider": "#ffffff",
        "textPrimary": "#ffffff",
        "textSecondary": "#ffffff",
        "textMuted": "#e6e6e6",
        "placeholderText": "#cccccc",
        "accent": "#ffd60a",
        "accentHover": "#ffea70",
        "accentPressed": "#cca800",
        "onAccent": "#000000",
        "accentSoftBg": "#332900",
        "accentSoftBorder": "#ffd60a",
        "accentSoftText": "#ffe566",
        "warn": "#5ce1ff",
        "warnHover": "#99efff",
        "warnPressed": "#24c8ee",
        "onWarn": "#000000",
        "warnSoftBg": "#002b36",
        "warnSoftBorder": "#5ce1ff",
        "warnSoftText": "#99efff",
        "danger": "#ff8585",
        "dangerHover": "#ffb3b3",
        "dangerPressed": "#e05e5e",
        "onDanger": "#000000",
        "dangerSoftBg": "#3b0a0a",
        "dangerSoftBorder": "#ff8585",
        "dangerSoftText": "#ffb3b3",
        "pillBg": "#f2000000",
        "pillStrongBg": "#ff000000",
        "busyBackdrop": "#e6000000",
    },
    "deuteranopia": {
        "label": "Deuteranopia (Green-Blind)",
        "isDark": False,
        "borderWidth": 1,
        "windowBg": "#f7f9fc",
        "surfaceBg": "#ffffff",
        "inputBg": "#ffffff",
        "subtleBg": "#eaf0f6",
        "hoverBg": "#d8e3ee",
        "pressedBg": "#c2d2e3",
        "border": "#9eb2c7",
        "divider": "#d3dde8",
        "textPrimary": "#0f172a",
        "textSecondary": "#253347",
        "textMuted": "#3f4f63",
        "placeholderText": "#55687d",
        "accent": "#005a94",
        "accentHover": "#004673",
        "accentPressed": "#003558",
        "onAccent": "#ffffff",
        "accentSoftBg": "#d6ecfa",
        "accentSoftBorder": "#005a94",
        "accentSoftText": "#003d66",
        "warn": "#9a5b00",
        "warnHover": "#7a4800",
        "warnPressed": "#5e3700",
        "onWarn": "#ffffff",
        "warnSoftBg": "#fff0cc",
        "warnSoftBorder": "#c47900",
        "warnSoftText": "#6b3e00",
        "danger": "#9c3200",
        "dangerHover": "#7d2800",
        "dangerPressed": "#611f00",
        "onDanger": "#ffffff",
        "dangerSoftBg": "#ffe4d6",
        "dangerSoftBorder": "#c8460a",
        "dangerSoftText": "#702300",
        "pillBg": "#d9ffffff",
        "pillStrongBg": "#e6ffffff",
        "busyBackdrop": "#ccf7f9fc",
    },
    "protanopia": {
        "label": "Protanopia (Red-Blind)",
        "isDark": False,
        "borderWidth": 1,
        "windowBg": "#f7f9fc",
        "surfaceBg": "#ffffff",
        "inputBg": "#ffffff",
        "subtleBg": "#eaedf7",
        "hoverBg": "#d6ddf0",
        "pressedBg": "#bcc8e6",
        "border": "#9aa8c7",
        "divider": "#d2d9ec",
        "textPrimary": "#0f172a",
        "textSecondary": "#27314a",
        "textMuted": "#434f69",
        "placeholderText": "#5a6680",
        "accent": "#1d4ed8",
        "accentHover": "#1e40af",
        "accentPressed": "#1e3a8a",
        "onAccent": "#ffffff",
        "accentSoftBg": "#dbeafe",
        "accentSoftBorder": "#1d4ed8",
        "accentSoftText": "#1e3a8a",
        "warn": "#8a5200",
        "warnHover": "#6e4100",
        "warnPressed": "#543200",
        "onWarn": "#ffffff",
        "warnSoftBg": "#fef0c7",
        "warnSoftBorder": "#b57400",
        "warnSoftText": "#613900",
        "danger": "#6b21a8",
        "dangerHover": "#581c87",
        "dangerPressed": "#4c1d95",
        "onDanger": "#ffffff",
        "dangerSoftBg": "#f3e8ff",
        "dangerSoftBorder": "#7e22ce",
        "dangerSoftText": "#4c1d95",
        "pillBg": "#d9ffffff",
        "pillStrongBg": "#e6ffffff",
        "busyBackdrop": "#ccf7f9fc",
    },
    "tritanopia": {
        "label": "Tritanopia (Blue-Yellow)",
        "isDark": False,
        "borderWidth": 1,
        "windowBg": "#f8faf9",
        "surfaceBg": "#ffffff",
        "inputBg": "#ffffff",
        "subtleBg": "#eaf2f1",
        "hoverBg": "#d5e5e3",
        "pressedBg": "#bcd4d1",
        "border": "#95b2ae",
        "divider": "#cfe0de",
        "textPrimary": "#0f1c1c",
        "textSecondary": "#243b3b",
        "textMuted": "#3d5555",
        "placeholderText": "#526b6b",
        "accent": "#0f6b63",
        "accentHover": "#0b544e",
        "accentPressed": "#08403b",
        "onAccent": "#ffffff",
        "accentSoftBg": "#d3f0ed",
        "accentSoftBorder": "#0f6b63",
        "accentSoftText": "#094a44",
        "warn": "#9d174d",
        "warnHover": "#831843",
        "warnPressed": "#6b1235",
        "onWarn": "#ffffff",
        "warnSoftBg": "#fce7f3",
        "warnSoftBorder": "#be185d",
        "warnSoftText": "#751039",
        "danger": "#b91c1c",
        "dangerHover": "#991b1b",
        "dangerPressed": "#7f1d1d",
        "onDanger": "#ffffff",
        "dangerSoftBg": "#fee2e2",
        "dangerSoftBorder": "#dc2626",
        "dangerSoftText": "#7f1d1d",
        "pillBg": "#d9ffffff",
        "pillStrongBg": "#e6ffffff",
        "busyBackdrop": "#ccf8faf9",
    },
    "achromatopsia": {
        "label": "Achromatopsia (Monochrome)",
        "isDark": False,
        "borderWidth": 2,
        "windowBg": "#f5f5f5",
        "surfaceBg": "#ffffff",
        "inputBg": "#ffffff",
        "subtleBg": "#e0e0e0",
        "hoverBg": "#cccccc",
        "pressedBg": "#b3b3b3",
        "border": "#262626",
        "divider": "#525252",
        "textPrimary": "#000000",
        "textSecondary": "#171717",
        "textMuted": "#333333",
        "placeholderText": "#4d4d4d",
        "accent": "#171717",
        "accentHover": "#333333",
        "accentPressed": "#000000",
        "onAccent": "#ffffff",
        "accentSoftBg": "#d4d4d4",
        "accentSoftBorder": "#171717",
        "accentSoftText": "#000000",
        "warn": "#4a4a4a",
        "warnHover": "#333333",
        "warnPressed": "#1f1f1f",
        "onWarn": "#ffffff",
        "warnSoftBg": "#e5e5e5",
        "warnSoftBorder": "#4a4a4a",
        "warnSoftText": "#171717",
        "danger": "#000000",
        "dangerHover": "#262626",
        "dangerPressed": "#000000",
        "onDanger": "#ffffff",
        "dangerSoftBg": "#d9d9d9",
        "dangerSoftBorder": "#000000",
        "dangerSoftText": "#000000",
        "pillBg": "#f2ffffff",
        "pillStrongBg": "#ffffffff",
        "busyBackdrop": "#e6f5f5f5",
    },
}

UI_THEME_ALIASES: dict[str, str] = {
    "default": "light",
    "hc-light": "high-contrast-light",
    "high_contrast_light": "high-contrast-light",
    "hc": "high-contrast-dark",
    "high-contrast": "high-contrast-dark",
    "hc-dark": "high-contrast-dark",
    "high_contrast_dark": "high-contrast-dark",
    "deutan": "deuteranopia",
    "green-blind": "deuteranopia",
    "protan": "protanopia",
    "red-blind": "protanopia",
    "tritan": "tritanopia",
    "blue-yellow": "tritanopia",
    "mono": "achromatopsia",
    "monochrome": "achromatopsia",
    "grayscale": "achromatopsia",
    "greyscale": "achromatopsia",
}


def _resolve_ui_theme(name: str) -> str:
    key = str(name).strip().lower()
    if key in UI_THEMES:
        return key
    if key in UI_THEME_ALIASES:
        return UI_THEME_ALIASES[key]
    all_names = list(UI_THEMES) + sorted(UI_THEME_ALIASES)
    raise ValueError(f"Unknown GUI theme {name!r}. Choose from: {', '.join(all_names)}.")


def _build_qt_palette(theme: dict[str, Any]) -> QPalette:
    pal = QPalette()
    roles = (
        (QPalette.ColorRole.Window, theme["windowBg"]),
        (QPalette.ColorRole.WindowText, theme["textPrimary"]),
        (QPalette.ColorRole.Base, theme["inputBg"]),
        (QPalette.ColorRole.AlternateBase, theme["subtleBg"]),
        (QPalette.ColorRole.ToolTipBase, theme["surfaceBg"]),
        (QPalette.ColorRole.ToolTipText, theme["textPrimary"]),
        (QPalette.ColorRole.Text, theme["textPrimary"]),
        (QPalette.ColorRole.Button, theme["subtleBg"]),
        (QPalette.ColorRole.ButtonText, theme["textPrimary"]),
        (QPalette.ColorRole.BrightText, theme["onAccent"]),
        (QPalette.ColorRole.Highlight, theme["accent"]),
        (QPalette.ColorRole.HighlightedText, theme["onAccent"]),
        (QPalette.ColorRole.PlaceholderText, theme["placeholderText"]),
        (QPalette.ColorRole.Mid, theme["border"]),
        (QPalette.ColorRole.Dark, theme["divider"]),
        (QPalette.ColorRole.Light, theme["surfaceBg"]),
    )
    for role, hex_col in roles:
        col = QColor(hex_col)
        pal.setColor(QPalette.ColorGroup.Active, role, col)
        pal.setColor(QPalette.ColorGroup.Inactive, role, col)
        pal.setColor(QPalette.ColorGroup.Disabled, role, col)
    return pal


def _apply_qt_theme_palette(theme_name: str) -> None:
    app = QGuiApplication.instance()
    if app is not None:
        app.setPalette(_build_qt_palette(UI_THEMES[theme_name]))


class _VtkRenderWorker(QObject):
    """Runs VTK offscreen rendering on a dedicated thread with 1-slot coalescing."""

    frameReady = Signal(int, object, str, int, int, object, object)
    frameFailed = Signal(int, str)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._cond = threading.Condition()
        self._pending: Optional[tuple[Any, ...]] = None
        self._stop = False
        self._thread: Optional[threading.Thread] = None

    def submit(
        self,
        req_id: int,
        cfg: rm.RenderConfig,
        frame_index: int,
        max_dim: int,
        viewport_size: Optional[tuple[int, int]],
        use_fxaa: bool,
        reflect_materials: bool,
        reflect_lights: bool,
        show_lights: bool,
        show_axes: bool = True,
        picked_home_indices: tuple[int, ...] = (),
        pick_tether: Optional[tuple[tuple[float, float, float], tuple[float, float, float]]] = None,
        show_diff: bool = True,
    ) -> None:
        with self._cond:
            if self._stop:
                return
            if self._thread is None:
                self._thread = threading.Thread(
                    target=self._run,
                    name="render-atoms-vtk",
                    daemon=True,
                )
                self._thread.start()
            self._pending = (
                req_id,
                cfg,
                frame_index,
                max_dim,
                viewport_size,
                use_fxaa,
                reflect_materials,
                reflect_lights,
                show_lights,
                show_axes,
                tuple(picked_home_indices),
                pick_tether,
                bool(show_diff),
            )
            self._cond.notify()

    def shutdown(self) -> None:
        with self._cond:
            self._stop = True
            self._pending = None
            self._cond.notify_all()
            th = self._thread
        if th is not None and th.is_alive():
            th.join(timeout=3.0)

    def _run(self) -> None:
        renderer: Optional[VtkStructureRenderer] = None
        try:
            while True:
                with self._cond:
                    while self._pending is None and not self._stop:
                        self._cond.wait()
                    if self._stop:
                        break
                    req = self._pending
                    self._pending = None

                (
                    req_id,
                    cfg,
                    frame_index,
                    max_dim,
                    viewport_size,
                    use_fxaa,
                    reflect_materials,
                    reflect_lights,
                    show_lights,
                    show_axes,
                    picked_home_indices,
                    pick_tether,
                    show_diff,
                ) = req
                try:
                    if renderer is None:
                        renderer = VtkStructureRenderer()
                    qimg, info, total_frames, clamped_idx = renderer.render_qimage(
                        cfg,
                        frame_index=frame_index,
                        max_dim=max_dim,
                        viewport_size=viewport_size,
                        use_fxaa=use_fxaa,
                        reflect_materials=reflect_materials,
                        reflect_lights=reflect_lights,
                        show_lights=show_lights,
                        show_axes=show_axes,
                        picked_home_indices=picked_home_indices,
                        pick_tether=pick_tether,
                        show_diff=show_diff,
                    )
                    edit_hud = renderer.last_edit_hud
                    pick_snapshot = renderer.last_pick_snapshot
                except Exception as exc:
                    with self._cond:
                        stopped = self._stop
                    if not stopped:
                        self.frameFailed.emit(req_id, str(exc))
                    continue

                with self._cond:
                    stopped = self._stop
                if not stopped:
                    self.frameReady.emit(
                        req_id, qimg, info, total_frames, clamped_idx, edit_hud, pick_snapshot
                    )
        finally:
            if renderer is not None:
                renderer.close()


class _AgentParseWorker(QThread):
    """Background worker for invoking CLI agents (e.g. agy) or HTTP LLM backends."""

    parseFinished = Signal(dict)

    def __init__(
        self,
        instruction: str,
        backend: str,
        ctx: Any,
        runtime_creds: Optional[dict[str, str]] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._instruction = instruction
        self._backend = backend
        self._ctx = ctx
        self._runtime_creds = dict(runtime_creds) if runtime_creds else None

    def run(self) -> None:
        try:
            from render_atoms.selections import parse_agent_instruction

            res = parse_agent_instruction(
                self._instruction,
                ctx=self._ctx,
                allow_llm=True,
                backend=self._backend,
                runtime_creds=self._runtime_creds,
            )
            validated = RenderController._coerce_selection_rules(res["rules"])
            self.parseFinished.emit({
                "ok": True,
                "source": str(res["source"]),
                "rules": [RenderController._rule_to_ui_dict(r) for r in validated],
                "error": "",
            })
        except Exception as exc:
            self.parseFinished.emit({
                "ok": False,
                "source": "",
                "rules": [],
                "error": str(exc),
            })


class _RecipeParseWorker(QThread):
    """Background worker for compiling a recipe step via an external agent/LLM."""

    parseFinished = Signal(dict)

    def __init__(
        self,
        gen: int,
        instruction: str,
        backend: str,
        current_cfg: rm.RenderConfig,
        ctx: Any,
        atoms: Any = None,
        runtime_creds: Optional[dict[str, str]] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._gen = gen
        self._instruction = instruction
        self._backend = backend
        self._current_cfg = current_cfg
        self._ctx = ctx
        self._atoms = atoms
        self._runtime_creds = dict(runtime_creds) if runtime_creds else None

    def run(self) -> None:
        try:
            from render_atoms.recipe import compile_recipe_instruction

            res = compile_recipe_instruction(
                self._instruction,
                self._current_cfg,
                ctx=self._ctx,
                backend=self._backend,
                allow_llm=True,
                atoms=self._atoms,
                runtime_creds=self._runtime_creds,
            )
            step = res["step"]
            self.parseFinished.emit({
                "gen": self._gen,
                "ok": True,
                "source": str(res["source"]),
                "step": RenderController._step_to_ui_dict(step),
                "error": "",
            })
        except Exception as exc:
            self.parseFinished.emit({
                "gen": self._gen,
                "ok": False,
                "source": "",
                "step": None,
                "error": str(exc),
            })


class _EditAgentWorker(QThread):
    """Background worker for LLM-assisted structure selection / editing in Edit popup."""

    parseFinished = Signal(dict)

    def __init__(
        self,
        gen: int,
        instruction: str,
        mode: str,
        backend: str,
        cur_atoms: Any,
        base_atoms: Any,
        bond_scale: float,
        runtime_creds: Optional[dict[str, str]] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._gen = gen
        self._instruction = instruction
        self._mode = mode
        self._backend = backend
        self._cur_atoms = cur_atoms
        self._base_atoms = base_atoms
        self._bond_scale = float(bond_scale)
        self._runtime_creds = dict(runtime_creds) if runtime_creds else None

    def run(self) -> None:
        try:
            from render_atoms.structure_edit import parse_edit_agent_instruction

            res = parse_edit_agent_instruction(
                self._instruction,
                self._cur_atoms,
                mode=self._mode,
                bond_scale=self._bond_scale,
                backend=self._backend,
                allow_llm=True,
                runtime_creds=self._runtime_creds,
                base_atoms=self._base_atoms,
            )
            self.parseFinished.emit({
                "gen": self._gen,
                "ok": True,
                "mode": str(res["mode"]),
                "source": str(res.get("source") or ""),
                "query": str(res.get("query") or ""),
                "indices": list(res.get("indices") or []),
                "count": int(res.get("count") or 0),
                "raw_ops": list(res.get("ops") or []),
                "clear_ops": bool(res.get("clear_ops", False)),
                "explanation": str(res.get("explanation") or ""),
                "error": "",
            })
        except Exception as exc:
            self.parseFinished.emit({
                "gen": self._gen,
                "ok": False,
                "mode": self._mode,
                "source": "",
                "query": "",
                "indices": [],
                "count": 0,
                "raw_ops": [],
                "clear_ops": False,
                "explanation": "",
                "error": str(exc),
            })


class RenderController(QObject):
    """QObject bridge between gui.qml and render_atoms.core."""

    # Structure & output signals
    inputFileChanged = Signal()
    outputFileChanged = Signal()
    svgOutChanged = Signal()
    svgOnlyChanged = Signal()
    saveBlendChanged = Signal()
    blendOutChanged = Signal()
    boundaryChanged = Signal()
    bondScaleChanged = Signal()
    repeatXChanged = Signal()
    repeatYChanged = Signal()
    repeatZChanged = Signal()
    frameSpecChanged = Signal()
    fpsChanged = Signal()
    saveFramesChanged = Signal()
    unitCellChanged = Signal()

    # Style signals
    colorSchemeChanged = Signal()
    materialChanged = Signal()
    representationChanged = Signal()
    bgColorChanged = Signal()
    atomColorsChanged = Signal()

    # Camera signals
    projectionChanged = Signal()
    zoomChanged = Signal()
    rxChanged = Signal()
    ryChanged = Signal()
    rzChanged = Signal()
    txChanged = Signal()
    tyChanged = Signal()
    tzChanged = Signal()
    viewDirXChanged = Signal()
    viewDirYChanged = Signal()
    viewDirZChanged = Signal()
    widthChanged = Signal()
    heightChanged = Signal()
    samplesChanged = Signal()

    # Lighting signals
    lightPresetChanged = Signal()
    lightEnergyChanged = Signal()
    lightAzimuthChanged = Signal()
    lightElevationChanged = Signal()
    lightSizeChanged = Signal()
    envStrengthChanged = Signal()
    exposureChanged = Signal()
    shadowsChanged = Signal()
    keyEnergyChanged = Signal()
    fillEnergyChanged = Signal()
    rimEnergyChanged = Signal()
    topEnergyChanged = Signal()
    keyColorChanged = Signal()
    fillColorChanged = Signal()
    rimColorChanged = Signal()
    topColorChanged = Signal()
    keyPosChanged = Signal()
    fillPosChanged = Signal()
    rimPosChanged = Signal()
    topPosChanged = Signal()

    # Live VTK preview options
    reflectMaterialsChanged = Signal()
    reflectLightsChanged = Signal()
    showLightsChanged = Signal()
    showAxesChanged = Signal()

    # Runtime / UI state signals
    isRenderingChanged = Signal()
    statusTextChanged = Signal()
    errorTextChanged = Signal()
    logTextChanged = Signal()
    previewSourceChanged = Signal()
    previewModeChanged = Signal()
    livePreviewSourceChanged = Signal()
    liveInfoTextChanged = Signal()
    frameCountChanged = Signal()
    currentFrameChanged = Signal()
    isPlayingChanged = Signal()
    loopPlaybackChanged = Signal()
    cliCommandChanged = Signal()
    activePresetChanged = Signal()
    uiThemeChanged = Signal()
    selectionsChanged = Signal()
    agentBackendChanged = Signal()
    agentCredsChanged = Signal()
    isParsingAgentChanged = Signal()
    agentParseCompleted = Signal("QVariantMap")
    isParsingEditAgentChanged = Signal()
    editAgentCompleted = Signal("QVariantMap")
    editAgentCancelled = Signal()
    recipeStepsChanged = Signal()
    isParsingRecipeChanged = Signal()
    recipeParseCompleted = Signal("QVariantMap")
    structureOpsChanged = Signal()
    pickedAtomsChanged = Signal()
    showDiffChanged = Signal()
    pickModeChanged = Signal()
    editHudChanged = Signal()

    def __init__(
        self,
        initial_config: Optional[rm.RenderConfig] = None,
        image_provider: Optional[VtkImageProvider] = None,
        ui_theme: Optional[str] = None,
        initial_recipe_steps: Optional[list[dict[str, Any]]] = None,
        initial_recipe_base_config: Optional[dict[str, Any]] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._defaults = rm.RenderConfig()
        raw_theme: Any = ui_theme
        if raw_theme is None and initial_config is not None and initial_config.ui_theme:
            raw_theme = initial_config.ui_theme
        if raw_theme is None:
            env_theme = os.environ.get("RENDER_ATOMS_UI_THEME", "").strip()
            if env_theme:
                raw_theme = env_theme
        if raw_theme is None:
            saved_theme = _load_user_gui_config().get("ui_theme")
            if isinstance(saved_theme, str) and saved_theme.strip():
                raw_theme = saved_theme.strip()
        if raw_theme is None:
            raw_theme = "light"
        try:
            self._ui_theme = _resolve_ui_theme(str(raw_theme))
        except ValueError:
            self._ui_theme = "light"
        self._process: Optional[QProcess] = None
        self._temp_cfg_path: Optional[Path] = None
        self._pending_preview_path: Optional[Path] = None
        self._preview_rev = 0
        self._live_rev = 0
        self._image_provider = image_provider
        self._vtk_worker: Optional[_VtkRenderWorker] = None
        self._render_req_id = 0
        self._last_applied_req_id = 0
        self._last_completed_req_id = 0
        if VTK_AVAILABLE and image_provider is not None:
            self._vtk_worker = _VtkRenderWorker(self)
            self._vtk_worker.frameReady.connect(self._on_vtk_frame_ready)
            self._vtk_worker.frameFailed.connect(self._on_vtk_frame_failed)
        self._custom_lights: list[rm.LightConfig] = []
        self._selections: list[rm.SelectionRule] = []
        self._structure_ops: list[rm.StructureOp] = []
        self._picked_home_indices: list[int] = []
        self._pick_tether: Optional[tuple[tuple[float, float, float], tuple[float, float, float]]] = None
        self._last_pick_info: Optional[dict[str, Any]] = None
        self._last_pick_snapshot: dict[str, Any] = {}
        self._show_diff: bool = True
        self._pick_mode: bool = False
        self._edit_hud_text: str = ""
        self._edit_clash_count: int = 0
        self._builtin_molecules_cache: Optional[list[str]] = None
        self._builtin_groups_cache: Optional[list[str]] = None
        self._sel_ctx_key: Optional[tuple[Any, ...]] = None
        self._sel_ctx: Any = None
        self._cell_cache_key: Optional[tuple[Any, ...]] = None
        self._cell_cache_mat: Optional[np.ndarray] = None
        from render_atoms.selections import _normalize_backend_name, detect_agent_backends

        self._agent_backends_info: list[dict[str, Any]] = detect_agent_backends()
        _api_ids = {"anthropic-api", "openai-api", "gemini-api", "ollama", "custom-url"}
        self._available_agent_backends: list[str] = [
            b["id"]
            for b in self._agent_backends_info
            if b["available"] or b["id"] in _api_ids
        ]
        raw_env_backend = os.environ.get("RENDER_ATOMS_AGENT_BACKEND", "").strip()
        norm_env_backend = _normalize_backend_name(raw_env_backend) if raw_env_backend else "auto"
        self._agent_backend: str = (
            norm_env_backend if norm_env_backend in self._available_agent_backends else "auto"
        )
        # Session-only in-memory credentials scoped per backend (NEVER saved to config/recipe/CLI/disk)
        self._agent_creds_by_backend: dict[str, dict[str, str]] = {}
        self._is_parsing_agent: bool = False
        self._agent_worker: Optional[_AgentParseWorker] = None
        self._is_parsing_edit_agent: bool = False
        self._edit_agent_worker: Optional[_EditAgentWorker] = None
        self._active_edit_agent_workers: set[_EditAgentWorker] = set()
        self._edit_agent_gen: int = 0
        self._recipe_steps: list[dict[str, Any]] = [
            dict(s) for s in (initial_recipe_steps or []) if isinstance(s, dict)
        ]
        if initial_recipe_base_config is not None and self._recipe_steps:
            self._recipe_base_cfg: Optional[dict[str, Any]] = dict(initial_recipe_base_config)
        elif self._recipe_steps and initial_config is not None:
            self._recipe_base_cfg = initial_config.to_serializable_dict()
        else:
            self._recipe_base_cfg = None
        self._is_parsing_recipe: bool = False
        self._recipe_worker: Optional[_RecipeParseWorker] = None
        self._active_recipe_workers: set[_RecipeParseWorker] = set()
        self._recipe_gen: int = 0
        self._blender_exe: Optional[str] = None
        self._ffmpeg_exe: Optional[str] = None
        self._frames_dir: str = ""

        # Runtime state
        self._is_rendering = False
        self._status_text = "Ready"
        self._error_text = ""
        self._log_text = ""
        self._preview_source = ""
        self._preview_mode = "live" if VTK_AVAILABLE else "blender"
        self._live_preview_source = ""
        self._live_info_text = ""
        self._reflect_materials = True
        self._reflect_lights = True
        self._show_lights = False
        self._show_axes = True
        self._frame_count = 1
        self._current_frame = 0
        self._is_playing = False
        self._loop_playback = True
        self._cli_command = ""
        self._active_preset = "screen"
        self._viewport_w = 0
        self._viewport_h = 0
        self._rot_mat = np.eye(3, dtype=float)
        self._shutdown_done = False

        self._live_timer = QTimer(self)
        self._live_timer.setSingleShot(True)
        self._live_timer.setInterval(16)
        self._live_timer.timeout.connect(self._on_live_timer)

        self._settle_timer = QTimer(self)
        self._settle_timer.setSingleShot(True)
        self._settle_timer.setInterval(140)
        self._settle_timer.timeout.connect(self._on_settle_timer)

        self._play_timer = QTimer(self)
        self._play_timer.setInterval(42)
        self._play_timer.timeout.connect(self._on_playback_tick)

        # Populate from defaults or provided RenderConfig
        init_cfg = initial_config if initial_config is not None else self._defaults
        self._apply_config_values(init_cfg, emit=False)
        self._active_preset = self._detect_scene_preset(init_cfg)
        self._refresh_cli_command(emit=False)

    def _detect_scene_preset(self, cfg: rm.RenderConfig) -> str:
        for name, spec in rm.SCENE_PRESETS.items():
            matched = True
            for k, v in spec.items():
                cur = getattr(cfg, k)
                if isinstance(v, float):
                    if abs(float(cur) - v) > 1e-6:
                        matched = False
                        break
                elif cur != v:
                    matched = False
                    break
            if matched:
                return name
        return ""

    def _set_active_preset(self, name: str) -> None:
        if self._active_preset != name:
            self._active_preset = name
            self.activePresetChanged.emit()

    # ---- Constant choice lists ----

    @Property("QStringList", constant=True)
    def scenePresets(self) -> list[str]:
        return list(rm.SCENE_PRESETS)

    @Property(str, notify=activePresetChanged)
    def activePreset(self) -> str:
        return self._active_preset

    @Property("QStringList", constant=True)
    def uiThemeNames(self) -> list[str]:
        return list(UI_THEMES)

    @Property("QStringList", constant=True)
    def uiThemeLabels(self) -> list[str]:
        return [str(UI_THEMES[k]["label"]) for k in UI_THEMES]

    def _set_ui_theme(self, name: str) -> None:
        try:
            resolved = _resolve_ui_theme(name)
        except ValueError as exc:
            self._set_error(str(exc))
            return
        if resolved == self._ui_theme:
            return
        self._ui_theme = resolved
        _apply_qt_theme_palette(resolved)
        _save_user_gui_config({"ui_theme": resolved})
        self.uiThemeChanged.emit()

    @Property(str, lambda self: self._ui_theme, _set_ui_theme, notify=uiThemeChanged)
    def uiTheme(self) -> str:
        return self._ui_theme

    @Property("QVariantMap", notify=uiThemeChanged)
    def uiThemeColors(self) -> dict[str, Any]:
        return dict(UI_THEMES[self._ui_theme])

    @Property("QStringList", constant=True)
    def boundaryModes(self) -> list[str]:
        return ["vesta", "complete", "raw"]

    @Property("QStringList", constant=True)
    def colorSchemes(self) -> list[str]:
        return list(rm.COLOR_SCHEMES)

    @Property("QStringList", constant=True)
    def materialPresets(self) -> list[str]:
        return list(rm.MATERIAL_PRESETS)

    @Property("QStringList", constant=True)
    def representationStyles(self) -> list[str]:
        return list(rm.REPRESENTATION_STYLES)

    @Property("QStringList", constant=True)
    def selectionRepresentationStyles(self) -> list[str]:
        return ["", *rm.SELECTION_REPRESENTATION_STYLES]

    @Property("QStringList", constant=True)
    def selectionMaterialStyles(self) -> list[str]:
        return ["", *rm.MATERIAL_PRESETS]

    @Property("QStringList", constant=True)
    def selectionColorSchemes(self) -> list[str]:
        return ["", *rm.COLOR_SCHEMES]

    @Property("QVariantList", notify=selectionsChanged)
    def selectionsModel(self) -> list[dict[str, Any]]:
        return [self._rule_to_ui_dict(r) for r in self._selections]

    @Property(int, notify=selectionsChanged)
    def selectionCount(self) -> int:
        return sum(1 for r in self._selections if r.enabled)

    @Property("QStringList", constant=True)
    def agentBackends(self) -> list[str]:
        return list(self._available_agent_backends)

    def _get_agent_backend(self) -> str:
        return self._agent_backend

    def _set_agent_backend(self, value: str) -> None:
        v = str(value).strip().lower()
        if v and v != self._agent_backend:
            self._agent_backend = v
            self.agentBackendChanged.emit()
            self.agentCredsChanged.emit()

    agentBackend = Property(str, _get_agent_backend, _set_agent_backend, notify=agentBackendChanged)

    def _get_runtime_creds(self, backend: Optional[str] = None) -> dict[str, str]:
        bid = str(backend or self._agent_backend or "auto").strip().lower()
        bucket = self._agent_creds_by_backend.get(bid) or {}
        creds: dict[str, str] = {}
        if bucket.get("api_key", "").strip():
            creds["api_key"] = bucket["api_key"].strip()
        if bucket.get("model", "").strip():
            creds["model"] = bucket["model"].strip()
        if bucket.get("base_url", "").strip():
            creds["base_url"] = bucket["base_url"].strip()
        if creds:
            creds["provider"] = bid
        return creds

    def _get_cred_field(self, field: str) -> str:
        bid = str(self._agent_backend or "auto").strip().lower()
        return str((self._agent_creds_by_backend.get(bid) or {}).get(field, ""))

    def _set_cred_field(self, field: str, value: str) -> None:
        bid = str(self._agent_backend or "auto").strip().lower()
        bucket = self._agent_creds_by_backend.setdefault(bid, {})
        v = str(value or "")
        if bucket.get(field, "") != v:
            bucket[field] = v
            self.agentCredsChanged.emit()

    agentApiKey = Property(
        str,
        lambda self: self._get_cred_field("api_key"),
        lambda self, v: self._set_cred_field("api_key", v),
        notify=agentCredsChanged,
    )
    agentModel = Property(
        str,
        lambda self: self._get_cred_field("model"),
        lambda self, v: self._set_cred_field("model", v),
        notify=agentCredsChanged,
    )
    agentBaseUrl = Property(
        str,
        lambda self: self._get_cred_field("base_url"),
        lambda self, v: self._set_cred_field("base_url", v),
        notify=agentCredsChanged,
    )

    @Property(bool, notify=isParsingAgentChanged)
    def isParsingAgent(self) -> bool:
        return self._is_parsing_agent

    @Property(bool, notify=isParsingEditAgentChanged)
    def isParsingEditAgent(self) -> bool:
        return self._is_parsing_edit_agent

    @Property("QStringList", constant=True)
    def builtinFunctionalGroups(self) -> list[str]:
        if self._builtin_groups_cache is None:
            from render_atoms.structure_edit import list_builtin_functional_groups

            self._builtin_groups_cache = list_builtin_functional_groups()
        return list(self._builtin_groups_cache)

    @Property("QVariantList", notify=recipeStepsChanged)
    def recipeStepsModel(self) -> list[dict[str, Any]]:
        return [self._step_to_ui_dict(s) for s in self._recipe_steps]

    @Property(int, notify=recipeStepsChanged)
    def recipeStepCount(self) -> int:
        return sum(1 for s in self._recipe_steps if s.get("enabled", True))

    @Property(bool, notify=isParsingRecipeChanged)
    def isParsingRecipe(self) -> bool:
        return self._is_parsing_recipe

    @Property("QStringList", constant=True)
    def projectionModes(self) -> list[str]:
        return ["orthographic", "perspective"]

    @Property("QStringList", constant=True)
    def orientationPresets(self) -> list[str]:
        return list(rm.ORIENTATION_PRESETS)

    @Property("QStringList", constant=True)
    def lightPresets(self) -> list[str]:
        return list(rm.LIGHT_PRESETS)

    # ---- Internal helpers ----

    def _sync_rot_mat(self) -> None:
        self._rot_mat = rm._rotation_matrix_xyz(self._rx, self._ry, self._rz)

    @staticmethod
    def _rule_to_ui_dict(r: rm.SelectionRule) -> dict[str, Any]:
        return {
            "query": str(r.query),
            "representation": r.representation or "",
            "material": r.material or "",
            "color": r.color or "",
            "color_scheme": r.color_scheme or "",
            "atom_scale": "" if r.atom_scale is None else _fmt_num(r.atom_scale),
            "bond_scale": "" if r.bond_scale is None else _fmt_num(r.bond_scale),
            "opacity": "" if r.opacity is None else _fmt_num(r.opacity),
            "polyhedron": r.polyhedron is True,
            "polyhedron_opacity": "" if r.polyhedron_opacity is None else _fmt_num(r.polyhedron_opacity),
            "polyhedron_edges": True if r.polyhedron_edges is None else bool(r.polyhedron_edges),
            "enabled": bool(r.enabled),
            "name": str(r.name or ""),
        }

    @staticmethod
    def _coerce_selection_rules(raw_list: Any) -> list[rm.SelectionRule]:
        if raw_list is None:
            return []
        out: list[rm.SelectionRule] = []
        for idx, item in enumerate(raw_list):
            if isinstance(item, rm.SelectionRule):
                out.append(item)
                continue
            if not isinstance(item, dict):
                raise ValueError(f"Selection rule #{idx + 1} must be a mapping.")
            q = str(item.get("query", "")).strip()
            if not q:
                raise ValueError(f"Selection rule #{idx + 1} has an empty query.")

            def _opt_txt(k: str) -> Optional[str]:
                v = item.get(k)
                if v is None:
                    return None
                s = str(v).strip()
                return s if s else None

            def _opt_flt(k: str, label: str) -> Optional[float]:
                v = item.get(k)
                if v is None:
                    return None
                if isinstance(v, str):
                    s = v.strip()
                    if not s:
                        return None
                    try:
                        return float(s)
                    except ValueError as exc:
                        raise ValueError(f"Rule #{idx + 1} {label} must be a number (got {v!r}).") from exc
                return float(v)

            raw_poly = item.get("polyhedron")
            if raw_poly is True:
                poly_val: Optional[bool] = True
            elif raw_poly is False:
                # Only preserve explicit False if nothing else implies unset
                poly_val = None
            else:
                poly_val = None

            raw_edges = item.get("polyhedron_edges")
            if poly_val is True and raw_edges is False:
                edges_val: Optional[bool] = False
            else:
                edges_val = None

            payload: dict[str, Any] = {
                "query": q,
                "representation": _opt_txt("representation"),
                "material": _opt_txt("material"),
                "color": _opt_txt("color"),
                "color_scheme": _opt_txt("color_scheme"),
                "atom_scale": _opt_flt("atom_scale", "atom scale"),
                "bond_scale": _opt_flt("bond_scale", "bond scale"),
                "opacity": _opt_flt("opacity", "opacity"),
                "polyhedron": poly_val,
                "polyhedron_opacity": _opt_flt("polyhedron_opacity", "polyhedron opacity") if poly_val is True else None,
                "polyhedron_edges": edges_val,
                "enabled": bool(item.get("enabled", True)),
                "name": str(item.get("name", "") or "").strip(),
            }
            out.append(rm.SelectionRule.model_validate(payload))
        return out

    def _get_selection_context(self) -> Any:
        input_str = self._input_file.strip()
        if not input_str:
            return None
        path = Path(input_str).expanduser().resolve()
        if not path.is_file():
            return None
        mtime = path.stat().st_mtime_ns
        frame_spec = self._frame_spec.strip()
        repeat = (int(self._repeat_x), int(self._repeat_y), int(self._repeat_z))
        repeat_opt = None if repeat == (1, 1, 1) else repeat
        ops_key = tuple(
            (
                op.op, op.query, op.element, op.molecule, op.molecule_source,
                op.group, op.group_source, round(float(op.dihedral_deg), 8),
                op.position, op.coord_mode, op.rotation_deg, op.wrap,
            )
            for op in self._structure_ops
            if op.enabled
        )
        key = (
            str(path),
            mtime,
            frame_spec,
            int(self._current_frame),
            repeat_opt,
            round(float(self._bond_scale), 4),
            str(self._boundary),
            ops_key,
        )
        if key == self._sel_ctx_key and self._sel_ctx is not None:
            return self._sel_ctx

        from ase.io import read as ase_read
        from render_atoms.selections import build_selection_context

        ase_index = rm._parse_frame_index(frame_spec or None)
        loaded = ase_read(str(path), index=ase_index)
        atoms_list = loaded if isinstance(loaded, list) else [loaded]
        if not atoms_list:
            return None
        idx = max(0, min(int(self._current_frame), len(atoms_list) - 1))
        base_at = atoms_list[idx].copy()
        if repeat_opt is not None and any(base_at.pbc):
            base_at = base_at.repeat(repeat_opt)
        if ops_key and len(atoms_list) == 1:
            from render_atoms.structure_edit import apply_structure_ops

            enabled_ops = [op for op in self._structure_ops if op.enabled]
            base_at = apply_structure_ops(base_at, enabled_ops, bond_scale=float(self._bond_scale))["atoms"]
        rf = rm._extract_frame_raw(
            base_at,
            repeat=None,
            bond_scale=float(self._bond_scale),
            boundary_mode=self._boundary,
        )
        pos_arr = rf["raw_pos"]
        syms = rf["symbols"]
        cut_arr = rf["cutoffs"]
        home_indices = rf["home_indices"]
        metal_has_ligand = rf["metal_has_ligand"]
        n_expanded = len(syms)
        bonds: list[dict[str, Any]] = []
        if n_expanded > 1:
            max_cut = float(2.0 * cut_arr.max())
            try:
                from scipy.spatial import cKDTree

                candidate_pairs = sorted(cKDTree(pos_arr).query_pairs(r=max_cut))
            except Exception:
                diff = pos_arr[:, None, :] - pos_arr[None, :, :]
                dist_mat = np.linalg.norm(diff, axis=-1)
                upper = np.triu(np.ones((n_expanded, n_expanded), dtype=bool), k=1)
                pi, pj = np.where(upper & (dist_mat > 1e-4) & (dist_mat <= max_cut))
                candidate_pairs = list(zip(pi.tolist(), pj.tolist()))
            for a, b in candidate_pairs:
                dist = float(np.linalg.norm(pos_arr[a] - pos_arr[b]))
                if dist <= 1e-4 or dist > float(cut_arr[a] + cut_arr[b]):
                    continue
                if syms[a] not in rm.NON_METALS and syms[b] not in rm.NON_METALS:
                    if home_indices[a] in metal_has_ligand or home_indices[b] in metal_has_ligand:
                        continue
                bonds.append({"i": a, "j": b, "sym_i": syms[a], "sym_j": syms[b]})

        ctx = build_selection_context(
            symbols=syms,
            positions=pos_arr,
            home_indices=home_indices,
            bonds=bonds,
            n_home=int(rf["n_home"]),
            non_metals=rm.NON_METALS,
        )
        self._sel_ctx_key = key
        self._sel_ctx = ctx
        return ctx

    def _clear_edit_hud_internal(self, emit: bool = True) -> None:
        had_hud = self._edit_hud_text != "" or self._edit_clash_count != 0
        self._edit_hud_text = ""
        self._edit_clash_count = 0
        if emit and had_hud:
            self.editHudChanged.emit()

    def _clear_picks_internal(self, emit: bool = True, invalidate_snapshot: bool = True) -> None:
        had_picks = bool(self._picked_home_indices) or self._pick_tether is not None or self._last_pick_info is not None
        self._picked_home_indices = []
        self._pick_tether = None
        self._last_pick_info = None
        if invalidate_snapshot:
            self._last_pick_snapshot = {}
        if emit and had_picks:
            self.pickedAtomsChanged.emit()

    def _set_attr(self, attr: str, value: Any, signal: Signal, update_cli: bool = True, live: bool = True) -> None:
        if getattr(self, attr) == value:
            return
        setattr(self, attr, value)
        if attr in ("_rx", "_ry", "_rz"):
            self._sync_rot_mat()
        elif attr in ("_input_file", "_repeat_x", "_repeat_y", "_repeat_z", "_frame_spec"):
            self._clear_picks_internal(emit=True, invalidate_snapshot=True)
            self._clear_edit_hud_internal(emit=True)
            self.cancelEditAgent()
            self._sel_ctx_key = None
        elif attr in ("_boundary", "_bond_scale"):
            self._pick_tether = None
            self._last_pick_snapshot = {}
            self._sel_ctx_key = None
            if attr == "_bond_scale":
                self.cancelEditAgent()
            self.pickedAtomsChanged.emit()
        signal.emit()
        if update_cli:
            self._set_active_preset("")
            self._refresh_cli_command()
        if live and self._preview_mode == "live" and VTK_AVAILABLE:
            self._schedule_live_preview()

    def _schedule_live_preview(self) -> None:
        if self._image_provider is None or not VTK_AVAILABLE:
            return
        self._live_timer.start()

    def _on_live_timer(self) -> None:
        self._request_live_preview(interactive=True)

    def _on_settle_timer(self) -> None:
        if self._preview_mode == "live" and VTK_AVAILABLE:
            self._request_live_preview(interactive=False)

    def _set_playing(self, playing: bool) -> None:
        if playing and self._frame_count <= 1:
            playing = False
        if self._is_playing == playing:
            return
        self._is_playing = playing
        if playing:
            interval = max(16, int(round(1000.0 / max(1.0, self._fps))))
            self._play_timer.setInterval(interval)
            self._play_timer.start()
        else:
            self._play_timer.stop()
            if self._preview_mode == "live" and self._frame_count > 1 and VTK_AVAILABLE:
                self._request_live_preview(interactive=False)
        self.isPlayingChanged.emit()

    def _on_playback_tick(self) -> None:
        if self._frame_count <= 1 or self._preview_mode != "live":
            self._set_playing(False)
            return
        next_idx = self._current_frame + 1
        if next_idx >= self._frame_count:
            if self._loop_playback:
                next_idx = 0
            else:
                self._set_playing(False)
                return
        self._current_frame = next_idx
        self._clear_picks_internal(emit=True, invalidate_snapshot=True)
        self.currentFrameChanged.emit()
        self._request_live_preview(interactive=True)

    def _set_fps(self, value: float) -> None:
        v = float(value)
        if self._fps == v:
            return
        self._fps = v
        self.fpsChanged.emit()
        self._refresh_cli_command()
        if self._is_playing:
            self._play_timer.setInterval(max(16, int(round(1000.0 / max(1.0, self._fps)))))

    def _request_live_preview(self, interactive: bool = False) -> int:
        if not VTK_AVAILABLE or self._image_provider is None or self._vtk_worker is None:
            return 0
        try:
            cfg = self.build_config()
        except Exception as exc:
            self._live_info_text = f"Preview error: {exc}"
            self.liveInfoTextChanged.emit()
            self._set_playing(False)
            return 0
        self._render_req_id += 1
        req_id = self._render_req_id
        vp_size = (
            (self._viewport_w, self._viewport_h)
            if (self._viewport_w >= 64 and self._viewport_h >= 64)
            else None
        )
        self._vtk_worker.submit(
            req_id,
            cfg,
            frame_index=self._current_frame,
            max_dim=1280,
            viewport_size=vp_size,
            use_fxaa=False,
            reflect_materials=self._reflect_materials,
            reflect_lights=self._reflect_lights,
            show_lights=self._show_lights,
            show_axes=self._show_axes,
            picked_home_indices=tuple(self._picked_home_indices),
            pick_tether=self._pick_tether,
            show_diff=self._show_diff,
        )
        self._settle_timer.stop()
        return req_id

    def _render_live_preview(self) -> None:
        self._request_live_preview(interactive=False)

    @Slot(int, object, str, int, int, object, object)
    def _on_vtk_frame_ready(
        self,
        req_id: int,
        qimg: object,
        info: str,
        total_frames: int,
        clamped_idx: int,
        edit_hud: object,
        pick_snapshot: object,
    ) -> None:
        self._last_completed_req_id = max(self._last_completed_req_id, req_id)
        if req_id < self._last_applied_req_id or self._image_provider is None:
            return
        self._last_applied_req_id = req_id
        if total_frames != self._frame_count:
            self._frame_count = total_frames
            self.frameCountChanged.emit()
        if clamped_idx != self._current_frame:
            self._current_frame = clamped_idx
            self.currentFrameChanged.emit()
        if total_frames <= 1 and self._is_playing:
            self._set_playing(False)
        if isinstance(pick_snapshot, dict):
            self._last_pick_snapshot = pick_snapshot
        if isinstance(edit_hud, dict):
            if edit_hud.get("active"):
                cc = int(edit_hud.get("clash_count", 0))
                ds = str(edit_hud.get("delta_summary") or "")
                hud_txt = f"{ds} · {cc} clash{'es' if cc != 1 else ''}"
            else:
                cc = 0
                hud_txt = ""
            if hud_txt != self._edit_hud_text or cc != self._edit_clash_count:
                self._edit_hud_text = hud_txt
                self._edit_clash_count = cc
                self.editHudChanged.emit()
        self._image_provider.set_image(qimg)
        self._live_rev += 1
        self._live_preview_source = f"image://vtk/live?rev={self._live_rev}"
        self._live_info_text = info
        self.livePreviewSourceChanged.emit()
        self.liveInfoTextChanged.emit()

    @Slot(int, str)
    def _on_vtk_frame_failed(self, req_id: int, error_msg: str) -> None:
        self._last_completed_req_id = max(self._last_completed_req_id, req_id)
        if req_id < self._last_applied_req_id:
            return
        self._last_applied_req_id = req_id
        self._live_info_text = f"Preview error: {error_msg}"
        self.liveInfoTextChanged.emit()
        self._set_playing(False)

    def wait_for_preview(self, timeout_ms: int = 15000) -> bool:
        """Request a full-quality preview and pump Qt events until it completes."""
        target = self._request_live_preview(interactive=False)
        if target == 0:
            return False
        deadline = time.monotonic() + (timeout_ms / 1000.0)
        while self._last_completed_req_id < target and time.monotonic() < deadline:
            QGuiApplication.processEvents()
            time.sleep(0.01)
        QGuiApplication.processEvents()
        return self._last_completed_req_id >= target

    @Slot()
    def shutdown(self) -> None:
        """Stop timers, cancel any Blender render, and cleanly terminate the VTK worker."""
        if self._shutdown_done:
            return
        self._shutdown_done = True
        self._live_timer.stop()
        self._settle_timer.stop()
        self.pausePlayback()
        self.cancelRender()
        if self._agent_worker is not None and self._agent_worker.isRunning():
            self._agent_worker.quit()
            if not self._agent_worker.wait(500):
                self._agent_worker.terminate()
                self._agent_worker.wait(500)
        self._recipe_gen += 1
        recipe_workers = list(self._active_recipe_workers)
        if self._recipe_worker is not None and self._recipe_worker not in recipe_workers:
            recipe_workers.append(self._recipe_worker)
        self._recipe_worker = None
        self._active_recipe_workers.clear()
        for rw in recipe_workers:
            try:
                if rw.isRunning():
                    rw.quit()
                    if not rw.wait(500):
                        rw.terminate()
                        rw.wait(500)
            except RuntimeError:
                pass
        self._edit_agent_gen += 1
        edit_workers = list(self._active_edit_agent_workers)
        if self._edit_agent_worker is not None and self._edit_agent_worker not in edit_workers:
            edit_workers.append(self._edit_agent_worker)
        self._edit_agent_worker = None
        self._active_edit_agent_workers.clear()
        for ew in edit_workers:
            try:
                if ew.isRunning():
                    ew.quit()
                    if not ew.wait(500):
                        ew.terminate()
                        ew.wait(500)
            except RuntimeError:
                pass
        if self._vtk_worker is not None:
            self._vtk_worker.shutdown()

    @Slot()
    def requestQuit(self) -> None:
        """Cleanly stop background work and force the Qt event loop to exit."""
        self.shutdown()
        app = QGuiApplication.instance()
        if app is not None:
            QTimer.singleShot(0, lambda: app.exit(0))

    def _set_preview_mode(self, mode: str) -> None:
        m = mode.strip().lower()
        if m == "live" and not VTK_AVAILABLE:
            return
        if m not in ("live", "blender") or m == self._preview_mode:
            return
        if m != "live":
            self._set_playing(False)
        self._preview_mode = m
        self.previewModeChanged.emit()
        if m == "live":
            self._request_live_preview(interactive=False)

    def _set_status(self, text: str) -> None:
        if self._status_text != text:
            self._status_text = text
            self.statusTextChanged.emit()

    def _set_error(self, text: str) -> None:
        if self._error_text != text:
            self._error_text = text
            self.errorTextChanged.emit()

    def _set_rendering(self, value: bool) -> None:
        if self._is_rendering != value:
            self._is_rendering = value
            self.isRenderingChanged.emit()

    def _append_log(self, chunk: str) -> None:
        if not chunk:
            return
        self._log_text += chunk
        # Cap in-memory log buffer at ~120 KB so long trajectory logs stay snappy
        if len(self._log_text) > 120_000:
            self._log_text = self._log_text[-100_000:]
        self.logTextChanged.emit()

    def _apply_config_values(self, cfg: rm.RenderConfig, emit: bool = True) -> None:
        old_struct_key = (
            getattr(self, "_input_file", ""),
            (getattr(self, "_repeat_x", 1), getattr(self, "_repeat_y", 1), getattr(self, "_repeat_z", 1)),
            getattr(self, "_frame_spec", ""),
            tuple(op.model_dump(mode="json") for op in getattr(self, "_structure_ops", [])),
        ) if emit else None
        old_bnd_key = (
            getattr(self, "_boundary", "vesta"),
            round(float(getattr(self, "_bond_scale", 1.20)), 4),
        ) if emit else None
        rep = cfg.repeat if cfg.repeat is not None else (1, 1, 1)
        rot = cfg.effective_rotation()
        self._input_file = str(cfg.input_file)
        self._output_file = str(cfg.output)
        self._svg_out = str(cfg.svg_out)
        self._svg_only = bool(cfg.svg_only)
        self._save_blend = cfg.blend_out is None or bool(cfg.blend_out)
        self._blend_out = "" if cfg.blend_out is None else str(cfg.blend_out)
        self._boundary = str(cfg.boundary)
        self._bond_scale = float(cfg.bond_scale)
        self._repeat_x = int(rep[0])
        self._repeat_y = int(rep[1])
        self._repeat_z = int(rep[2])
        self._frame_spec = "" if cfg.frame is None else str(cfg.frame)
        self._fps = float(cfg.fps)
        self._save_frames = bool(cfg.save_frames)
        self._frames_dir = str(cfg.frames_dir)
        self._unit_cell = bool(cfg.unit_cell)

        self._color_scheme = str(cfg.color_scheme)
        self._material = str(cfg.material)
        self._representation = str(cfg.representation)
        self._bg_color = str(cfg.bg_color)
        self._atom_colors = ", ".join(f"{el}={col}" for el, col in cfg.atom_color.items())

        self._projection = str(cfg.projection)
        self._zoom = float(cfg.zoom)
        self._rx = float(rot[0])
        self._ry = float(rot[1])
        self._rz = float(rot[2])
        self._tx = float(cfg.translate[0])
        self._ty = float(cfg.translate[1])
        self._tz = float(cfg.translate[2])
        self._sync_rot_mat()
        self._view_dir_x = float(cfg.view_dir[0])
        self._view_dir_y = float(cfg.view_dir[1])
        self._view_dir_z = float(cfg.view_dir[2])
        self._width = int(cfg.width)
        self._height = int(cfg.height)
        self._samples = int(cfg.samples)

        self._light_preset = str(cfg.light_preset)
        self._light_energy = float(cfg.light_energy)
        self._light_azimuth = float(cfg.light_azimuth)
        self._light_elevation = float(cfg.light_elevation)
        self._light_size = float(cfg.light_size)
        self._env_strength = "" if cfg.env_strength is None else _fmt_num(cfg.env_strength)
        self._exposure = float(cfg.exposure)
        self._shadows = bool(cfg.shadows)
        self._key_energy = "" if cfg.key_energy is None else _fmt_num(cfg.key_energy)
        self._fill_energy = "" if cfg.fill_energy is None else _fmt_num(cfg.fill_energy)
        self._rim_energy = "" if cfg.rim_energy is None else _fmt_num(cfg.rim_energy)
        self._top_energy = "" if cfg.top_energy is None else _fmt_num(cfg.top_energy)
        self._key_color = "" if cfg.key_color is None else str(cfg.key_color)
        self._fill_color = "" if cfg.fill_color is None else str(cfg.fill_color)
        self._rim_color = "" if cfg.rim_color is None else str(cfg.rim_color)
        self._top_color = "" if cfg.top_color is None else str(cfg.top_color)
        self._key_pos = _fmt_vec3(cfg.key_pos)
        self._fill_pos = _fmt_vec3(cfg.fill_pos)
        self._rim_pos = _fmt_vec3(cfg.rim_pos)
        self._top_pos = _fmt_vec3(cfg.top_pos)
        self._custom_lights = list(cfg.lights)
        self._selections = list(cfg.selections)
        self._structure_ops = list(cfg.structure_ops)
        self._blender_exe = cfg.blender
        self._ffmpeg_exe = cfg.ffmpeg

        if emit and old_struct_key is not None:
            new_struct_key = (
                self._input_file,
                (self._repeat_x, self._repeat_y, self._repeat_z),
                self._frame_spec,
                tuple(op.model_dump(mode="json") for op in self._structure_ops),
            )
            new_bnd_key = (self._boundary, round(float(self._bond_scale), 4))
            if new_struct_key != old_struct_key:
                self._clear_picks_internal(emit=True, invalidate_snapshot=True)
                self._clear_edit_hud_internal(emit=True)
                self.cancelEditAgent()
                self._sel_ctx_key = None
            elif old_bnd_key is not None and new_bnd_key != old_bnd_key:
                self._pick_tether = None
                self._last_pick_snapshot = {}
                self._sel_ctx_key = None
                self.cancelEditAgent()
                self.pickedAtomsChanged.emit()

        theme_changed = False
        if cfg.ui_theme is not None:
            try:
                resolved_theme = _resolve_ui_theme(cfg.ui_theme)
            except ValueError:
                resolved_theme = self._ui_theme
            if resolved_theme != self._ui_theme:
                self._ui_theme = resolved_theme
                _apply_qt_theme_palette(resolved_theme)
                _save_user_gui_config({"ui_theme": resolved_theme})
                theme_changed = True

        if emit:
            for sig in (
                self.inputFileChanged,
                self.outputFileChanged,
                self.svgOutChanged,
                self.svgOnlyChanged,
                self.saveBlendChanged,
                self.blendOutChanged,
                self.boundaryChanged,
                self.bondScaleChanged,
                self.repeatXChanged,
                self.repeatYChanged,
                self.repeatZChanged,
                self.frameSpecChanged,
                self.fpsChanged,
                self.saveFramesChanged,
                self.unitCellChanged,
                self.colorSchemeChanged,
                self.materialChanged,
                self.representationChanged,
                self.bgColorChanged,
                self.atomColorsChanged,
                self.projectionChanged,
                self.zoomChanged,
                self.rxChanged,
                self.ryChanged,
                self.rzChanged,
                self.txChanged,
                self.tyChanged,
                self.tzChanged,
                self.viewDirXChanged,
                self.viewDirYChanged,
                self.viewDirZChanged,
                self.widthChanged,
                self.heightChanged,
                self.samplesChanged,
                self.lightPresetChanged,
                self.lightEnergyChanged,
                self.lightAzimuthChanged,
                self.lightElevationChanged,
                self.lightSizeChanged,
                self.envStrengthChanged,
                self.exposureChanged,
                self.shadowsChanged,
                self.keyEnergyChanged,
                self.fillEnergyChanged,
                self.rimEnergyChanged,
                self.topEnergyChanged,
                self.keyColorChanged,
                self.fillColorChanged,
                self.rimColorChanged,
                self.topColorChanged,
                self.keyPosChanged,
                self.fillPosChanged,
                self.rimPosChanged,
                self.topPosChanged,
                self.selectionsChanged,
                self.structureOpsChanged,
            ):
                sig.emit()
            if theme_changed:
                self.uiThemeChanged.emit()
            self._refresh_cli_command(emit=True)

    def build_config(self) -> rm.RenderConfig:
        """Build and validate a RenderConfig from the current UI state."""
        repeat = None
        if (self._repeat_x, self._repeat_y, self._repeat_z) != (1, 1, 1):
            repeat = (int(self._repeat_x), int(self._repeat_y), int(self._repeat_z))

        if not self._save_blend:
            blend_out: Optional[str] = ""
        else:
            b = self._blend_out.strip()
            blend_out = b if b else None

        atom_color_dict = _parse_atom_colors_text(self._atom_colors)

        def _opt_str(val: str) -> Optional[str]:
            s = val.strip()
            return s if s else None

        payload: dict[str, Any] = {
            "input_file": self._input_file.strip(),
            "output": self._output_file.strip(),
            "svg_out": self._svg_out.strip(),
            "svg_only": bool(self._svg_only),
            "blend_out": blend_out,
            "frame": _opt_str(self._frame_spec),
            "fps": float(self._fps),
            "save_frames": bool(self._save_frames),
            "frames_dir": self._frames_dir.strip(),
            "repeat": repeat,
            "bond_scale": float(self._bond_scale),
            "boundary": self._boundary,
            "color_scheme": self._color_scheme,
            "material": self._material,
            "representation": self._representation,
            "atom_color": atom_color_dict,
            "selections": [r.model_dump() for r in self._selections],
            "structure_ops": [op.model_dump(mode="json") for op in self._structure_ops],
            "bg_color": self._bg_color.strip(),
            "rotate": (0.0, 0.0, 0.0),
            "rx": float(self._rx),
            "ry": float(self._ry),
            "rz": float(self._rz),
            "translate": (float(self._tx), float(self._ty), float(self._tz)),
            "view_dir": (float(self._view_dir_x), float(self._view_dir_y), float(self._view_dir_z)),
            "projection": self._projection,
            "zoom": float(self._zoom),
            "light_preset": self._light_preset,
            "light_energy": float(self._light_energy),
            "light_azimuth": float(self._light_azimuth),
            "light_elevation": float(self._light_elevation),
            "light_size": float(self._light_size),
            "key_energy": _parse_optional_float(self._key_energy, "Key energy"),
            "fill_energy": _parse_optional_float(self._fill_energy, "Fill energy"),
            "rim_energy": _parse_optional_float(self._rim_energy, "Rim energy"),
            "top_energy": _parse_optional_float(self._top_energy, "Top energy"),
            "key_color": _opt_str(self._key_color),
            "fill_color": _opt_str(self._fill_color),
            "rim_color": _opt_str(self._rim_color),
            "top_color": _opt_str(self._top_color),
            "key_pos": _parse_optional_vec3(self._key_pos, "Key position"),
            "fill_pos": _parse_optional_vec3(self._fill_pos, "Fill position"),
            "rim_pos": _parse_optional_vec3(self._rim_pos, "Rim position"),
            "top_pos": _parse_optional_vec3(self._top_pos, "Top position"),
            "env_strength": _parse_optional_float(self._env_strength, "Env strength"),
            "exposure": float(self._exposure),
            "shadows": bool(self._shadows),
            "lights": [lt.model_dump() for lt in self._custom_lights],
            "unit_cell": bool(self._unit_cell),
            "width": int(self._width),
            "height": int(self._height),
            "samples": int(self._samples),
            "blender": self._blender_exe,
            "ffmpeg": self._ffmpeg_exe,
            "ui_theme": self._ui_theme,
        }
        return rm.RenderConfig.model_validate(payload)

    def _build_cli_string(self) -> str:
        d = self._defaults
        parts = ["render_atoms.py"]
        inp = self._input_file.strip()
        if inp:
            parts.append(inp)
        if self._output_file.strip():
            parts.extend(["-o", self._output_file.strip()])
        if self._svg_out.strip():
            parts.extend(["--svg-out", self._svg_out.strip()])
        if self._svg_only:
            parts.append("--svg-only")
        if not self._save_blend:
            parts.extend(["--blend-out", ""])
        elif self._blend_out.strip():
            parts.extend(["--blend-out", self._blend_out.strip()])
        if self._frame_spec.strip():
            parts.extend(["--frame", self._frame_spec.strip()])
        if abs(self._fps - float(d.fps)) > 1e-6:
            parts.extend(["--fps", _fmt_num(self._fps)])
        if self._save_frames:
            parts.append("--save-frames")
        if (self._repeat_x, self._repeat_y, self._repeat_z) != (1, 1, 1):
            parts.extend(["--repeat", str(self._repeat_x), str(self._repeat_y), str(self._repeat_z)])
        if abs(self._bond_scale - float(d.bond_scale)) > 1e-6:
            parts.extend(["--bond-scale", _fmt_num(self._bond_scale)])
        if self._boundary != d.boundary:
            parts.extend(["--boundary", self._boundary])
        if self._color_scheme != d.color_scheme:
            parts.extend(["--color-scheme", self._color_scheme])
        if self._material != d.material:
            parts.extend(["--material", self._material])
        if self._representation != d.representation:
            parts.extend(["--representation", self._representation])
        if self._bg_color.strip() and self._bg_color.strip().lower() != d.bg_color.lower():
            parts.extend(["--bg-color", self._bg_color.strip()])
        if self._atom_colors.strip():
            try:
                for el, col in _parse_atom_colors_text(self._atom_colors).items():
                    parts.extend(["--atom-color", f"{el}={col}"])
            except ValueError:
                pass
        if self._selections:
            from render_atoms.selections import format_cli_select_spec

            for rule in self._selections:
                if rule.enabled:
                    parts.extend(["--select", format_cli_select_spec(rule.model_dump())])
        if self._structure_ops:
            from render_atoms.structure_edit import format_cli_edit_spec

            for op in self._structure_ops:
                if op.enabled:
                    parts.extend(["--edit", format_cli_edit_spec(op)])
        if self._projection != d.projection:
            parts.extend(["--projection", self._projection])
        if abs(self._zoom - float(d.zoom)) > 1e-4:
            parts.extend(["--zoom", _fmt_num(round(self._zoom, 2))])
        if abs(round(self._rx, 1) - float(d.rx)) > 1e-6:
            parts.extend(["--rx", _fmt_num(round(self._rx, 1))])
        if abs(round(self._ry, 1) - float(d.ry)) > 1e-6:
            parts.extend(["--ry", _fmt_num(round(self._ry, 1))])
        if abs(round(self._rz, 1) - float(d.rz)) > 1e-6:
            parts.extend(["--rz", _fmt_num(round(self._rz, 1))])
        if abs(self._tx) > 1e-6 or abs(self._ty) > 1e-6 or abs(self._tz) > 1e-6:
            parts.extend([
                "--translate",
                _fmt_num(round(self._tx, 2)),
                _fmt_num(round(self._ty, 2)),
                _fmt_num(round(self._tz, 2)),
            ])
        if (
            abs(self._view_dir_x - float(d.view_dir[0])) > 1e-6
            or abs(self._view_dir_y - float(d.view_dir[1])) > 1e-6
            or abs(self._view_dir_z - float(d.view_dir[2])) > 1e-6
        ):
            parts.extend(
                [
                    "--view-dir",
                    _fmt_num(self._view_dir_x),
                    _fmt_num(self._view_dir_y),
                    _fmt_num(self._view_dir_z),
                ]
            )
        if not self._unit_cell:
            parts.append("--no-unit-cell")
        if self._light_preset != d.light_preset:
            parts.extend(["--light-preset", self._light_preset])
        if abs(self._light_energy - float(d.light_energy)) > 1e-6:
            parts.extend(["--light-energy", _fmt_num(self._light_energy)])
        if abs(self._light_azimuth - float(d.light_azimuth)) > 1e-6:
            parts.extend(["--light-azimuth", _fmt_num(self._light_azimuth)])
        if abs(self._light_elevation - float(d.light_elevation)) > 1e-6:
            parts.extend(["--light-elevation", _fmt_num(self._light_elevation)])
        if abs(self._light_size - float(d.light_size)) > 1e-6:
            parts.extend(["--light-size", _fmt_num(self._light_size)])
        if self._env_strength.strip():
            parts.extend(["--env-strength", self._env_strength.strip()])
        if abs(self._exposure - float(d.exposure)) > 1e-6:
            parts.extend(["--exposure", _fmt_num(self._exposure)])
        if not self._shadows:
            parts.append("--no-shadows")
        for flag, val in (
            ("--key-energy", self._key_energy),
            ("--fill-energy", self._fill_energy),
            ("--rim-energy", self._rim_energy),
            ("--top-energy", self._top_energy),
            ("--key-color", self._key_color),
            ("--fill-color", self._fill_color),
            ("--rim-color", self._rim_color),
            ("--top-color", self._top_color),
        ):
            if val.strip():
                parts.extend([flag, val.strip()])
        for flag, val, label in (
            ("--key-pos", self._key_pos, "Key position"),
            ("--fill-pos", self._fill_pos, "Fill position"),
            ("--rim-pos", self._rim_pos, "Rim position"),
            ("--top-pos", self._top_pos, "Top position"),
        ):
            if val.strip():
                try:
                    vx, vy, vz = _parse_optional_vec3(val, label) or (0.0, 0.0, 0.0)
                    parts.extend([flag, _fmt_num(vx), _fmt_num(vy), _fmt_num(vz)])
                except ValueError:
                    pass
        if self._width != int(d.width):
            parts.extend(["--width", str(self._width)])
        if self._height != int(d.height):
            parts.extend(["--height", str(self._height)])
        if self._samples != int(d.samples):
            parts.extend(["--samples", str(self._samples)])
        return " ".join(shlex.quote(p) for p in parts)

    def _refresh_cli_command(self, emit: bool = True) -> None:
        cmd = self._build_cli_string()
        if cmd != self._cli_command:
            self._cli_command = cmd
            if emit:
                self.cliCommandChanged.emit()

    def _resolve_preview_target(self, cfg: rm.RenderConfig) -> Optional[Path]:
        stem = Path(cfg.input_file).resolve().stem
        raw_out = cfg.output.strip()
        if cfg.svg_only:
            if cfg.svg_out.strip():
                return Path(cfg.svg_out.strip()).resolve()
            if raw_out.lower().endswith(".svg"):
                return Path(raw_out).resolve()
            return None
        if raw_out:
            p = Path(raw_out).resolve()
            if p.suffix.lower() in rm.VIDEO_EXTENSIONS:
                return None
            if p.suffix.lower() == ".svg":
                return p
            return p
        return Path(f"{stem}_render.png").resolve()

    def _cleanup_temp_cfg(self) -> None:
        if self._temp_cfg_path is not None:
            try:
                self._temp_cfg_path.unlink(missing_ok=True)
            except OSError:
                pass
            self._temp_cfg_path = None

    # ---- Slots ----

    @Slot(str, result=str)
    def urlToPath(self, url_str: str) -> str:
        s = url_str.strip()
        if not s:
            return ""
        url = QUrl(s)
        if url.isLocalFile():
            return url.toLocalFile()
        return s

    @Slot(str)
    def applyScenePreset(self, name: str) -> None:
        try:
            key = rm._resolve_scene_preset(name)
            preset = rm.SCENE_PRESETS[key]
            cur_cfg = self.build_config()
            update = dict(preset)
            update.update(
                {
                    "rotate": (0.0, 0.0, 0.0),
                    "env_strength": None,
                    "key_energy": None,
                    "fill_energy": None,
                    "rim_energy": None,
                    "top_energy": None,
                    "key_color": None,
                    "fill_color": None,
                    "rim_color": None,
                    "top_color": None,
                    "key_pos": None,
                    "fill_pos": None,
                    "rim_pos": None,
                    "top_pos": None,
                    "lights": [],
                }
            )
            new_cfg = cur_cfg.model_copy(update=update)
        except Exception as exc:
            self._set_error(f"Failed to apply preset {name!r}: {exc}")
            self._set_status("Preset failed")
            return
        self._apply_config_values(new_cfg, emit=True)
        self._set_active_preset(key)
        self._set_error("")
        self._set_status(f"Preset: {key}")
        if self._preview_mode == "live" and VTK_AVAILABLE:
            self._request_live_preview(interactive=False)

    def _get_current_cell(self) -> Optional[np.ndarray]:
        inp = self._input_file.strip()
        if not inp:
            return None
        path = Path(inp).expanduser().resolve()
        if not path.is_file():
            return None
        mtime = path.stat().st_mtime_ns
        frame_spec = self._frame_spec.strip()
        key = (str(path), mtime, frame_spec, int(self._current_frame))
        if key == self._cell_cache_key:
            return self._cell_cache_mat
        try:
            from ase.io import read as ase_read

            ase_idx = rm._parse_frame_index(frame_spec or None)
            loaded = ase_read(str(path), index=ase_idx)
            atoms_list = loaded if isinstance(loaded, list) else [loaded]
            if not atoms_list:
                return None
            idx = max(0, min(int(self._current_frame), len(atoms_list) - 1))
            at = atoms_list[idx]
            mat = np.array(at.get_cell(), dtype=float) if bool(at.pbc.any()) else None
        except Exception:
            mat = None
        self._cell_cache_key = key
        self._cell_cache_mat = mat
        return mat

    @Slot(str, result="QVariantMap")
    def orientationAngles(self, name: str) -> dict[str, float]:
        """Return (rx, ry, rz, viewDir) for vesta, a, b, c, a*, b*, or c*."""
        try:
            rx, ry, rz = rm._compute_orientation_euler(self._get_current_cell(), name)
        except Exception as exc:
            self._set_error(str(exc))
            return {"rx": float(self._rx), "ry": float(self._ry), "rz": float(self._rz), "viewDirX": 0.0, "viewDirY": 0.0, "viewDirZ": 1.0}
        return {"rx": float(rx), "ry": float(ry), "rz": float(rz), "viewDirX": 0.0, "viewDirY": 0.0, "viewDirZ": 1.0}

    @Slot(str)
    def applyOrientation(self, name: str) -> None:
        """Snap the live camera view to vesta, a, b, c, a*, b*, or c*."""
        try:
            key = rm._resolve_orientation(name)
            rx, ry, rz = rm._compute_orientation_euler(self._get_current_cell(), key)
        except Exception as exc:
            self._set_error(str(exc))
            return
        self.applyRotationPreset(rx, ry, rz)
        self._set_status(f"View: {key}")

    @Slot(float, float, float)
    def nudgeTranslate(self, dx: float, dy: float, dz: float) -> None:
        self._tx = round(self._tx + float(dx), 3)
        self._ty = round(self._ty + float(dy), 3)
        self._tz = round(self._tz + float(dz), 3)
        self.txChanged.emit()
        self.tyChanged.emit()
        self.tzChanged.emit()
        self._set_active_preset("")
        self._refresh_cli_command()
        if self._preview_mode == "live" and VTK_AVAILABLE:
            self._schedule_live_preview()

    @Slot()
    def resetTranslation(self) -> None:
        self._tx = 0.0
        self._ty = 0.0
        self._tz = 0.0
        self.txChanged.emit()
        self.tyChanged.emit()
        self.tzChanged.emit()
        self._set_active_preset("")
        self._refresh_cli_command()
        if self._preview_mode == "live" and VTK_AVAILABLE:
            self._schedule_live_preview()

    @Slot(float, float, float)
    def applyRotationPreset(self, rx: float, ry: float, rz: float) -> None:
        self._rx = float(rx)
        self._ry = float(ry)
        self._rz = float(rz)
        self._sync_rot_mat()
        self._view_dir_x = 0.0
        self._view_dir_y = 0.0
        self._view_dir_z = 1.0
        self.rxChanged.emit()
        self.ryChanged.emit()
        self.rzChanged.emit()
        self.viewDirXChanged.emit()
        self.viewDirYChanged.emit()
        self.viewDirZChanged.emit()
        self._set_active_preset("")
        self._refresh_cli_command()
        if self._preview_mode == "live" and VTK_AVAILABLE:
            self._schedule_live_preview()

    @Slot(float, float, bool)
    def dragRotate(self, dx: float, dy: float, roll_mode: bool = False) -> None:
        cam_right, cam_up, cam_front = _camera_basis(
            (self._view_dir_x, self._view_dir_y, self._view_dir_z)
        )
        if roll_mode:
            r_delta = _axis_angle_matrix(cam_front, float(dx) * 0.45)
        else:
            r_yaw = _axis_angle_matrix(cam_up, float(dx) * 0.45)
            r_pitch = _axis_angle_matrix(cam_right, float(dy) * 0.45)
            r_delta = r_pitch @ r_yaw
        r_next = r_delta @ self._rot_mat
        # Keep the accumulated rotation strictly orthonormal (SO(3)) to avoid drift/scale
        u, _, vt = np.linalg.svd(r_next)
        r_next = u @ vt
        if float(np.linalg.det(r_next)) < 0.0:
            u[:, -1] *= -1.0
            r_next = u @ vt
        self._rot_mat = r_next
        rx, ry, rz = _decompose_xyz_deg(r_next)
        self._rx = rx
        self._ry = ry
        self._rz = rz
        self.rxChanged.emit()
        self.ryChanged.emit()
        self.rzChanged.emit()
        self._set_active_preset("")
        self._refresh_cli_command()
        if self._preview_mode == "live" and VTK_AVAILABLE:
            self._request_live_preview(interactive=True)

    @Slot(float)
    def zoomBy(self, factor: float) -> None:
        new_zoom = max(0.25, min(10.0, self._zoom * float(factor)))
        new_zoom = round(new_zoom, 2)
        if abs(new_zoom - self._zoom) < 1e-6:
            return
        self._zoom = new_zoom
        self.zoomChanged.emit()
        self._set_active_preset("")
        self._refresh_cli_command()
        if self._preview_mode == "live" and VTK_AVAILABLE:
            self._request_live_preview(interactive=True)

    @Slot()
    def resetZoom(self) -> None:
        if abs(self._zoom - 1.0) < 1e-6:
            return
        self._zoom = 1.0
        self.zoomChanged.emit()
        self._refresh_cli_command()
        if self._preview_mode == "live" and VTK_AVAILABLE:
            self._request_live_preview(interactive=False)

    @Slot(float, float)
    def dragLights(self, dx: float, dy: float) -> None:
        az = self._light_azimuth + float(dx) * 0.5
        while az > 180.0:
            az -= 360.0
        while az < -180.0:
            az += 360.0
        el = max(-90.0, min(90.0, self._light_elevation - float(dy) * 0.5))
        self._light_azimuth = round(az, 1)
        self._light_elevation = round(el, 1)
        self.lightAzimuthChanged.emit()
        self.lightElevationChanged.emit()
        self._set_active_preset("")
        self._refresh_cli_command()
        if self._preview_mode == "live" and VTK_AVAILABLE:
            self._request_live_preview(interactive=True)

    @Slot(int, int)
    def setViewportSize(self, width: int, height: int) -> None:
        w = int(width)
        h = int(height)
        if w < 64 or h < 64:
            return
        if abs(w - self._viewport_w) <= 1 and abs(h - self._viewport_h) <= 1:
            return
        self._viewport_w = w
        self._viewport_h = h
        if self._render_req_id > 0 and self._preview_mode == "live" and VTK_AVAILABLE:
            self._request_live_preview(interactive=True)

    @Slot()
    def refreshLivePreview(self) -> None:
        if VTK_AVAILABLE and self._image_provider is not None:
            self._request_live_preview(interactive=False)

    @Slot()
    def togglePlay(self) -> None:
        if self._frame_count <= 1 or self._preview_mode != "live":
            return
        self._set_playing(not self._is_playing)

    @Slot()
    def pausePlayback(self) -> None:
        self._set_playing(False)

    @Slot(int)
    def seekFrame(self, index: int) -> None:
        if self._frame_count <= 0:
            return
        clamped = max(0, min(int(index), self._frame_count - 1))
        if clamped != self._current_frame:
            self._current_frame = clamped
            self._clear_picks_internal(emit=True, invalidate_snapshot=True)
            self.currentFrameChanged.emit()
        if self._preview_mode == "live" and VTK_AVAILABLE:
            self._request_live_preview(interactive=True)

    @Slot(int)
    def stepFrame(self, delta: int) -> None:
        if self._frame_count <= 1:
            return
        self._set_playing(False)
        target = self._current_frame + int(delta)
        if self._loop_playback:
            target %= self._frame_count
        else:
            target = max(0, min(target, self._frame_count - 1))
        self.seekFrame(target)

    @Slot()
    def firstFrame(self) -> None:
        self._set_playing(False)
        self.seekFrame(0)

    @Slot()
    def lastFrame(self) -> None:
        self._set_playing(False)
        self.seekFrame(max(0, self._frame_count - 1))

    @Slot("QVariantMap", result=bool)
    def applyPanel(self, values: dict[str, Any]) -> bool:
        """Atomically validate and apply staged popup panel values."""
        field_map: dict[str, tuple[str, Any, str, bool, bool]] = {
            # Structure
            "inputFile": ("_input_file", str, "inputFileChanged", True, True),
            "outputFile": ("_output_file", str, "outputFileChanged", True, False),
            "svgOut": ("_svg_out", str, "svgOutChanged", True, False),
            "svgOnly": ("_svg_only", bool, "svgOnlyChanged", True, False),
            "saveBlend": ("_save_blend", bool, "saveBlendChanged", True, False),
            "blendOut": ("_blend_out", str, "blendOutChanged", True, False),
            "unitCell": ("_unit_cell", bool, "unitCellChanged", True, True),
            "boundary": ("_boundary", str, "boundaryChanged", True, True),
            "bondScale": ("_bond_scale", float, "bondScaleChanged", True, True),
            "repeatX": ("_repeat_x", int, "repeatXChanged", True, True),
            "repeatY": ("_repeat_y", int, "repeatYChanged", True, True),
            "repeatZ": ("_repeat_z", int, "repeatZChanged", True, True),
            "frameSpec": ("_frame_spec", str, "frameSpecChanged", True, True),
            "fps": ("_fps", float, "fpsChanged", True, True),
            "saveFrames": ("_save_frames", bool, "saveFramesChanged", True, False),
            # Style
            "representation": ("_representation", str, "representationChanged", True, True),
            "colorScheme": ("_color_scheme", str, "colorSchemeChanged", True, True),
            "material": ("_material", str, "materialChanged", True, True),
            "bgColor": ("_bg_color", str, "bgColorChanged", True, True),
            "atomColors": ("_atom_colors", str, "atomColorsChanged", True, True),
            "reflectMaterials": ("_reflect_materials", bool, "reflectMaterialsChanged", False, True),
            "uiTheme": ("_ui_theme", _resolve_ui_theme, "uiThemeChanged", False, False),
            # Camera
            "projection": ("_projection", str, "projectionChanged", True, True),
            "zoom": ("_zoom", lambda v: max(0.25, min(10.0, float(v))), "zoomChanged", True, True),
            "rx": ("_rx", float, "rxChanged", True, True),
            "ry": ("_ry", float, "ryChanged", True, True),
            "rz": ("_rz", float, "rzChanged", True, True),
            "tx": ("_tx", float, "txChanged", True, True),
            "ty": ("_ty", float, "tyChanged", True, True),
            "tz": ("_tz", float, "tzChanged", True, True),
            "viewDirX": ("_view_dir_x", float, "viewDirXChanged", True, True),
            "viewDirY": ("_view_dir_y", float, "viewDirYChanged", True, True),
            "viewDirZ": ("_view_dir_z", float, "viewDirZChanged", True, True),
            "showAxes": ("_show_axes", bool, "showAxesChanged", False, True),
            "width": ("_width", int, "widthChanged", True, True),
            "height": ("_height", int, "heightChanged", True, True),
            "samples": ("_samples", int, "samplesChanged", True, False),
            # Lights
            "lightPreset": ("_light_preset", str, "lightPresetChanged", True, True),
            "lightEnergy": ("_light_energy", float, "lightEnergyChanged", True, True),
            "lightAzimuth": ("_light_azimuth", float, "lightAzimuthChanged", True, True),
            "lightElevation": ("_light_elevation", float, "lightElevationChanged", True, True),
            "lightSize": ("_light_size", float, "lightSizeChanged", True, True),
            "exposure": ("_exposure", float, "exposureChanged", True, True),
            "envStrength": ("_env_strength", str, "envStrengthChanged", True, True),
            "shadows": ("_shadows", bool, "shadowsChanged", True, True),
            "reflectLights": ("_reflect_lights", bool, "reflectLightsChanged", False, True),
            "showLights": ("_show_lights", bool, "showLightsChanged", False, True),
            "keyEnergy": ("_key_energy", str, "keyEnergyChanged", True, True),
            "fillEnergy": ("_fill_energy", str, "fillEnergyChanged", True, True),
            "rimEnergy": ("_rim_energy", str, "rimEnergyChanged", True, True),
            "topEnergy": ("_top_energy", str, "topEnergyChanged", True, True),
            "keyColor": ("_key_color", str, "keyColorChanged", True, True),
            "fillColor": ("_fill_color", str, "fillColorChanged", True, True),
            "rimColor": ("_rim_color", str, "rimColorChanged", True, True),
            "topColor": ("_top_color", str, "topColorChanged", True, True),
            "keyPos": ("_key_pos", str, "keyPosChanged", True, True),
            "fillPos": ("_fill_pos", str, "fillPosChanged", True, True),
            "rimPos": ("_rim_pos", str, "rimPosChanged", True, True),
            "topPos": ("_top_pos", str, "topPosChanged", True, True),
            # Selections
            "selections": ("_selections", self._coerce_selection_rules, "selectionsChanged", True, True),
        }

        prev: dict[str, Any] = {}
        changed_signals: list[str] = []
        cli_dirty = False
        live_dirty = False
        fps_changed = False

        try:
            parsed: dict[str, tuple[str, Any, str, bool, bool]] = {}
            for key, raw_val in values.items():
                spec = field_map.get(str(key))
                if spec is None:
                    continue
                attr, conv, sig_name, affects_cli, affects_live = spec
                parsed[str(key)] = (attr, conv(raw_val), sig_name, affects_cli, affects_live)

            for key, (attr, new_val, sig_name, affects_cli, affects_live) in parsed.items():
                old_val = getattr(self, attr)
                if old_val != new_val:
                    prev[attr] = old_val
                    setattr(self, attr, new_val)
                    changed_signals.append(sig_name)
                    if affects_cli:
                        cli_dirty = True
                    if affects_live:
                        live_dirty = True
                    if key == "fps":
                        fps_changed = True

            # Validate the combined state before committing
            self.build_config()
        except Exception as exc:
            for attr, old_val in prev.items():
                setattr(self, attr, old_val)
            self._set_error(str(exc))
            return False

        self._set_error("")
        if any(s in changed_signals for s in ("rxChanged", "ryChanged", "rzChanged")):
            self._sync_rot_mat()
        if any(s in changed_signals for s in ("inputFileChanged", "repeatXChanged", "repeatYChanged", "repeatZChanged", "frameSpecChanged")):
            self._clear_picks_internal(emit=True, invalidate_snapshot=True)
            self._clear_edit_hud_internal(emit=True)
            self.cancelEditAgent()
            self._sel_ctx_key = None
        elif any(s in changed_signals for s in ("boundaryChanged", "bondScaleChanged")):
            self._pick_tether = None
            self._last_pick_snapshot = {}
            self._sel_ctx_key = None
            if "bondScaleChanged" in changed_signals:
                self.cancelEditAgent()
            self.pickedAtomsChanged.emit()
        if "uiThemeChanged" in changed_signals:
            _apply_qt_theme_palette(self._ui_theme)
            _save_user_gui_config({"ui_theme": self._ui_theme})
        for sig_name in changed_signals:
            getattr(self, sig_name).emit()
        if fps_changed and self._is_playing:
            self._play_timer.setInterval(max(16, int(round(1000.0 / max(1.0, self._fps)))))
        if cli_dirty:
            self._set_active_preset("")
            self._refresh_cli_command()
        if live_dirty and self._preview_mode == "live" and VTK_AVAILABLE:
            self._request_live_preview(interactive=False)
        return True

    @Slot(str, result="QVariantMap")
    @Slot(str, str, result="QVariantMap")
    def parseSelectionCommand(self, instruction: str, backend: str = "") -> dict[str, Any]:
        """Parse a natural-language selection command using local parser, CLI agent, or LLM API."""
        try:
            from render_atoms.selections import parse_agent_instruction

            ctx = None
            try:
                ctx = self._get_selection_context()
            except Exception:
                ctx = None
            chosen = (backend or self._agent_backend or "auto").strip().lower()
            res = parse_agent_instruction(
                instruction,
                ctx=ctx,
                allow_llm=True,
                backend=chosen,
                runtime_creds=self._get_runtime_creds(chosen),
            )
            validated = self._coerce_selection_rules(res["rules"])
            return {
                "ok": True,
                "source": str(res["source"]),
                "rules": [self._rule_to_ui_dict(r) for r in validated],
                "error": "",
            }
        except Exception as exc:
            return {
                "ok": False,
                "source": "",
                "rules": [],
                "error": str(exc),
            }

    @Slot(dict)
    def _on_agent_parse_finished(self, result: dict[str, Any]) -> None:
        self._is_parsing_agent = False
        self.isParsingAgentChanged.emit()
        self._agent_worker = None
        self.agentParseCompleted.emit(result)

    @Slot(str)
    @Slot(str, str)
    def requestAgentParse(self, instruction: str, backend: str = "") -> None:
        """Parse locally when possible (instant) or dispatch an external agent on a QThread."""
        text = str(instruction).strip()
        if not text:
            self.agentParseCompleted.emit({
                "ok": False,
                "source": "",
                "rules": [],
                "error": "Enter a selection instruction first.",
            })
            return

        if self._is_parsing_agent:
            return

        chosen = (backend or self._agent_backend or "auto").strip().lower()
        if chosen in self._available_agent_backends and chosen != self._agent_backend:
            self._set_agent_backend(chosen)

        # Instant synchronous path for local parser (or auto when local succeeds)
        if chosen in ("local", "auto"):
            try:
                from render_atoms.selections import parse_agent_instruction

                res = parse_agent_instruction(text, ctx=None, allow_llm=False, backend="local")
                validated = self._coerce_selection_rules(res["rules"])
                self.agentParseCompleted.emit({
                    "ok": True,
                    "source": "local",
                    "rules": [self._rule_to_ui_dict(r) for r in validated],
                    "error": "",
                })
                return
            except Exception as exc:
                if chosen == "local":
                    self.agentParseCompleted.emit({
                        "ok": False,
                        "source": "",
                        "rules": [],
                        "error": str(exc),
                    })
                    return

        ctx = None
        try:
            ctx = self._get_selection_context()
        except Exception:
            ctx = None

        self._is_parsing_agent = True
        self.isParsingAgentChanged.emit()
        worker = _AgentParseWorker(text, chosen, ctx, self._get_runtime_creds(chosen), self)
        worker.parseFinished.connect(self._on_agent_parse_finished)
        worker.finished.connect(worker.deleteLater)
        self._agent_worker = worker
        worker.start()

    @staticmethod
    def _step_to_ui_dict(step: dict[str, Any]) -> dict[str, Any]:
        from render_atoms.recipe import format_patch_summary

        patch = step.get("patch") if isinstance(step.get("patch"), dict) else {}
        return {
            "id": str(step.get("id") or ""),
            "intent": str(step.get("intent") or format_patch_summary(patch)),
            "enabled": bool(step.get("enabled", True)),
            "source": str(step.get("source") or "local"),
            "patch": dict(patch),
            "patch_json": json.dumps(patch, indent=2),
            "summary": format_patch_summary(patch),
        }

    @Slot(dict)
    def _on_recipe_parse_finished(self, result: dict[str, Any]) -> None:
        sender = self.sender()
        if sender in self._active_recipe_workers:
            self._active_recipe_workers.discard(sender)
        if sender is self._recipe_worker:
            self._recipe_worker = None
        if int(result.get("gen", -1)) != self._recipe_gen:
            return
        self._is_parsing_recipe = False
        self.isParsingRecipeChanged.emit()
        self._recipe_worker = None
        self.recipeParseCompleted.emit({
            "ok": bool(result.get("ok")),
            "source": str(result.get("source") or ""),
            "step": result.get("step"),
            "error": str(result.get("error") or ""),
        })

    @Slot()
    def cancelRecipeParse(self) -> None:
        """Invalidate any in-flight async recipe parse and clear busy state."""
        self._recipe_gen += 1
        if self._is_parsing_recipe:
            self._is_parsing_recipe = False
            self.isParsingRecipeChanged.emit()

    @Slot(str)
    @Slot(str, str)
    def requestRecipeStep(self, instruction: str, backend: str = "") -> None:
        """Compile a recipe step locally (instant) or dispatch an external agent on a QThread."""
        text = str(instruction).strip()
        if not text:
            self.recipeParseCompleted.emit({
                "ok": False,
                "source": "",
                "step": None,
                "error": "Enter a scene instruction first.",
            })
            return

        if self._is_parsing_recipe:
            return

        chosen = (backend or self._agent_backend or "auto").strip().lower()
        if chosen in self._available_agent_backends and chosen != self._agent_backend:
            self._set_agent_backend(chosen)

        current_cfg = self.build_config()

        if chosen in ("local", "auto"):
            try:
                from render_atoms.recipe import compile_recipe_instruction

                res = compile_recipe_instruction(
                    text,
                    current_cfg,
                    ctx=None,
                    backend="local",
                    allow_llm=False,
                )
                self.recipeParseCompleted.emit({
                    "ok": True,
                    "source": "local",
                    "step": self._step_to_ui_dict(res["step"]),
                    "error": "",
                })
                return
            except Exception as exc:
                if chosen == "local":
                    self.recipeParseCompleted.emit({
                        "ok": False,
                        "source": "",
                        "step": None,
                        "error": str(exc),
                    })
                    return

        ctx = None
        try:
            ctx = self._get_selection_context()
        except Exception:
            ctx = None

        atoms_for_recipe = None
        try:
            atoms_for_recipe = self._get_current_home_atoms(apply_ops=True)
        except Exception:
            try:
                atoms_for_recipe = self._get_current_home_atoms(apply_ops=False)
            except Exception:
                atoms_for_recipe = None
        self._recipe_gen += 1
        gen = self._recipe_gen
        self._is_parsing_recipe = True
        self.isParsingRecipeChanged.emit()
        worker = _RecipeParseWorker(
            gen,
            text,
            chosen,
            current_cfg,
            ctx,
            atoms=atoms_for_recipe,
            runtime_creds=self._get_runtime_creds(chosen),
            parent=self,
        )
        worker.parseFinished.connect(self._on_recipe_parse_finished)
        worker.finished.connect(worker.deleteLater)
        self._active_recipe_workers.add(worker)
        self._recipe_worker = worker
        worker.start()

    @Slot(list, result=bool)
    @Slot(list, "QVariantMap", result=bool)
    def applyRecipeSteps(self, steps: list[Any], base_override: Any = None) -> bool:
        """Validate and evaluate recipe steps onto the base config, updating the live scene."""
        try:
            from render_atoms.recipe import evaluate_recipe, format_patch_summary, validate_recipe_patch

            cleaned_steps: list[dict[str, Any]] = []
            for idx, raw in enumerate(steps or []):
                if not isinstance(raw, dict):
                    raise ValueError(f"Recipe step #{idx + 1} must be an object.")
                pj = raw.get("patch_json")
                if isinstance(pj, str) and pj.strip():
                    parsed_patch = json.loads(pj)
                    if not isinstance(parsed_patch, dict):
                        raise ValueError(f"Step #{idx + 1} JSON must be an object (dict).")
                else:
                    raw_patch = raw.get("patch", {})
                    if not isinstance(raw_patch, dict):
                        raise ValueError(f"Step #{idx + 1} patch must be an object (dict).")
                    parsed_patch = raw_patch
                validated_patch = validate_recipe_patch(parsed_patch)
                cleaned_steps.append({
                    "id": str(raw.get("id") or f"s{idx + 1}"),
                    "intent": str(raw.get("intent") or format_patch_summary(validated_patch)),
                    "enabled": bool(raw.get("enabled", True)),
                    "source": str(raw.get("source") or "local"),
                    "patch": validated_patch,
                })

            if not cleaned_steps:
                self._recipe_steps = []
                self._recipe_base_cfg = None
                self.recipeStepsChanged.emit()
                self._set_error("")
                return True

            if isinstance(base_override, dict) and base_override:
                base_dict = dict(base_override)
                base_dict["input_file"] = self._input_file
                base_cfg = rm.RenderConfig.model_validate(base_dict)
                candidate_base = base_cfg.to_serializable_dict()
            elif self._recipe_base_cfg is not None:
                base_dict = dict(self._recipe_base_cfg)
                base_dict["input_file"] = self._input_file
                base_cfg = rm.RenderConfig.model_validate(base_dict)
                candidate_base = base_cfg.to_serializable_dict()
            else:
                base_cfg = self.build_config()
                candidate_base = base_cfg.to_serializable_dict()

            cell = self._get_current_cell()
            new_cfg = evaluate_recipe(base_cfg, cleaned_steps, cell=cell)
            new_cfg = new_cfg.model_copy(update={"input_file": self._input_file})

            enabled_ops = [op for op in new_cfg.structure_ops if op.enabled]
            if enabled_ops:
                self._dry_run_structure_ops(
                    new_cfg.input_file,
                    new_cfg.frame,
                    new_cfg.repeat,
                    enabled_ops,
                    float(new_cfg.bond_scale),
                )

            self._recipe_base_cfg = candidate_base
            self._recipe_steps = cleaned_steps
            self.recipeStepsChanged.emit()
            self._apply_config_values(new_cfg, emit=True)
            self._set_active_preset("")
            self._refresh_cli_command()
            if self._preview_mode == "live" and VTK_AVAILABLE:
                self._schedule_live_preview()
            self._set_error("")
            return True
        except Exception as exc:
            self._set_error(f"Recipe error: {exc}")
            return False

    @Slot(result="QVariantMap")
    def snapshotRecipeSession(self) -> dict[str, Any]:
        return {
            "steps": [dict(s) for s in self._recipe_steps],
            "base_cfg": dict(self._recipe_base_cfg) if self._recipe_base_cfg is not None else None,
            "live_cfg": self.build_config().to_serializable_dict(),
        }

    @Slot("QVariantMap")
    def restoreRecipeSession(self, snap: dict[str, Any]) -> None:
        if not isinstance(snap, dict):
            return
        raw_steps = snap.get("steps")
        self._recipe_steps = [dict(s) for s in (raw_steps or []) if isinstance(s, dict)]
        raw_base = snap.get("base_cfg")
        self._recipe_base_cfg = dict(raw_base) if isinstance(raw_base, dict) else None
        raw_live = snap.get("live_cfg")
        if isinstance(raw_live, dict) and raw_live:
            restored_cfg = rm.RenderConfig.model_validate(raw_live)
            self._apply_config_values(restored_cfg, emit=True)
            self._set_active_preset("")
            self._refresh_cli_command()
            if self._preview_mode == "live" and VTK_AVAILABLE:
                self._schedule_live_preview()
        self.recipeStepsChanged.emit()

    @Slot()
    def resetRecipeBase(self) -> None:
        """Snapshot the current live config as the recipe tape's base."""
        self._recipe_base_cfg = self.build_config().to_serializable_dict()

    # ---- Structure Editor & Viewport Picking ----

    @staticmethod
    def _strip_ui_op_keys(raw: Any) -> dict[str, Any]:
        if hasattr(raw, "model_dump"):
            d = raw.model_dump()
        elif isinstance(raw, dict):
            d = dict(raw)
        else:
            raise ValueError(f"StructureOp must be an object, got {type(raw).__name__}.")
        d.pop("summary", None)
        return d

    @staticmethod
    def _op_to_ui_dict(op: rm.StructureOp) -> dict[str, Any]:
        from render_atoms.structure_edit import format_op_summary

        d = op.model_dump(mode="json")
        d["summary"] = format_op_summary(op)
        return d

    @staticmethod
    def _dry_run_structure_ops(
        input_file: str,
        frame_spec: Optional[str],
        repeat: Optional[tuple[int, int, int]],
        enabled_ops: list[Any],
        bond_scale: float,
    ) -> dict[str, Any]:
        from ase.io import read as ase_read
        from render_atoms.structure_edit import apply_structure_ops

        path = Path(str(input_file)).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"Structure file not found: {path}")
        f_idx = rm._parse_frame_index(frame_spec or None)
        loaded = ase_read(str(path), index=f_idx)
        atoms_list = loaded if isinstance(loaded, list) else [loaded]
        if not atoms_list:
            raise ValueError(f"No structures found in {path} for frame={frame_spec!r}.")
        if len(atoms_list) > 1:
            raise ValueError(
                "Structure editing currently supports single-frame structures "
                "(pass --frame N to select one frame)."
            )
        base_at = atoms_list[0].copy()
        if repeat is not None and any(base_at.pbc):
            base_at = base_at.repeat(repeat)
        return apply_structure_ops(base_at, enabled_ops, bond_scale=bond_scale)

    @Slot(float, float, float, float, bool, result="QVariantMap")
    def pickAtomAt(self, x: float, y: float, img_w: float, img_h: float, multi: bool) -> dict[str, Any]:
        """Analytically ray-pick an atom in the offscreen VTK viewport."""
        snap = self._last_pick_snapshot
        if not VTK_AVAILABLE or not snap or img_w <= 0.0 or img_h <= 0.0:
            return {"hit": False}
        ren_w = float(snap.get("ren_w", 0))
        ren_h = float(snap.get("ren_h", 0))
        if ren_w <= 0.0 or ren_h <= 0.0:
            return {"hit": False}

        # Account for Qt Image.PreserveAspectFit letterboxing
        scale = min(float(img_w) / ren_w, float(img_h) / ren_h)
        drawn_w = ren_w * scale
        drawn_h = ren_h * scale
        off_x = 0.5 * (float(img_w) - drawn_w)
        off_y = 0.5 * (float(img_h) - drawn_h)
        nx = (float(x) - off_x) / drawn_w
        ny = (float(y) - off_y) / drawn_h

        from render_atoms.vtk_preview import pick_atom_at_normalized_pos

        res = pick_atom_at_normalized_pos(nx, ny, snap)
        if not res.get("hit"):
            if not multi:
                self._clear_picks_internal(emit=True, invalidate_snapshot=False)
                if self._preview_mode == "live" and VTK_AVAILABLE:
                    self._request_live_preview(interactive=False)
            return {"hit": False}

        hi = int(res["home_index"])
        is_bnd = bool(res["is_boundary_copy"])
        tether = (
            (tuple(float(c) for c in res["pos_visual"]), tuple(float(c) for c in res["pos_home_visual"]))
            if is_bnd
            else None
        )
        if multi:
            cur = set(self._picked_home_indices)
            if hi in cur:
                cur.discard(hi)
                self._picked_home_indices = sorted(cur)
                self._pick_tether = None
                self._last_pick_info = None
            else:
                cur.add(hi)
                self._picked_home_indices = sorted(cur)
                self._pick_tether = tether
                self._last_pick_info = dict(res)
        else:
            self._picked_home_indices = [hi]
            self._pick_tether = tether
            self._last_pick_info = dict(res)

        self.pickedAtomsChanged.emit()
        if self._preview_mode == "live" and VTK_AVAILABLE:
            self._request_live_preview(interactive=False)
        return res

    @Slot(str, result="QVariantMap")
    def selectAtomsByQuery(self, query: str) -> dict[str, Any]:
        """Select home-cell atoms matching a selections.py query (parity with apply_structure_ops)."""
        q = str(query or "").strip()
        if not q:
            return {"ok": False, "count": 0, "query": "", "error": "Enter a selection query first."}
        try:
            from ase.io import read as ase_read
            from render_atoms.selections import evaluate_selection, validate_query
            from render_atoms.structure_edit import apply_structure_ops, build_home_selection_context

            q_valid = validate_query(q)
            path = Path(self._input_file).expanduser().resolve()
            if not path.is_file():
                raise FileNotFoundError(f"Structure file not found: {path}")
            f_idx = rm._parse_frame_index(self._frame_spec.strip() or None)
            loaded = ase_read(str(path), index=f_idx)
            atoms_list = loaded if isinstance(loaded, list) else [loaded]
            if not atoms_list:
                raise ValueError(f"No structures found in {path}.")
            if len(atoms_list) > 1:
                idx = max(0, min(int(self._current_frame), len(atoms_list) - 1))
                base_at = atoms_list[idx].copy()
            else:
                base_at = atoms_list[0].copy()
                rep = (int(self._repeat_x), int(self._repeat_y), int(self._repeat_z))
                if rep != (1, 1, 1) and any(base_at.pbc):
                    base_at = base_at.repeat(rep)
                enabled_ops = [op for op in self._structure_ops if op.enabled]
                if enabled_ops:
                    base_at = apply_structure_ops(base_at, enabled_ops, bond_scale=float(self._bond_scale))["atoms"]
            ctx = build_home_selection_context(base_at, bond_scale=float(self._bond_scale))
            matched = sorted(int(i) for i in evaluate_selection(q_valid, ctx))
            self._picked_home_indices = matched
            self._pick_tether = None
            self._last_pick_info = None
            self.pickedAtomsChanged.emit()
            if self._preview_mode == "live" and VTK_AVAILABLE:
                self._request_live_preview(interactive=False)
            return {"ok": True, "count": len(matched), "query": q_valid, "error": ""}
        except Exception as exc:
            return {"ok": False, "count": 0, "query": "", "error": str(exc)}

    @Slot()
    def clearPickedAtoms(self) -> None:
        self._clear_picks_internal(emit=True, invalidate_snapshot=False)
        if self._preview_mode == "live" and VTK_AVAILABLE:
            self._request_live_preview(interactive=False)

    @Slot("QVariantMap", result="QVariantMap")
    def validateStructureOp(self, op_dict: dict[str, Any]) -> dict[str, Any]:
        try:
            cleaned = self._strip_ui_op_keys(op_dict)
            op = rm.StructureOp.model_validate(cleaned)
            ui = self._op_to_ui_dict(op)
            return {"ok": True, "op": ui, "summary": ui["summary"], "error": ""}
        except Exception as exc:
            return {"ok": False, "op": None, "summary": "", "error": str(exc)}

    @Slot(list, result=bool)
    def applyStructureOps(self, ops: list[Any]) -> bool:
        """Validate, dry-run on current single-frame structure, and commit structure ops."""
        try:
            validated = [rm.StructureOp.model_validate(self._strip_ui_op_keys(raw)) for raw in (ops or [])]
            enabled_ops = [op for op in validated if op.enabled]
            if enabled_ops:
                rep = (int(self._repeat_x), int(self._repeat_y), int(self._repeat_z))
                repeat_opt = None if rep == (1, 1, 1) else rep
                self._dry_run_structure_ops(
                    self._input_file,
                    self._frame_spec.strip() or None,
                    repeat_opt,
                    enabled_ops,
                    float(self._bond_scale),
                )
        except Exception as exc:
            self._set_error(str(exc))
            return False

        self._structure_ops = validated
        self._clear_picks_internal(emit=True, invalidate_snapshot=True)
        self._clear_edit_hud_internal(emit=True)
        self.cancelEditAgent()
        self._sel_ctx_key = None
        self.structureOpsChanged.emit()
        self._set_active_preset("")
        self._refresh_cli_command()
        self._set_error("")
        if self._preview_mode == "live" and VTK_AVAILABLE:
            self._request_live_preview(interactive=False)
        return True

    @Slot(result="QVariantMap")
    def snapshotEditSession(self) -> dict[str, Any]:
        return {
            "ops": [op.model_dump(mode="json") for op in self._structure_ops],
            "picked": list(self._picked_home_indices),
            "pick_tether": (
                [[float(c) for c in pt] for pt in self._pick_tether]
                if self._pick_tether is not None
                else None
            ),
            "last_pick_info": dict(self._last_pick_info) if self._last_pick_info is not None else None,
            "show_diff": bool(self._show_diff),
            "pick_mode": bool(self._pick_mode),
        }

    @Slot("QVariantMap")
    def restoreEditSession(self, snap: dict[str, Any]) -> None:
        if not isinstance(snap, dict):
            return
        raw_ops = snap.get("ops") or []
        self._structure_ops = [
            rm.StructureOp.model_validate(self._strip_ui_op_keys(r))
            for r in raw_ops
        ]
        self._picked_home_indices = [int(i) for i in (snap.get("picked") or [])]
        raw_tether = snap.get("pick_tether")
        if (
            isinstance(raw_tether, (list, tuple))
            and len(raw_tether) == 2
            and len(raw_tether[0]) == 3
            and len(raw_tether[1]) == 3
        ):
            self._pick_tether = (
                (float(raw_tether[0][0]), float(raw_tether[0][1]), float(raw_tether[0][2])),
                (float(raw_tether[1][0]), float(raw_tether[1][1]), float(raw_tether[1][2])),
            )
        else:
            self._pick_tether = None
        raw_info = snap.get("last_pick_info")
        self._last_pick_info = dict(raw_info) if isinstance(raw_info, dict) else None
        self._show_diff = bool(snap.get("show_diff", True))
        self._pick_mode = bool(snap.get("pick_mode", False))
        self._last_pick_snapshot = {}
        self._clear_edit_hud_internal(emit=True)
        self.cancelEditAgent()
        self._sel_ctx_key = None
        self.structureOpsChanged.emit()
        self.pickedAtomsChanged.emit()
        self.showDiffChanged.emit()
        self.pickModeChanged.emit()
        self._refresh_cli_command()
        if self._preview_mode == "live" and VTK_AVAILABLE:
            self._request_live_preview(interactive=False)

    def _get_current_home_atoms(self, apply_ops: bool = True) -> Any:
        input_str = self._input_file.strip()
        if not input_str:
            return None
        path = Path(input_str).expanduser().resolve()
        if not path.is_file():
            return None
        from ase.io import read as ase_read

        f_idx = rm._parse_frame_index(self._frame_spec.strip() or None)
        loaded = ase_read(str(path), index=f_idx)
        atoms_list = loaded if isinstance(loaded, list) else [loaded]
        if len(atoms_list) != 1:
            return None
        at = atoms_list[0].copy()
        rep = (int(self._repeat_x), int(self._repeat_y), int(self._repeat_z))
        if rep != (1, 1, 1) and any(at.pbc):
            at = at.repeat(rep)
        if apply_ops:
            enabled_ops = [op for op in self._structure_ops if op.enabled]
            if enabled_ops:
                from render_atoms.structure_edit import apply_structure_ops

                at = apply_structure_ops(at, enabled_ops, bond_scale=float(self._bond_scale))["atoms"]
        return at

    @staticmethod
    def _empty_edit_agent_payload(mode: str, error: str) -> dict[str, Any]:
        return {
            "ok": False,
            "mode": str(mode or ""),
            "source": "",
            "query": "",
            "indices": [],
            "count": 0,
            "ops": [],
            "clear_ops": False,
            "explanation": "",
            "error": str(error),
        }

    @Slot(dict)
    def _on_edit_agent_finished(self, result: dict[str, Any]) -> None:
        sender = self.sender()
        if sender in self._active_edit_agent_workers:
            self._active_edit_agent_workers.discard(sender)
        if sender is self._edit_agent_worker:
            self._edit_agent_worker = None
        if int(result.get("gen", -1)) != self._edit_agent_gen:
            return
        self._is_parsing_edit_agent = False
        self.isParsingEditAgentChanged.emit()
        raw_ops = result.get("raw_ops") or []
        ui_ops: list[dict[str, Any]] = []
        if result.get("ok") and raw_ops:
            try:
                ui_ops = [self._op_to_ui_dict(rm.StructureOp.model_validate(o)) for o in raw_ops]
            except Exception as exc:
                self.editAgentCompleted.emit(
                    self._empty_edit_agent_payload(str(result.get("mode") or ""), str(exc))
                )
                return
        self.editAgentCompleted.emit({
            "ok": bool(result.get("ok")),
            "mode": str(result.get("mode") or ""),
            "source": str(result.get("source") or ""),
            "query": str(result.get("query") or ""),
            "indices": list(result.get("indices") or []),
            "count": int(result.get("count") or 0),
            "ops": ui_ops,
            "clear_ops": bool(result.get("clear_ops", False)),
            "explanation": str(result.get("explanation") or ""),
            "error": str(result.get("error") or ""),
        })

    @Slot()
    def cancelEditAgent(self) -> None:
        """Invalidate any in-flight async edit-agent request and clear busy state."""
        self._edit_agent_gen += 1
        if self._is_parsing_edit_agent:
            self._is_parsing_edit_agent = False
            self.isParsingEditAgentChanged.emit()
            self.editAgentCancelled.emit()

    @Slot(str, str)
    @Slot(str, str, str)
    def requestEditAgent(self, instruction: str, mode: str, backend: str = "") -> None:
        """Resolve an Edit popup AI select/edit request synchronously (local) or via QThread."""
        text = str(instruction).strip()
        mode_norm = str(mode or "").strip().lower()
        if not text:
            self.editAgentCompleted.emit(
                self._empty_edit_agent_payload(mode_norm, "Enter an instruction first.")
            )
            return
        if mode_norm not in ("select", "edit"):
            self.editAgentCompleted.emit(
                self._empty_edit_agent_payload(mode_norm, f"Invalid edit-agent mode: {mode!r}.")
            )
            return
        if self._is_parsing_edit_agent:
            return

        chosen = (backend or self._agent_backend or "auto").strip().lower()
        if chosen in self._available_agent_backends and chosen != self._agent_backend:
            self._agent_backend = chosen
            self.agentBackendChanged.emit()
            self.agentCredsChanged.emit()

        try:
            base_atoms = self._get_current_home_atoms(apply_ops=False)
        except Exception as exc:
            self.editAgentCompleted.emit(self._empty_edit_agent_payload(mode_norm, str(exc)))
            return
        if base_atoms is None:
            self.editAgentCompleted.emit(
                self._empty_edit_agent_payload(
                    mode_norm,
                    "Edit assistant requires a valid single-frame structure.",
                )
            )
            return
        cur_atoms = base_atoms.copy()
        enabled_ops = [op for op in self._structure_ops if op.enabled]
        if enabled_ops:
            try:
                from render_atoms.structure_edit import apply_structure_ops

                cur_atoms = apply_structure_ops(
                    base_atoms,
                    enabled_ops,
                    bond_scale=float(self._bond_scale),
                )["atoms"]
            except Exception:
                cur_atoms = base_atoms.copy()

        if chosen in ("local", "auto"):
            try:
                from render_atoms.structure_edit import parse_edit_agent_instruction

                res = parse_edit_agent_instruction(
                    text,
                    cur_atoms,
                    mode=mode_norm,
                    bond_scale=float(self._bond_scale),
                    backend="local",
                    allow_llm=False,
                    base_atoms=base_atoms,
                )
                ui_ops = [
                    self._op_to_ui_dict(rm.StructureOp.model_validate(o))
                    for o in (res.get("ops") or [])
                ]
                self.editAgentCompleted.emit({
                    "ok": True,
                    "mode": str(res["mode"]),
                    "source": str(res.get("source") or "local"),
                    "query": str(res.get("query") or ""),
                    "indices": list(res.get("indices") or []),
                    "count": int(res.get("count") or 0),
                    "ops": ui_ops,
                    "clear_ops": bool(res.get("clear_ops", False)),
                    "explanation": str(res.get("explanation") or ""),
                    "error": "",
                })
                return
            except Exception as exc:
                if chosen == "local":
                    self.editAgentCompleted.emit(self._empty_edit_agent_payload(mode_norm, str(exc)))
                    return

        self._edit_agent_gen += 1
        gen = self._edit_agent_gen
        self._is_parsing_edit_agent = True
        self.isParsingEditAgentChanged.emit()
        worker = _EditAgentWorker(
            gen,
            text,
            mode_norm,
            chosen,
            cur_atoms,
            base_atoms,
            float(self._bond_scale),
            runtime_creds=self._get_runtime_creds(chosen),
            parent=self,
        )
        worker.parseFinished.connect(self._on_edit_agent_finished)
        worker.finished.connect(worker.deleteLater)
        self._active_edit_agent_workers.add(worker)
        self._edit_agent_worker = worker
        worker.start()

    @Slot(str, result="QVariantMap")
    def saveEditedStructure(self, path_or_url: str) -> dict[str, Any]:
        path_str = self.urlToPath(path_or_url)
        if not path_str:
            return {
                "ok": False, "path": "", "n_atoms": 0, "formula": "",
                "delta_summary": "", "clash_count": 0, "warning": "",
                "error": "No output file selected.",
            }
        try:
            from render_atoms.structure_edit import save_edited_structure

            rep = (int(self._repeat_x), int(self._repeat_y), int(self._repeat_z))
            repeat_opt = None if rep == (1, 1, 1) else rep
            res = save_edited_structure(
                Path(self._input_file),
                Path(path_str),
                self._structure_ops,
                repeat=repeat_opt,
                frame_spec=self._frame_spec.strip() or None,
                bond_scale=float(self._bond_scale),
            )
            self._set_error("")
            return {"ok": True, **res, "error": ""}
        except Exception as exc:
            self._set_error(str(exc))
            return {
                "ok": False, "path": "", "n_atoms": 0, "formula": "",
                "delta_summary": "", "clash_count": 0, "warning": "",
                "error": str(exc),
            }

    @Slot(str, result="QVariantMap")
    def parseRecipeFile(self, path_or_url: str) -> dict[str, Any]:
        path_str = self.urlToPath(path_or_url)
        if not path_str:
            return {"ok": False, "steps": [], "base_config": None, "error": "No file selected."}
        try:
            from render_atoms.recipe import load_recipe_file

            loaded = load_recipe_file(path_str)
            return {
                "ok": True,
                "steps": [self._step_to_ui_dict(s) for s in loaded["steps"]],
                "base_config": loaded.get("base_config"),
                "error": "",
            }
        except Exception as exc:
            return {"ok": False, "steps": [], "base_config": None, "error": str(exc)}

    @Slot(str, result=bool)
    def saveRecipe(self, path_or_url: str) -> bool:
        path_str = self.urlToPath(path_or_url)
        if not path_str:
            return False
        try:
            from render_atoms.recipe import save_recipe_file

            save_recipe_file(self._recipe_steps, path_str, base_config=self._recipe_base_cfg)
            self._set_error("")
            return True
        except Exception as exc:
            self._set_error(f"Save recipe failed: {exc}")
            return False

    @Slot(str, result=bool)
    def loadRecipe(self, path_or_url: str) -> bool:
        res = self.parseRecipeFile(path_or_url)
        if not res.get("ok"):
            self._set_error(f"Load recipe failed: {res.get('error')}")
            return False
        return self.applyRecipeSteps(res["steps"], res.get("base_config") or {})

    @Slot(str, result=str)
    def previewSelectionMatch(self, query: str) -> str:
        """Evaluate a selection query against the current frame and return a badge string."""
        q = str(query).strip()
        if not q:
            return ""
        try:
            from render_atoms.selections import evaluate_selection, validate_query

            validate_query(q)
            ctx = self._get_selection_context()
            if ctx is None:
                return "valid"
            matched = evaluate_selection(q, ctx)
            n_total = len(matched)
            if ctx.n_atoms > ctx.n_home:
                n_home = sum(1 for i in matched if i < ctx.n_home)
                return f"{n_total} atoms ({n_home} home)"
            return f"{n_total} atom" if n_total == 1 else f"{n_total} atoms"
        except Exception as exc:
            return f"Invalid: {exc}"

    @Slot(int, int)
    def applyResolutionPreset(self, width: int, height: int) -> None:
        self._width = int(width)
        self._height = int(height)
        self.widthChanged.emit()
        self.heightChanged.emit()
        self._set_active_preset("")
        self._refresh_cli_command()
        if self._preview_mode == "live" and VTK_AVAILABLE:
            self._schedule_live_preview()

    @Slot(str)
    def loadConfig(self, path_or_url: str) -> None:
        path_str = self.urlToPath(path_or_url)
        if not path_str:
            return
        try:
            raw = rm.load_config_file(Path(path_str))
            cfg = rm.RenderConfig.model_validate(raw)
        except Exception as exc:
            self._set_error(f"Failed to load config: {exc}")
            self._set_status("Config load failed")
            return
        self._apply_config_values(cfg, emit=True)
        self._set_active_preset(self._detect_scene_preset(cfg))
        self._set_error("")
        extra = f" ({len(cfg.lights)} custom lights)" if cfg.lights else ""
        self._set_status(f"Loaded {Path(path_str).name}{extra}")
        if self._preview_mode == "live" and VTK_AVAILABLE:
            self._schedule_live_preview()

    @Slot(str)
    def saveConfig(self, path_or_url: str) -> None:
        path_str = self.urlToPath(path_or_url)
        if not path_str:
            return
        try:
            cfg = self.build_config()
            rm.save_config_file(cfg, path_str)
        except Exception as exc:
            self._set_error(f"Failed to save config: {exc}")
            self._set_status("Config save failed")
            return
        self._set_error("")
        self._set_status(f"Saved {Path(path_str).name}")

    @Slot()
    def copyCliCommand(self) -> None:
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText(self._cli_command)
            self._set_status("Copied CLI command to clipboard")

    @Slot()
    def clearLog(self) -> None:
        self._log_text = ""
        self.logTextChanged.emit()

    @Slot()
    def resetDefaults(self) -> None:
        keep_input = self._input_file
        self._show_diff = True
        self._pick_mode = False
        self._clear_picks_internal(emit=True, invalidate_snapshot=True)
        self._apply_config_values(self._defaults, emit=True)
        self._set_attr("_input_file", keep_input, self.inputFileChanged)
        self.showDiffChanged.emit()
        self.pickModeChanged.emit()
        self._set_active_preset("screen")
        self._set_error("")
        self._set_status("Reset options to defaults")
        if self._preview_mode == "live" and VTK_AVAILABLE:
            self._schedule_live_preview()

    @Slot()
    def startRender(self) -> None:
        if self._is_rendering:
            return
        self._set_playing(False)
        try:
            cfg = self.build_config()
        except Exception as exc:
            self._set_error(str(exc))
            self._set_status("Invalid options")
            return

        input_path = Path(cfg.input_file).expanduser()
        if not input_path.is_file():
            self._set_error(f"Input structure file not found: {input_path}")
            self._set_status("Missing input file")
            return

        self._set_error("")
        self._log_text = ""
        self.logTextChanged.emit()

        fd, tmp_name = tempfile.mkstemp(prefix="render_atoms_gui_", suffix=".yaml")
        os.close(fd)
        tmp_path = Path(tmp_name)
        try:
            rm.save_config_file(cfg, str(tmp_path))
        except Exception as exc:
            tmp_path.unlink(missing_ok=True)
            self._set_error(f"Failed to write temporary config: {exc}")
            self._set_status("Render failed")
            return

        self._temp_cfg_path = tmp_path
        self._pending_preview_path = self._resolve_preview_target(cfg)

        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUNBUFFERED", "1")
        proc.setProcessEnvironment(env)
        proc.setWorkingDirectory(str(Path.cwd()))
        proc.readyReadStandardOutput.connect(self._on_process_output)
        proc.finished.connect(self._on_process_finished)
        proc.errorOccurred.connect(self._on_process_error)

        self._process = proc
        self._set_rendering(True)
        self._set_status(f"Rendering {input_path.name}...")
        self._append_log(f"$ {self._cli_command}\n")
        proc.start(sys.executable, ["-m", "render_atoms", "--config", str(tmp_path)])

    @Slot()
    def cancelRender(self) -> None:
        proc = self._process
        if proc is None:
            return
        self._set_status("Cancelling render...")
        proc.terminate()
        if not proc.waitForFinished(1500):
            proc.kill()
            proc.waitForFinished(1000)

    def _on_process_output(self) -> None:
        proc = self._process
        if proc is None:
            return
        raw = bytes(proc.readAllStandardOutput())
        if raw:
            self._append_log(raw.decode("utf-8", errors="replace"))

    def _on_process_error(self, error) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self._cleanup_temp_cfg()
            self._process = None
            self._set_rendering(False)
            self._set_error("Failed to launch render_atoms.py subprocess.")
            self._set_status("Render failed")

    def _on_process_finished(self, exit_code: int, exit_status) -> None:
        self._on_process_output()
        self._cleanup_temp_cfg()
        preview_target = self._pending_preview_path
        self._pending_preview_path = None
        self._process = None
        self._set_rendering(False)

        crashed = exit_status == QProcess.ExitStatus.CrashExit
        if exit_code == 0 and not crashed:
            if preview_target is not None and preview_target.is_file():
                self._preview_rev += 1
                url = QUrl.fromLocalFile(str(preview_target))
                url.setQuery(f"rev={self._preview_rev}")
                self._preview_source = url.toString()
                self.previewSourceChanged.emit()
                self._set_preview_mode("blender")
            self._set_error("")
            self._set_status("Done")
        elif crashed:
            self._set_status("Cancelled")
        else:
            self._set_error(f"Render exited with code {exit_code}. See log for details.")
            self._set_status("Render failed")

    # ---- Qt Properties ----

    @Property("QVariantList", notify=structureOpsChanged)
    def structureOpsModel(self) -> list[dict[str, Any]]:
        return [self._op_to_ui_dict(op) for op in self._structure_ops]

    @Property(int, notify=structureOpsChanged)
    def structureOpCount(self) -> int:
        return sum(1 for op in self._structure_ops if op.enabled)

    @Property("QVariantList", notify=pickedAtomsChanged)
    def pickedHomeIndices(self) -> list[int]:
        return list(self._picked_home_indices)

    @Property(int, notify=pickedAtomsChanged)
    def pickedAtomCount(self) -> int:
        return len(self._picked_home_indices)

    @Property(str, notify=pickedAtomsChanged)
    def pickedIndexQuery(self) -> str:
        if not self._picked_home_indices:
            return ""
        return "index " + ",".join(str(i + 1) for i in sorted(self._picked_home_indices))

    @Property(str, notify=pickedAtomsChanged)
    def pickedSummaryText(self) -> str:
        n = len(self._picked_home_indices)
        if n == 0:
            return ""
        base = f"{n} selected ({self.pickedIndexQuery})"
        info = self._last_pick_info
        if isinstance(info, dict) and info.get("hit"):
            sym = str(info.get("symbol", ""))
            hi = int(info.get("home_index", 0))
            pr = info.get("pos_raw") or [0.0, 0.0, 0.0]
            base += f" · last: {sym} #{hi + 1} ({float(pr[0]):.2f}, {float(pr[1]):.2f}, {float(pr[2]):.2f} Å)"
        return base

    def _set_show_diff(self, value: bool) -> None:
        v = bool(value)
        if v == self._show_diff:
            return
        self._show_diff = v
        self.showDiffChanged.emit()
        if self._preview_mode == "live" and VTK_AVAILABLE:
            self._request_live_preview(interactive=False)

    showDiff = Property(bool, lambda self: self._show_diff, _set_show_diff, notify=showDiffChanged)

    def _set_pick_mode(self, value: bool) -> None:
        v = bool(value)
        if v == self._pick_mode:
            return
        self._pick_mode = v
        self.pickModeChanged.emit()

    pickMode = Property(bool, lambda self: self._pick_mode, _set_pick_mode, notify=pickModeChanged)

    @Property(str, notify=editHudChanged)
    def editHudText(self) -> str:
        return self._edit_hud_text

    @Property(int, notify=editHudChanged)
    def editClashCount(self) -> int:
        return self._edit_clash_count

    @Property("QStringList", constant=True)
    def builtinMolecules(self) -> list[str]:
        if self._builtin_molecules_cache is None:
            from render_atoms.structure_edit import list_builtin_molecules

            self._builtin_molecules_cache = list_builtin_molecules()
        return list(self._builtin_molecules_cache)

    @Property(bool, notify=frameCountChanged)
    def isMultiFrame(self) -> bool:
        return self._frame_count > 1

    inputFile = Property(str, lambda self: self._input_file, lambda self, v: self._set_attr("_input_file", v, self.inputFileChanged), notify=inputFileChanged)
    outputFile = Property(str, lambda self: self._output_file, lambda self, v: self._set_attr("_output_file", v, self.outputFileChanged, live=False), notify=outputFileChanged)
    svgOut = Property(str, lambda self: self._svg_out, lambda self, v: self._set_attr("_svg_out", v, self.svgOutChanged, live=False), notify=svgOutChanged)
    svgOnly = Property(bool, lambda self: self._svg_only, lambda self, v: self._set_attr("_svg_only", bool(v), self.svgOnlyChanged, live=False), notify=svgOnlyChanged)
    saveBlend = Property(bool, lambda self: self._save_blend, lambda self, v: self._set_attr("_save_blend", bool(v), self.saveBlendChanged, live=False), notify=saveBlendChanged)
    blendOut = Property(str, lambda self: self._blend_out, lambda self, v: self._set_attr("_blend_out", v, self.blendOutChanged, live=False), notify=blendOutChanged)
    boundary = Property(str, lambda self: self._boundary, lambda self, v: self._set_attr("_boundary", v, self.boundaryChanged), notify=boundaryChanged)
    bondScale = Property(float, lambda self: self._bond_scale, lambda self, v: self._set_attr("_bond_scale", float(v), self.bondScaleChanged), notify=bondScaleChanged)
    repeatX = Property(int, lambda self: self._repeat_x, lambda self, v: self._set_attr("_repeat_x", int(v), self.repeatXChanged), notify=repeatXChanged)
    repeatY = Property(int, lambda self: self._repeat_y, lambda self, v: self._set_attr("_repeat_y", int(v), self.repeatYChanged), notify=repeatYChanged)
    repeatZ = Property(int, lambda self: self._repeat_z, lambda self, v: self._set_attr("_repeat_z", int(v), self.repeatZChanged), notify=repeatZChanged)
    frameSpec = Property(str, lambda self: self._frame_spec, lambda self, v: self._set_attr("_frame_spec", v, self.frameSpecChanged), notify=frameSpecChanged)
    fps = Property(float, lambda self: self._fps, lambda self, v: self._set_fps(v), notify=fpsChanged)
    saveFrames = Property(bool, lambda self: self._save_frames, lambda self, v: self._set_attr("_save_frames", bool(v), self.saveFramesChanged, live=False), notify=saveFramesChanged)
    unitCell = Property(bool, lambda self: self._unit_cell, lambda self, v: self._set_attr("_unit_cell", bool(v), self.unitCellChanged), notify=unitCellChanged)

    def _set_instant_attr(self, attr: str, value: Any, signal: Signal) -> None:
        if getattr(self, attr) == value:
            return
        setattr(self, attr, value)
        signal.emit()
        self._set_active_preset("")
        self._refresh_cli_command()
        if self._preview_mode == "live" and VTK_AVAILABLE:
            self._request_live_preview(interactive=False)

    colorScheme = Property(str, lambda self: self._color_scheme, lambda self, v: self._set_instant_attr("_color_scheme", v, self.colorSchemeChanged), notify=colorSchemeChanged)
    material = Property(str, lambda self: self._material, lambda self, v: self._set_instant_attr("_material", v, self.materialChanged), notify=materialChanged)
    representation = Property(str, lambda self: self._representation, lambda self, v: self._set_instant_attr("_representation", v, self.representationChanged), notify=representationChanged)
    bgColor = Property(str, lambda self: self._bg_color, lambda self, v: self._set_attr("_bg_color", v, self.bgColorChanged), notify=bgColorChanged)
    atomColors = Property(str, lambda self: self._atom_colors, lambda self, v: self._set_attr("_atom_colors", v, self.atomColorsChanged), notify=atomColorsChanged)

    projection = Property(str, lambda self: self._projection, lambda self, v: self._set_attr("_projection", v, self.projectionChanged), notify=projectionChanged)
    zoom = Property(float, lambda self: self._zoom, lambda self, v: self._set_attr("_zoom", max(0.25, min(10.0, float(v))), self.zoomChanged), notify=zoomChanged)
    rx = Property(float, lambda self: self._rx, lambda self, v: self._set_attr("_rx", float(v), self.rxChanged), notify=rxChanged)
    ry = Property(float, lambda self: self._ry, lambda self, v: self._set_attr("_ry", float(v), self.ryChanged), notify=ryChanged)
    rz = Property(float, lambda self: self._rz, lambda self, v: self._set_attr("_rz", float(v), self.rzChanged), notify=rzChanged)
    tx = Property(float, lambda self: self._tx, lambda self, v: self._set_attr("_tx", float(v), self.txChanged), notify=txChanged)
    ty = Property(float, lambda self: self._ty, lambda self, v: self._set_attr("_ty", float(v), self.tyChanged), notify=tyChanged)
    tz = Property(float, lambda self: self._tz, lambda self, v: self._set_attr("_tz", float(v), self.tzChanged), notify=tzChanged)
    viewDirX = Property(float, lambda self: self._view_dir_x, lambda self, v: self._set_attr("_view_dir_x", float(v), self.viewDirXChanged), notify=viewDirXChanged)
    viewDirY = Property(float, lambda self: self._view_dir_y, lambda self, v: self._set_attr("_view_dir_y", float(v), self.viewDirYChanged), notify=viewDirYChanged)
    viewDirZ = Property(float, lambda self: self._view_dir_z, lambda self, v: self._set_attr("_view_dir_z", float(v), self.viewDirZChanged), notify=viewDirZChanged)
    width = Property(int, lambda self: self._width, lambda self, v: self._set_attr("_width", int(v), self.widthChanged), notify=widthChanged)
    height = Property(int, lambda self: self._height, lambda self, v: self._set_attr("_height", int(v), self.heightChanged), notify=heightChanged)
    samples = Property(int, lambda self: self._samples, lambda self, v: self._set_attr("_samples", int(v), self.samplesChanged, live=False), notify=samplesChanged)

    lightPreset = Property(str, lambda self: self._light_preset, lambda self, v: self._set_attr("_light_preset", v, self.lightPresetChanged), notify=lightPresetChanged)
    lightEnergy = Property(float, lambda self: self._light_energy, lambda self, v: self._set_attr("_light_energy", float(v), self.lightEnergyChanged), notify=lightEnergyChanged)
    lightAzimuth = Property(float, lambda self: self._light_azimuth, lambda self, v: self._set_attr("_light_azimuth", float(v), self.lightAzimuthChanged), notify=lightAzimuthChanged)
    lightElevation = Property(float, lambda self: self._light_elevation, lambda self, v: self._set_attr("_light_elevation", float(v), self.lightElevationChanged), notify=lightElevationChanged)
    lightSize = Property(float, lambda self: self._light_size, lambda self, v: self._set_attr("_light_size", float(v), self.lightSizeChanged), notify=lightSizeChanged)
    envStrength = Property(str, lambda self: self._env_strength, lambda self, v: self._set_attr("_env_strength", v, self.envStrengthChanged), notify=envStrengthChanged)
    exposure = Property(float, lambda self: self._exposure, lambda self, v: self._set_attr("_exposure", float(v), self.exposureChanged), notify=exposureChanged)
    shadows = Property(bool, lambda self: self._shadows, lambda self, v: self._set_attr("_shadows", bool(v), self.shadowsChanged), notify=shadowsChanged)
    keyEnergy = Property(str, lambda self: self._key_energy, lambda self, v: self._set_attr("_key_energy", v, self.keyEnergyChanged), notify=keyEnergyChanged)
    fillEnergy = Property(str, lambda self: self._fill_energy, lambda self, v: self._set_attr("_fill_energy", v, self.fillEnergyChanged), notify=fillEnergyChanged)
    rimEnergy = Property(str, lambda self: self._rim_energy, lambda self, v: self._set_attr("_rim_energy", v, self.rimEnergyChanged), notify=rimEnergyChanged)
    topEnergy = Property(str, lambda self: self._top_energy, lambda self, v: self._set_attr("_top_energy", v, self.topEnergyChanged), notify=topEnergyChanged)
    keyColor = Property(str, lambda self: self._key_color, lambda self, v: self._set_attr("_key_color", v, self.keyColorChanged), notify=keyColorChanged)
    fillColor = Property(str, lambda self: self._fill_color, lambda self, v: self._set_attr("_fill_color", v, self.fillColorChanged), notify=fillColorChanged)
    rimColor = Property(str, lambda self: self._rim_color, lambda self, v: self._set_attr("_rim_color", v, self.rimColorChanged), notify=rimColorChanged)
    topColor = Property(str, lambda self: self._top_color, lambda self, v: self._set_attr("_top_color", v, self.topColorChanged), notify=topColorChanged)
    keyPos = Property(str, lambda self: self._key_pos, lambda self, v: self._set_attr("_key_pos", v, self.keyPosChanged), notify=keyPosChanged)
    fillPos = Property(str, lambda self: self._fill_pos, lambda self, v: self._set_attr("_fill_pos", v, self.fillPosChanged), notify=fillPosChanged)
    rimPos = Property(str, lambda self: self._rim_pos, lambda self, v: self._set_attr("_rim_pos", v, self.rimPosChanged), notify=rimPosChanged)
    topPos = Property(str, lambda self: self._top_pos, lambda self, v: self._set_attr("_top_pos", v, self.topPosChanged), notify=topPosChanged)

    reflectMaterials = Property(bool, lambda self: self._reflect_materials, lambda self, v: self._set_attr("_reflect_materials", bool(v), self.reflectMaterialsChanged, update_cli=False), notify=reflectMaterialsChanged)
    reflectLights = Property(bool, lambda self: self._reflect_lights, lambda self, v: self._set_attr("_reflect_lights", bool(v), self.reflectLightsChanged, update_cli=False), notify=reflectLightsChanged)
    showLights = Property(bool, lambda self: self._show_lights, lambda self, v: self._set_attr("_show_lights", bool(v), self.showLightsChanged, update_cli=False), notify=showLightsChanged)
    showAxes = Property(bool, lambda self: self._show_axes, lambda self, v: self._set_attr("_show_axes", bool(v), self.showAxesChanged, update_cli=False), notify=showAxesChanged)

    vtkAvailable = Property(bool, lambda self: VTK_AVAILABLE, constant=True)
    previewMode = Property(str, lambda self: self._preview_mode, lambda self, v: self._set_preview_mode(v), notify=previewModeChanged)
    livePreviewSource = Property(str, lambda self: self._live_preview_source, notify=livePreviewSourceChanged)
    liveInfoText = Property(str, lambda self: self._live_info_text, notify=liveInfoTextChanged)
    frameCount = Property(int, lambda self: self._frame_count, notify=frameCountChanged)
    currentFrame = Property(int, lambda self: self._current_frame, notify=currentFrameChanged)
    isPlaying = Property(bool, lambda self: self._is_playing, notify=isPlayingChanged)
    loopPlayback = Property(bool, lambda self: self._loop_playback, lambda self, v: self._set_attr("_loop_playback", bool(v), self.loopPlaybackChanged, update_cli=False, live=False), notify=loopPlaybackChanged)
    isRendering = Property(bool, lambda self: self._is_rendering, notify=isRenderingChanged)
    statusText = Property(str, lambda self: self._status_text, notify=statusTextChanged)
    errorText = Property(str, lambda self: self._error_text, notify=errorTextChanged)
    logText = Property(str, lambda self: self._log_text, notify=logTextChanged)
    previewSource = Property(str, lambda self: self._preview_source, notify=previewSourceChanged)
    cliCommand = Property(str, lambda self: self._cli_command, notify=cliCommandChanged)


def launch_gui(
    initial_config: Optional[rm.RenderConfig] = None,
    input_file: Optional[str] = None,
    screenshot_out: Optional[str] = None,
    ui_theme: Optional[str] = None,
    initial_recipe_steps: Optional[list[dict[str, Any]]] = None,
    initial_recipe_base_config: Optional[dict[str, Any]] = None,
) -> int:
    """Create and run the Qt 6 / QML GUI."""
    if initial_config is None:
        initial_config = rm.RenderConfig(input_file=input_file) if input_file else rm.RenderConfig()
    elif input_file:
        initial_config = initial_config.model_copy(update={"input_file": input_file})

    QQuickStyle.setStyle("Fusion")
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)
    app.setApplicationName("render_atoms")

    provider = VtkImageProvider() if VTK_AVAILABLE else None
    ctrl = RenderController(
        initial_config=initial_config,
        image_provider=provider,
        ui_theme=ui_theme,
        initial_recipe_steps=initial_recipe_steps,
        initial_recipe_base_config=initial_recipe_base_config,
    )
    _apply_qt_theme_palette(ctrl.uiTheme)
    app.aboutToQuit.connect(ctrl.shutdown)

    engine = QQmlApplicationEngine()
    if provider is not None:
        engine.addImageProvider("vtk", provider)
    engine.rootContext().setContextProperty("ctrl", ctrl)
    engine.load(QUrl.fromLocalFile(str(QML_FILE)))

    roots = engine.rootObjects()
    if not roots:
        raise RuntimeError(f"Failed to load QML interface from {QML_FILE}")

    if screenshot_out:
        app.processEvents()
        if VTK_AVAILABLE:
            ctrl.wait_for_preview(timeout_ms=15000)
        win = roots[0]
        app.processEvents()
        app.processEvents()
        win.grabWindow().save(screenshot_out)
        ctrl.shutdown()
        roots.clear()
        del win
        del engine
        return 0

    if VTK_AVAILABLE:
        QTimer.singleShot(0, ctrl.refreshLivePreview)

    interrupted = False
    sigint_timer: Optional[QTimer] = None
    prev_sigint = None
    on_main_thread = threading.current_thread() is threading.main_thread()
    if on_main_thread:
        def _handle_sigint(_signum, _frame) -> None:
            nonlocal interrupted
            interrupted = True
            app.exit(130)

        prev_sigint = signal.signal(signal.SIGINT, _handle_sigint)
        sigint_timer = QTimer()
        sigint_timer.setInterval(200)
        sigint_timer.timeout.connect(lambda: None)
        sigint_timer.start()

    try:
        rc = app.exec()
    finally:
        if sigint_timer is not None:
            sigint_timer.stop()
        if on_main_thread and prev_sigint is not None:
            signal.signal(signal.SIGINT, prev_sigint)
        ctrl.shutdown()
        roots.clear()
        del engine

    return 130 if interrupted else rc


def main() -> None:
    input_file = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else None
    sys.exit(launch_gui(input_file=input_file))


if __name__ == "__main__":
    main()
