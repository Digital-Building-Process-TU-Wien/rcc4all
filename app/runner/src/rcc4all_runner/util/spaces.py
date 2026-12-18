"""Adjacent-space lookup and room merging for spaces.

``IfcRelSpaceBoundary`` relates a space to the building element it bounds. The
boundary plane's normal is stored in the space's local coordinate system, so
`build_space_boundary_map` rotates it into world coordinates. Consumers then
resolve which side of a host (a wall's two faces, an opening's two caps) the
given spaces lie on and select their geometry accordingly.

The boundary normal is not universally reliable — some exports store it
pointing *away* from the space — so `resolve_adjacent_sides` determines the
side from the space's own plan footprint first, falling back to the normal
(:func:`resolve_facing_sides`) only for spaces without a geometry verdict.

Rooms are a separate concern: `merge_rooms` groups a set of seed spaces into
rooms by union-find, expanding through *open* boundaries and volume overlap so
windowless connector spaces join the room without scanning the whole model.
"""

from __future__ import annotations

import math
import warnings
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import combinations
from typing import Any

import numpy as np
import trimesh
import trimesh.boolean
from ifcopenshell.util.placement import get_local_placement
from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from rcc4all_runner.nodes.base import ExecutionContext
from rcc4all_runner.util.geometry import (
    aabb_overlap,
    resolve_mesh,
    safe_volume,
    xy_footprint,
)
from rcc4all_runner.util.references import expr_key, parse_element_refs, split_expr_key

# A boundary counts as facing a side of the host when its normal runs parallel
# to the side axis within ~25 degrees. Perpendicular boundaries (a host bounded
# on its end faces or top) never select a side.
SPACE_PARALLEL_COS = math.cos(math.radians(25.0))

# Spaces merge when their volumes intersect by more than this (m³).
VOLUME_MERGE_TOLERANCE = 1e-6
# Element-less boundary planes pair when their origins are within this (m).
BOUNDARY_ORIGIN_TOLERANCE = 1.0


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

    The normal's direction is not universally reliable — some exports store it
    pointing *away* from the space — so callers with the space's geometry
    should prefer :func:`resolve_sides_by_geometry` and use this vote only as
    a fallback.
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


# Geometry-based side resolution probes (metres). Two oriented rectangles sit
# just outside each side of the opening, spanning its width plus a small
# margin; the side whose probe intersects the space's plan footprint wins. The
# margin stays small so a distant arm of an L-shaped space cannot bleed into
# the probe (door 37284's office has its north leg ~2 m east of the door).
_SPACE_PROBE_GAP = 0.02  # clearance between the opening face and the probe
_SPACE_PROBE_DEPTH = 0.4  # how far the probe reaches past the opening face
_SPACE_PROBE_MARGIN = 0.2  # probe width extension beyond the opening per side
# Intersection areas up to this (m²) count as no hit; when both sides hit and
# their areas differ by no more than this, the side is ambiguous and no
# geometry verdict is issued.
_SPACE_PROBE_AREA_TOLERANCE = 1e-4


def resolve_sides_by_geometry(
    context: ExecutionContext,
    slug: str,
    boundaries: list[tuple[Any, np.ndarray]],
    space_ids: set[int],
    axis: np.ndarray,
    long_axis: np.ndarray,
    opening_center: np.ndarray,
    half_width: float,
    half_thickness: float,
    footprint_cache: dict[tuple[str, int], BaseGeometry | None] | None = None,
) -> dict[int, np.ndarray]:
    """The side each bound space actually lies on, from the space's own geometry.

    The boundary plane's normal (what :func:`resolve_facing_sides` votes on) is
    not trustworthy: some IFC exports store it pointing *away* from the space
    (measured on the test models: 18/162 and 7/199 door boundaries). This
    resolver ignores the normals and instead probes where the space's plan
    footprint lies relative to the opening:

    - The space mesh comes from the geometry cache (``<slug>:expr:<id>``); a
      space without a cached mesh gets no verdict.
    - The mesh projects to the XY plane (triangle union — concave and
      L-shaped footprints are preserved) as its footprint.
    - Two oriented probe rectangles sit just outside each side of the opening
      (along ``±axis``, spanning ``long_axis`` with the opening width plus a
      margin). The side whose probe intersects the footprint wins; when both
      intersect the larger intersection area wins; a tie or no hit is
      undecided.

    Returns ``space_id -> direction`` (the unit vector pointing from the host
    toward that side). Spaces without a verdict are absent from the mapping —
    the caller falls back to the normal-based side for them. Candidate spaces
    are exactly the ``boundaries`` entries whose id is in ``space_ids``; the
    other space of a two-sided opening is never consulted. A vertical ``axis``
    (a horizontal opening) degenerates the probes to zero area, so such spaces
    get no verdict either.
    """
    axis = np.asarray(axis, dtype=np.float64)
    axis_length = float(np.linalg.norm(axis))
    if axis_length <= 1e-10:
        return {}
    axis = axis / axis_length
    long_axis = np.asarray(long_axis, dtype=np.float64)
    long_length = float(np.linalg.norm(long_axis))
    if long_length <= 1e-10:
        return {}
    long_axis = long_axis / long_length
    center = np.asarray(opening_center, dtype=np.float64)

    probe_width = 2.0 * (half_width + _SPACE_PROBE_MARGIN)
    probe_inner = half_thickness + _SPACE_PROBE_GAP
    probe_outer = probe_inner + _SPACE_PROBE_DEPTH

    sides: dict[int, np.ndarray] = {}
    for space, _normal in boundaries:
        space_id = space.id()
        if space_id not in space_ids or space_id in sides:
            continue
        footprint = _space_footprint(context, slug, space_id, footprint_cache)
        if footprint is None or footprint.is_empty:
            continue  # no geometry verdict; the normal fallback decides
        area_plus = _probe_hit_area(
            footprint,
            center,
            axis,
            long_axis,
            probe_width,
            probe_inner,
            probe_outer,
            1.0,
        )
        area_minus = _probe_hit_area(
            footprint,
            center,
            axis,
            long_axis,
            probe_width,
            probe_inner,
            probe_outer,
            -1.0,
        )
        tolerance = _SPACE_PROBE_AREA_TOLERANCE
        if area_plus > tolerance and area_minus > tolerance:
            if abs(area_plus - area_minus) <= tolerance:
                continue  # the space sits on both sides alike: ambiguous
            direction = axis if area_plus > area_minus else -axis
        elif area_plus > tolerance:
            direction = axis
        elif area_minus > tolerance:
            direction = -axis
        else:
            continue
        sides[space_id] = direction
    return sides


@dataclass(frozen=True)
class OpeningProbeFrame:
    """The opening's placement frame for geometric side probing.

    Bundles the values that place the two probe rectangles used by
    :func:`resolve_sides_by_geometry` / :func:`resolve_adjacent_sides` relative
    to the opening:

    - ``long_axis``: the opening's width direction (unit vector);
    - ``center``: the opening's mid-thickness centre;
    - ``half_width`` / ``half_thickness``: half the extents along ``long_axis``
      and the side ``axis``.
    """

    long_axis: np.ndarray
    center: np.ndarray
    half_width: float
    half_thickness: float


def resolve_adjacent_sides(
    context: ExecutionContext,
    slug: str,
    boundaries: list[tuple[Any, np.ndarray]],
    space_ids: set[int],
    axis: np.ndarray,
    frame: OpeningProbeFrame | None = None,
    footprint_cache: dict[tuple[str, int], BaseGeometry | None] | None = None,
) -> list[tuple[np.ndarray, Any]]:
    """The ``(direction, space)`` per matched side of the host along ``axis``.

    This is the single entry point for side resolution: it combines the two
    stages that were previously split (a normal-based vote and a geometric
    probe) and deduplicates **by the resolved side afterwards**. That ordering
    is what keeps a side from being dropped before the geometric verdict is
    consulted (an inverted boundary normal makes two opposite-side spaces vote
    the same sign) and from being emitted twice (two same-side spaces with
    opposite normals collapse onto one side).

    For each candidate space (a ``boundaries`` entry whose id is in
    ``space_ids``), in first-boundary order:

    - a geometric verdict from :func:`resolve_sides_by_geometry` wins when the
      space's plan footprint lies decisively on one side (a space that is
      ambiguous or has no cached mesh yields no verdict);
    - otherwise the boundary normal's vote decides, but only when the normal
      runs parallel to ``axis`` (``|dot| > SPACE_PARALLEL_COS``); a perpendicular
      boundary (the host's end face or top) never selects a side.

    Spaces are grouped by resolved side; one entry per side is kept (the first
    space in model order is the representative), so both the entry order and
    the representatives stay deterministic. ``direction`` is the unit vector
    pointing from the host toward that side.
    """
    axis = np.asarray(axis, dtype=np.float64)
    axis_length = float(np.linalg.norm(axis))
    if axis_length <= 1e-10:
        return []
    axis = axis / axis_length

    geometric: dict[int, np.ndarray] = {}
    if frame is not None:
        geometric = resolve_sides_by_geometry(
            context,
            slug,
            boundaries,
            space_ids,
            axis,
            frame.long_axis,
            frame.center,
            frame.half_width,
            frame.half_thickness,
            footprint_cache,
        )

    sides: dict[int, tuple[np.ndarray, Any]] = {}
    for space, normal in boundaries:
        space_id = space.id()
        if space_id not in space_ids:
            continue
        if space_id in geometric:
            direction = geometric[space_id]
        else:
            dot = float(np.asarray(normal, dtype=np.float64) @ axis)
            if abs(dot) <= SPACE_PARALLEL_COS:
                continue
            direction = axis if dot > 0.0 else -axis
        # Deduplicate by the resolved side, not by the raw normal sign.
        side_sign = 1 if float(np.asarray(direction) @ axis) > 0.0 else -1
        if side_sign not in sides:
            sides[side_sign] = (direction, space)
    return list(sides.values())


def _space_footprint(
    context: ExecutionContext,
    slug: str,
    space_id: int,
    cache: dict[tuple[str, int], BaseGeometry | None] | None,
) -> BaseGeometry | None:
    """The space's plan-view footprint from the geometry cache, or ``None``.

    Best effort: a space without a cached mesh (or with an empty projection)
    yields ``None``. Results — including misses — are memoised in ``cache``
    when given, so several openings of one space project it only once. The
    cache key carries the slug: two models may reuse the same express id.
    """
    cache_key = (slug, space_id)
    if cache is not None and cache_key in cache:
        return cache[cache_key]
    footprint: BaseGeometry | None = None
    try:
        mesh = resolve_mesh(context, expr_key(slug, space_id))
    except ValueError:
        mesh = None
    if mesh is not None and len(mesh.faces) > 0:
        footprint = xy_footprint(mesh)
        if footprint.is_empty:
            footprint = None
    if cache is not None:
        cache[cache_key] = footprint
    return footprint


def _probe_hit_area(
    footprint: BaseGeometry,
    center: np.ndarray,
    axis: np.ndarray,
    long_axis: np.ndarray,
    width: float,
    inner: float,
    outer: float,
    sign: float,
) -> float:
    """The intersection area of one oriented probe rectangle with the footprint.

    The probe spans ``inner``..``outer`` along ``sign * axis`` from the opening
    centre and ``±width / 2`` along ``long_axis``. Only the XY components enter
    (the footprint is a plan-view projection), so a vertical axis degenerates
    the probe to zero area.
    """
    corners = (
        (sign * inner, -width / 2.0),
        (sign * inner, width / 2.0),
        (sign * outer, width / 2.0),
        (sign * outer, -width / 2.0),
    )
    probe = Polygon(
        [
            (
                center[0] + axis[0] * along + long_axis[0] * across,
                center[1] + axis[1] * along + long_axis[1] * across,
            )
            for along, across in corners
        ]
    )
    if probe.area <= 0.0:
        return 0.0
    return float(footprint.intersection(probe).area)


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


def opening_space_boundaries(
    boundary_map: dict[int, list[tuple[Any, np.ndarray]]],
    opening: Any,
    filled_products: Sequence[Any] = (),
) -> list[tuple[Any, np.ndarray]]:
    """The adjacent-space boundaries of one opening, product-first.

    The model records opening ``IfcRelSpaceBoundary`` entries against the
    filled window/door product (``IfcRelFillsElement``), not the host wall, so
    a wall spanning several rooms must not over-assign an opening to rooms the
    window/door itself does not bound (e.g. a door in a long interior wall).
    Prefer the first filled product's boundaries, then the opening void's own;
    the host wall is never consulted. Returns ``[]`` when neither the product
    nor the opening void carries a boundary.

    Empty-list map entries fall through to the next source (products are
    resolved independently, so several may be tried); a missing product is
    tolerated.
    """
    for product in filled_products:
        product_bounds = boundary_map.get(product.id())
        if product_bounds:
            return product_bounds
    return boundary_map.get(opening.id()) or []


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
        rotated = get_local_placement(placement)[:3, :3] @ normal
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


# --- room merging -------------------------------------------------------------------


@dataclass
class SpaceEntry:
    """One space of a room: its reference, mesh, footprint and z-extent."""

    reference: str
    mesh: trimesh.Trimesh | None
    solid: trimesh.Trimesh | None  # watertight repair, for volume merging
    footprint: BaseGeometry | None
    centroid: np.ndarray | None
    bottom: float
    top: float


@dataclass
class Room:
    """A room: one or more merged spaces with its footprint."""

    spaces: list[SpaceEntry]
    footprint: BaseGeometry | None
    floor_area: float
    complete: bool

    @property
    def references(self) -> list[str]:
        return [space.reference for space in self.spaces]


def _is_open_boundary(element: Any) -> bool:
    """True when a boundary does not separate the space from a real element.

    A boundary to ``None`` (no related building element) or to an
    ``IfcVirtualElement`` is open — the two spaces on its sides are the same
    room. A boundary to a real building element (a wall, slab, window) is
    closed and never merges spaces.
    """
    return element is None or element.is_a("IfcVirtualElement")


def _boundary_plane(
    rel: Any, space: Any
) -> tuple[tuple[float, ...], np.ndarray] | None:
    """An element-less boundary's quantized plane key and world origin, or None.

    The key is the sign-normalized normal and the plane offset, both
    quantized, so boundaries two spaces share on one wall match regardless of
    each space's local frame.
    """
    geometry = getattr(rel, "ConnectionGeometry", None)
    if geometry is None:
        return None
    plane = _plane_basis(geometry.SurfaceOnRelatingElement) or _plane_basis(
        geometry.SurfaceOnRelatedElement
    )
    if plane is None:
        return None
    position = getattr(plane, "Position", None)
    location = getattr(position, "Location", None) if position is not None else None
    if position is None or location is None:
        return None
    axis = getattr(position, "Axis", None)
    if axis is None:
        normal = np.array([0.0, 0.0, 1.0])
    else:
        normal = np.array(list(axis.DirectionRatios), dtype=np.float64)
    length = float(np.linalg.norm(normal))
    if length <= 1e-10:
        return None
    normal = normal / length
    point = np.array(list(location.Coordinates), dtype=np.float64)
    placement = getattr(space, "ObjectPlacement", None)
    if placement is not None:
        matrix = get_local_placement(placement)
        point = (matrix @ np.append(point, 1.0))[:3]
        rotated = matrix[:3, :3] @ normal
        rotated_length = float(np.linalg.norm(rotated))
        if rotated_length <= 1e-10:
            return None
        normal = rotated / rotated_length
    for component in normal:
        if abs(float(component)) > 1e-9:
            if component < 0.0:
                normal = -normal
            break
    key = (
        round(float(normal[0]), 3),
        round(float(normal[1]), 3),
        round(float(normal[2]), 3),
        round(float(point @ normal), 2),
    )
    return key, point


def _open_neighbor_ids(model: Any) -> dict[int, set[int]]:
    """Open-boundary neighbors (space express ids) per space, or an empty map.

    Two spaces are open neighbours when they bound the same ``IfcVirtualElement``
    or share an element-less boundary plane at close origins. Boundaries to real
    building elements never connect spaces. Any model query failure degrades to
    an empty map (best effort, mirroring the node's other boundary scans).
    """
    try:
        rels = list(model.by_type("IfcRelSpaceBoundary"))
    except Exception:
        return {}
    virtual_spaces: dict[int, set[int]] = {}
    plane_origins: dict[tuple[float, ...], list[tuple[int, np.ndarray]]] = {}
    for rel in rels:
        space = getattr(rel, "RelatingSpace", None)
        if space is None:
            continue
        element = getattr(rel, "RelatedBuildingElement", None)
        if element is not None and element.is_a("IfcVirtualElement"):
            virtual_spaces.setdefault(element.id(), set()).add(space.id())
            continue
        if not _is_open_boundary(element):
            continue  # a real element : closed boundary
        plane = _boundary_plane(rel, space)
        if plane is None:
            continue
        key, point = plane
        plane_origins.setdefault(key, []).append((space.id(), point))

    neighbors: dict[int, set[int]] = {}

    def link(a: int, b: int) -> None:
        if a != b:
            neighbors.setdefault(a, set()).add(b)
            neighbors.setdefault(b, set()).add(a)

    for members in virtual_spaces.values():
        for a, b in combinations(sorted(members), 2):
            link(a, b)
    for members in plane_origins.values():
        for (a, point_a), (b, point_b) in combinations(members, 2):
            if a != b and (
                float(np.linalg.norm(point_a - point_b)) <= BOUNDARY_ORIGIN_TOLERANCE
            ):
                link(a, b)
    return neighbors


def _volumes_intersect(a: SpaceEntry, b: SpaceEntry) -> bool:
    """True when both solids are available and intersect with volume."""
    if a.solid is None or b.solid is None:
        return False
    if not aabb_overlap(a.solid, b.solid):
        return False
    intersection: trimesh.Trimesh | None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            intersection = trimesh.boolean.intersection(
                [a.solid, b.solid],
                engine="manifold",
                check_volume=False,
            )
    except Exception:
        return False
    return (
        intersection is not None and safe_volume(intersection) > VOLUME_MERGE_TOLERANCE
    )


def _room(spaces: list[SpaceEntry]) -> Room:
    """A room from its member spaces; incomplete when any footprint is unusable."""
    polygons = [space.footprint for space in spaces if space.footprint is not None]
    complete = len(polygons) == len(spaces)
    footprint: BaseGeometry | None = None
    area = 0.0
    if polygons:
        unioned = polygons[0] if len(polygons) == 1 else unary_union(polygons)
        if not unioned.is_empty and unioned.area > 0.0:
            footprint = unioned
            area = float(unioned.area)
    if footprint is None:
        complete = False
    return Room(spaces=spaces, footprint=footprint, floor_area=area, complete=complete)


def merge_rooms(
    context: ExecutionContext,
    space_refs: Sequence[str],
    *,
    resolve_entry: Callable[[str], SpaceEntry],
) -> list[Room]:
    """Merge the given spaces into rooms, expanding through open boundaries (BFS).

    A room is one or more interconnected spaces of the same model. Two spaces
    merge when:

    - their watertight volumes intersect beyond ``VOLUME_MERGE_TOLERANCE`` and
      their elevations overlap; or
    - they share an open boundary — an ``IfcRelSpaceBoundary`` to an
      ``IfcVirtualElement`` (both spaces bound the same virtual element) or two
      element-less boundaries on the same plane — and their elevations overlap.

    The merge seeds from ``space_refs`` (the opening-bearing spaces) and
    expands transitively through open boundaries, so windowless connector
    spaces join the room without scanning the whole model. ``resolve_entry``
    builds the geometric ``SpaceEntry`` for any reference, including connector
    spaces discovered along the way — best effort, so an unresolvable space
    joins the room but marks it incomplete. Spaces sharing only a real building
    element (a wall) never merge: the wall closes the boundary.
    """
    refs = list(dict.fromkeys(space_refs))
    entries = [resolve_entry(ref) for ref in refs]
    index = {ref: i for i, ref in enumerate(refs)}
    parent = list(range(len(refs)))

    def entry_for(ref: str) -> SpaceEntry:
        return resolve_entry(ref)

    def add(ref: str, entry: SpaceEntry) -> int:
        if ref not in index:
            index[ref] = len(refs)
            refs.append(ref)
            entries.append(entry)
            parent.append(len(parent))
        return index[ref]

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a: int, b: int) -> None:
        root_a, root_b = find(a), find(b)
        if root_a != root_b:
            parent[max(root_a, root_b)] = min(root_a, root_b)

    def overlaps(a: SpaceEntry, b: SpaceEntry) -> bool:
        return a.bottom < b.top and b.bottom < a.top

    slug_neighbors: dict[str, dict[int, set[int]]] = {}

    def neighbors_of(slug: str) -> dict[int, set[int]]:
        if slug not in slug_neighbors:
            try:
                model = context.resolve_model(slug)
            except Exception:
                slug_neighbors[slug] = {}
            else:
                slug_neighbors[slug] = _open_neighbor_ids(model)
        return slug_neighbors[slug]

    # BFS discovery from the seeds: a neighbour joins the room only when it
    # overlaps the space in elevation (so a space separated by a stairwell or
    # a different storey is never pulled in). Each open-boundary edge reached
    # unions the two spaces.
    expanded: set[int] = set()
    queue = list(range(len(refs)))
    while queue:
        i = queue.pop()
        if i in expanded:
            continue
        expanded.add(i)
        parsed = split_expr_key(refs[i])
        if parsed is None:
            continue
        slug, space_id = parsed
        for neighbour_id in sorted(neighbors_of(slug).get(space_id, ())):
            neighbour_ref = expr_key(slug, neighbour_id)
            j = index.get(neighbour_ref)
            if j is None:
                neighbour_entry = entry_for(neighbour_ref)
                if not overlaps(entries[i], neighbour_entry):
                    continue
                j = add(neighbour_ref, neighbour_entry)
                union(i, j)
                queue.append(j)
            elif overlaps(entries[i], entries[j]):
                union(i, j)

    # Volume-intersection union among all candidate spaces, per model.
    by_slug: dict[str, list[int]] = {}
    for i, ref in enumerate(refs):
        parsed = split_expr_key(ref)
        if parsed is not None:
            by_slug.setdefault(parsed[0], []).append(i)
    for indices in by_slug.values():
        for a, b in combinations(indices, 2):
            if overlaps(entries[a], entries[b]) and _volumes_intersect(
                entries[a], entries[b]
            ):
                union(a, b)

    components: dict[int, list[SpaceEntry]] = {}
    for i in range(len(refs)):
        components.setdefault(find(i), []).append(entries[i])
    return [_room(spaces) for spaces in components.values()]


__all__ = [
    "BOUNDARY_ORIGIN_TOLERANCE",
    "SPACE_PARALLEL_COS",
    "VOLUME_MERGE_TOLERANCE",
    "OpeningProbeFrame",
    "Room",
    "SpaceEntry",
    "bound_space_ids_by_slug",
    "build_space_boundary_map",
    "merge_rooms",
    "opening_space_boundaries",
    "resolve_adjacent_sides",
    "resolve_facing_sides",
    "resolve_sides_by_geometry",
]
