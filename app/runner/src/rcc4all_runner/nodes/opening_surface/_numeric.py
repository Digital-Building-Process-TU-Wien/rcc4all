"""Numeric helpers for the opening_surface node."""

from __future__ import annotations

from typing import Any

import numpy as np
import trimesh

from rcc4all_runner.util.geometry import (
    _in_plane_axes,  # pyright: ignore[reportPrivateUsage]  re-export für node-interne Caller
)

__all__ = [
    "_face_normals",
    "_group_area",
    "_in_plane_axes",
    "_iter_openings",
    "_report_face_ranges",
    "_resolve_entity",
]


def _resolve_entity(model: Any, express_id: int) -> Any | None:
    """The entity for ``express_id``, or None when the model has none."""
    try:
        return model.by_id(express_id)
    except RuntimeError:
        return None


def _iter_openings(host: Any) -> list[Any]:
    """The openings that void ``host``, via its ``IfcRelVoidsElement`` links."""
    openings: list[Any] = []
    for relationship in getattr(host, "HasOpenings", None) or []:
        opening = getattr(relationship, "RelatedOpeningElement", None)
        if opening is not None:
            openings.append(opening)
    return openings


def _face_normals(vertices: np.ndarray, faces: np.ndarray) -> np.ndarray:
    """The unit normals of ``faces``; degenerate faces get a zero normal."""
    v0 = vertices[faces[:, 0]]
    v1 = vertices[faces[:, 1]]
    v2 = vertices[faces[:, 2]]
    cross = np.cross(v1 - v0, v2 - v0)
    lengths = np.linalg.norm(cross, axis=1)
    normals = np.zeros_like(cross)
    np.divide(cross, lengths[:, None], out=normals, where=lengths[:, None] > 0)
    return normals


def _group_area(vertices: np.ndarray, faces: np.ndarray, group: list[int]) -> float:
    """The total area of the ``group`` faces of ``faces``."""
    v0 = vertices[faces[group, 0]]
    v1 = vertices[faces[group, 1]]
    v2 = vertices[faces[group, 2]]
    cross = np.cross(v1 - v0, v2 - v0)
    return float(0.5 * np.linalg.norm(cross, axis=1).sum())


def _report_face_ranges(
    mesh: trimesh.Trimesh,
    report: dict[str, trimesh.Trimesh] | None,
    *ranges: tuple[str, int, int],
) -> None:
    """Fill ``report`` with ``mesh``'s own faces in ``(key, start, end)`` ranges.

    The envelope builders repair the assembled mesh in place — ``fix_normals``
    flips individual faces and the negative-volume flip reverses them all — so
    the raw assembled face lists keep the pre-repair winding while the emitted
    envelope is consistently oriented outward. The reports must slice the
    repaired ``mesh.faces`` instead, so the caps and ring outputs carry the
    envelope's own faces with its outward winding (a space-selected cap is
    picked by its face normals). Empty ranges are skipped.
    """
    if report is None:
        return
    vertices = np.asarray(mesh.vertices, dtype=np.float64)
    faces = np.asarray(mesh.faces, dtype=np.int64)
    for key, start, end in ranges:
        if end > start:
            report[key] = trimesh.Trimesh(
                vertices=vertices, faces=faces[start:end], process=False
            )
