"""Host-surface analysis for the opening_surface node."""

from __future__ import annotations

import math
import weakref
from typing import NamedTuple

import numpy as np
import trimesh

from rcc4all_runner.nodes.base import ExecutionContext
from rcc4all_runner.nodes.opening_surface._numeric import (
    _face_normals,
    _group_area,
)
from rcc4all_runner.nodes.opening_surface._planes import (
    _planar_groups,
)
from rcc4all_runner.util.curved_host import (  # pyright: ignore[reportPrivateUsage]
    _CAP_VERTICAL_COS,
    _CURVED_HOST_MIN_SHARE,
    _OPENING_PERPENDICULAR_COS,
    _bbox_overlap,
    _host_band_depth,
    _host_mesh,
    _region_is_curved,
    _reveal_host_mesh,
    _surface_regions,
)
from rcc4all_runner.util.references import expr_key, split_expr_key

# Two face groups oppose each other when their normals cross within ~10°.
_OPPOSING_COS = -math.cos(math.radians(10.0))
_MIN_SLAB_THICKNESS = 0.01


class _HostRegions(NamedTuple):
    """Cutter-independent curved-region analysis of one host mesh.

    ``curved_bounds`` holds the ``(min, max)`` bounding box of every smooth
    surface region that counts as curved, ``curved_area`` their combined area
    and ``total_area`` the area of the whole mesh — everything the curved-host
    heuristics need to know about the host, so only the cutter comparison
    stays per opening.
    """

    vertices: np.ndarray
    faces: np.ndarray
    normals: np.ndarray
    curved_bounds: list[tuple[np.ndarray, np.ndarray]]
    curved_area: float
    total_area: float


# The plane pairs and the curved-region analysis depend only on the cached host
# mesh, which is immutable while the node runs, so each is computed once per
# mesh and memoized weakly keyed by it: the openings on one host share it
# instead of re-deriving it per opening. An entry dies with its mesh, so a
# rebuilt geometry cache is analysed fresh.
_HOST_PLANES_MEMO: weakref.WeakKeyDictionary[
    trimesh.Trimesh, list[tuple[np.ndarray, float, float, float]]
] = weakref.WeakKeyDictionary()
_HOST_REGIONS_MEMO: weakref.WeakKeyDictionary[trimesh.Trimesh, _HostRegions] = (
    weakref.WeakKeyDictionary()
)


__all__ = [
    "_CAP_VERTICAL_COS",
    "_CURVED_HOST_MIN_SHARE",
    "_OPENING_PERPENDICULAR_COS",
    "_OPPOSING_COS",
    "_bbox_overlap",
    "_curved_host_caps",
    "_curved_host_reaches",
    "_host_band_depth",
    "_host_mesh",
    "_host_surface_planes",
    "_region_is_curved",
    "_reveal_host_mesh",
    "_surface_regions",
]


def _host_surface_planes(
    context: ExecutionContext, host_ref: str
) -> list[tuple[np.ndarray, float, float, float]]:
    """The host's significant opposing surface-plane pairs, dominant first.

    Every entry is ``(normal, t_min, t_max, area)``: ``normal`` is the shared
    pierce direction of two opposing planar host face groups and ``t_min``/``t_max``
    bound the host slab along it. The largest pair comes first; the remaining
    significant pairs (e.g. the secondary pitch of a multi-slope roof) follow, so
    an opening that sits outside the dominant slab can be clipped to its own
    surface. Returns an empty list when the host cannot be analysed.

    The pairs depend only on the cached host mesh, so they are memoized per
    mesh: the openings on one host derive them once instead of per opening.
    """
    parsed = split_expr_key(host_ref)
    if parsed is None:
        return []
    host_slug, host_id = parsed
    host_mesh = context.geometry_cache.get(expr_key(host_slug, host_id))
    if host_mesh is None:
        return []
    planes = _HOST_PLANES_MEMO.get(host_mesh)
    if planes is None:
        planes = _compute_host_surface_planes(host_mesh)
        _HOST_PLANES_MEMO[host_mesh] = planes
    return planes


def _compute_host_surface_planes(
    host_mesh: trimesh.Trimesh,
) -> list[tuple[np.ndarray, float, float, float]]:
    """The plane-pair computation behind ``_host_surface_planes`` for one mesh."""
    try:
        vertices = np.asarray(host_mesh.vertices, dtype=np.float64)
        faces = np.asarray(host_mesh.faces, dtype=np.int64)
    except Exception:
        return []
    if len(faces) == 0:
        return []

    normals = _face_normals(vertices, faces)
    sized = [
        (group, _group_area(vertices, faces, group), normals[group[0]])
        for group in _planar_groups(vertices, faces, normals)
    ]
    sized = [(group, area, normal) for group, area, normal in sized if area > 0.0]
    sized.sort(key=lambda item: item[1], reverse=True)
    if not sized:
        return []

    # Opposing-plane pairs, deduplicated by their (sign-aware) pierce normal so
    # mirrored pitches are kept as separate candidates.
    pairs: list[tuple[np.ndarray, float, float, float]] = []
    seen: set[tuple[float, ...]] = set()
    for group, area, normal in sized:
        key = tuple(np.round(normal, 2))
        if key in seen:
            continue
        for other, other_area, other_normal in sized:
            if float(other_normal @ normal) > _OPPOSING_COS:
                continue
            first_off = float(np.mean(vertices[np.unique(faces[group])] @ normal))
            second_off = float(np.mean(vertices[np.unique(faces[other])] @ normal))
            thickness = abs(second_off - first_off)
            if thickness < _MIN_SLAB_THICKNESS:
                continue
            pairs.append(
                (
                    normal,
                    min(first_off, second_off),
                    max(first_off, second_off),
                    area + other_area,
                )
            )
            seen.add(key)
            break

    pairs.sort(key=lambda item: item[3], reverse=True)
    return pairs


def _host_regions(mesh: trimesh.Trimesh) -> _HostRegions:
    """The memoized curved-region analysis of one host mesh."""
    analysis = _HOST_REGIONS_MEMO.get(mesh)
    if analysis is not None:
        return analysis
    vertices = np.asarray(mesh.vertices, dtype=np.float64)
    faces = np.asarray(mesh.faces, dtype=np.int64)
    normals = _face_normals(vertices, faces)
    curved_bounds: list[tuple[np.ndarray, np.ndarray]] = []
    curved_area = 0.0
    total_area = 0.0
    if len(faces) > 0:
        for region in _surface_regions(vertices, faces, normals):
            if not _region_is_curved(normals, region):
                continue
            curved_area += _group_area(vertices, faces, region)
            region_vertices = vertices[np.unique(faces[region])]
            curved_bounds.append(
                (region_vertices.min(axis=0), region_vertices.max(axis=0))
            )
        total_area = _group_area(vertices, faces, list(range(len(faces))))
    analysis = _HostRegions(
        vertices=vertices,
        faces=faces,
        normals=normals,
        curved_bounds=curved_bounds,
        curved_area=curved_area,
        total_area=total_area,
    )
    _HOST_REGIONS_MEMO[mesh] = analysis
    return analysis


def _curved_host_reaches(
    host_mesh: trimesh.Trimesh | None, cutter: trimesh.Trimesh
) -> bool:
    """Whether a curved surface region of the host reaches the cutter.

    The default cache library tessellates a curved host's bore reveal degraded
    (the vertical reveal faces are fanned to a centroid vertex), so a tube that
    fails to close on the cached mesh may still close on the cgal
    re-tessellation. A flat host tessellates the same in both libraries, so
    only a curved surface region overlapping the cutter makes the host a
    candidate for that re-tessellation. The host's curved regions are
    analysed once per mesh (``_host_regions``), not once per opening.
    """
    if host_mesh is None:
        return False
    analysis = _host_regions(host_mesh)
    if not analysis.curved_bounds:
        return False
    cutter_vertices = np.asarray(cutter.vertices, dtype=np.float64)
    cutter_min = cutter_vertices.min(axis=0)
    cutter_max = cutter_vertices.max(axis=0)
    return any(
        _bbox_overlap(cutter_min, cutter_max, region_min, region_max)
        for region_min, region_max in analysis.curved_bounds
    )


def _curved_host_caps(
    context: ExecutionContext,
    host_ref: str,
    vertices: np.ndarray,
    faces: np.ndarray,
    normals: np.ndarray,
) -> tuple[list[list[int]], float | None] | None:
    """The hole caps of an oversized cutter on a curved host surface.

    A curved host (round wall) is faceted into thin strips, so it has no single
    dominant opposing plane pair to clip an oversized cutter to. The cutter's
    largest vertical faces are then its reveal wings — large faces lying along
    the wall — while the true hole caps are the vertical faces perpendicular to
    those wings (the through-window / through-door cross-section). The hole caps
    are selected from the cutter itself, and the depth is the host wall band
    along the hole normal.

    Returns ``(caps, depth)`` for a cutter that sits on a curved host surface
    region, or ``None`` for a flat host (which keeps the clip heuristic). The
    host's curved regions are analysed once per mesh (``_host_regions``), not
    once per opening.
    """
    if len(faces) == 0:
        return None
    host_mesh = _host_mesh(context, host_ref)
    if host_mesh is None:
        return None
    analysis = _host_regions(host_mesh)
    if not analysis.curved_bounds or analysis.total_area <= 0.0:
        return None
    if analysis.curved_area / analysis.total_area < _CURVED_HOST_MIN_SHARE:
        return None
    cutter_min = vertices.min(axis=0)
    cutter_max = vertices.max(axis=0)
    if not any(
        _bbox_overlap(cutter_min, cutter_max, region_min, region_max)
        for region_min, region_max in analysis.curved_bounds
    ):
        return None

    vertical = [
        (group, _group_area(vertices, faces, group), normals[group[0]])
        for group in _planar_groups(vertices, faces, normals)
    ]
    vertical = [
        (group, area, normal)
        for group, area, normal in vertical
        if area > 0.0 and abs(float(normal[2])) < _CAP_VERTICAL_COS
    ]
    if len(vertical) < 2:
        return None
    vertical.sort(key=lambda item: item[1], reverse=True)

    # The largest vertical face is a reveal wing; the hole caps are the vertical
    # faces perpendicular to it. Wing faces themselves and the horizontal
    # top/bottom faces are dropped.
    wing_normal = vertical[0][2]
    hole_faces = [
        group
        for group, _area, normal in vertical
        if abs(float(normal @ wing_normal)) < _OPENING_PERPENDICULAR_COS
    ]
    if not hole_faces:
        return None

    depth = _host_band_depth(
        analysis.vertices,
        analysis.faces,
        analysis.normals,
        hole_faces[0],
        normals[hole_faces[0][0]],
        vertices,
        faces,
    )
    return (hole_faces, depth)
