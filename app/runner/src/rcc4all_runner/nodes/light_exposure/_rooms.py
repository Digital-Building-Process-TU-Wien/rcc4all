"""Rooms: merging the openings' spaces, room footprints and room-depth casting.

A room is one or more interconnected spaces: two spaces of the same model merge
when their meshes intersect with volume or they share an open boundary (an
``IfcRelSpaceBoundary`` to an ``IfcVirtualElement``, or an element-less boundary
on the same plane); the merge expands transitively through open boundaries from
the opening-bearing spaces (see ``util.spaces.merge_rooms``). The room footprint
is the union of the member spaces' XY-projected outlines. The room depth per
opening is cast from the opening's cap into the room footprint, mirroring the
Java reference rule's segment casting: every cast measures the room-footprint
interval it first passes through, and the depth is the maximum over the casts.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import trimesh
from shapely.geometry import (
    GeometryCollection,
    LineString,
    MultiLineString,
    MultiPoint,
    MultiPolygon,
    Point,
    Polygon,
)
from shapely.geometry.base import BaseGeometry

from rcc4all_runner.nodes.base import ExecutionContext
from rcc4all_runner.nodes.light_exposure._exposure import (
    CapPlane,
    cap_xy_outline,
    polygons_from_geometry,
)
from rcc4all_runner.util.geometry import ensure_watertight, resolve_mesh
from rcc4all_runner.util.spaces import (
    Room,
    SpaceEntry,
)
from rcc4all_runner.util.spaces import (
    merge_rooms as _merge_rooms,
)

# Room-depth casting: miss distance, cast length, 5 cm start inset along an
# edge, and the 2 cm inside-edge test offset.
DEPTH_MISS = 100.0
CAST_LENGTH = 100.0
CAST_START_GAP = 0.05
EDGE_TEST_OFFSET = 0.02


def _space_entry(context: ExecutionContext, reference: str) -> SpaceEntry:
    """Resolve a space's mesh, footprint, centroid and z-extent (all best effort)."""
    try:
        mesh = resolve_mesh(context, reference)
    except ValueError:
        mesh = None
    footprint: BaseGeometry | None = None
    centroid: np.ndarray | None = None
    solid: trimesh.Trimesh | None = None
    bottom, top = float("inf"), float("-inf")
    if mesh is not None and len(mesh.faces) > 0:
        footprint = cap_xy_outline(mesh)
        if footprint.is_empty:
            footprint = None
        centroid = np.asarray(mesh.centroid, dtype=np.float64)
        bottom = float(mesh.bounds[0][2])
        top = float(mesh.bounds[1][2])
        solid, _error = ensure_watertight(mesh)
    return SpaceEntry(
        reference=reference,
        mesh=mesh,
        solid=solid,
        footprint=footprint,
        centroid=centroid,
        bottom=bottom,
        top=top,
    )


def merge_rooms(context: ExecutionContext, space_refs: Sequence[str]) -> list[Room]:
    """Merge the openings' spaces into rooms (union-find, best effort).

    The semantics live in :func:`rcc4all_runner.util.spaces.merge_rooms`: the
    openings' spaces seed the merge, which expands through open boundaries to
    pull in windowless connector spaces and unions same-room volume overlaps.
    Merging is best effort — an unresolvable mesh never merges and marks its
    room incomplete.
    """
    return _merge_rooms(
        context,
        space_refs,
        resolve_entry=lambda reference: _space_entry(context, reference),
    )


def _largest_polygon(geometry: BaseGeometry) -> Polygon | None:
    polygons = polygons_from_geometry(geometry)
    if not polygons:
        return None
    return max(polygons, key=lambda polygon: polygon.area)


def _line_pieces(geometry: BaseGeometry | None) -> list[LineString]:
    """Line pieces of an intersection result (points and empties dropped)."""
    if geometry is None or geometry.is_empty:
        return []
    if isinstance(geometry, LineString):
        return [geometry]
    if isinstance(geometry, (MultiLineString, GeometryCollection)):
        return [piece for child in geometry.geoms for piece in _line_pieces(child)]
    return []


def _cast_depth(
    footprint: BaseGeometry, origin: np.ndarray, direction: np.ndarray
) -> float:
    """The room-footprint interval the cast first passes through.

    Mirrors the Java rule's first-hit segment: the cast starts at the window
    and measures up to the first room boundary it crosses (the length of the
    first cast ∩ footprint interval). No interval means no hit.
    """
    start = (float(origin[0]), float(origin[1]))
    end = (
        float(origin[0] + direction[0] * CAST_LENGTH),
        float(origin[1] + direction[1] * CAST_LENGTH),
    )
    try:
        hit = LineString([start, end]).intersection(footprint)
    except Exception:
        return DEPTH_MISS
    pieces = [piece for piece in _line_pieces(hit) if piece.length > 0.0]
    if not pieces:
        return DEPTH_MISS
    start_point = Point(start)
    first = min(pieces, key=lambda piece: piece.distance(start_point))
    return float(min(first.length, DEPTH_MISS))


def _edge_offsets(total: float) -> list[float]:
    """Cast positions along an edge: 5 cm from both ends and the middle."""
    return [
        min(max(offset, 0.0), total)
        for offset in (CAST_START_GAP, total / 2.0, total - CAST_START_GAP)
    ]


def _vertical_depth(
    plane: CapPlane,
    footprint: BaseGeometry,
    space_centroid: np.ndarray | None,
) -> float:
    """Room depth of a vertical cap: cast from its floor trace into the room.

    The trace is the cap outline's world extent along the wall (vertical caps
    project to a line on XY); the casts run perpendicular to it, toward the
    adjacent space's centroid side, at 5 cm, the middle and 5 cm from the end.
    """
    normal = plane.normal
    along = np.array([normal[1], -normal[0], 0.0])
    length = float(np.linalg.norm(along))
    if length <= 1e-9:
        return DEPTH_MISS
    wall = along[:2] / length
    polygon = _largest_polygon(plane.outline)
    if polygon is None:
        return DEPTH_MISS
    trace = plane.to_3d(np.asarray(polygon.exterior.coords, dtype=np.float64))[:, :2]
    positions = trace @ wall
    start = trace[int(np.argmin(positions))]
    end = trace[int(np.argmax(positions))]
    edge = end - start
    total = float(np.linalg.norm(edge))
    if total <= 1e-9:
        return DEPTH_MISS
    perpendicular = np.array([-wall[1], wall[0]])
    mid = (start + end) / 2.0
    if space_centroid is not None:
        toward = np.asarray(space_centroid, dtype=np.float64)[:2] - mid
        if float(np.dot(toward, perpendicular)) < 0.0:
            perpendicular = -perpendicular
    elif not footprint.contains(Point(mid + perpendicular * EDGE_TEST_OFFSET)):
        perpendicular = -perpendicular
    direction = edge / total
    return max(
        _cast_depth(footprint, start + direction * offset, perpendicular)
        for offset in _edge_offsets(total)
    )


def _outline_depth(outline: BaseGeometry, footprint: BaseGeometry) -> float:
    """Room depth of a tilted/horizontal cap: cast outward from every outline edge.

    The outward side of each edge follows the polygon's ring orientation; the
    depth is the maximum first-hit interval over three casts per edge.
    """
    polygons = polygons_from_geometry(outline)
    if not polygons:
        return DEPTH_MISS
    best = 0.0
    for polygon in polygons:
        ccw = polygon.exterior.is_ccw
        coords = list(polygon.exterior.coords)
        for index in range(len(coords) - 1):
            start = np.asarray(coords[index], dtype=np.float64)
            edge = np.asarray(coords[index + 1], dtype=np.float64) - start
            total = float(np.linalg.norm(edge))
            if total <= 1e-9:
                continue
            direction = edge / total
            left = np.array([-direction[1], direction[0]])
            outward = -left if ccw else left
            for offset in _edge_offsets(total):
                best = max(
                    best, _cast_depth(footprint, start + direction * offset, outward)
                )
    return best


def room_depth(
    plane: CapPlane,
    cap_mesh: trimesh.Trimesh,
    room: Room,
    space_centroid: np.ndarray | None,
) -> float:
    """The opening's room depth in metres (Java reference rule semantics).

    Rooms without a usable footprint contribute no depth (they fail the check
    anyway); ``DEPTH_MISS`` (100 m) marks an unmeasurable cast.
    """
    footprint = room.footprint
    if footprint is None or footprint.is_empty:
        return 0.0
    if plane.vertical:
        return _vertical_depth(plane, footprint, space_centroid)
    return _outline_depth(cap_xy_outline(cap_mesh), footprint)


def _exterior_rings(geometry: BaseGeometry | None) -> list[np.ndarray]:
    """The exterior (outer) rings of every polygon, holes removed.

    Mirrors the Java reference's ``MArea.removeHoles`` before ``getVertices``:
    only each polygon's exterior ring contributes, interior rings are dropped,
    so the maximum vertex distance measures the room's outer outline.
    """
    if geometry is None or geometry.is_empty:
        return []
    if isinstance(geometry, Polygon):
        return [np.asarray(geometry.exterior.coords, dtype=np.float64)]
    if isinstance(geometry, (MultiPolygon, GeometryCollection)):
        rings: list[np.ndarray] = []
        for child in geometry.geoms:
            rings.extend(_exterior_rings(child))
        return rings
    return []


def _max_pairwise_distance(points: np.ndarray) -> float:
    """Maximum distance between two 2D points (brute force, exact)."""
    best_sq = 0.0
    for index in range(points.shape[0]):
        delta = points[index + 1 :] - points[index]
        if delta.shape[0]:
            squared = np.einsum("ij,ij->i", delta, delta)
            best_sq = max(best_sq, float(squared.max()))
    return float(np.sqrt(best_sq))


def max_distance_inside_area(footprint: BaseGeometry | None) -> float:
    """The maximum distance between two vertices of the room footprint.

    Mirrors the Java reference's ``getMaxDistanceInsideArea``: holes are removed
    so only each polygon's exterior-ring vertices count, and the maximum pairwise
    distance among them is the room's "c" in the a/c room shape coefficient.

    The pairwise search runs on the vertices' convex hull — the diameter of a
    point set is always realized by two hull vertices — so it is exact and stays
    cheap for large footprints. Returns ``0.0`` when no usable vertex exists.
    """
    rings = _exterior_rings(footprint)
    if len(rings) == 1 and rings[0].shape[0] < 2:
        return 0.0
    vertices = [coordinate for ring in rings for coordinate in ring]
    if len(vertices) < 2:
        return 0.0
    hull = MultiPoint(vertices).convex_hull
    coords = (
        list(hull.exterior.coords) if isinstance(hull, Polygon) else list(hull.coords)
    )
    if len(coords) < 2:
        return 0.0
    points = np.asarray(coords, dtype=np.float64)
    # Drop the closing coordinate that repeats the first (ring or line path).
    if points.shape[0] >= 2 and np.allclose(points[-1], points[0]):
        points = points[:-1]
    if points.shape[0] < 2:
        return 0.0
    return _max_pairwise_distance(points)


__all__ = [
    "CAST_LENGTH",
    "CAST_START_GAP",
    "DEPTH_MISS",
    "Room",
    "SpaceEntry",
    "max_distance_inside_area",
    "merge_rooms",
    "room_depth",
]
