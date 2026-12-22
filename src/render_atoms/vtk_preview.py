#!/usr/bin/env python3
"""Interactive offscreen VTK live preview renderer for render_atoms.gui.

Uses VTK offscreen rendering into an in-memory QImage served via QQuickImageProvider,
so it works cleanly on Wayland, X11, and headless offscreen Qt without OpenGL
context conflicts against Qt Quick's RHI backend.
"""

from __future__ import annotations

import math
import sys
import threading
import time
from pathlib import Path
from typing import Any, Optional

import numpy as np
from PySide6.QtCore import QSize
from PySide6.QtGui import QImage
from PySide6.QtQuick import QQuickImageProvider

from . import core as rm

try:
    from vtkmodules.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray, vtk_to_numpy
    from vtkmodules.vtkCommonCore import VTK_FLOAT, vtkPoints
    from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkImageData, vtkPolyData
    from vtkmodules.vtkCommonMath import vtkMatrix4x4
    from vtkmodules.vtkFiltersCore import vtkTubeFilter
    from vtkmodules.vtkFiltersSources import vtkSphereSource
    from vtkmodules.vtkRenderingAnnotation import vtkAxesActor
    from vtkmodules.vtkRenderingCore import (
        vtkActor,
        vtkGlyph3DMapper,
        vtkLight,
        vtkPolyDataMapper,
        vtkRenderer,
        vtkRenderWindow,
        vtkTexture,
        vtkWindowToImageFilter,
    )
    # Register OpenGL2 object factories (required for modular VTK imports)
    import vtkmodules.vtkInteractionStyle  # noqa: F401
    import vtkmodules.vtkRenderingFreeType  # noqa: F401
    import vtkmodules.vtkRenderingOpenGL2  # noqa: F401
    try:
        from vtkmodules.vtkRenderingOpenGL2 import vtkEGLRenderWindow
    except Exception:
        vtkEGLRenderWindow = None

    VTK_AVAILABLE = True
except Exception:  # pragma: no cover
    vtkAxesActor = None
    vtkEGLRenderWindow = None
    VTK_AVAILABLE = False


def _create_offscreen_render_window():
    """Prefer headless EGL on Linux to avoid X11 warnings and Qt/Wayland context conflicts."""
    if sys.platform.startswith("linux") and vtkEGLRenderWindow is not None:
        try:
            egl_rw = vtkEGLRenderWindow()
            if egl_rw.GetNumberOfDevices() > 0:
                egl_rw.SetOffScreenRendering(True)
                egl_rw.SetMultiSamples(2)
                return egl_rw
            egl_rw.Finalize()
        except Exception:
            pass
    rw = vtkRenderWindow()
    rw.SetOffScreenRendering(True)
    rw.SetMultiSamples(2)
    return rw


def _linear_to_srgb(val: float) -> float:
    c = max(0.0, min(1.0, float(val)))
    if c <= 0.0031308:
        return 12.92 * c
    return 1.055 * (c ** (1.0 / 2.4)) - 0.055


def _linear_rgb_to_srgb(rgb: tuple[float, float, float]) -> tuple[float, float, float]:
    return (_linear_to_srgb(rgb[0]), _linear_to_srgb(rgb[1]), _linear_to_srgb(rgb[2]))


def _material_phong(preset: str, is_metal: bool) -> dict[str, float]:
    """Approximate Blender Principled/Glass material presets using VTK Phong terms."""
    p = preset.strip().lower()
    if p == "glossy":
        return {"ambient": 0.16, "diffuse": 0.78, "specular": 0.65, "specular_power": 50.0, "opacity": 1.0, "tint_spec": 0.0}
    if p == "satin":
        return {"ambient": 0.18, "diffuse": 0.78, "specular": 0.35, "specular_power": 22.0, "opacity": 1.0, "tint_spec": 0.15 if is_metal else 0.0}
    if p == "matte":
        return {"ambient": 0.24, "diffuse": 0.85, "specular": 0.05, "specular_power": 6.0, "opacity": 1.0, "tint_spec": 0.0}
    if p == "metallic":
        return {"ambient": 0.14, "diffuse": 0.55, "specular": 0.95, "specular_power": 75.0, "opacity": 1.0, "tint_spec": 0.85}
    if p == "glass":
        return {"ambient": 0.14, "diffuse": 0.62, "specular": 0.95, "specular_power": 110.0, "opacity": 0.68, "tint_spec": 0.15}
    # Default: "shiny"
    if is_metal:
        return {"ambient": 0.14, "diffuse": 0.64, "specular": 0.90, "specular_power": 70.0, "opacity": 1.0, "tint_spec": 0.65}
    return {"ambient": 0.16, "diffuse": 0.76, "specular": 0.72, "specular_power": 60.0, "opacity": 1.0, "tint_spec": 0.0}


def _resolve_preview_frame_index(frame_spec: Optional[str]) -> str:
    """Resolve a frame index/slice to a single frame index for fast live preview."""
    if frame_spec is None or not str(frame_spec).strip():
        return "0"
    s = str(frame_spec).strip()
    if ":" not in s:
        return s
    parts = s.split(":")
    start = parts[0].strip() if len(parts) >= 1 else ""
    if start:
        return start
    return "0"


def _apply_pbr_material(
    prop,
    srgb_rgb: tuple[float, float, float],
    style: dict[str, Any],
    preset: str,
    opacity: float = 1.0,
) -> None:
    """Apply VTK 9.x PBR material driven directly by render_atoms.py element_styles."""
    prop.SetInterpolationToPBR()
    prop.SetColor(*srgb_rgb)
    prop.SetMetallic(max(0.0, min(1.0, float(style.get("metallic", 0.0)))))
    prop.SetRoughness(max(0.10, min(1.0, float(style.get("roughness", 0.12)))))
    prop.SetCoatStrength(max(0.0, min(1.0, float(style.get("coat_weight", 0.0)))))
    prop.SetCoatRoughness(max(0.08, min(1.0, float(style.get("coat_roughness", 0.08)))))
    op = max(0.0, min(1.0, float(opacity)))
    if preset.strip().lower() == "glass" or style.get("shader") == "glass":
        prop.SetOpacity(0.58 * op)
    else:
        prop.SetOpacity(op)


def _apply_plain_material(prop, srgb_rgb: tuple[float, float, float], opacity: float = 1.0) -> None:
    """Clean low-glare diffuse shading when material reflection is disabled."""
    prop.SetInterpolationToPhong()
    prop.SetColor(*srgb_rgb)
    prop.SetAmbient(0.24)
    prop.SetDiffuse(0.84)
    prop.SetSpecular(0.08)
    prop.SetSpecularPower(10.0)
    prop.SetSpecularColor(1.0, 1.0, 1.0)
    prop.SetOpacity(max(0.0, min(1.0, float(opacity))))


def _build_studio_ibl_texture(scale: float = 1.0) -> vtkTexture:
    """Create a smooth equirectangular linear float studio softbox texture for clean PBR reflections."""
    h, w = 128, 256
    ys = np.linspace(1.0, -1.0, h)
    # Smooth broad studio dome gradient (avoids harsh zebra banding on metallic spheres)
    stops = [
        (-1.0, (0.20, 0.24, 0.30)),
        (-0.55, (0.34, 0.39, 0.48)),
        (-0.15, (0.58, 0.64, 0.74)),
        (0.15, (0.86, 0.90, 0.96)),
        (0.45, (0.62, 0.68, 0.78)),
        (0.75, (1.00, 0.98, 0.94)),
        (1.0, (0.82, 0.85, 0.90)),
    ]
    xp = [s[0] for s in stops]
    img_f = np.zeros((h, w, 3), dtype=np.float32)
    for ch in range(3):
        fp = [s[1][ch] for s in stops]
        col = np.interp(ys, xp, fp).astype(np.float32)
        img_f[:, :, ch] = col[:, None] * float(scale)

    img_data = vtkImageData()
    img_data.SetDimensions(w, h, 1)
    vtk_arr = numpy_to_vtk(img_f.reshape(-1, 3), deep=True, array_type=VTK_FLOAT)
    vtk_arr.SetNumberOfComponents(3)
    img_data.GetPointData().SetScalars(vtk_arr)

    tex = vtkTexture()
    tex.SetInputData(img_data)
    tex.SetColorModeToDirectScalars()
    tex.MipmapOn()
    tex.InterpolateOn()
    return tex


def _make_tube_actor(
    segments: list[tuple[list[float], list[float]]],
    radius: float,
    sides: int = 12,
) -> Optional[vtkActor]:
    if not segments:
        return None
    n_seg = len(segments)
    pts_arr = np.empty((n_seg * 2, 3), dtype=np.float64)
    for k, (p1, p2) in enumerate(segments):
        pts_arr[2 * k] = p1
        pts_arr[2 * k + 1] = p2

    vtk_pts = vtkPoints()
    vtk_pts.SetData(numpy_to_vtk(pts_arr, deep=True))

    # VTK cell array connectivity layout: [2, 0, 1, 2, 2, 3, ...]
    conn = np.empty((n_seg, 3), dtype=np.int64)
    conn[:, 0] = 2
    conn[:, 1] = np.arange(0, 2 * n_seg, 2, dtype=np.int64)
    conn[:, 2] = np.arange(1, 2 * n_seg, 2, dtype=np.int64)
    lines = vtkCellArray()
    lines.SetCells(n_seg, numpy_to_vtkIdTypeArray(conn.ravel(), deep=True))

    poly = vtkPolyData()
    poly.SetPoints(vtk_pts)
    poly.SetLines(lines)

    tube = vtkTubeFilter()
    tube.SetInputData(poly)
    tube.SetRadius(radius)
    tube.SetNumberOfSides(sides)
    tube.CappingOff()
    tube.Update()

    mapper = vtkPolyDataMapper()
    mapper.SetInputConnection(tube.GetOutputPort())
    mapper.ScalarVisibilityOff()

    actor = vtkActor()
    actor.SetMapper(mapper)
    return actor


def _make_polyhedra_face_actor(poly_list: list[dict[str, Any]]) -> Optional[vtkActor]:
    """Build a flat-faceted vtkPolyData actor from resolved coordination polyhedra."""
    pts_out: list[list[float]] = []
    norms_out: list[list[float]] = []
    for poly in poly_list:
        verts = poly.get("vertices") or []
        faces = poly.get("faces") or []
        if len(verts) < 3 or not faces:
            continue
        v_arr = np.asarray(verts, dtype=np.float64)
        for tri in faces:
            if len(tri) != 3:
                continue
            p0 = v_arr[int(tri[0])]
            p1 = v_arr[int(tri[1])]
            p2 = v_arr[int(tri[2])]
            n = np.cross(p1 - p0, p2 - p0)
            nn = float(np.linalg.norm(n))
            if nn < 1e-9:
                continue
            n_unit = (n / nn).tolist()
            pts_out.append(p0.tolist())
            pts_out.append(p1.tolist())
            pts_out.append(p2.tolist())
            norms_out.append(n_unit)
            norms_out.append(n_unit)
            norms_out.append(n_unit)

    n_verts = len(pts_out)
    if n_verts == 0:
        return None
    n_tris = n_verts // 3

    vtk_pts = vtkPoints()
    vtk_pts.SetData(numpy_to_vtk(np.asarray(pts_out, dtype=np.float64), deep=True))

    conn = np.empty((n_tris, 4), dtype=np.int64)
    conn[:, 0] = 3
    idx = np.arange(n_verts, dtype=np.int64).reshape(n_tris, 3)
    conn[:, 1:] = idx
    cells = vtkCellArray()
    cells.SetCells(n_tris, numpy_to_vtkIdTypeArray(conn.ravel(), deep=True))

    normals_arr = numpy_to_vtk(np.asarray(norms_out, dtype=np.float32), deep=True, array_type=VTK_FLOAT)
    normals_arr.SetNumberOfComponents(3)
    normals_arr.SetName("Normals")

    pd = vtkPolyData()
    pd.SetPoints(vtk_pts)
    pd.SetPolys(cells)
    pd.GetPointData().SetNormals(normals_arr)

    mapper = vtkPolyDataMapper()
    mapper.SetInputData(pd)
    mapper.ScalarVisibilityOff()

    actor = vtkActor()
    actor.SetMapper(mapper)
    return actor


def _make_sphere_glyph_actor(
    positions: list[list[float]],
    radius: float,
    theta_res: int = 24,
    phi_res: int = 16,
) -> Optional[vtkActor]:
    if not positions:
        return None
    pts_arr = np.asarray(positions, dtype=np.float64)
    vtk_pts = vtkPoints()
    vtk_pts.SetData(numpy_to_vtk(pts_arr, deep=True))

    poly = vtkPolyData()
    poly.SetPoints(vtk_pts)

    sphere = vtkSphereSource()
    sphere.SetRadius(radius)
    sphere.SetThetaResolution(theta_res)
    sphere.SetPhiResolution(phi_res)
    sphere.Update()

    mapper = vtkGlyph3DMapper()
    mapper.SetInputData(poly)
    mapper.SetSourceConnection(sphere.GetOutputPort())
    mapper.ScalingOff()
    mapper.ScalarVisibilityOff()

    actor = vtkActor()
    actor.SetMapper(mapper)
    return actor


def _empty_edit_hud(multi_frame: bool = False) -> dict[str, Any]:
    return {
        "active": False,
        "multi_frame": bool(multi_frame),
        "formula_before": "",
        "formula_after": "",
        "delta_summary": "",
        "clash_count": 0,
    }


def _compute_camera_params(
    bbox_radius: float,
    view_dir: tuple[float, float, float],
    projection: str,
    width: int,
    height: int,
    zoom: float = 1.0,
) -> dict[str, Any]:
    z = max(0.05, float(zoom))
    aspect = float(width) / float(height) if height else 1.0
    half_fov_h = math.atan(18.0 / 60.0)
    half_fov_v = math.atan(math.tan(half_fov_h) / aspect)
    limiting_half_fov = min(half_fov_h, half_fov_v)
    fill_factor = 0.96
    distance = (bbox_radius / fill_factor) / math.sin(limiting_half_fov)

    v = np.asarray(view_dir, dtype=float)
    n = float(np.linalg.norm(v))
    cam_front = v / n if n > 1e-12 else np.array([0.0, 0.0, 1.0], dtype=float)

    if cam_front[2] > 0.999999:
        cam_up = np.array([0.0, 1.0, 0.0], dtype=float)
        cam_right = np.array([1.0, 0.0, 0.0], dtype=float)
    elif cam_front[2] < -0.999999:
        cam_up = np.array([0.0, -1.0, 0.0], dtype=float)
        cam_right = np.array([1.0, 0.0, 0.0], dtype=float)
    else:
        ref_up = np.array([0.0, 1.0, 0.0], dtype=float)
        if abs(float(np.dot(cam_front, ref_up))) > 0.999:
            ref_up = np.array([0.0, 0.0, 1.0], dtype=float)
        cam_right = np.cross(ref_up, cam_front)
        cam_right /= float(np.linalg.norm(cam_right))
        cam_up = np.cross(cam_front, cam_right)
        cam_up /= float(np.linalg.norm(cam_up))

    cam_pos = cam_front * distance
    near_clip = max(0.1, distance - bbox_radius * 2.5)
    far_clip = max(near_clip + 10.0, distance + bbox_radius * 2.5)

    base_half_height = (bbox_radius / fill_factor) if aspect >= 1.0 else (bbox_radius / fill_factor) / aspect
    parallel_scale = float(base_half_height / z)
    zoomed_half_fov_v = math.atan(math.tan(half_fov_v) / z)
    tan_half_fov_v = float(math.tan(zoomed_half_fov_v))
    tan_half_fov_h = float(tan_half_fov_v * aspect)

    return {
        "cam_pos": cam_pos,
        "cam_right": cam_right,
        "cam_up": cam_up,
        "cam_front": cam_front,
        "distance": float(distance),
        "aspect": aspect,
        "projection": str(projection),
        "parallel_scale": parallel_scale,
        "tan_half_fov_v": tan_half_fov_v,
        "tan_half_fov_h": tan_half_fov_h,
        "near_clip": float(near_clip),
        "far_clip": float(far_clip),
        "view_angle_deg": float(math.degrees(2.0 * zoomed_half_fov_v)),
    }


def pick_atom_at_normalized_pos(
    nx: float,
    ny: float,
    pick_snapshot: dict[str, Any],
) -> dict[str, Any]:
    """Pure-NumPy analytical ray-sphere picker against an immutable pick_snapshot.

    ``nx, ny`` are in ``[0.0, 1.0]`` with origin at the top-left of the rendered image.
    """
    if not pick_snapshot:
        return {"hit": False}
    ren_w = int(pick_snapshot.get("ren_w", 0))
    ren_h = int(pick_snapshot.get("ren_h", 0))
    if ren_w <= 0 or ren_h <= 0:
        return {"hit": False}
    if not (0.0 <= nx <= 1.0 and 0.0 <= ny <= 1.0):
        return {"hit": False}

    vis_pos = pick_snapshot.get("vis_positions")
    vis_rad = pick_snapshot.get("vis_radii")
    if vis_pos is None or vis_rad is None or len(vis_pos) == 0:
        return {"hit": False}

    cam = pick_snapshot["cam_params"]
    cam_pos = np.asarray(cam["cam_pos"], dtype=float)
    cam_right = np.asarray(cam["cam_right"], dtype=float)
    cam_up = np.asarray(cam["cam_up"], dtype=float)
    cam_front = np.asarray(cam["cam_front"], dtype=float)
    rot = np.asarray(pick_snapshot["rot"], dtype=float)
    translate = np.asarray(pick_snapshot["translate"], dtype=float)

    ndc_x = 2.0 * float(nx) - 1.0
    ndc_y = 1.0 - 2.0 * float(ny)

    if cam["projection"] == "orthographic":
        ps = float(cam["parallel_scale"])
        aspect = float(cam["aspect"])
        ray_origin = cam_pos + (ndc_x * ps * aspect) * cam_right + (ndc_y * ps) * cam_up
        ray_dir = -cam_front
    else:
        th = float(cam["tan_half_fov_h"])
        tv = float(cam["tan_half_fov_v"])
        ray_origin = cam_pos
        d_raw = -cam_front + (ndc_x * th) * cam_right + (ndc_y * tv) * cam_up
        dn = float(np.linalg.norm(d_raw))
        if dn < 1e-12:
            return {"hit": False}
        ray_dir = d_raw / dn

    # Transform ray into unrotated frame space: world = rot @ local + translate
    ro = rot.T @ (ray_origin - translate)
    rd = rot.T @ ray_dir
    rd_norm2 = float(np.dot(rd, rd))
    if rd_norm2 < 1e-12:
        return {"hit": False}

    oc = ro[None, :] - np.asarray(vis_pos, dtype=float)
    r = np.asarray(vis_rad, dtype=float)
    b = oc @ rd
    c = np.einsum("ij,ij->i", oc, oc) - r * r
    disc = b * b - rd_norm2 * c
    valid = disc >= 0.0
    if not np.any(valid):
        return {"hit": False}

    sqrt_disc = np.zeros_like(disc)
    sqrt_disc[valid] = np.sqrt(disc[valid])
    t_near = (-b - sqrt_disc) / rd_norm2
    t_far = (-b + sqrt_disc) / rd_norm2
    t_hit = np.where(t_near > 1e-6, t_near, t_far)
    hit_mask = valid & (t_hit > 1e-6)
    if not np.any(hit_mask):
        return {"hit": False}

    t_candidates = np.where(hit_mask, t_hit, np.inf)
    t_min = float(np.min(t_candidates))
    near_idxs = np.flatnonzero(t_candidates <= t_min + 1e-5)
    is_bnd_list = pick_snapshot["vis_is_boundary"]
    vis_idx = int(min(near_idxs, key=lambda idx: (bool(is_bnd_list[int(idx)]), float(t_candidates[int(idx)]))))
    home_idx = int(pick_snapshot["vis_home_indices"][vis_idx])
    is_bnd = bool(pick_snapshot["vis_is_boundary"][vis_idx])
    sym = str(pick_snapshot["vis_symbols"][vis_idx])

    raw_home_pos = np.asarray(pick_snapshot["raw_home_pos"], dtype=float)
    home_centered_pos = np.asarray(pick_snapshot["home_centered_pos"], dtype=float)
    pos_raw = raw_home_pos[home_idx].tolist() if home_idx < len(raw_home_pos) else [0.0, 0.0, 0.0]
    pos_home_vis = (
        home_centered_pos[home_idx].tolist()
        if home_idx < len(home_centered_pos)
        else vis_pos[vis_idx].tolist()
    )
    pos_vis = np.asarray(vis_pos[vis_idx], dtype=float).tolist()

    pos_frac: Optional[list[float]] = None
    if bool(pick_snapshot.get("has_cell")) and home_idx < len(raw_home_pos):
        cell = np.asarray(pick_snapshot["home_cell"], dtype=float)
        if abs(float(np.linalg.det(cell))) > 1e-6:
            pos_frac = (raw_home_pos[home_idx] @ np.linalg.inv(cell)).tolist()

    return {
        "hit": True,
        "visual_index": vis_idx,
        "home_index": home_idx,
        "symbol": sym,
        "pos_raw": [float(v) for v in pos_raw],
        "pos_frac": [float(v) for v in pos_frac] if pos_frac is not None else None,
        "pos_visual": [float(v) for v in pos_vis],
        "pos_home_visual": [float(v) for v in pos_home_vis],
        "is_boundary_copy": is_bnd,
    }


def _ops_cache_key(structure_ops: list[Any] | None) -> tuple[Any, ...]:
    items: list[tuple[Any, ...]] = []
    for raw in structure_ops or []:
        if hasattr(raw, "model_dump"):
            d = raw.model_dump()
        elif isinstance(raw, dict):
            d = raw
        else:
            continue
        if not d.get("enabled", True):
            continue
        pos = d.get("position")
        rot = d.get("rotation_deg") or (0.0, 0.0, 0.0)
        items.append((
            str(d.get("op", "")),
            d.get("query"),
            d.get("element"),
            d.get("molecule"),
            str(d.get("molecule_source", "auto")),
            d.get("group"),
            str(d.get("group_source", "auto")),
            round(float(d.get("dihedral_deg") or 0.0), 8),
            tuple(round(float(c), 8) for c in pos) if pos is not None else None,
            str(d.get("coord_mode", "cartesian")),
            tuple(round(float(c), 8) for c in rot),
            bool(d.get("wrap", True)),
        ))
    return tuple(items)


class VtkImageProvider(QQuickImageProvider):
    """Serves the latest offscreen-rendered VTK QImage to QML via image://vtk/..."""

    def __init__(self) -> None:
        super().__init__(QQuickImageProvider.ImageType.Image)
        self._lock = threading.Lock()
        self._image = QImage(320, 240, QImage.Format.Format_RGB888)
        self._image.fill(0xF8FAFC)

    def set_image(self, image: QImage) -> None:
        with self._lock:
            self._image = image

    def requestImage(self, _id: str, size: QSize, _requested_size: QSize) -> QImage:  # noqa: N802
        with self._lock:
            img = self._image
        if size is not None:
            size.setWidth(img.width())
            size.setHeight(img.height())
        return img


class VtkStructureRenderer:
    """Cached offscreen VTK renderer matching render_atoms.py geometry, camera, and lights."""

    def __init__(self) -> None:
        if not VTK_AVAILABLE:
            raise RuntimeError("VTK is not installed in this Python environment.")

        self._renderer = vtkRenderer()
        self._renderer.SetLayer(0)
        self._renderer.SetUseDepthPeeling(False)
        self._renderer.AutomaticLightCreationOff()

        self._rw = _create_offscreen_render_window()
        self._rw.SetSize(640, 480)
        self._rw.SetNumberOfLayers(2)
        self._rw.AddRenderer(self._renderer)

        # Layer 1 corner orientation axes overlay
        self._axes_renderer = vtkRenderer()
        self._axes_renderer.SetLayer(1)
        self._axes_renderer.InteractiveOff()
        self._axes_renderer.SetPreserveColorBuffer(True)
        self._axes_renderer.SetPreserveDepthBuffer(False)
        self._axes_actor = vtkAxesActor()
        self._axes_actor.SetShaftTypeToCylinder()
        self._axes_actor.SetCylinderRadius(0.055)
        self._axes_actor.SetConeRadius(0.28)
        self._axes_actor.SetNormalizedShaftLength(0.78, 0.78, 0.78)
        self._axes_actor.SetNormalizedTipLength(0.22, 0.22, 0.22)
        self._axes_actor.SetTotalLength(1.0, 1.0, 1.0)
        self._axes_actor.GetXAxisShaftProperty().SetColor(0.92, 0.26, 0.26)
        self._axes_actor.GetXAxisTipProperty().SetColor(0.92, 0.26, 0.26)
        self._axes_actor.GetYAxisShaftProperty().SetColor(0.18, 0.78, 0.36)
        self._axes_actor.GetYAxisTipProperty().SetColor(0.18, 0.78, 0.36)
        self._axes_actor.GetZAxisShaftProperty().SetColor(0.24, 0.54, 0.98)
        self._axes_actor.GetZAxisTipProperty().SetColor(0.24, 0.54, 0.98)
        for cap_actor in (
            self._axes_actor.GetXAxisCaptionActor2D(),
            self._axes_actor.GetYAxisCaptionActor2D(),
            self._axes_actor.GetZAxisCaptionActor2D(),
        ):
            tprop = cap_actor.GetCaptionTextProperty()
            tprop.BoldOn()
            tprop.ItalicOff()
            tprop.ShadowOn()
            tprop.SetFontSize(14)
        self._axes_renderer.AddActor(self._axes_actor)
        self._rw.AddRenderer(self._axes_renderer)
        self._axes_label_dark: Optional[bool] = None

        self._w2i = vtkWindowToImageFilter()
        self._w2i.SetInput(self._rw)
        self._w2i.SetInputBufferTypeToRGB()
        self._w2i.ReadFrontBufferOff()
        self._w2i.ShouldRerenderOff()

        self._traj_key: Optional[tuple[Any, ...]] = None
        self._atoms_list: list[Any] = []
        self._global_nonp_center: Optional[np.ndarray] = None
        self._global_bbox_r: float = 1.0
        self._frame_cache: dict[tuple[Any, ...], dict[str, Any]] = {}
        self._actors_key: Optional[tuple[Any, ...]] = None
        self._actors: list[vtkActor] = []
        self._overlay_actors: list[vtkActor] = []
        self._overlay_key: Optional[tuple[Any, ...]] = None
        self._base_has_transparency: bool = False
        self._vis_pick_atoms: list[dict[str, Any]] = []
        self._gizmo_actors: list[vtkActor] = []
        self._ibl_scale_cached: Optional[float] = None
        self._lighting_key: Optional[tuple[Any, ...]] = None
        self._use_fxaa: Optional[bool] = None
        self._max_atom_radius: float = 1.5
        self._active_size: tuple[int, int] = (640, 480)
        self.last_edit_hud: dict[str, Any] = _empty_edit_hud()
        self.last_pick_snapshot: dict[str, Any] = {}

    def close(self) -> None:
        """Release any bound GL/EGL context and finalize the offscreen render window."""
        rw = getattr(self, "_rw", None)
        if rw is None:
            return
        try:
            if hasattr(rw, "ReleaseCurrent"):
                rw.ReleaseCurrent()
        except Exception:
            pass
        try:
            rw.Finalize()
        except Exception:
            pass

    def _ensure_trajectory(self, cfg: rm.RenderConfig) -> tuple[tuple[Any, ...], int]:
        input_path = Path(cfg.input_file).expanduser().resolve()
        if not input_path.is_file():
            raise FileNotFoundError(f"Structure file not found: {input_path}")

        mtime = input_path.stat().st_mtime_ns
        frame_spec = (cfg.frame or "").strip()
        traj_key = (str(input_path), mtime, frame_spec)

        if traj_key != self._traj_key or not self._atoms_list:
            from ase.io import read as ase_read

            ase_index = rm._parse_frame_index(frame_spec or None)
            loaded = ase_read(str(input_path), index=ase_index)
            atoms_list = loaded if isinstance(loaded, list) else [loaded]
            if not atoms_list:
                raise ValueError(f"No structures found in {input_path} for frame={frame_spec!r}.")
            for i, at in enumerate(atoms_list):
                if len(at) == 0:
                    raise ValueError(f"Structure in {input_path} (frame {i}) contains zero atoms.")

            # Consistent centering for non-periodic trajectories across playback
            non_p_mins = []
            non_p_maxs = []
            max_r = 1.0
            for at in atoms_list:
                cell = np.array(at.get_cell(), dtype=float)
                has_cell = bool(np.any(at.pbc)) and abs(float(np.linalg.det(cell))) > 1e-6
                pos = np.array(at.get_positions(), dtype=float)
                if has_cell:
                    center = 0.5 * (cell[0] + cell[1] + cell[2])
                    corners = np.array(
                        [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]],
                        dtype=float,
                    ) @ cell - center
                    max_r = max(max_r, float(np.max(np.linalg.norm(corners, axis=1))))
                else:
                    non_p_mins.append(pos.min(axis=0))
                    non_p_maxs.append(pos.max(axis=0))

            global_nonp_center = None
            if non_p_mins:
                gmin = np.min(np.vstack(non_p_mins), axis=0)
                gmax = np.max(np.vstack(non_p_maxs), axis=0)
                global_nonp_center = 0.5 * (gmin + gmax)
                for at in atoms_list:
                    cell = np.array(at.get_cell(), dtype=float)
                    has_cell = bool(np.any(at.pbc)) and abs(float(np.linalg.det(cell))) > 1e-6
                    if not has_cell:
                        rel = np.array(at.get_positions(), dtype=float) - global_nonp_center
                        max_r = max(max_r, float(np.max(np.linalg.norm(rel, axis=1))) + 1.5)

            self._traj_key = traj_key
            self._atoms_list = atoms_list
            self._global_nonp_center = global_nonp_center
            self._global_bbox_r = max_r
            self._frame_cache.clear()
            self._actors_key = None

        return traj_key, len(self._atoms_list)

    def _ensure_frame(self, cfg: rm.RenderConfig, frame_idx: int) -> tuple[tuple[Any, ...], dict[str, Any]]:
        repeat = tuple(cfg.repeat) if cfg.repeat is not None else None
        bond_scale = round(float(cfg.bond_scale), 4)
        boundary = cfg.boundary
        ops_key = _ops_cache_key(cfg.structure_ops)
        fkey = (frame_idx, repeat, bond_scale, boundary, ops_key)
        cached = self._frame_cache.get(fkey)
        if cached is not None:
            return fkey, cached

        base_at = self._atoms_list[frame_idx].copy()
        if repeat is not None and any(base_at.pbc):
            base_at = base_at.repeat(repeat)

        if len(self._atoms_list) > 1:
            edit_atoms = base_at
            atom_statuses = ["unchanged"] * len(edit_atoms)
            deleted_ghosts: list[dict[str, Any]] = []
            clashes: list[dict[str, Any]] = []
            edit_hud = _empty_edit_hud(multi_frame=True)
        elif ops_key:
            from render_atoms.structure_edit import apply_structure_ops

            enabled_ops = [
                op for op in (cfg.structure_ops or [])
                if (op.enabled if hasattr(op, "enabled") else (op.get("enabled", True) if isinstance(op, dict) else True))
            ]
            edit_res = apply_structure_ops(base_at, enabled_ops, bond_scale=float(cfg.bond_scale))
            edit_atoms = edit_res["atoms"]
            atom_statuses = list(edit_res["atom_statuses"])
            deleted_ghosts = list(edit_res["deleted_ghosts"])
            clashes = list(edit_res["clashes"])
            edit_hud = {
                "active": True,
                "multi_frame": False,
                "formula_before": str(edit_res["formula_before"]),
                "formula_after": str(edit_res["formula_after"]),
                "delta_summary": str(edit_res["delta_summary"]),
                "clash_count": int(edit_res["clash_count"]),
            }
        else:
            edit_atoms = base_at
            atom_statuses = ["unchanged"] * len(edit_atoms)
            deleted_ghosts = []
            clashes = []
            edit_hud = _empty_edit_hud(multi_frame=False)

        rf = rm._extract_frame_raw(
            edit_atoms,
            repeat=None,
            bond_scale=float(cfg.bond_scale),
            boundary_mode=boundary,
        )
        cell = rf["cell"]
        corners_frac = np.array(
            [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]],
            dtype=float,
        )
        unit_cell_edges = [
            [0, 1], [1, 2], [2, 3], [3, 0],
            [4, 5], [5, 6], [6, 7], [7, 4],
            [0, 4], [1, 5], [2, 6], [3, 7],
        ]
        if rf["has_cell"]:
            center = 0.5 * (cell[0] + cell[1] + cell[2])
            cell_corners = corners_frac @ cell - center
            cell_edges = unit_cell_edges
        elif len(self._atoms_list) == 1:
            center = 0.5 * (rf["raw_pos"].min(axis=0) + rf["raw_pos"].max(axis=0))
            cell_corners = np.zeros((0, 3), dtype=float)
            cell_edges = []
        else:
            center = self._global_nonp_center if self._global_nonp_center is not None else np.zeros(3)
            cell_corners = np.zeros((0, 3), dtype=float)
            cell_edges = []

        pos_arr = rf["raw_pos"] - center

        # Compute 1-to-1 aligned home atom positions (immune to seen_coords dedup)
        home_wrapped = edit_atoms.copy()
        if rf["has_cell"] and boundary == "vesta":
            home_wrapped.wrap(eps=1e-5)
        home_centered_pos = np.array(home_wrapped.get_positions(), dtype=float) - center
        raw_home_pos = np.array(edit_atoms.get_positions(), dtype=float)

        # Wrap deleted ghosts identically in vesta mode
        deleted_ghosts_centered: list[dict[str, Any]] = []
        if deleted_ghosts:
            from ase import Atoms as AseAtoms

            ghost_at = AseAtoms(
                symbols=[g["symbol"] for g in deleted_ghosts],
                positions=[g["pos"] for g in deleted_ghosts],
                cell=edit_atoms.get_cell(),
                pbc=edit_atoms.pbc,
            )
            if rf["has_cell"] and boundary == "vesta":
                ghost_at.wrap(eps=1e-5)
            g_pos_centered = np.array(ghost_at.get_positions(), dtype=float) - center
            for g, gp in zip(deleted_ghosts, g_pos_centered):
                deleted_ghosts_centered.append({
                    "symbol": str(g["symbol"]),
                    "pos": [float(c) for c in gp],
                    "orig_index": int(g["orig_index"]),
                })

        syms = rf["symbols"]
        cut_arr = rf["cutoffs"]
        home_indices = rf["home_indices"]
        is_boundary_list = list(rf.get("is_boundary") or [i >= int(rf["n_home"]) for i in range(len(syms))])
        metal_has_ligand = rf["metal_has_ligand"]
        n_expanded = len(syms)
        bonds: list[dict] = []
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

        max_pos_norm = float(np.max(np.linalg.norm(pos_arr, axis=1))) if n_expanded else 0.0
        max_atom_r = max_pos_norm + 1.5 if n_expanded else 1.0
        max_cell_r = float(np.max(np.linalg.norm(cell_corners, axis=1))) if len(cell_corners) else 0.0
        frame_bbox_r = max(1.0, max_atom_r, max_cell_r)

        frame_dict = {
            "has_cell": rf["has_cell"],
            "atoms": [{"symbol": sym, "pos": [float(c) for c in pos]} for sym, pos in zip(syms, pos_arr)],
            "bonds": bonds,
            "home_indices": list(home_indices),
            "is_boundary": is_boundary_list,
            "n_home": int(len(edit_atoms)),
            "home_centered_pos": home_centered_pos,
            "raw_home_pos": raw_home_pos,
            "home_cell": np.array(cell, dtype=float),
            "atom_statuses": atom_statuses,
            "deleted_ghosts_centered": deleted_ghosts_centered,
            "clashes": clashes,
            "edit_hud": edit_hud,
            "cell_corners": [[float(c) for c in pt] for pt in cell_corners],
            "cell_edges": cell_edges,
            "bbox_radius": frame_bbox_r,
            "max_pos_norm": max_pos_norm,
            "max_cell_r": max_cell_r,
        }
        self._frame_cache[fkey] = frame_dict
        return fkey, frame_dict

    def _ensure_actors(
        self,
        cfg: rm.RenderConfig,
        traj_key: tuple[Any, ...],
        frame_key: tuple[Any, ...],
        frame: dict[str, Any],
        bbox_radius: float,
        reflect_materials: bool = True,
    ) -> None:
        atom_overrides_items = tuple(sorted(cfg.atom_color.items()))
        sel_key = tuple(tuple(sorted(r.model_dump().items())) for r in cfg.selections)
        actors_key = (
            traj_key,
            frame_key,
            cfg.color_scheme,
            cfg.material,
            cfg.representation,
            atom_overrides_items,
            sel_key,
            bool(cfg.unit_cell),
            bool(reflect_materials),
        )
        if actors_key == self._actors_key:
            return

        for actor in self._actors:
            self._renderer.RemoveActor(actor)
        self._actors.clear()

        atoms = frame["atoms"]
        bonds = frame["bonds"]
        symbols = [a["symbol"] for a in atoms]

        atom_color_overrides = rm._parse_atom_color_overrides(
            [f"{el}={col}" for el, col in cfg.atom_color.items()]
        )

        # Slightly lower sphere tessellation for very large MOFs keeps dragging silky-smooth
        n_atoms = len(atoms)
        if n_atoms > 3500:
            theta_res, phi_res, tube_sides = 14, 10, 8
        elif n_atoms > 1200:
            theta_res, phi_res, tube_sides = 18, 12, 10
        else:
            theta_res, phi_res, tube_sides = 24, 16, 12

        has_transparency = False
        vis_pick_atoms: list[dict[str, Any]] = []
        home_indices_frame = frame.get("home_indices", list(range(len(atoms))))
        is_bnd_frame = frame.get("is_boundary", [i >= int(frame.get("n_home", len(atoms))) for i in range(len(atoms))])

        if cfg.selections:
            from render_atoms.selections import resolve_frame_styles

            resolved = resolve_frame_styles(
                atoms=atoms,
                bonds=bonds,
                home_indices=home_indices_frame,
                n_home=int(frame.get("n_home", len(atoms))),
                base_color_scheme=cfg.color_scheme,
                base_material=cfg.material,
                base_representation=cfg.representation,
                base_atom_color_overrides=atom_color_overrides,
                selections=list(cfg.selections),
                non_metals=rm.NON_METALS,
                is_boundary=is_bnd_frame,
            )
            style_table = resolved["style_table"]
            vis_atoms = resolved["atoms"]
            vis_bonds = resolved["bonds"]
            self._max_atom_radius = float(resolved["max_radius"])
            has_transparency = bool(resolved["has_transparency"])
            for va in vis_atoms:
                rr = float(style_table[va["style_id"]]["radius"])
                vis_pick_atoms.append({
                    "pos": list(va["pos"]),
                    "home_index": int(va["home_index"]),
                    "is_boundary": bool(va["is_boundary"]),
                    "symbol": str(va["symbol"]),
                    "render_radius": rr,
                    "pick_radius": max(rr, 0.35),
                })

            atoms_by_style: dict[str, list[list[float]]] = {}
            for a in vis_atoms:
                atoms_by_style.setdefault(a["style_id"], []).append(a["pos"])

            for sid, pos_list in sorted(atoms_by_style.items()):
                style = style_table[sid]
                actor = _make_sphere_glyph_actor(
                    pos_list,
                    radius=float(style["radius"]),
                    theta_res=theta_res,
                    phi_res=phi_res,
                )
                if actor is None:
                    continue
                bc = style["base_color"]
                srgb = _linear_rgb_to_srgb((bc[0], bc[1], bc[2]))
                op = float(style.get("opacity", 1.0))
                mat_preset = str(style.get("material_preset", cfg.material))
                if reflect_materials:
                    _apply_pbr_material(actor.GetProperty(), srgb, style, mat_preset, opacity=op)
                else:
                    _apply_plain_material(actor.GetProperty(), srgb, opacity=op)
                self._renderer.AddActor(actor)
                self._actors.append(actor)

            bonds_by_style_rad: dict[tuple[str, float], list[tuple[list[float], list[float]]]] = {}
            for b in vis_bonds:
                pi = vis_atoms[b["i"]]["pos"]
                pj = vis_atoms[b["j"]]["pos"]
                mid = [0.5 * (pi[0] + pj[0]), 0.5 * (pi[1] + pj[1]), 0.5 * (pi[2] + pj[2])]
                ri = float(b["rad_i"])
                rj = float(b["rad_j"])
                if ri > 0.0:
                    bonds_by_style_rad.setdefault((b["style_i"], round(ri, 4)), []).append((pi, mid))
                if rj > 0.0:
                    bonds_by_style_rad.setdefault((b["style_j"], round(rj, 4)), []).append((mid, pj))

            for (sid, rad), segs in sorted(bonds_by_style_rad.items()):
                actor = _make_tube_actor(segs, radius=rad, sides=tube_sides)
                if actor is None:
                    continue
                style = style_table.get(sid)
                if style is not None:
                    bc = style["base_color"]
                    srgb = _linear_rgb_to_srgb((bc[0], bc[1], bc[2]))
                    op = float(style.get("opacity", 1.0))
                    mat_preset = str(style.get("material_preset", cfg.material))
                else:
                    srgb = (0.55, 0.60, 0.68)
                    op = 1.0
                    mat_preset = cfg.material
                    style = {"metallic": 0.45, "roughness": 0.14, "coat_weight": 0.70, "coat_roughness": 0.04, "shader": "principled"}
                if reflect_materials:
                    _apply_pbr_material(actor.GetProperty(), srgb, style, mat_preset, opacity=op)
                else:
                    _apply_plain_material(actor.GetProperty(), srgb, opacity=op)
                self._renderer.AddActor(actor)
                self._actors.append(actor)

            # Group coordination polyhedra faces & sharp edges by style_id
            polyhedra_list = resolved.get("polyhedra") or []
            if polyhedra_list:
                polys_by_style: dict[str, list[dict[str, Any]]] = {}
                for p in polyhedra_list:
                    polys_by_style.setdefault(str(p["style_id"]), []).append(p)
                for sid, plist in sorted(polys_by_style.items()):
                    style = style_table.get(sid)
                    if style is not None:
                        bc = style["base_color"]
                        srgb = _linear_rgb_to_srgb((bc[0], bc[1], bc[2]))
                        op = float(style.get("opacity", 0.45))
                        mat_preset = str(style.get("material_preset", cfg.material))
                    else:
                        srgb = (0.55, 0.60, 0.68)
                        op = 0.45
                        mat_preset = cfg.material
                        style = {"metallic": 0.10, "roughness": 0.25, "coat_weight": 0.35, "coat_roughness": 0.08, "shader": "principled"}
                    face_actor = _make_polyhedra_face_actor(plist)
                    if face_actor is not None:
                        if reflect_materials:
                            _apply_pbr_material(face_actor.GetProperty(), srgb, style, mat_preset, opacity=op)
                        else:
                            _apply_plain_material(face_actor.GetProperty(), srgb, opacity=op)
                        self._renderer.AddActor(face_actor)
                        self._actors.append(face_actor)

                    edge_segs: list[tuple[list[float], list[float]]] = []
                    for p in plist:
                        if p.get("show_edges", True):
                            verts = p.get("vertices") or []
                            for edge in p.get("edges") or []:
                                if len(edge) == 2:
                                    edge_segs.append((verts[edge[0]], verts[edge[1]]))
                    if edge_segs:
                        edge_actor = _make_tube_actor(edge_segs, radius=0.025, sides=6)
                        if edge_actor is not None:
                            edge_srgb = (0.32 * srgb[0], 0.32 * srgb[1], 0.32 * srgb[2])
                            edge_op = min(1.0, op + 0.35)
                            edge_style = {"metallic": 0.15, "roughness": 0.28, "coat_weight": 0.20, "coat_roughness": 0.08, "shader": "principled"}
                            if reflect_materials:
                                _apply_pbr_material(edge_actor.GetProperty(), edge_srgb, edge_style, "satin", opacity=edge_op)
                            else:
                                _apply_plain_material(edge_actor.GetProperty(), edge_srgb, opacity=edge_op)
                            self._renderer.AddActor(edge_actor)
                            self._actors.append(edge_actor)
        else:
            self._renderer.SetUseDepthPeeling(False)
            element_styles = rm._build_element_styles(
                symbols,
                color_scheme=cfg.color_scheme,
                material_preset=cfg.material,
                atom_color_overrides=atom_color_overrides,
                representation=cfg.representation,
            )
            self._max_atom_radius = max(
                (float(s["radius"]) for s in element_styles.values()),
                default=1.5,
            )
            bond_radius = rm._representation_bond_radius(cfg.representation)

            for i, a in enumerate(atoms):
                sym = a["symbol"]
                rr = float(element_styles[sym]["radius"])
                vis_pick_atoms.append({
                    "pos": list(a["pos"]),
                    "home_index": int(home_indices_frame[i]),
                    "is_boundary": bool(is_bnd_frame[i]),
                    "symbol": str(sym),
                    "render_radius": rr,
                    "pick_radius": max(rr, 0.35),
                })

            # Group atoms by element
            atoms_by_el: dict[str, list[list[float]]] = {}
            for a in atoms:
                atoms_by_el.setdefault(a["symbol"], []).append(a["pos"])

            for sym, pos_list in sorted(atoms_by_el.items()):
                style = element_styles[sym]
                actor = _make_sphere_glyph_actor(
                    pos_list,
                    radius=float(style["radius"]),
                    theta_res=theta_res,
                    phi_res=phi_res,
                )
                if actor is None:
                    continue
                bc = style["base_color"]
                srgb = _linear_rgb_to_srgb((bc[0], bc[1], bc[2]))
                if reflect_materials:
                    _apply_pbr_material(actor.GetProperty(), srgb, style, cfg.material)
                else:
                    _apply_plain_material(actor.GetProperty(), srgb)
                self._renderer.AddActor(actor)
                self._actors.append(actor)

            # Group two-tone half-bonds by element (skip for bondless representations like CPK/covalent)
            if bond_radius > 0.0:
                bonds_by_el: dict[str, list[tuple[list[float], list[float]]]] = {}
                for b in bonds:
                    pi = atoms[b["i"]]["pos"]
                    pj = atoms[b["j"]]["pos"]
                    mid = [0.5 * (pi[0] + pj[0]), 0.5 * (pi[1] + pj[1]), 0.5 * (pi[2] + pj[2])]
                    bonds_by_el.setdefault(b["sym_i"], []).append((pi, mid))
                    bonds_by_el.setdefault(b["sym_j"], []).append((mid, pj))

                for sym, segs in sorted(bonds_by_el.items()):
                    actor = _make_tube_actor(segs, radius=bond_radius, sides=tube_sides)
                    if actor is None:
                        continue
                    style = element_styles.get(sym)
                    if style is not None:
                        bc = style["base_color"]
                        srgb = _linear_rgb_to_srgb((bc[0], bc[1], bc[2]))
                    else:
                        srgb = (0.55, 0.60, 0.68)
                        style = {"metallic": 0.45, "roughness": 0.14, "coat_weight": 0.70, "coat_roughness": 0.04, "shader": "principled"}
                    if reflect_materials:
                        _apply_pbr_material(actor.GetProperty(), srgb, style, cfg.material)
                    else:
                        _apply_plain_material(actor.GetProperty(), srgb)
                    self._renderer.AddActor(actor)
                    self._actors.append(actor)

        # Unit cell wireframe matching render_atoms._build_unit_cell
        corners = frame["cell_corners"]
        edges = frame["cell_edges"]
        if cfg.unit_cell and corners and edges:
            edge_radius = max(0.025, min(0.09, 0.0025 * bbox_radius))
            edge_segs = [(corners[ia], corners[ib]) for ia, ib in edges]
            cell_actor = _make_tube_actor(edge_segs, radius=edge_radius, sides=8)
            if cell_actor is not None:
                srgb = _linear_rgb_to_srgb((0.82, 0.64, 0.30))
                if reflect_materials:
                    cell_style = {"metallic": 0.92, "roughness": 0.20, "coat_weight": 0.25, "coat_roughness": 0.06, "shader": "principled"}
                    _apply_pbr_material(cell_actor.GetProperty(), srgb, cell_style, "metallic")
                else:
                    _apply_plain_material(cell_actor.GetProperty(), srgb)
                self._renderer.AddActor(cell_actor)
                self._actors.append(cell_actor)

        self._base_has_transparency = bool(has_transparency) or (cfg.material == "glass")
        self._vis_pick_atoms = vis_pick_atoms
        self._actors_key = actors_key

    def _ensure_overlay_actors(
        self,
        traj_key: tuple[Any, ...],
        frame_key: tuple[Any, ...],
        frame: dict[str, Any],
        picked_home_indices: tuple[int, ...] = (),
        pick_tether: Optional[tuple[tuple[float, float, float], tuple[float, float, float]]] = None,
        show_diff: bool = True,
    ) -> None:
        picked_tuple = tuple(sorted(set(int(i) for i in (picked_home_indices or ()))))
        tether_key = (
            (
                tuple(round(float(c), 5) for c in pick_tether[0]),
                tuple(round(float(c), 5) for c in pick_tether[1]),
            )
            if pick_tether is not None
            else None
        )
        overlay_key = (
            traj_key,
            frame_key,
            self._actors_key,
            picked_tuple,
            tether_key,
            bool(show_diff),
        )
        if overlay_key == self._overlay_key:
            return

        for actor in self._overlay_actors:
            self._renderer.RemoveActor(actor)
        self._overlay_actors.clear()

        def _add_unlit_halos(
            pts_by_radius: dict[float, list[list[float]]],
            color: tuple[float, float, float],
            opacity: float,
            wireframe: bool = False,
        ) -> None:
            for rad, pos_list in sorted(pts_by_radius.items()):
                actor = _make_sphere_glyph_actor(pos_list, radius=rad, theta_res=16, phi_res=12)
                if actor is None:
                    continue
                prop = actor.GetProperty()
                prop.LightingOff()
                prop.SetColor(*color)
                prop.SetOpacity(opacity)
                if wireframe:
                    prop.SetRepresentationToWireframe()
                    prop.SetLineWidth(1.5)
                self._renderer.AddActor(actor)
                self._overlay_actors.append(actor)

        picked_set = set(picked_tuple)
        atom_statuses = frame.get("atom_statuses") or []
        picked_groups: dict[float, list[list[float]]] = {}
        sub_groups: dict[float, list[list[float]]] = {}
        add_groups: dict[float, list[list[float]]] = {}

        for va in self._vis_pick_atoms:
            hi = int(va["home_index"])
            eff_r = max(float(va["render_radius"]), 0.35)
            pos = va["pos"]
            if hi in picked_set:
                picked_groups.setdefault(round(eff_r * 1.32, 4), []).append(pos)
            if show_diff and hi < len(atom_statuses):
                st = atom_statuses[hi]
                if st == "substituted":
                    sub_groups.setdefault(round(eff_r * 1.28, 4), []).append(pos)
                elif st == "added":
                    add_groups.setdefault(round(eff_r * 1.26, 4), []).append(pos)

        # Picked selection halos (always visible even when show_diff=False)
        _add_unlit_halos(picked_groups, (0.06, 0.78, 0.94), 0.42)

        # Boundary-to-home tether (always visible when pick_tether is set)
        if pick_tether is not None:
            tether_actor = _make_tube_actor([pick_tether], radius=0.055, sides=8)
            if tether_actor is not None:
                tp = tether_actor.GetProperty()
                tp.LightingOff()
                tp.SetColor(0.06, 0.78, 0.94)
                tp.SetOpacity(0.90)
                self._renderer.AddActor(tether_actor)
                self._overlay_actors.append(tether_actor)

        if show_diff:
            _add_unlit_halos(sub_groups, (0.96, 0.68, 0.14), 0.38)
            _add_unlit_halos(add_groups, (0.14, 0.80, 0.54), 0.36)

            # Red wireframe vacancy ghosts
            ghosts = frame.get("deleted_ghosts_centered") or []
            if ghosts:
                from ase.data import atomic_numbers, covalent_radii

                ghost_groups: dict[float, list[list[float]]] = {}
                for g in ghosts:
                    z = int(atomic_numbers.get(str(g["symbol"]), 6))
                    cov_r = float(covalent_radii[z]) if z > 0 else 0.75
                    rad = round(max(0.45, 0.60 * cov_r), 4)
                    ghost_groups.setdefault(rad, []).append(g["pos"])
                _add_unlit_halos(ghost_groups, (0.95, 0.24, 0.24), 0.55, wireframe=True)

            # Magenta minimum-image steric clash tubes (and sphere markers for dist < 1e-4)
            clashes = frame.get("clashes") or []
            if clashes:
                home_centered = frame.get("home_centered_pos")
                clash_segs: list[tuple[list[float], list[float]]] = []
                zero_pts: list[list[float]] = []
                for c in clashes:
                    ci = int(c["i"])
                    if home_centered is None or ci >= len(home_centered):
                        continue
                    pi = home_centered[ci]
                    if float(c.get("dist", 0.0)) < 1e-4:
                        zero_pts.append([float(pi[0]), float(pi[1]), float(pi[2])])
                    else:
                        vec = c["vec"]
                        pj = [float(pi[0] + vec[0]), float(pi[1] + vec[1]), float(pi[2] + vec[2])]
                        clash_segs.append(([float(pi[0]), float(pi[1]), float(pi[2])], pj))
                if clash_segs:
                    clash_actor = _make_tube_actor(clash_segs, radius=0.06, sides=8)
                    if clash_actor is not None:
                        cp = clash_actor.GetProperty()
                        cp.LightingOff()
                        cp.SetColor(1.0, 0.14, 0.48)
                        cp.SetOpacity(0.95)
                        self._renderer.AddActor(clash_actor)
                        self._overlay_actors.append(clash_actor)
                if zero_pts:
                    _add_unlit_halos({0.35: zero_pts}, (1.0, 0.14, 0.48), 0.85)

        if self._base_has_transparency or bool(self._overlay_actors):
            self._renderer.SetUseDepthPeeling(True)
            self._renderer.SetMaximumNumberOfPeels(8)
        else:
            self._renderer.SetUseDepthPeeling(False)

        self._overlay_key = overlay_key

    def _apply_transform(
        self,
        rx_deg: float,
        ry_deg: float,
        rz_deg: float,
        translate: tuple[float, float, float] = (0.0, 0.0, 0.0),
    ) -> None:
        rot = rm._rotation_matrix_xyz(rx_deg, ry_deg, rz_deg)
        mat = vtkMatrix4x4()
        mat.Identity()
        for r in range(3):
            for c in range(3):
                mat.SetElement(r, c, float(rot[r, c]))
        mat.SetElement(0, 3, float(translate[0]))
        mat.SetElement(1, 3, float(translate[1]))
        mat.SetElement(2, 3, float(translate[2]))
        for actor in self._actors:
            actor.SetUserMatrix(mat)
        for actor in self._overlay_actors:
            actor.SetUserMatrix(mat)

    def _apply_camera(
        self,
        bbox_radius: float,
        view_dir: tuple[float, float, float],
        projection: str,
        width: int,
        height: int,
        zoom: float = 1.0,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        cam_p = _compute_camera_params(bbox_radius, view_dir, projection, width, height, zoom=zoom)
        cam = self._renderer.GetActiveCamera()
        cam_pos = cam_p["cam_pos"]
        cam_up = cam_p["cam_up"]
        cam.SetPosition(float(cam_pos[0]), float(cam_pos[1]), float(cam_pos[2]))
        cam.SetFocalPoint(0.0, 0.0, 0.0)
        cam.SetViewUp(float(cam_up[0]), float(cam_up[1]), float(cam_up[2]))
        cam.SetClippingRange(cam_p["near_clip"], cam_p["far_clip"])

        if cam_p["projection"] == "orthographic":
            cam.ParallelProjectionOn()
            cam.SetParallelScale(cam_p["parallel_scale"])
        else:
            cam.ParallelProjectionOff()
            cam.SetViewAngle(cam_p["view_angle_deg"])

        return cam_p["cam_right"], cam_p["cam_up"], cam_p["cam_front"]

    def _clear_gizmos(self) -> None:
        for actor in self._gizmo_actors:
            self._renderer.RemoveActor(actor)
        self._gizmo_actors.clear()

    def _build_light_gizmos(
        self,
        bbox_radius: float,
        light_entries: list[tuple[np.ndarray, np.ndarray, tuple[float, float, float], float, str]],
    ) -> None:
        """Place unlit color-coded 3D spheres and aim rays showing each active light's direction."""
        self._clear_gizmos()
        if not light_entries:
            return
        r = bbox_radius
        for loc, tgt, srgb, raw_intensity, name in light_entries:
            vec = loc - tgt
            norm = float(np.linalg.norm(vec))
            if norm < 1e-6:
                continue
            dir_v = vec / norm
            g_pos = dir_v * (0.94 * r)
            aim_end = dir_v * (0.56 * r)

            # Distinct outline tint on very bright lights so they remain crisp on white backgrounds
            cr, cg, cb = srgb
            lum = 0.2126 * cr + 0.7152 * cg + 0.0722 * cb
            if lum > 0.85:
                marker_col = (0.95, 0.68, 0.12) if "key" in name.lower() else (0.35, 0.56, 0.88)
            else:
                marker_col = srgb

            sphere_r = max(0.28, r * (0.042 + min(0.032, 0.004 * raw_intensity)))
            sph = vtkSphereSource()
            sph.SetCenter(float(g_pos[0]), float(g_pos[1]), float(g_pos[2]))
            sph.SetRadius(sphere_r)
            sph.SetThetaResolution(16)
            sph.SetPhiResolution(12)
            sph.Update()

            mapper = vtkPolyDataMapper()
            mapper.SetInputConnection(sph.GetOutputPort())
            g_actor = vtkActor()
            g_actor.SetMapper(mapper)
            gp = g_actor.GetProperty()
            gp.LightingOff()
            gp.SetColor(*marker_col)
            self._renderer.AddActor(g_actor)
            self._gizmo_actors.append(g_actor)

            # Aim ray pointing inward toward the molecule center
            ray_actor = _make_tube_actor(
                [(g_pos.tolist(), aim_end.tolist())],
                radius=max(0.05, r * 0.008),
                sides=6,
            )
            if ray_actor is not None:
                rp = ray_actor.GetProperty()
                rp.LightingOff()
                rp.SetColor(*marker_col)
                rp.SetOpacity(0.85)
                self._renderer.AddActor(ray_actor)
                self._gizmo_actors.append(ray_actor)

    def _apply_lighting(
        self,
        bbox_radius: float,
        cam_right: np.ndarray,
        cam_up: np.ndarray,
        cam_front: np.ndarray,
        lighting: dict[str, Any],
        reflect_materials: bool = True,
        reflect_lights: bool = True,
        show_lights: bool = False,
    ) -> None:
        lights_sig = tuple(
            (
                str(lt.get("name", "")),
                str(lt.get("space", "camera")),
                tuple(round(float(v), 5) for v in lt.get("location", ())),
                tuple(round(float(v), 5) for v in lt.get("target", ())),
                tuple(round(float(v), 5) for v in lt.get("color", ())),
                round(float(lt.get("intensity", 4.0)), 5),
            )
            for lt in lighting.get("lights", [])
        )
        lighting_key = (
            round(float(bbox_radius), 4),
            tuple(round(float(x), 6) for x in (*cam_right, *cam_up, *cam_front)),
            round(float(lighting.get("azimuth_deg", 0.0)), 4),
            round(float(lighting.get("elevation_deg", 0.0)), 4),
            round(float(lighting.get("exposure", -0.25)), 4),
            round(float(lighting.get("env_strength", 1.15)), 4),
            lights_sig,
            bool(reflect_materials),
            bool(reflect_lights),
            bool(show_lights),
        )
        if lighting_key == self._lighting_key:
            return

        self._renderer.RemoveAllLights()

        az = math.radians(float(lighting.get("azimuth_deg", 0.0)))
        el = math.radians(float(lighting.get("elevation_deg", 0.0)))
        # Match Blender Euler((el, az, 0), "YXZ") applied to camera basis
        rig_rot = rm._rotation_matrix_xyz(math.degrees(el), math.degrees(az), 0.0)
        cam_basis = np.column_stack([cam_right, cam_up, cam_front])
        basis = cam_basis @ rig_rot
        r_vec, u_vec, f_vec = basis[:, 0], basis[:, 1], basis[:, 2]

        exposure = float(lighting.get("exposure", -0.25))
        ev_scale = max(0.05, min(6.0, 2.0 ** (exposure + 0.25)))
        env_strength = float(lighting.get("env_strength", 1.15))

        # Studio IBL environment texture for realistic PBR reflections
        if reflect_materials:
            ibl_mult = 0.62 if reflect_lights else 0.35
            ibl_scale = round(max(0.05, min(3.5, ibl_mult * env_strength * ev_scale)), 2)
            if self._ibl_scale_cached != ibl_scale:
                tex = _build_studio_ibl_texture(scale=ibl_scale)
                self._renderer.SetEnvironmentTexture(tex, False)
                self._ibl_scale_cached = ibl_scale
            self._renderer.UseImageBasedLightingOn()
        else:
            self._renderer.UseImageBasedLightingOff()

        r = bbox_radius
        gizmo_entries: list[tuple[np.ndarray, np.ndarray, tuple[float, float, float], float, str]] = []
        for lt in lighting.get("lights", []):
            space = str(lt.get("space", "camera")).lower()
            lx, ly, lz = (float(x) for x in lt.get("location", (2.0, 1.8, 2.2)))
            tx, ty, tz = (float(x) for x in lt.get("target", (0.0, 0.0, 0.0)))
            if space == "world":
                loc = rig_rot @ np.array([lx * r, ly * r, lz * r], dtype=float)
                tgt = rig_rot @ np.array([tx * r, ty * r, tz * r], dtype=float)
            else:
                loc = r_vec * (lx * r) + u_vec * (ly * r) + f_vec * (lz * r)
                tgt = r_vec * (tx * r) + u_vec * (ty * r) + f_vec * (tz * r)
            col_lin = tuple(float(c) for c in lt.get("color", (1.0, 1.0, 1.0)))
            srgb_col = _linear_rgb_to_srgb(col_lin)
            raw_int = float(lt.get("intensity", 4.0))
            gizmo_entries.append((loc, tgt, srgb_col, raw_int, str(lt.get("name", ""))))

            if reflect_lights:
                vtk_lt = vtkLight()
                vtk_lt.SetLightTypeToSceneLight()
                vtk_lt.SetPositional(False)
                vtk_lt.SetPosition(float(loc[0]), float(loc[1]), float(loc[2]))
                vtk_lt.SetFocalPoint(float(tgt[0]), float(tgt[1]), float(tgt[2]))
                vtk_lt.SetColor(*srgb_col)
                scale_k = 0.34 if reflect_materials else 0.14
                intensity = raw_int * scale_k * ev_scale
                vtk_lt.SetIntensity(min(4.0, max(0.0, intensity)))
                self._renderer.AddLight(vtk_lt)

        if reflect_lights:
            # Subtle headlight ambient so reflection-only / dramatic rigs stay legible
            amb_light = vtkLight()
            amb_light.SetLightTypeToHeadlight()
            amb_k = 0.14 if reflect_materials else 0.24
            amb_light.SetIntensity(min(1.5, amb_k * env_strength * ev_scale))
            amb_light.SetColor(0.96, 0.98, 1.0)
            amb_light.SetPositional(False)
            self._renderer.AddLight(amb_light)
        else:
            # Neutral uniform camera headlight when light reflection is disabled
            neutral = vtkLight()
            neutral.SetLightTypeToHeadlight()
            neutral.SetIntensity(1.0)
            neutral.SetColor(1.0, 1.0, 1.0)
            neutral.SetPositional(False)
            self._renderer.AddLight(neutral)

        if show_lights:
            self._build_light_gizmos(bbox_radius, gizmo_entries)
        else:
            self._clear_gizmos()

        self._lighting_key = lighting_key

    def _apply_background(self, bg: dict[str, Any]) -> None:
        if bg["mode"] == "studio":
            self._renderer.GradientBackgroundOn()
            self._renderer.SetBackground(0.08, 0.11, 0.17)
            self._renderer.SetBackground2(0.18, 0.22, 0.31)
        elif bg["mode"] == "solid" and bg.get("rgb"):
            r, g, b = bg["rgb"]
            self._renderer.GradientBackgroundOff()
            self._renderer.SetBackground(r / 255.0, g / 255.0, b / 255.0)
        else:
            # Transparent preview sits cleanly on subtle light slate
            self._renderer.GradientBackgroundOff()
            self._renderer.SetBackground(0.95, 0.96, 0.98)

    def _update_axes_indicator(
        self,
        rx_deg: float,
        ry_deg: float,
        rz_deg: float,
        cam_up: np.ndarray,
        cam_front: np.ndarray,
        bg: dict[str, Any],
        ren_w: int,
        ren_h: int,
        show_axes: bool = True,
    ) -> None:
        self._axes_actor.SetVisibility(bool(show_axes))
        if not show_axes:
            return

        size_px = max(92, min(144, int(min(ren_w, ren_h) * 0.22)))
        x0 = 10.0 / float(ren_w)
        y0 = 30.0 / float(ren_h)
        x1 = min(0.45, (10.0 + float(size_px)) / float(ren_w))
        y1 = min(0.45, (30.0 + float(size_px)) / float(ren_h))
        self._axes_renderer.SetViewport(x0, y0, x1, y1)

        rot = rm._rotation_matrix_xyz(rx_deg, ry_deg, rz_deg)
        mat = vtkMatrix4x4()
        mat.Identity()
        for r in range(3):
            for c in range(3):
                mat.SetElement(r, c, float(rot[r, c]))
        self._axes_actor.SetUserMatrix(mat)

        axes_cam = self._axes_renderer.GetActiveCamera()
        axes_cam.ParallelProjectionOn()
        axes_cam.SetFocalPoint(0.0, 0.0, 0.0)
        pos = cam_front * 3.8
        axes_cam.SetPosition(float(pos[0]), float(pos[1]), float(pos[2]))
        axes_cam.SetViewUp(float(cam_up[0]), float(cam_up[1]), float(cam_up[2]))
        axes_cam.SetParallelScale(1.42)
        axes_cam.SetClippingRange(0.1, 20.0)

        if bg["mode"] == "studio":
            is_dark_bg = True
        elif bg["mode"] == "solid" and bg.get("rgb"):
            rb, gb, bb = bg["rgb"]
            lum = (0.2126 * rb + 0.7152 * gb + 0.0722 * bb) / 255.0
            is_dark_bg = lum < 0.45
        else:
            is_dark_bg = False

        if self._axes_label_dark is not is_dark_bg:
            txt_col = (0.95, 0.97, 1.0) if is_dark_bg else (0.08, 0.11, 0.17)
            for cap_actor in (
                self._axes_actor.GetXAxisCaptionActor2D(),
                self._axes_actor.GetYAxisCaptionActor2D(),
                self._axes_actor.GetZAxisCaptionActor2D(),
            ):
                tprop = cap_actor.GetCaptionTextProperty()
                tprop.SetColor(*txt_col)
                if is_dark_bg:
                    tprop.ShadowOn()
                else:
                    tprop.ShadowOff()
            self._axes_label_dark = is_dark_bg

    def render_qimage(
        self,
        cfg: rm.RenderConfig,
        frame_index: int = 0,
        max_dim: int = 720,
        viewport_size: Optional[tuple[int, int]] = None,
        use_fxaa: bool = False,
        reflect_materials: bool = True,
        reflect_lights: bool = True,
        show_lights: bool = False,
        show_axes: bool = True,
        picked_home_indices: tuple[int, ...] = (),
        pick_tether: Optional[tuple[tuple[float, float, float], tuple[float, float, float]]] = None,
        show_diff: bool = True,
    ) -> tuple[QImage, str, int, int]:
        t0 = time.perf_counter()

        if viewport_size is not None and viewport_size[0] >= 64 and viewport_size[1] >= 64:
            vp_w, vp_h = int(viewport_size[0]), int(viewport_size[1])
            aspect = float(vp_w) / float(vp_h)
            target_max = max(120, min(int(max_dim), max(vp_w, vp_h)))
            if aspect >= 1.0:
                ren_w = target_max
                ren_h = max(120, int(round(target_max / aspect)))
            else:
                ren_h = target_max
                ren_w = max(120, int(round(target_max * aspect)))
        else:
            aspect = float(cfg.width) / float(cfg.height) if cfg.height else 1.0
            if aspect >= 1.0:
                ren_w = int(max_dim)
                ren_h = max(120, int(round(max_dim / aspect)))
            else:
                ren_h = int(max_dim)
                ren_w = max(120, int(round(max_dim * aspect)))

        if (ren_w, ren_h) != self._active_size:
            self._rw.SetSize(ren_w, ren_h)
            self._active_size = (ren_w, ren_h)

        want_fxaa = bool(use_fxaa)
        if want_fxaa != self._use_fxaa:
            self._renderer.SetUseFXAA(want_fxaa)
            self._use_fxaa = want_fxaa

        traj_key, total_frames = self._ensure_trajectory(cfg)
        clamped_idx = max(0, min(int(frame_index), total_frames - 1))
        frame_key, frame = self._ensure_frame(cfg, clamped_idx)
        bbox_radius = float(frame["bbox_radius"]) if total_frames == 1 else max(self._global_bbox_r, float(frame["bbox_radius"]))

        self._ensure_actors(cfg, traj_key, frame_key, frame, bbox_radius, reflect_materials=reflect_materials)
        rep_bbox_r = max(
            1.0,
            float(frame.get("max_pos_norm", 0.0)) + self._max_atom_radius,
            float(frame.get("max_cell_r", 0.0)),
        )
        bbox_radius = max(bbox_radius, rep_bbox_r)

        self._ensure_overlay_actors(
            traj_key,
            frame_key,
            frame,
            picked_home_indices=picked_home_indices,
            pick_tether=pick_tether,
            show_diff=show_diff,
        )

        rx, ry, rz = cfg.effective_rotation()
        self._apply_transform(rx, ry, rz, translate=cfg.translate)

        cam_params = _compute_camera_params(
            bbox_radius,
            cfg.view_dir,
            cfg.projection,
            ren_w,
            ren_h,
            zoom=float(cfg.zoom),
        )
        cam_right, cam_up, cam_front = self._apply_camera(
            bbox_radius,
            cfg.view_dir,
            cfg.projection,
            ren_w,
            ren_h,
            zoom=float(cfg.zoom),
        )

        # Fresh immutable snapshots for cross-thread queued emission
        self.last_edit_hud = dict(frame.get("edit_hud") or _empty_edit_hud())
        rot_mat = rm._rotation_matrix_xyz(rx, ry, rz)
        vis_pos_arr = (
            np.array([va["pos"] for va in self._vis_pick_atoms], dtype=np.float64)
            if self._vis_pick_atoms
            else np.zeros((0, 3), dtype=np.float64)
        )
        vis_rad_arr = (
            np.array([va["pick_radius"] for va in self._vis_pick_atoms], dtype=np.float64)
            if self._vis_pick_atoms
            else np.zeros((0,), dtype=np.float64)
        )
        self.last_pick_snapshot = {
            "ren_w": int(ren_w),
            "ren_h": int(ren_h),
            "cam_params": {
                k: (v.copy() if isinstance(v, np.ndarray) else v)
                for k, v in cam_params.items()
            },
            "rot": rot_mat.copy(),
            "translate": (float(cfg.translate[0]), float(cfg.translate[1]), float(cfg.translate[2])),
            "vis_positions": vis_pos_arr,
            "vis_radii": vis_rad_arr,
            "vis_home_indices": [int(va["home_index"]) for va in self._vis_pick_atoms],
            "vis_is_boundary": [bool(va["is_boundary"]) for va in self._vis_pick_atoms],
            "vis_symbols": [str(va["symbol"]) for va in self._vis_pick_atoms],
            "n_home": int(frame.get("n_home", 0)),
            "home_centered_pos": np.array(frame["home_centered_pos"], dtype=np.float64, copy=True),
            "raw_home_pos": np.array(frame["raw_home_pos"], dtype=np.float64, copy=True),
            "home_cell": np.array(frame["home_cell"], dtype=np.float64, copy=True),
            "has_cell": bool(frame.get("has_cell", False)),
        }
        lighting = rm._build_lighting_payload(cfg)
        self._apply_lighting(
            bbox_radius,
            cam_right,
            cam_up,
            cam_front,
            lighting,
            reflect_materials=reflect_materials,
            reflect_lights=reflect_lights,
            show_lights=show_lights,
        )
        bg = rm._parse_bg_color(cfg.bg_color)
        self._apply_background(bg)
        self._update_axes_indicator(
            rx,
            ry,
            rz,
            cam_up,
            cam_front,
            bg,
            ren_w,
            ren_h,
            show_axes=show_axes,
        )

        try:
            self._rw.Render()
            self._w2i.Modified()
            self._w2i.Update()

            vtk_img = self._w2i.GetOutput()
            w, h, _ = vtk_img.GetDimensions()
            arr = vtk_to_numpy(vtk_img.GetPointData().GetScalars()).reshape(h, w, 3)
            # OpenGL framebuffer is bottom-up; flip vertically for top-down QImage
            flipped = np.ascontiguousarray(arr[::-1, :, :])
            qimg = QImage(flipped.data, w, h, w * 3, QImage.Format.Format_RGB888).copy()
        finally:
            if hasattr(self._rw, "ReleaseCurrent"):
                self._rw.ReleaseCurrent()

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        base_info = f"{len(frame['atoms'])} atoms · {len(frame['bonds'])} bonds · {elapsed_ms:.0f} ms"
        info = f"Frame {clamped_idx + 1}/{total_frames} · {base_info}" if total_frames > 1 else base_info
        return qimg, info, total_frames, clamped_idx
