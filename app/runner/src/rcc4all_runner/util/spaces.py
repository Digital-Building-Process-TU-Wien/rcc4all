"""Adjacent-space lookup: which side of a host element a given space faces.

``IfcRelSpaceBoundary`` relates a space to the building element it bounds. The
boundary plane's normal is stored in the space's local coordinate system, so
`build_space_boundary_map` rotates it into world coordinates. Consumers then
resolve which side of a host (a wall's two faces, an opening's two caps) the
given spaces lie on and select their geometry accordingly.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from rcc4all_runner.util.references import parse_element_refs

# A boundary counts as facing a side of the host when its normal runs parallel
# to the side axis within ~25 degrees. Perpendicular boundaries (a host bounded
# on its end faces or top) never select a side.
SPACE_PARALLEL_COS = math.cos(math.radians(25.0))


def resolve_facing_sides(
    boundaries: list[tuple[Any, np.ndarray]],
    space_ids: set[int],
    axis: np.ndarray,
) -> list[tuple[np.ndarray, Any]]:
    """The sides of the host the given spaces face along ``axis``.

    Only boundaries of the given spaces whose normal is parallel to ``axis``
    vote (``|dot| > SPACE_PARALLEL_COS``); the side is the sign of the dot
    product. Returns one entry per matched side, in first-boundary order:

    - ``[]`` — no given space bounds the host parallel to the axis (a
      degenerate axis resolves to no side too);
    - one entry — all matched spaces face the same side;
    - two entries — the host is bounded on both sides of the axis.

    Each entry is ``(direction, space)``: the unit vector pointing from the
    host toward that side and a representative space of that side (the first
    boundary of the side in model order, so both the entry order and the
    representative are deterministic).
    """
    axis = np.asarray(axis, dtype=np.float64)
    length = float(np.linalg.norm(axis))
    if length <= 1e-10:
        return []
    axis = axis / length

    sides: dict[int, tuple[np.ndarray, Any]] = {}
    for space, normal in boundaries:
        if space.id() not in space_ids:
            continue
        dot = float(np.asarray(normal, dtype=np.float64) @ axis)
        if abs(dot) <= SPACE_PARALLEL_COS:
            continue
        sign = 1 if dot > 0.0 else -1
        if sign not in sides:
            sides[sign] = (axis if sign > 0 else -axis, space)
    return list(sides.values())


def build_space_boundary_map(ifc_model: Any) -> dict[int, list[tuple[Any, np.ndarray]]]:
    """Build O(1) lookup map: host express id -> [(space entity, world normal)].

    One scan of ``IfcRelSpaceBoundary``. The normal is the boundary plane's
    axis rotated into world coordinates (the axis is stored in the space's
    local frame). Boundaries without a planar basis surface are skipped.
    """
    mapping: dict[int, list[tuple[Any, np.ndarray]]] = {}
    for rel in ifc_model.by_type("IfcRelSpaceBoundary"):
        element = rel.RelatedBuildingElement
        space = rel.RelatingSpace
        if element is None or space is None:
            continue
        normal = _boundary_world_normal(rel, space)
        if normal is None:
            continue
        mapping.setdefault(element.id(), []).append((space, normal))
    return mapping


def bound_space_ids_by_slug(
    space_express_ids: list[str], *, node: str
) -> dict[str, set[int]]:
    """Bound space express ids grouped by model slug; empty dict when none are bound.

    ``node`` names the consuming node for the parse error message, matching
    ``parse_element_refs``.
    """
    if not space_express_ids:
        return {}
    ids_by_slug: dict[str, set[int]] = {}
    for ref in parse_element_refs(space_express_ids, node=node):
        ids_by_slug.setdefault(ref.slug, set()).add(ref.express_id)
    return ids_by_slug


def _boundary_world_normal(rel: Any, space: Any) -> np.ndarray | None:
    """The boundary plane's unit normal in world coordinates, or ``None``.

    The normal is read from the plane basis of the connection geometry
    (``SurfaceOnRelatingElement``, falling back to ``SurfaceOnRelatedElement``)
    and rotated from the space's local frame into world coordinates via the
    space's ``ObjectPlacement``. A space without a placement keeps its local
    axis as the world axis.
    """
    geometry = getattr(rel, "ConnectionGeometry", None)
    if geometry is None:
        return None
    plane = _plane_basis(geometry.SurfaceOnRelatingElement) or _plane_basis(
        geometry.SurfaceOnRelatedElement
    )
    if plane is None:
        return None
    axis = getattr(plane.Position, "Axis", None)
    if axis is None:
        # A plane without an explicit Axis defaults its normal to global Z.
        normal = np.array([0.0, 0.0, 1.0])
    else:
        normal = np.array(list(axis.DirectionRatios), dtype=np.float64)
    length = float(np.linalg.norm(normal))
    if length <= 1e-10:
        return None
    normal = normal / length

    placement = getattr(space, "ObjectPlacement", None)
    if placement is not None:
        rotated = _placement_matrix(placement)[:3, :3] @ normal
        rotated_length = float(np.linalg.norm(rotated))
        if rotated_length <= 1e-10:
            return None
        normal = rotated / rotated_length
    return normal


def _plane_basis(surface: Any) -> Any | None:
    """The ``IfcPlane`` behind a boundary surface, or ``None``.

    The surface may be the plane itself or a bounded surface whose
    ``BasisSurface`` is the plane; curved basis surfaces return ``None``.
    """
    if surface is None:
        return None
    if surface.is_a("IfcPlane"):
        return surface
    basis = getattr(surface, "BasisSurface", None)
    if basis is not None and basis.is_a("IfcPlane"):
        return basis
    return None


def _placement_matrix(placement: Any) -> np.ndarray:
    """The full 4x4 world matrix of a placement hierarchy.

    Same math as the door node's ``_get_placement_matrix``, kept self-contained
    so ``util`` does not depend on a node module.
    """
    if not placement:
        return np.identity(4)

    if placement.is_a("IfcLocalPlacement"):
        parent_matrix = _placement_matrix(placement.PlacementRelTo)

        relative = placement.RelativePlacement
        if not relative:
            return parent_matrix

        if relative.is_a("IfcAxis2Placement3D"):
            coords = list(relative.Location.Coordinates)
            ref_dir = np.array(list(relative.RefDirection.DirectionRatios))
            axis = np.array(list(relative.Axis.DirectionRatios))

            x_axis = ref_dir / np.linalg.norm(ref_dir)
            z_axis = axis / np.linalg.norm(axis)
            y_axis = np.cross(z_axis, x_axis)

            rotation = np.array(
                [
                    [x_axis[0], y_axis[0], z_axis[0], coords[0]],
                    [x_axis[1], y_axis[1], z_axis[1], coords[1]],
                    [x_axis[2], y_axis[2], z_axis[2], coords[2]],
                    [0, 0, 0, 1],
                ]
            )

            return parent_matrix @ rotation

    return np.identity(4)


__all__ = [
    "SPACE_PARALLEL_COS",
    "bound_space_ids_by_slug",
    "build_space_boundary_map",
    "resolve_facing_sides",
]
