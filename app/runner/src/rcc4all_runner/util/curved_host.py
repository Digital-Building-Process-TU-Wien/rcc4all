"""Curved-host surface analysis shared across nodes.

Pure, mesh-level helpers for detecting and measuring curved (faceted) host
surfaces — round walls and their openings. Lifted from
``nodes/opening_surface/_host_surface.py`` so
``get_element_creation_position_door`` can reuse curved-host detection,
facet-region analysis, wall-band measurement and CGAL re-tessellation without
importing from a sibling node.

The memoized, cutter-aware wrappers (``_host_regions``, ``_curved_host_reaches``,
``_curved_host_caps``) stay in ``opening_surface`` because their tests spy on
``_host_surface``'s module attributes and share one region memoization per mesh;
this module holds the stateless building blocks they (and other nodes) compose.
"""

from __future__ import annotations

import math
import weakref
from typing import NamedTuple

import ifcopenshell
import ifcopenshell.geom
import numpy as np
import trimesh

from rcc4all_runner.nodes.base import ExecutionContext
from rcc4all_runner.util.geometry import (
    _in_plane_axes,  # pyright: ignore[reportPrivateUsage]
    reshape_flat,
)
from rcc4all_runner.util.references import expr_key, split_expr_key

# A face joins the region of an edge-adjacent face when its normal deviates by
# less than ~3° — the facet step of a tessellated curve.
_SURFACE_REGION_COS = math.cos(math.radians(3.0))
# A smooth surface region counts as curved when its normals span more than ~2°.
_CURVED_REGION_COS = math.cos(math.radians(2.0))
_CAP_VERTICAL_COS = math.cos(math.radians(45.0))
_OPENING_PERPENDICULAR_COS = math.cos(math.radians(60.0))
# Only a genuinely curved host (its curved regions dominate its surface) gets
# the hole-cap rewrite; a flat wall with a tiny rounded corner keeps the
# clip-to-slab path.
_CURVED_HOST_MIN_SHARE = 0.25

# A curved (faceted) host wall can sit the hole cap plane noticeably proud of
# the outer facet centroids, so the outer->inner facet span under-reads the wall
# and the generated void is left too shallow. When the cap plane is this far
# beyond the facet span, re-measure the depth from the cap plane out to the
# innermost host surface instead; a near-flush cap leaves the facet-span depth
# unchanged.
_CAP_PROUD_TOL = 0.08

_REVEAL_GEOMETRY_LIBRARY: ifcopenshell.geom.GEOMETRY_LIBRARY = "cgal"
_REVEAL_HOST_MEMO: weakref.WeakKeyDictionary[
    ExecutionContext, dict[str, trimesh.Trimesh | None]
] = weakref.WeakKeyDictionary()

__all__ = [
    "_CAP_PROUD_TOL",
    "_CAP_VERTICAL_COS",
    "_CURVED_HOST_MIN_SHARE",
    "_CURVED_REGION_COS",
    "_OPENING_PERPENDICULAR_COS",
    "_REVEAL_GEOMETRY_LIBRARY",
    "_REVEAL_HOST_MEMO",
    "_SURFACE_REGION_COS",
    "_CurvedHostAnalysis",
    "_bbox_overlap",
    "_curved_host_analysis",
    "_curved_host_at_cutter",
    "_host_band_depth",
    "_host_mesh",
    "_region_is_curved",
    "_reveal_host_mesh",
    "_surface_regions",
]


def _host_mesh(context: ExecutionContext, host_ref: str) -> trimesh.Trimesh | None:
    """The cached host mesh for ``host_ref``, or None when it is unavailable."""
    parsed = split_expr_key(host_ref)
    if parsed is None:
        return None
    host_slug, host_id = parsed
    return context.geometry_cache.get(expr_key(host_slug, host_id))


def _reveal_host_mesh(
    context: ExecutionContext, host_ref: str
) -> trimesh.Trimesh | None:
    """The host mesh re-tessellated so the bore reveal stays planar.

    The default geometry cache library fans a curved wall's opening bore to a
    centroid vertex, collapsing the vertical reveal faces into slivers that are
    no longer coplanar with the cutter. Re-tessellating just the host with the
    ``cgal`` library keeps them as clean planar strips. Falls back to the cached
    host mesh when the host cannot be re-tessellated (e.g. a decomposed parent
    with no own body). Re-tessellated meshes are memoized per context so a host
    with several openings is tessellated once.

    Only a host whose cached mesh fails to close one of its openings' bores
    pays for this (see ``_opening_surface``); a flat host's cached mesh
    classifies exactly like this re-tessellation.
    """
    memo: dict[str, trimesh.Trimesh | None] = _REVEAL_HOST_MEMO.setdefault(context, {})
    if host_ref in memo:
        return memo[host_ref]
    parsed = split_expr_key(host_ref)
    if parsed is not None:
        slug, express_id = parsed
        mesh: trimesh.Trimesh | None = None
        try:
            settings = ifcopenshell.geom.settings()
            settings.set("use-world-coords", True)
            settings.set("weld-vertices", True)
            settings.set("context_types", ["Body"])  # pyright: ignore[reportArgumentType]
            entity = context.resolve_model(slug).by_id(express_id)
            shape = ifcopenshell.geom.create_shape(
                settings, entity, geometry_library=_REVEAL_GEOMETRY_LIBRARY
            )
            geometry = shape.geometry  # pyright: ignore[reportAttributeAccessIssue]
            mesh = reshape_flat(geometry.verts, geometry.faces)  # pyright: ignore[reportAttributeAccessIssue]
        except Exception:
            mesh = None
        if mesh is not None and len(mesh.faces) == 0:
            # An empty re-tessellation (a host with no tessellatable body)
            # yields an empty non-``None`` Trimesh; memoizing it would shadow a
            # valid cached host mesh. Fall back to the cached host instead.
            mesh = None
        memo[host_ref] = mesh if mesh is not None else _host_mesh(context, host_ref)
        return memo[host_ref]
    memo[host_ref] = _host_mesh(context, host_ref)
    return memo[host_ref]


def _surface_regions(
    vertices: np.ndarray, faces: np.ndarray, normals: np.ndarray
) -> list[list[int]]:
    """Group faces into smooth surface regions.

    A face joins the region of an edge-adjacent face when its normal deviates by
    less than ~3° — the facet step of a tessellated curve. The result groups a
    curved/faceted surface (e.g. a round wall) into one contiguous region, while
    sharper junction edges split distinct surfaces apart.
    """
    face_count = len(faces)
    if face_count == 0:
        return []
    edges: dict[tuple[int, int], list[int]] = {}
    for face_index in range(face_count):
        for offset in (0, 1, 2):
            a = int(faces[face_index, offset])
            b = int(faces[face_index, (offset + 1) % 3])
            key = (a, b) if a < b else (b, a)
            edges.setdefault(key, []).append(face_index)

    assigned = np.zeros(face_count, dtype=bool)
    regions: list[list[int]] = []
    for seed in range(face_count):
        if assigned[seed]:
            continue
        region = [seed]
        assigned[seed] = True
        stack = [seed]
        while stack:
            current = stack.pop()
            for offset in (0, 1, 2):
                a = int(faces[current, offset])
                b = int(faces[current, (offset + 1) % 3])
                key = (a, b) if a < b else (b, a)
                for neighbor in edges.get(key, ()):
                    if assigned[neighbor]:
                        continue
                    if (
                        float(normals[neighbor] @ normals[current])
                        < _SURFACE_REGION_COS
                    ):
                        continue
                    assigned[neighbor] = True
                    region.append(neighbor)
                    stack.append(neighbor)
        regions.append(region)
    return regions


def _region_is_curved(normals: np.ndarray, region: list[int]) -> bool:
    """Whether a smooth surface region is curved (normals span more than ~2°)."""
    region_normals = normals[region]
    mean_normal = region_normals.mean(axis=0)
    length = float(np.linalg.norm(mean_normal))
    if length <= 1e-10:
        # A full 360° region's radial normals cancel, so the mean is ~0. Fall
        # back to a single face normal as the reference and still test the
        # deviation, so a closed cylinder is curved and a flat region stays
        # flat rather than being misclassified as flat.
        ref = region_normals[0]
        ref_len = float(np.linalg.norm(ref))
        if ref_len <= 1e-10:
            return False
        mean_normal = ref / ref_len
    else:
        mean_normal = mean_normal / length
    return bool((np.abs(region_normals @ mean_normal) < _CURVED_REGION_COS).any())


def _bbox_overlap(
    a_min: np.ndarray, a_max: np.ndarray, b_min: np.ndarray, b_max: np.ndarray
) -> bool:
    """Whether two axis-aligned boxes overlap."""
    return bool(np.all(a_min <= b_max) and np.all(a_max >= b_min))


class _CurvedHostAnalysis(NamedTuple):
    """Cutter-independent curved-region analysis of one host mesh."""

    vertices: np.ndarray
    faces: np.ndarray
    normals: np.ndarray
    curved_bounds: list[tuple[np.ndarray, np.ndarray]]
    curved_area: float
    total_area: float


def _face_group_area(
    vertices: np.ndarray, faces: np.ndarray, group: list[int]
) -> float:
    """The total area of the ``group`` faces of ``faces``."""
    v0 = vertices[faces[group, 0]]
    v1 = vertices[faces[group, 1]]
    v2 = vertices[faces[group, 2]]
    cross = np.cross(v1 - v0, v2 - v0)
    return float(0.5 * np.linalg.norm(cross, axis=1).sum())


def _curved_host_analysis(mesh: trimesh.Trimesh) -> _CurvedHostAnalysis | None:
    """The curved-region analysis of one host mesh, or None when it is empty.

    Stateless counterpart of ``opening_surface``'s memoized ``_host_regions``,
    for nodes that compose their own curved-host detection gate. Groups the
    mesh into smooth surface regions, keeps the curved ones (their bounding
    boxes plus the curved vs. total area) and returns the raw mesh data so
    callers can go on to facet selection and band measurement.
    """
    vertices = np.asarray(mesh.vertices, dtype=np.float64)
    faces = np.asarray(mesh.faces, dtype=np.int64)
    if len(faces) == 0:
        return None
    # trimesh's face normals are unit normals with zero vectors on degenerate
    # faces — the same convention as opening_surface's _face_normals, so the
    # region/curvature tests classify identically.
    normals = np.asarray(mesh.face_normals, dtype=np.float64)
    curved_bounds: list[tuple[np.ndarray, np.ndarray]] = []
    curved_area = 0.0
    for region in _surface_regions(vertices, faces, normals):
        if not _region_is_curved(normals, region):
            continue
        curved_area += _face_group_area(vertices, faces, region)
        region_vertices = vertices[np.unique(faces[region])]
        curved_bounds.append((region_vertices.min(axis=0), region_vertices.max(axis=0)))
    total_area = _face_group_area(vertices, faces, list(range(len(faces))))
    return _CurvedHostAnalysis(
        vertices=vertices,
        faces=faces,
        normals=normals,
        curved_bounds=curved_bounds,
        curved_area=curved_area,
        total_area=total_area,
    )


def _curved_host_at_cutter(
    analysis: _CurvedHostAnalysis | None, cutter_vertices: np.ndarray
) -> bool:
    """Whether a genuinely curved host surface reaches the cutter's bounding box.

    ``opening_surface``'s detection gate (a curved region whose bounding box
    overlaps the cutter), plus the minimum curved-area share: a flat wall with
    a small rounded corner near the opening stays on the flat path, exactly
    like ``_curved_host_caps``.
    """
    if analysis is None or not analysis.curved_bounds or analysis.total_area <= 0.0:
        return False
    if analysis.curved_area / analysis.total_area < _CURVED_HOST_MIN_SHARE:
        return False
    cutter_min = cutter_vertices.min(axis=0)
    cutter_max = cutter_vertices.max(axis=0)
    return any(
        _bbox_overlap(cutter_min, cutter_max, region_min, region_max)
        for region_min, region_max in analysis.curved_bounds
    )


def _host_band_depth(
    host_vertices: np.ndarray,
    host_faces: np.ndarray,
    host_normals: np.ndarray,
    cap_group: list[int],
    cap_normal: np.ndarray,
    cutter_vertices: np.ndarray,
    cutter_faces: np.ndarray,
    axis: np.ndarray | None = None,
) -> float | None:
    """The host wall thickness along ``axis`` (default ``cap_normal``) under the
    hole cap face.

    ``axis`` generalizes the measurement direction: ``opening_surface`` measures
    along the hole-cap normal, while ``get_element_creation_position_door``'s
    curved path measures along the wall's radial direction. The lateral facet
    selection stays keyed to ``cap_normal`` (the cap face's own in-plane extent);
    only the offset projection and the proud-correction reference follow ``axis``.

    The in-plane footprint of the hole cap selects the host wall facets that lie
    behind the opening. Their offsets along the cap normal span the inner and the
    outer wall surface; the full outer-to-inner span is the wall thickness the
    opening must reach (a faceted curved wall spans several offset bands, so a
    single-gap split would under-measure it). Returns ``None`` when the host
    contributes too few facets.
    """
    measure_axis = cap_normal if axis is None else axis
    hole_points = cutter_vertices[np.unique(cutter_faces[cap_group])]
    center = hole_points.mean(axis=0)
    axis_u, axis_v = _in_plane_axes(cap_normal)
    pu = (hole_points - center) @ axis_u
    pv = (hole_points - center) @ axis_v
    u_min, u_max = float(pu.min()), float(pu.max())
    v_min, v_max = float(pv.min()), float(pv.max())

    centroids = host_vertices[host_faces].mean(axis=1)
    cu = (centroids - center) @ axis_u
    cv = (centroids - center) @ axis_v
    lateral = np.abs(host_normals[:, 2]) < _CAP_VERTICAL_COS
    in_region = lateral & (cu >= u_min) & (cu <= u_max) & (cv >= v_min) & (cv <= v_max)
    offsets = np.sort(centroids[in_region] @ measure_axis)
    if len(offsets) < 2:
        return None

    # A curved (faceted) wall that wraps a large angular span can place facets
    # radially *opposite* the cap at the same in-plane (u/v) position: the
    # radial direction runs along the measure axis, so the u/v box cannot tell
    # the facets backing the opening from the far ring side, and their offsets
    # span ~2x the ring radius — grossly over-measuring the wall. Keep only the
    # contiguous band of offsets that sits nearest the cap plane: the backing
    # wall is offset-contiguous over its own thickness, and any cluster separated
    # from it by more than the hole's in-plane extent is a far-side band.
    #
    # ``cap_off`` is the cap plane's offset along the measure axis; the backing
    # band lies within one hole-extent of it (a door's depth is bounded by its
    # width/height), while the far ring side is ~2x the ring radius away.
    cap_off = float(center @ measure_axis)
    if len(offsets) > 2:
        gap_threshold = max(u_max - u_min, v_max - v_min)
        splits = np.where(np.diff(offsets) > gap_threshold)[0] + 1
        if len(splits) > 0:
            cluster_id = np.repeat(
                np.arange(len(splits) + 1),
                np.diff(np.concatenate([[0], splits, [len(offsets)]])),
            )
            nearest = int(np.argmin(np.abs(offsets - cap_off)))
            cluster = offsets[cluster_id == cluster_id[nearest]]
            # Guard a pathological single-facet cluster: fall back to the full
            # band rather than reporting a zero-thickness wall.
            if len(cluster) >= 2:
                offsets = cluster

    span = abs(float(offsets[-1]) - float(offsets[0]))

    # A cap plane sitting proud of the outer facet centroids stops short of the
    # far wall surface; re-measure from the cap plane out to the innermost host
    # surface, and keep the plain facet span when the cap is near-flush.
    cap_to_far = max(
        abs(cap_off - float(offsets[0])),
        abs(cap_off - float(offsets[-1])),
    )
    if cap_to_far - span > _CAP_PROUD_TOL:
        return cap_to_far
    return span
