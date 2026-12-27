"""Planar clear view check (OIB 3.9.1.1 at a specific height).

Per opening, a thin horizontal sight band is sliced from the exposed
(reduced) light entry area at the sight height (floor elevation plus
``planar_clear_view_height``) and extruded horizontally outward by
``planar_clear_view_distance``; the opening passes when no bound obstacle
intersects that sight slab. The floor elevation comes from FLOORING
``IfcCovering`` entities near the opening (the Java rule's
``defineFloorElevationForLightEntryObject``), falling back to the adjacent
space's bottom elevation.

Deviations from the Java rule (user decisions): the slice is computed as an
exact 2D strip in the cap plane's (u, v) frame instead of a 3D boolean with a
100 m plate; the obstruction test follows the node's conventions (AABB
pre-filter, manifold boolean, ``VOLUME_TOLERANCE``, per-opening soft errors)
instead of the Java's 0.002 m³ threshold; horizontal caps (light domes) are
``unsuitable`` by geometry, and openings with zero exposed area report
``obstructed`` (not the Java's wrong-elevation category).
"""

from __future__ import annotations

import warnings
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, cast

import numpy as np
import trimesh
import trimesh.boolean
from shapely.geometry import Polygon, box
from shapely.geometry.base import BaseGeometry

from rcc4all_runner.nodes.base import ExecutionContext
from rcc4all_runner.nodes.light_exposure._exposure import (
    HORIZONTAL_NORMAL_Z,
    VOLUME_TOLERANCE,
    CapPlane,
    Obstacle,
    cap_xy_outline,
    polygons_from_geometry,
)
from rcc4all_runner.nodes.light_exposure._models import (
    LightExposureOpening,
    LightExposureSettings,
)
from rcc4all_runner.nodes.light_exposure._rooms import SpaceEntry
from rcc4all_runner.nodes.light_exposure._summary import Contribution
from rcc4all_runner.util.geometry import aabb_overlap, resolve_mesh, safe_volume
from rcc4all_runner.util.references import expr_key, split_expr_key

# Sight band thickness in metres (the Java rule's 1 cm plate).
PLANAR_BAND_THICKNESS = 0.01
# A band below this area counts as empty (m²).
BAND_AREA_TOLERANCE = 1e-12
# FLOORING footprints match the cap outline within this XY distance (m).
FLOORING_PROXIMITY = 0.02
# FLOORING tops may sit this far below the space's bottom elevation (m).
FLOORING_BOTTOM_SLACK = 0.05

STATUS_PASSED = "passed"
STATUS_OBSTRUCTED = "obstructed"
STATUS_WRONG_ELEVATION = "wrong_elevation"
STATUS_UNSUITABLE = "unsuitable"


class PlanarError(Exception):
    """Raised when an opening's planar clear view computation cannot proceed."""


@dataclass(frozen=True)
class PlanarResult:
    """One opening's planar clear view outcome."""

    status: str
    slab: trimesh.Trimesh | None = None


def window_outline(cap: trimesh.Trimesh) -> BaseGeometry:
    """The cap's XY footprint for floor-elevation matching.

    Vertical caps project to a line (no area), so their XY bounding
    rectangle stands in — the Java rule matches the window component's
    footprint, which spans the wall strip the cap lies in.
    """
    outline = cap_xy_outline(cap)
    if not outline.is_empty:
        return outline
    min_x, min_y, _z = cap.bounds[0]
    max_x, max_y, _z = cap.bounds[1]
    return box(min_x, min_y, max_x, max_y)


def horizontal_direction(plane: CapPlane) -> np.ndarray | None:
    """The cap normal's horizontal projection (unit), or None when degenerate."""
    horizontal = np.array([plane.normal[0], plane.normal[1], 0.0], dtype=np.float64)
    length = float(np.linalg.norm(horizontal))
    if length <= 1e-9:
        return None
    return horizontal / length


def _z_of(plane: CapPlane, u: float, v: float) -> float:
    """World z of a (u, v) point on the cap plane (z is linear over it)."""
    return (
        float(plane.normal[2]) * plane.offset
        + u * float(plane.u[2])
        + v * float(plane.v[2])
    )


def z_extent(plane: CapPlane, geometry: BaseGeometry) -> tuple[float, float] | None:
    """The z range of a (u, v) geometry on the plane, or None when empty."""
    values: list[float] = []
    for polygon in polygons_from_geometry(geometry):
        rings = [polygon.exterior, *polygon.interiors]
        values.extend(
            _z_of(plane, u, v)
            for ring in rings
            for u, v in ring.coords  # pyright: ignore[reportAttributeAccessIssue]
        )
    if not values:
        return None
    return min(values), max(values)


def sight_band(
    plane: CapPlane, visible: BaseGeometry, height: float
) -> BaseGeometry | None:
    """The strip between the z = height and z = height + 1 cm planes, in (u, v).

    Over the cap plane z is the linear function u·u_z + v·v_z + offset·n_z, so
    the two height planes cut the plane in two parallel lines; the strip
    between them, intersected with the exposed geometry, is the sight band.
    """
    gradient = float(np.hypot(float(plane.u[2]), float(plane.v[2])))
    if gradient <= 1e-9:
        return None  # horizontal cap (excluded earlier, defensive)
    gu, gv = float(plane.u[2]) / gradient, float(plane.v[2]) / gradient
    tu, tv = -gv, gu
    low = (height - float(plane.normal[2]) * plane.offset) / gradient
    high = low + PLANAR_BAND_THICKNESS / gradient
    minx, miny, maxx, maxy = visible.bounds
    tangents = [
        u * tu + v * tv
        for u, v in ((minx, miny), (maxx, miny), (maxx, maxy), (minx, maxy))
    ]
    span = max(tangents) - min(tangents)
    t0, t1 = min(tangents) - span, max(tangents) + span
    strip = Polygon(
        [
            (low * gu + t0 * tu, low * gv + t0 * tv),
            (low * gu + t1 * tu, low * gv + t1 * tv),
            (high * gu + t1 * tu, high * gv + t1 * tv),
            (high * gu + t0 * tu, high * gv + t0 * tv),
        ]
    )
    return visible.intersection(strip)


def sight_slab(
    plane: CapPlane, band: BaseGeometry, direction: np.ndarray, distance: float
) -> trimesh.Trimesh:
    """Extrude the sight band horizontally along ``direction`` (like sweep_prism)."""
    polygons = polygons_from_geometry(band)
    if not polygons:
        raise PlanarError("sight band has no polygons")
    matrix = np.eye(4)
    matrix[:3, 0] = plane.u
    matrix[:3, 1] = plane.v
    matrix[:3, 2] = direction
    matrix[:3, 3] = plane.normal * plane.offset
    meshes: list[trimesh.Trimesh] = []
    for polygon in polygons:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                mesh = trimesh.creation.extrude_polygon(polygon, height=distance)
        except Exception as exc:
            raise PlanarError(
                f"sight slab extrusion failed ({type(exc).__name__})"
            ) from exc
        mesh.apply_transform(matrix)
        meshes.append(mesh)
    slab = meshes[0] if len(meshes) == 1 else trimesh.util.concatenate(meshes)
    if safe_volume(slab) < 0.0:
        slab.invert()
    return slab


def obstructed(
    slab: trimesh.Trimesh, obstacles: Sequence[Obstacle]
) -> tuple[bool, list[tuple[str, str]]]:
    """True when any obstacle intersects the sight slab with volume.

    Mirrors the exposure check's obstruction conventions: AABB pre-filter,
    manifold boolean (``check_volume=False``), ``VOLUME_TOLERANCE`` sliver
    threshold; a boolean failure records a soft error and skips that obstacle
    for this opening.
    """
    errors: list[tuple[str, str]] = []
    failed: set[str] = set()
    for obstacle in obstacles:
        if obstacle.reference in failed:
            continue
        if not obstacle.obstructs_light:
            # Overhang-only obstacles raise the ladder but never block the sight band.
            continue
        if not aabb_overlap(slab, obstacle.mesh):
            continue
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                intersection = trimesh.boolean.intersection(
                    [slab, obstacle.mesh],
                    engine="manifold",
                    check_volume=False,
                )
        except Exception as exc:
            errors.append(
                (
                    obstacle.reference,
                    f"planar intersection failed ({type(exc).__name__})",
                )
            )
            failed.add(obstacle.reference)
            continue
        if intersection is None or len(intersection.faces) == 0:
            continue
        if safe_volume(intersection) <= VOLUME_TOLERANCE:
            continue
        return True, errors
    return False, errors


def planar_check(
    settings: LightExposureSettings,
    contribution: Contribution,
    used_level: float,
    floor_elevation: float,
    add_error: Callable[[str, str], None],
) -> PlanarResult:
    """Evaluate one opening's planar clear view at its used level."""
    plane = contribution.plane
    if plane is None or abs(float(plane.normal[2])) >= HORIZONTAL_NORMAL_Z:
        return PlanarResult(STATUS_UNSUITABLE)
    entry = contribution.exposure.levels.get(used_level)
    if entry is None or entry.visible is None or entry.visible_area <= 0.0:
        return PlanarResult(STATUS_OBSTRUCTED)  # zero exposure (user decision)
    visible = entry.visible
    height = floor_elevation + settings.planar_clear_view_height
    extent = z_extent(plane, visible)
    if extent is None or not extent[0] <= height < extent[1]:
        return PlanarResult(STATUS_WRONG_ELEVATION)
    band = sight_band(plane, visible, height)
    if band is None or band.is_empty or band.area <= BAND_AREA_TOLERANCE:
        return PlanarResult(STATUS_WRONG_ELEVATION)
    if not polygons_from_geometry(band):
        # A band that passes the BAND_AREA_TOLERANCE gate but whose only
        # polygons are sub-_POLYGON_AREA_TOLERANCE hairlines is effectively
        # empty at the slab tolerance; treat it like an empty band instead of
        # letting sight_slab raise (opening 2385 on the real test model).
        return PlanarResult(STATUS_WRONG_ELEVATION)
    direction = horizontal_direction(plane)
    if direction is None:
        return PlanarResult(STATUS_UNSUITABLE)  # defensive (see horizontal check)
    slab = sight_slab(plane, band, direction, settings.planar_clear_view_distance)
    blocked, errors = obstructed(slab, contribution.obstacles)
    for reference, error in errors:
        add_error(reference, error)
    return PlanarResult(STATUS_OBSTRUCTED if blocked else STATUS_PASSED, slab)


def opening_evaluator(
    settings: LightExposureSettings,
    context: ExecutionContext,
    resolver: FloorResolver,
    spaces: dict[str, SpaceEntry],
    openings_by_ref: dict[tuple[str, str], LightExposureOpening],
    contributions: Sequence[Contribution],
    add_error: Callable[[str, str], None],
    cache_geometry: Callable[
        [ExecutionContext, trimesh.Trimesh | None, str], str | None
    ],
) -> Callable[[int, float], str]:
    """Build the per-opening planar evaluator for one room's contributions.

    The evaluator resolves the opening's floor elevation (FLOORING covering
    near its cap, else the space's bottom elevation), evaluates the sight band
    at the used level and stores the status, the sight-slab key and the slab's
    length and height above floor on the result opening; failures are soft
    errors with an empty status.
    """

    def evaluate(index: int, used_level: float) -> str:
        contribution = contributions[index]
        if contribution.connecting:
            # A connecting opening links an inner room to a wintergarden; it is
            # credited at full cap area with no sight band, so it never counts
            # toward the planar passed windows (status stays None).
            return ""
        entry = openings_by_ref[(contribution.reference, contribution.space_ref)]
        space = spaces.get(contribution.space_ref)
        bottom = space.bottom if space is not None else 0.0
        top = space.top if space is not None else float("inf")
        try:
            floor = resolver.elevation(contribution, bottom, top)
            result = planar_check(settings, contribution, used_level, floor, add_error)
        except Exception as exc:
            add_error(
                contribution.reference,
                f"planar clear view check failed ({type(exc).__name__})",
            )
            return ""
        entry.planar_clear_view = result.status
        if result.slab is not None:
            entry.planar_slab_length = settings.planar_clear_view_distance
            entry.planar_slab_height = settings.planar_clear_view_height
            try:
                # The space disambiguates shared openings (one cap per adjacent
                # space): their express_id repeats, so a key without the space
                # would collide in the cache.
                entry.planar_prism_key = cache_geometry(
                    context,
                    result.slab,
                    f"light_exposure_{contribution.reference}_"
                    f"{contribution.space_ref}_planar_prism",
                )
            except Exception as exc:
                add_error(
                    contribution.reference,
                    f"planar sight slab export failed ({type(exc).__name__})",
                )
        return result.status

    return evaluate


@dataclass(frozen=True)
class _Flooring:
    """One FLOORING IfcCovering candidate for floor-elevation matching."""

    top: float
    footprint: BaseGeometry
    space_ids: frozenset[int]
    storey_ids: frozenset[int]


def _related_ids(rels: Any, attribute: str) -> frozenset[int]:
    """Express ids of an inverse relationship's targets (defensive)."""
    ids: set[int] = set()
    for rel in rels or ():
        entity = getattr(rel, attribute, None)
        id_of = getattr(entity, "id", None)
        if entity is None or not callable(id_of):
            continue
        try:
            ids.add(int(cast(Any, id_of)()))
        except Exception:
            continue
    return frozenset(ids)


def _floorings(context: ExecutionContext, slug: str) -> list[_Flooring]:
    """All FLOORING coverings of one model with footprint and relations."""
    try:
        model = context.resolve_model(slug)
        coverings = list(model.by_type("IfcCovering"))
    except Exception:
        return []
    result: list[_Flooring] = []
    for covering in coverings:
        if str(getattr(covering, "PredefinedType", None)).upper() != "FLOORING":
            continue
        try:
            mesh = resolve_mesh(context, expr_key(slug, covering.id()))
        except Exception:
            continue
        if len(mesh.faces) == 0:
            continue
        footprint = cap_xy_outline(mesh)
        if footprint.is_empty:
            continue
        result.append(
            _Flooring(
                top=float(mesh.bounds[1][2]),
                footprint=footprint,
                space_ids=_related_ids(
                    getattr(covering, "ProvidesBoundaries", ()), "RelatingSpace"
                ),
                storey_ids=_related_ids(
                    getattr(covering, "ContainedInStructure", ()), "RelatingStructure"
                ),
            )
        )
    return result


class FloorResolver:
    """Resolves per-space floor elevations from FLOORING coverings (cached)."""

    def __init__(self, context: ExecutionContext) -> None:
        self._context = context
        self._by_slug: dict[str, list[_Flooring]] = {}
        self._by_space: dict[str, list[_Flooring]] = {}

    def _floorings(self, slug: str) -> list[_Flooring]:
        if slug not in self._by_slug:
            self._by_slug[slug] = _floorings(self._context, slug)
        return self._by_slug[slug]

    def _storey_ids(self, slug: str, express_id: int) -> frozenset[int]:
        try:
            space = self._context.resolve_model(slug).by_id(express_id)
        except Exception:
            return frozenset()
        return _related_ids(getattr(space, "Decomposes", ()), "RelatingObject")

    def floorings_for_space(self, space_ref: str) -> list[_Flooring]:
        """Coverings related to the space or contained in its storeys."""
        if space_ref in self._by_space:
            return self._by_space[space_ref]
        parsed = split_expr_key(space_ref)
        candidates: list[_Flooring] = []
        if parsed is not None:
            slug, express_id = parsed
            storeys = self._storey_ids(slug, express_id)
            for flooring in self._floorings(slug):
                if express_id in flooring.space_ids or flooring.storey_ids & storeys:
                    candidates.append(flooring)
        self._by_space[space_ref] = candidates
        return candidates

    def elevation(self, contribution: Contribution, bottom: float, top: float) -> float:
        """The floor elevation for one opening: the highest matching FLOORING
        top near its window outline, falling back to the space's bottom."""
        best = bottom
        outline = contribution.window_xy
        if outline is None or outline.is_empty:
            return best
        for flooring in self.floorings_for_space(contribution.space_ref):
            if not bottom - FLOORING_BOTTOM_SLACK <= flooring.top <= top:
                continue
            if flooring.footprint.distance(outline) <= FLOORING_PROXIMITY:
                best = max(best, flooring.top)
        return best


__all__ = [
    "PLANAR_BAND_THICKNESS",
    "FloorResolver",
    "PlanarError",
    "PlanarResult",
    "horizontal_direction",
    "obstructed",
    "opening_evaluator",
    "planar_check",
    "sight_band",
    "sight_slab",
    "window_outline",
    "z_extent",
]
