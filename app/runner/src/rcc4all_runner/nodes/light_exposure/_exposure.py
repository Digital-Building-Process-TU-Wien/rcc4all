"""Sweep prisms, obstacle shadows and exposure in the cap plane's frame.

The per-opening computation works in the cap plane's own 2D coordinate
system (built in ``_cap_plane``): prisms, obstacle shadows and visible areas
all live in the same frame so they can be intersected directly.
"""

from __future__ import annotations

import math
import warnings
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np
import trimesh
import trimesh.boolean
from shapely.affinity import affine_transform
from shapely.geometry import GeometryCollection, MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from rcc4all_runner.nodes.light_exposure._cap_plane import (
    CROSS_TOLERANCE,
    HORIZONTAL_NORMAL_Z,
    CapPlane,
    ExposureError,
    cap_plane,
    cap_xy_outline,
    dominant_normal,
)
from rcc4all_runner.nodes.light_exposure._ladder import level_for
from rcc4all_runner.nodes.light_exposure._models import LightExposureSettings
from rcc4all_runner.util.geometry import aabb_overlap, safe_volume

if TYPE_CHECKING:
    import numpy.typing as npt

VOLUME_TOLERANCE = 1e-9
# Standalone polygons below this area (m²) are numerical hairlines.
_POLYGON_AREA_TOLERANCE = 1e-6
# A full-shadowed cap's surviving intersection (m²) up to this size is pure
# floating-point residue and is clamped to zero so the opening is treated as
# not exposing the room.
AREA_EPSILON = 1e-5
_FACADE_EXTENT_TOLERANCE = 1e-12
_UNIT_Z = np.array([0.0, 0.0, 1.0], dtype=np.float64)


@dataclass(frozen=True)
class Obstacle:
    """A resolved, watertight obstacle mesh with its light/overhang roles.

    ``obstructs_light`` marks the ``obstacles`` input (the element casts shadows
    and blocks the planar sight band); ``counts_as_overhang`` marks the
    ``overhang_obstacles`` input (the element alone raises the overhang
    ladder). An element bound to both sets carries both flags.
    """

    reference: str
    mesh: trimesh.Trimesh
    obstructs_light: bool = True
    counts_as_overhang: bool = False


@dataclass(frozen=True)
class AngleExposure:
    """Exposure result of one sweep angle."""

    angle: float  # degrees
    visible_area: float  # clear view ∩ light incidence at this angle
    overhang: float  # overhang-obstacle distance in the cap plane
    visible: BaseGeometry | None = None  # exposed polygon in (u, v) coordinates


@dataclass(frozen=True)
class OpeningExposure:
    """Per-opening exposure with the level → best-angle map."""

    clear_area: float
    levels: dict[
        float, AngleExposure
    ]  # level → best AngleExposure (strictly greater wins)
    errors: list[tuple[str, str]]  # soft errors (reference, reason)
    clear_prism: trimesh.Trimesh | None = None  # straight clear-view prism


def polygons_from_geometry(geometry: BaseGeometry | None) -> list[Polygon]:
    """The geometry's standalone polygons above the hairline area tolerance.

    Intersection leftovers at shadow boundaries can be disconnected hairlines
    of near-zero width; a polygon below ``_POLYGON_AREA_TOLERANCE`` is dropped
    so no degenerate fragment reaches an extrusion or an export mesh. The
    geometry's measures (``.area``/``.bounds``) keep the fragment — only the
    polygon list is filtered.
    """
    if geometry is None or geometry.is_empty:
        return []
    if isinstance(geometry, Polygon):
        return [geometry] if geometry.area > _POLYGON_AREA_TOLERANCE else []
    if isinstance(geometry, (MultiPolygon, GeometryCollection)):
        return [
            polygon
            for child in geometry.geoms
            for polygon in polygons_from_geometry(child)
        ]
    return []


_FOOTPRINT_COORD_TOLERANCE = 1e-6
_FOOTPRINT_COORD_DECIMALS = round(-math.log10(_FOOTPRINT_COORD_TOLERANCE))


def xy_footprint(mesh: trimesh.Trimesh) -> BaseGeometry:
    """Plan-view footprint: the union of the mesh's triangles projected to XY.

    Mirrors the Java reference's ``getFootprintOfTriangleMesh`` (LightExposureRule):
    each triangle is projected to the 2D XY plane and the union of the projected
    triangles is the footprint. Degenerate projections (triangles that collapse
    to a line or a point, e.g. the vertical end caps of a swept prism outline)
    are dropped — they have no area and would otherwise poison the union.

    This is deliberately NOT a convex hull: the hull fills concave notches, so it
    over-estimates the overhang of a non-convex element (e.g. ``Decke-002``).
    """
    triangle_xy = mesh.vertices[mesh.faces][:, :, 0:2]
    polygons = [
        Polygon(triangle_xy[index])
        for index in range(len(triangle_xy))
        if len(
            np.unique(np.round(triangle_xy[index], _FOOTPRINT_COORD_DECIMALS), axis=0)
        )
        >= 3
    ]
    if not polygons:
        return Polygon()
    return unary_union(polygons)


def sweep_angles(settings: LightExposureSettings) -> list[float]:
    """Sweep angles in degrees, ascending absolute angle: 0, -s, +s, -2s, +2s, ..."""
    count = math.floor(settings.horizontal_angle / settings.angle_step + 1e-9)
    angles = [0.0]
    for index in range(1, count + 1):
        angle = index * settings.angle_step
        angles.extend((-angle, angle))
    return angles


def light_directions(
    plane: CapPlane, settings: LightExposureSettings
) -> list[tuple[float, npt.NDArray[np.float64]]]:
    """Sweep directions as (angle in degrees, unit direction).

    Horizontal caps (light domes) get a single direction along the cap normal
    — light perpendicular to the opening surface. Every other cap (vertical
    windows, tilted skylights) gets directions at vertical_angle elevation
    above the global XY plane (OIB 3.9.1.2: 45 degrees to the horizontal,
    independent of the cap's own tilt), anchored on the cap normal's
    horizontal projection and rotated about +Z per sweep angle.
    """
    if abs(float(plane.normal[2])) >= HORIZONTAL_NORMAL_Z:
        return [(0.0, plane.normal.copy())]
    tilt = math.radians(settings.vertical_angle)
    azimuth = plane.normal - _UNIT_Z * float(plane.normal[2])
    azimuth = azimuth / np.linalg.norm(azimuth)
    base = azimuth * math.cos(tilt) + _UNIT_Z * math.sin(tilt)
    base = base / np.linalg.norm(base)
    directions: list[tuple[float, npt.NDArray[np.float64]]] = []
    for angle in sweep_angles(settings):
        radians = math.radians(angle)
        cos, sin = math.cos(radians), math.sin(radians)
        rotation = np.array(
            [[cos, -sin, 0.0], [sin, cos, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64
        )
        directions.append((angle, rotation @ base))
    return directions


def sweep_prism(
    plane: CapPlane,
    direction: npt.NDArray[np.float64],
    distance: float,
) -> trimesh.Trimesh:
    """Extrude the cap outline along `direction` (unit, off-plane) by `distance`."""
    polygons = polygons_from_geometry(plane.outline)
    if not polygons:
        raise ExposureError("cap outline has no polygons")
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
            raise ExposureError(
                f"prism extrusion failed ({type(exc).__name__})"
            ) from exc
        mesh.apply_transform(matrix)
        meshes.append(mesh)
    prism = meshes[0] if len(meshes) == 1 else trimesh.util.concatenate(meshes)
    if safe_volume(prism) < 0.0:
        prism.invert()
    return prism


def direction_for_angle(
    plane: CapPlane, settings: LightExposureSettings, angle: float
) -> npt.NDArray[np.float64]:
    """The light-incidence direction (unit) of one exact sweep angle (degrees)."""
    if abs(float(plane.normal[2])) >= HORIZONTAL_NORMAL_Z:
        return plane.normal.copy()
    for candidate, candidate_direction in light_directions(plane, settings):
        if abs(candidate - angle) < 1e-6:
            return candidate_direction
    return light_directions(plane, settings)[0][1]


def prism_for_angle(
    plane: CapPlane, settings: LightExposureSettings, angle: float
) -> trimesh.Trimesh:
    """Rebuild the light-incidence prism for one exact sweep angle (degrees)."""
    return sweep_prism(
        plane,
        direction_for_angle(plane, settings, angle),
        settings.light_incidence_distance,
    )


def _shadow_triangles(
    mesh: trimesh.Trimesh,
    plane: CapPlane,
    direction: npt.NDArray[np.float64],
) -> list[Polygon]:
    """Oblique projection of a mesh's triangles onto the cap plane along `direction`."""
    denominator = float(np.dot(direction, plane.normal))
    t = (mesh.vertices - plane.origin) @ plane.normal / denominator
    projected = mesh.vertices - t[:, None] * direction
    xy = plane.to_2d(projected)
    p0 = xy[mesh.faces[:, 0]]
    p1 = xy[mesh.faces[:, 1]]
    p2 = xy[mesh.faces[:, 2]]
    cross = (p1[:, 0] - p0[:, 0]) * (p2[:, 1] - p0[:, 1]) - (p1[:, 1] - p0[:, 1]) * (
        p2[:, 0] - p0[:, 0]
    )
    return [
        Polygon(np.stack((p0[index], p1[index], p2[index])))
        for index in np.nonzero(np.abs(cross) > CROSS_TOLERANCE)[0]
    ]


def _facade_frame(
    plane: CapPlane,
) -> tuple[
    npt.NDArray[np.float64],
    npt.NDArray[np.float64],
    npt.NDArray[np.float64],
]:
    """Map world (x, y) to (lateral, facade-normal) coordinates.

    Returns ``(aa, bb, off)`` so a world point ``(x, y)`` maps to
    ``A = aa @ (x, y) + off[0]`` (the lateral coordinate across the facade)
    and ``B = bb @ (x, y) + off[1]`` (the signed distance from the facade
    along its normal). The lateral axis is the horizontal direction
    perpendicular to the facade normal; ``B`` mirrors the original
    ``(point - origin) @ normal`` read-out (points lifted to z = 0).
    """
    n = plane.normal
    horizontal = math.hypot(float(n[0]), float(n[1]))
    if horizontal <= _FACADE_EXTENT_TOLERANCE:
        raise ExposureError("facade normal has no horizontal component")
    lateral = np.array([-n[1] / horizontal, n[0] / horizontal])
    origin = plane.origin
    aa = np.array([lateral[0], lateral[1]])
    bb = np.array([n[0], n[1]])
    off = np.array(
        [
            -(aa @ origin[:2]),
            -plane.offset,
        ],
        dtype=np.float64,
    )
    return aa, bb, off


def _outermost_overhang(
    plane: CapPlane,
    prism: trimesh.Trimesh,
    obstacle: trimesh.Trimesh,
) -> float:
    """The overhang element's outermost facade-normal reach in the beam.

    Every facade-normal ray through the element's footprint may cross several
    edges (a slab's inner and outer edge, a notched canopy's two wings); the
    outermost — furthest from the facade — is the overhang element's real
    forward extent. The reach is read per lateral column the light prism's
    plan-view footprint actually covers, so a single projecting canopy yields
    one constant distance while a multi-front element raises a distinct level
    per wing. Unlike the previous clipped-intersection read-out, this never
    produces angle-dependent distances that are not real extents of the
    element.
    """
    frame = _facade_frame(plane)
    aa, bb, off = frame
    matrix = [
        float(aa[0]),
        float(aa[1]),
        float(bb[0]),
        float(bb[1]),
        float(off[0]),
        float(off[1]),
    ]
    element_fp = xy_footprint(obstacle)
    overlap = xy_footprint(prism).intersection(element_fp)
    if overlap.is_empty:
        return 0.0
    element_ab = affine_transform(element_fp, matrix)
    overlap_ab = affine_transform(overlap, matrix)
    amin, _ymin, amax, _ymax = overlap_ab.bounds
    big = 1e6
    window = Polygon([(amin, -big), (amax, -big), (amax, big), (amin, big)])
    reach = element_ab.intersection(window)
    if reach.is_empty:
        return 0.0
    return float(reach.bounds[3])


def _overlaps_z_range(mesh: trimesh.Trimesh, z_range: tuple[float, float]) -> bool:
    """True when the mesh's vertical span overlaps ``z_range``."""
    return bool(
        float(mesh.bounds[1][2]) >= z_range[0]
        and float(mesh.bounds[0][2]) <= z_range[1]
    )


def _prism_shadow(
    plane: CapPlane,
    direction: npt.NDArray[np.float64],
    prism: trimesh.Trimesh,
    obstacles: Sequence[Obstacle],
    errors: list[tuple[str, str]],
    failed: set[str],
    cap_z_range: tuple[float, float],
) -> tuple[BaseGeometry | None, float]:
    """Obstacle shadow of `prism` on the cap plane plus the overhang distance.

    Returns the union of all light-obstructing obstacle intersection shadows
    (None when nothing intersects with volume) and the overhang distance from
    the `counts_as_overhang` obstacles whose z-span overlaps ``cap_z_range``:
    the element's own outermost facade-normal reach over the beam's plan-view
    footprint (the real forward extent, not the clipped intersection polygon's
    distance). Horizontal light domes skip the overhang check entirely. An
    obstacle whose boolean fails is recorded once and skipped for the rest of
    the opening's computation.
    """
    shadows: list[Polygon] = []
    overhang = 0.0
    for obstacle in obstacles:
        if obstacle.reference in failed:
            continue
        if not aabb_overlap(prism, obstacle.mesh):
            continue
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                intersection = trimesh.boolean.intersection(
                    [prism, obstacle.mesh],
                    engine="manifold",
                    check_volume=False,
                )
        except Exception as exc:
            errors.append(
                (obstacle.reference, f"intersection failed ({type(exc).__name__})")
            )
            failed.add(obstacle.reference)
            continue
        if intersection is None or len(intersection.faces) == 0:
            continue
        if safe_volume(intersection) <= VOLUME_TOLERANCE:
            continue
        if (
            obstacle.counts_as_overhang
            and _overlaps_z_range(obstacle.mesh, cap_z_range)
            and abs(float(plane.normal[2])) < HORIZONTAL_NORMAL_Z
        ):
            # Overhang is the overhang element's OWN outermost facade-normal
            # reach (its real forward extent), not the clipped intersection
            # polygon's vertex distances. Along each facade-normal ray the
            # element may cross several edges (a slab's inner and outer edge,
            # a notched canopy's two wings); the outermost — furthest from the
            # facade — wins, so a single projecting canopy reads one constant
            # distance while a multi-front element raises a level per wing.
            # Horizontal light domes skip the ladder (OIB 3.9.1.3).
            overhang = max(overhang, _outermost_overhang(plane, prism, obstacle.mesh))
        if obstacle.obstructs_light:
            shadows.extend(_shadow_triangles(intersection, plane, direction))
    if not shadows:
        return None, overhang
    return unary_union(shadows), overhang


def _visible(outline: BaseGeometry, shadow: BaseGeometry | None) -> BaseGeometry:
    if shadow is None or shadow.is_empty:
        return outline
    return outline.difference(shadow)


def _keep_best(
    levels: dict[float, AngleExposure], level: float, entry: AngleExposure
) -> None:
    """Keep the best entry per level; strictly greater area wins (first angle wins ties)."""
    current = levels.get(level)
    if current is None or entry.visible_area > current.visible_area:
        levels[level] = entry


def opening_exposure(
    settings: LightExposureSettings,
    plane: CapPlane,
    obstacles: Sequence[Obstacle],
    room_depth: float,
    cap_z_range: tuple[float, float],
) -> OpeningExposure:
    """Compute the opening's exposure: clear view ∩ angled light incidence.

    Per sweep angle the exposed area is the cap outline minus the projected
    obstacle shadows of both the straight clear-view prism and the angled
    prism; the required-ratio level comes from the overhang distance of the
    `overhang_obstacles` at that angle plus the opening's room-depth extra.
    """
    errors: list[tuple[str, str]] = []
    failed: set[str] = set()
    clear_prism = sweep_prism(plane, plane.normal, settings.clear_view_distance)
    clear_shadow, _ = _prism_shadow(
        plane,
        plane.normal,
        clear_prism,
        obstacles,
        errors,
        failed,
        cap_z_range,
    )
    clear_visible = _visible(plane.outline, clear_shadow)

    levels: dict[float, AngleExposure] = {}
    for angle, direction in light_directions(plane, settings):
        if abs(float(np.dot(direction, plane.normal))) <= 1e-9:
            # Light parallel to the cap plane illuminates nothing (grazing).
            _keep_best(
                levels,
                level_for(settings, 0.0, room_depth),
                AngleExposure(angle, 0.0, 0.0),
            )
            continue
        prism = sweep_prism(plane, direction, settings.light_incidence_distance)
        shadow, overhang = _prism_shadow(
            plane, direction, prism, obstacles, errors, failed, cap_z_range
        )
        light_visible = _visible(plane.outline, shadow)
        exposed = clear_visible.intersection(light_visible)
        area = float(exposed.area)
        if area < AREA_EPSILON:
            area = 0.0
        _keep_best(
            levels,
            level_for(settings, overhang, room_depth),
            AngleExposure(angle, area, overhang, visible=exposed),
        )
    return OpeningExposure(
        clear_area=float(clear_visible.area),
        levels=levels,
        errors=errors,
        clear_prism=clear_prism,
    )


__all__ = [
    "AngleExposure",
    "CapPlane",
    "ExposureError",
    "Obstacle",
    "OpeningExposure",
    "cap_plane",
    "cap_xy_outline",
    "direction_for_angle",
    "dominant_normal",
    "light_directions",
    "opening_exposure",
    "polygons_from_geometry",
    "prism_for_angle",
    "sweep_angles",
    "sweep_prism",
]
