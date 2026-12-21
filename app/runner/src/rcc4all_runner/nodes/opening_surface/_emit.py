"""Mesh-to-result emission helpers for the opening_surface node.

Turn a computed mesh into a geometry-cached, dimensioned ``OpeningSurface``
entry (or a failure entry).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
import trimesh

from rcc4all_runner.nodes.base import ExecutionContext
from rcc4all_runner.nodes.opening_surface._caps import (
    _cap_depth,
    _cap_extents,
    _cap_groups,
    _CapInfo,
)
from rcc4all_runner.nodes.opening_surface._models import (
    OpeningSurface,
    OutputType,
)
from rcc4all_runner.nodes.opening_surface._numeric import _face_normals
from rcc4all_runner.util.geometry import cache_mesh, is_watertight_solid

__all__ = [
    "_OpeningRefs",
    "_dims",
    "_emit_opening",
    "_failed",
    "_selected_cap_dims",
]


@dataclass(frozen=True)
class _OpeningRefs:
    """The immutable identity of one opening inside a host element."""

    slug: str
    opening_ref: str
    guid: str
    host_ref: str
    entity: Any


def _emit_opening(
    context: ExecutionContext,
    refs: _OpeningRefs,
    *,
    mesh: trimesh.Trimesh,
    method: str | None,
    result_type: OutputType,
    cap_info: _CapInfo | None,
    selected_surface: Literal["front", "back"] | None = None,
    adjacent_space_ref: str | None = None,
    dims: tuple[float | None, float | None, float | None, float | None] | None = None,
    object_id: str | None = None,
) -> OpeningSurface:
    """Cache ``mesh`` and build the ``OpeningSurface`` result entry for one opening.

    ``object_id`` overrides the cache key's object id — needed when one opening
    emits several entries (spaces on both sides), each with its own mesh.
    """
    area, width, height, depth = _dims(cap_info, mesh) if dims is None else dims
    object_id = object_id or f"opening_surface_{refs.slug}_{refs.entity.id()}"
    if context.node_id:
        # Different node instances touching the same opening must not collide in
        # the shared cache, so the owning workflow-node id disambiguates the key.
        object_id = f"{object_id}_{context.node_id}"
    geometry_key = cache_mesh(context, mesh, object_id=object_id)
    return OpeningSurface(
        express_id=refs.opening_ref,
        guid=refs.guid,
        host_express_id=refs.host_ref,
        geometry_key=geometry_key,
        result_type=result_type,
        method=method,
        watertight=is_watertight_solid(mesh),
        area=area,
        width=width,
        height=height,
        depth=depth,
        selected_surface=selected_surface,
        adjacent_space_ref=adjacent_space_ref,
    )


def _failed(
    refs: _OpeningRefs,
    reason: str,
    *,
    result_type: OutputType = "envelope",
) -> OpeningSurface:
    return OpeningSurface(
        express_id=refs.opening_ref,
        guid=refs.guid,
        host_express_id=refs.host_ref,
        result_type=result_type,
        error=reason,
    )


def _dims(
    cap_info: _CapInfo | None,
    volume: trimesh.Trimesh,
) -> tuple[float | None, float | None, float | None, float | None]:
    """``(area, width, height, depth)`` from the cap analysis, or from the volume."""
    if cap_info is None:
        vertices = np.asarray(volume.vertices, dtype=np.float64)
        faces = np.asarray(volume.faces, dtype=np.int64)
        normals = _face_normals(vertices, faces)
        caps = _cap_groups(vertices, faces, normals)
        if not caps:
            return None, None, None, None
        cap_normal = normals[caps[0][0]]
        depth = _cap_depth(vertices, faces, cap_normal, caps)
        return (*_cap_extents(vertices, faces, caps, cap_normal), depth)
    vertices, faces, caps, cap_normal, depth = cap_info
    area, width, height = _cap_extents(vertices, faces, caps, cap_normal)
    return area, width, height, depth


def _selected_cap_dims(
    selected: trimesh.Trimesh,
    cap_info: _CapInfo | None,
) -> tuple[float | None, float | None, float | None, float | None]:
    """``(area, width, height, depth)`` of one selected cap.

    area/width/height describe the emitted cap; depth keeps the opening's
    distance between its two cap planes when the cap analysis knows it.
    """
    area, width, height, _depth = _dims(None, selected)
    depth = cap_info[4] if cap_info is not None else None
    return area, width, height, depth
