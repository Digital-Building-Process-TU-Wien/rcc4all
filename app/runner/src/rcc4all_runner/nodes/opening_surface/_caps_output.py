"""The 'caps' output branch for the opening_surface node.

Derives the caps mesh for one opening and, with space selection active, returns
the cap facing the matched adjacent space (one entry per matched side).
"""

from __future__ import annotations

from typing import Any, Literal

import numpy as np
import trimesh
from shapely.geometry.base import BaseGeometry

from rcc4all_runner.nodes.base import ExecutionContext
from rcc4all_runner.nodes.opening_surface._caps import _cap_groups, _CapInfo
from rcc4all_runner.nodes.opening_surface._classify import _ResolvedOpening
from rcc4all_runner.nodes.opening_surface._emit import (
    _emit_opening,
    _failed,
    _OpeningRefs,
    _selected_cap_dims,
)
from rcc4all_runner.nodes.opening_surface._models import (
    OpeningSurface,
    SpaceSurface,
)
from rcc4all_runner.nodes.opening_surface._numeric import _face_normals
from rcc4all_runner.util.references import expr_key
from rcc4all_runner.util.spaces import (
    resolve_facing_sides,
    resolve_sides_by_geometry,
)

__all__ = [
    "_caps_axis",
    "_caps_mesh",
    "_caps_output",
    "_caps_probe_frame",
    "_select_cap",
]


def _caps_output(
    context: ExecutionContext,
    refs: _OpeningRefs,
    resolved: _ResolvedOpening,
    cap_info: _CapInfo | None,
    space_ids: set[int] | None,
    space_surface: SpaceSurface,
    boundaries: list[tuple[Any, np.ndarray]],
    footprint_cache: dict[tuple[str, int], BaseGeometry | None] | None = None,
) -> list[OpeningSurface]:
    """The 'caps' output of one opening; an empty list skips it.

    Uses the classifier's caps when recorded, else falls back to the identified
    cap faces (``_caps_mesh``). With ``space_ids`` bound, returns one entry per
    matched side, each carrying the cap selected against that side's matched
    space; an opening whose host no given space bounds is skipped (empty list).

    The side each matched space faces comes from the space's own plan footprint
    (:func:`resolve_sides_by_geometry`) when it has a geometric verdict; the
    boundary normal's vote (:func:`resolve_facing_sides`) is the fallback for
    spaces without one — the boundary normal is not universally reliable.
    """
    caps = resolved.caps
    if caps is None:
        caps = _caps_mesh(cap_info)
    method = "caps_closed" if resolved.path == "a" else "caps_only"
    if caps is None:
        if cap_info is None:
            return [_failed(refs, "no planar surfaces", result_type="caps")]
        return [_failed(refs, "no cap faces", result_type="caps")]

    if space_ids is not None:
        # No filled product or opening void carries a space boundary: the side
        # cannot be resolved. Reported as an error (the door node's equivalent
        # error), distinct from an opening whose boundaries exist but match no
        # bound space — which is a deliberate silent skip below.
        if not boundaries:
            return [
                _failed(
                    refs,
                    "no adjacent space bounds this opening",
                    result_type="caps",
                )
            ]
        axis = _caps_axis(cap_info, caps)
        if axis is None:
            return [_failed(refs, "no planar surfaces", result_type="caps")]
        sides = resolve_facing_sides(boundaries, space_ids, axis)
        if not sides:
            return []
        # Geometric side verdicts override the boundary normal's vote per
        # space; spaces without a verdict (no cached mesh, ambiguous probes)
        # keep the normal-based side. The probe frame comes from the caps
        # mesh: its centroid is the opening's mid-thickness centre, and an
        # axis-perpendicular PCA of its vertices yields the opening's width
        # direction (the more horizontal of the two in-plane directions).
        probe_frame = _caps_probe_frame(caps, axis)
        geometric: dict[int, np.ndarray] = {}
        if probe_frame is not None:
            center, long_axis, half_width, half_thickness = probe_frame
            geometric = resolve_sides_by_geometry(
                context,
                refs.slug,
                boundaries,
                space_ids,
                axis,
                long_axis,
                center,
                half_width,
                half_thickness,
                footprint_cache,
            )
        # One entry per matched side: with spaces on both sides of the host
        # each side emits its own entry, carrying the cap selected against
        # that side's matched space. A side whose selection is empty is
        # skipped; if no side yields a cap the opening is reported failed.
        selected_sides: list[OpeningSurface] = []
        used_object_ids: set[str] = set()
        decided: set[int] = set()
        for direction, space in sides:
            space_id = space.id()
            if space_id not in decided and space_id in geometric:
                # The space's own geometry overrides the boundary normal's
                # vote. Each space is decided once: a pathological space
                # bounding both sides keeps its normal-based sides.
                direction = geometric[space_id]
                decided.add(space_id)
            selected, side = _select_cap(caps, direction, space_surface)
            if selected is None:
                continue
            # Both-sides openings emit two entries for one opening, so
            # each needs its own cache key: the matched space's id
            # disambiguates (an entry index when one pathological space
            # represents both sides).
            object_id = f"opening_surface_{refs.slug}_{refs.entity.id()}"
            if len(sides) > 1:
                object_id = f"{object_id}_{space.id()}"
                if object_id in used_object_ids:
                    object_id = f"{object_id}_{len(selected_sides)}"
            used_object_ids.add(object_id)
            selected_sides.append(
                _emit_opening(
                    context,
                    refs,
                    mesh=selected,
                    method=method,
                    result_type="caps",
                    cap_info=None,
                    object_id=object_id,
                    selected_surface=side,
                    adjacent_space_ref=expr_key(refs.slug, space.id()),
                    dims=_selected_cap_dims(selected, cap_info),
                )
            )
        if not selected_sides:
            return [
                _failed(
                    refs,
                    "no cap face on the selected side",
                    result_type="caps",
                )
            ]
        return selected_sides

    return [
        _emit_opening(
            context,
            refs,
            mesh=caps,
            method=method,
            result_type="caps",
            cap_info=cap_info,
        )
    ]


def _caps_mesh(cap_info: _CapInfo | None) -> trimesh.Trimesh | None:
    """The cap-face mesh ``(vertices, faces[cap_indices])`` of ``cap_info``, or None.

    Subsets the cutter's ``(n, 3)`` face array by the cap indices, not a flat
    list of face ids: passing a 1-D array to trimesh stores a degenerate
    ``faces`` that crashes downstream.
    """
    if cap_info is None:
        return None
    vertices, faces, caps = cap_info[0], cap_info[1], cap_info[2]
    cap_face_indices = [index for group in caps for index in group]
    if not cap_face_indices:
        return None
    return trimesh.Trimesh(
        vertices=vertices,
        faces=np.asarray(faces[cap_face_indices], int),
        process=False,
    )


def _caps_axis(cap_info: _CapInfo | None, caps: trimesh.Trimesh) -> np.ndarray | None:
    """The reference axis separating the two cap sides of a caps mesh.

    The cap normal of the cap analysis when it exists; otherwise the normal of
    the caps mesh's own dominant planar face group (path-a closing caps exist
    even without a cap analysis).
    """
    if cap_info is not None:
        return np.asarray(cap_info[3], dtype=np.float64)
    vertices = np.asarray(caps.vertices, dtype=np.float64)
    faces = np.asarray(caps.faces, dtype=np.int64)
    if len(faces) == 0:
        return None
    normals = _face_normals(vertices, faces)
    groups = _cap_groups(vertices, faces, normals)
    if not groups:
        return None
    return normals[groups[0][0]]


def _caps_probe_frame(
    caps: trimesh.Trimesh, axis: np.ndarray
) -> tuple[np.ndarray, np.ndarray, float, float] | None:
    """Probe frame for the geometric side resolver, from the caps mesh.

    Returns ``(center, long_axis, half_width, half_thickness)`` or ``None``
    when no frame can be derived (degenerate vertices, a vertical axis whose
    XY probes would collapse, or a directionally degenerate mesh):

    - ``center``: the caps' vertex centroid — the opening's mid-thickness
      centre (the caps mesh carries both cap faces, symmetric about it);
    - ``long_axis``: the opening's width direction — an axis-perpendicular PCA
      of the vertices yields the two in-plane directions, of which the more
      horizontal one is the width (a door's cap is taller than wide, a
      window's wider than tall);
    - ``half_width`` / ``half_thickness``: half the vertex extents along
      ``long_axis`` and ``axis``.

    The frame only orients the probe rectangles; the side verdict still comes
    from the intersection with the space's footprint, so a slightly off frame
    degrades gracefully.
    """
    axis = np.asarray(axis, dtype=np.float64)
    norm = float(np.linalg.norm(axis))
    if norm <= 1e-10 or abs(float(axis[2]) / norm) > 1.0 - 1e-9:
        return None  # degenerate or vertical axis: the XY probes collapse
    axis = axis / norm
    vertices = np.asarray(caps.vertices, dtype=np.float64)
    if len(vertices) < 3:
        return None
    center = vertices.mean(axis=0)
    centered = vertices - center
    along_axis = centered @ axis
    in_plane = centered - np.outer(along_axis, axis)
    _U, _S, Vh = np.linalg.svd(in_plane, full_matrices=False)
    if Vh.shape[0] < 2 or float(_S[1]) <= 1e-9:
        return None  # directionally degenerate (e.g. a single flat line)
    first, second = Vh[0], Vh[1]
    long_axis = first if abs(float(first[2])) <= abs(float(second[2])) else second
    along_long = centered @ long_axis
    half_thickness = float((along_axis.max() - along_axis.min()) / 2.0)
    half_width = float((along_long.max() - along_long.min()) / 2.0)
    if half_width <= 1e-9:
        return None
    return center, long_axis, half_width, half_thickness


def _select_cap(
    caps: trimesh.Trimesh,
    direction: np.ndarray,
    space_surface: SpaceSurface,
) -> tuple[trimesh.Trimesh | None, Literal["front", "back"]]:
    """The cap whose outward normal faces the selected side, or ``None``.

    ``front`` is the cap on the side the matched space faces (positive dot with
    ``direction``, the direction from the host toward the space), ``back`` the
    opposite cap. A single-cap mesh that agrees with the selected side is
    returned whole; one that faces away yields ``None``.
    """
    toward = np.asarray(direction, dtype=np.float64)
    vertices = np.asarray(caps.vertices, dtype=np.float64)
    faces = np.asarray(caps.faces, dtype=np.int64)
    facing = _face_normals(vertices, faces) @ toward >= 0.0
    want_facing = space_surface == "facing_space"
    selected = facing if want_facing else ~facing
    side: Literal["front", "back"] = "front" if want_facing else "back"
    if not bool(selected.any()):
        return None, side
    return (
        trimesh.Trimesh(vertices=vertices, faces=faces[selected], process=False),
        side,
    )
