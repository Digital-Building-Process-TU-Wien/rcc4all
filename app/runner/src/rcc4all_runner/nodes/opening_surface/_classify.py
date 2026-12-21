"""Opening classification for the opening_surface node.

Classifies one opening into a path and derives the watertight envelope volume
together with the caps / ring sub-meshes it was built from.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

import numpy as np
import trimesh

from rcc4all_runner.nodes.base import ExecutionContext
from rcc4all_runner.nodes.opening_surface._caps import _CapInfo
from rcc4all_runner.nodes.opening_surface._loft import _loft_open_ring
from rcc4all_runner.nodes.opening_surface._numeric import _face_normals
from rcc4all_runner.nodes.opening_surface._tube import (
    _close_tube_rings,
    _cut_surface_tube,
    _select_cut_faces,
)
from rcc4all_runner.util.geometry import is_watertight_solid, safe_volume

# A cut-surface tube that closes into a shell enclosing (near-)zero volume is a
# degenerate "pillow" from a host that exposes only two opposite cut surfaces
# (the tube collapses to a zero-thickness band). It is not a real through-bore,
# so it must not be kept as closed_cut_surface; the opening falls through to the
# lofted-caps path, which uses the two true cap faces. Genuine closed tubes on
# the real-world model measure 0.35 m^3 and up; only the degenerate pillow is
# ~1e-16 m^3.
_MIN_CLOSED_TUBE_VOLUME = 1e-6

# A closing cap of a closed ring is a true cap only when it is parallel to the
# opening's pierce direction (the cap normal): it seals the bore where the host
# surface is. A closing face perpendicular to it — the horizontal ledge of a
# stepped lintel or threshold — reaches into the host and is reveal geometry
# that belongs to the ring. On the real-world model the true caps measure
# |dot| >= 0.99 against the cap normal and the reveal ledges 0.0, so a
# 30-degree threshold separates them with ample margin (the faceted caps of a
# curved host stay within ~8 degrees of the pierce direction).
_CAP_SPLIT_COS = math.cos(math.radians(30.0))


__all__ = [
    "_ResolvedOpening",
    "_merge_ring_parts",
    "_resolve_opening",
    "_split_closing_caps",
]


@dataclass(frozen=True)
class _ResolvedOpening:
    """The classification result of one opening.

    ``path`` is "a" (closed through-bore), "b" (open ring lofted into a
    watertight volume) or "c" (degenerate: neither a closed ring nor a loft).
    ``volume`` is the watertight closed solid (``None`` for path c) and
    ``method`` the envelope derivation method. When a sub-mesh exists it is
    stored here: path a — ``caps`` are the closing caps parallel to the pierce
    direction, ``ring`` the tube plus any reveal ledges; path b — ``caps`` the
    cap pair the loft was built from, ``ring`` the connector faces. In both
    non-degenerate paths ``caps`` + ``ring`` carry exactly the faces of
    ``volume``.
    """

    path: Literal["a", "b", "c"]
    volume: trimesh.Trimesh | None
    method: str | None
    caps: trimesh.Trimesh | None
    ring: trimesh.Trimesh | None


def _split_closing_caps(
    caps: trimesh.Trimesh | None,
    cap_info: _CapInfo | None,
) -> tuple[trimesh.Trimesh | None, trimesh.Trimesh | None]:
    """Split path-a closing caps into the true caps and the reveal ledges.

    The cap normal of ``cap_info`` is the direction the opening pierces the
    host. A closing face parallel to it seals the bore at the host surface — a
    true cap. A closing face perpendicular to it (the ledge of a stepped lintel
    or threshold) is normal to the host and reaches into it: reveal geometry
    that belongs to the ring. Returns ``(caps, reveal)``; either side is
    ``None`` when nothing fits it. Without a usable cap normal the caps are
    returned unsplit.
    """
    if caps is None or cap_info is None:
        return caps, None
    cap_normal = np.asarray(cap_info[3], dtype=np.float64)
    length = float(np.linalg.norm(cap_normal))
    if length <= 1e-10:
        return caps, None
    cap_normal = cap_normal / length
    vertices = np.asarray(caps.vertices, dtype=np.float64)
    faces = np.asarray(caps.faces, dtype=np.int64)
    if len(faces) == 0:
        return caps, None
    parallel = np.abs(_face_normals(vertices, faces) @ cap_normal) >= _CAP_SPLIT_COS
    if bool(parallel.all()):
        return caps, None
    split_caps = (
        trimesh.Trimesh(vertices=vertices, faces=faces[parallel], process=False)
        if bool(parallel.any())
        else None
    )
    reveal = (
        trimesh.Trimesh(vertices=vertices, faces=faces[~parallel], process=False)
        if bool((~parallel).any())
        else None
    )
    return split_caps, reveal


def _merge_ring_parts(
    ring: trimesh.Trimesh | None, reveal: trimesh.Trimesh
) -> trimesh.Trimesh:
    """The ring with the split-off reveal faces appended."""
    if ring is None:
        return reveal
    return trimesh.util.concatenate([ring, reveal])


def _resolve_opening(
    context: ExecutionContext,
    host_ref: str,
    host_mesh: trimesh.Trimesh | None,
    cutter: trimesh.Trimesh,
    cap_info: _CapInfo | None,
) -> _ResolvedOpening:
    """Classify the opening and derive the envelope volume plus the sub-meshes.

    Returns a ``_ResolvedOpening`` with ``path`` in {"a", "b", "c"}:

    - ``volume``: the watertight closed solid (``None`` when degenerate, path c).
    - ``method``: the envelope derivation method (``closed_cut_surface`` /
      ``lofted_caps``).
    - ``caps``: path a — the generated closing caps parallel to the pierce
      direction (the faces that seal the bore at the host surface); closing
      faces perpendicular to it (reveal ledges) are merged into ``ring``.
      Path b — the cap pair the envelope was built from (``report["caps"]`` of
      the loft: the identified faces kept verbatim, or the re-fanned /
      synthesised pair); ``None`` when no pair was recorded (the caller emits
      the identified caps).
    - ``ring``: path a — the envelope's tube portion (its own faces, before
      the closing caps) plus any split-off reveal ledges; path b — the lofted
      connector faces. In both paths ``caps`` + ``ring`` carry exactly the
      faces of ``volume``.
    """
    tube_report: dict[str, trimesh.Trimesh] = {}
    tube = (
        _cut_surface_tube(context, host_ref, host_mesh, cutter, report=tube_report)
        if host_mesh is not None
        else None
    )

    volume: trimesh.Trimesh | None = None
    method: str | None = None
    path = "c"
    caps: trimesh.Trimesh | None = None
    ring: trimesh.Trimesh | None = None

    if (
        host_mesh is not None
        and tube is not None
        and is_watertight_solid(tube)
        and safe_volume(tube) > _MIN_CLOSED_TUBE_VOLUME
    ):
        # Path a: the cut-surface tube closes into a real bore.
        path = "a"
        method = "closed_cut_surface"
        reclose_report: dict[str, trimesh.Trimesh] = {}
        reclosed = _close_tube_rings(
            context,
            host_ref,
            host_mesh,
            cutter,
            cap_info,
            report=reclose_report,
        )
        volume = reclosed if reclosed is not None else tube
        # Both ring and caps come from the report of the builder that actually
        # closed the envelope, so their faces are exactly the envelope's own.
        envelope_report = reclose_report if reclosed is not None else tube_report
        closing_caps = envelope_report.get("caps")
        caps, reveal = _split_closing_caps(closing_caps, cap_info)
        ring = envelope_report.get("tube")
        if ring is None:
            ring = tube_report.get("open_tube") or _select_cut_faces(host_mesh, cutter)
        if reveal is not None:
            ring = _merge_ring_parts(ring, reveal)

    if volume is None and cap_info is not None:
        # Path b attempt: loft the two cap faces into a watertight volume.
        vertices, faces, cap_groups, cap_normal, depth = cap_info
        loft_report: dict[str, trimesh.Trimesh] = {}
        volume = _loft_open_ring(
            vertices,
            faces,
            cap_groups,
            cap_normal,
            depth,
            tube,
            cutter,
            host_mesh,
            report=loft_report,
        )
        if volume is not None:
            path = "b"
            method = "lofted_caps"
            ring = loft_report.get("ring")
            # The loft records the cap pair the envelope was built from (the
            # identified faces kept verbatim, or the re-fanned / synthesised
            # pair), so caps + ring carry exactly the envelope's faces. With no
            # recorded pair the caller falls back to the identified caps.
            caps = loft_report.get("caps")

    if volume is None:
        # Path c: degenerate — neither a closed ring nor a loft.
        path = "c"
        method = None
        ring = None

    return _ResolvedOpening(
        path=path,
        volume=volume,
        method=method,
        caps=caps,
        ring=ring,
    )
