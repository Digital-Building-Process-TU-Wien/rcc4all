"""Tests for the light_exposure node: ladder, exposure geometry, rooms, node."""

from __future__ import annotations

import asyncio
import math
from dataclasses import dataclass
from typing import Any, Literal, cast

import ifcopenshell
import numpy as np
import pytest
import trimesh
from shapely.geometry import MultiPolygon, Polygon

from conftest import main_ref as _ref
from rcc4all_runner.inspect_models import MODELS_ROOT
from rcc4all_runner.nodes.base import ExecutionContext
from rcc4all_runner.nodes.light_exposure._exposure import (
    AngleExposure,
    CapPlane,
    Obstacle,
    OpeningExposure,
    cap_plane,
    light_directions,
    opening_exposure,
    polygons_from_geometry,
    sweep_angles,
    xy_footprint,
)
from rcc4all_runner.nodes.light_exposure._ladder import (
    level_for,
    required_ratio_from_overhang,
    room_depth_extra,
)
from rcc4all_runner.nodes.light_exposure._models import (
    LightExposureInputs,
    LightExposureSettings,
)
from rcc4all_runner.nodes.light_exposure._planar import (
    FloorResolver,
    planar_check,
    sight_band,
    window_outline,
    z_extent,
)
from rcc4all_runner.nodes.light_exposure._roomcheck import check_room, room_outcome
from rcc4all_runner.nodes.light_exposure._rooms import (
    DEPTH_MISS,
    Room,
    merge_rooms,
    room_depth,
)
from rcc4all_runner.nodes.light_exposure._summary import (
    Contribution,
    deciding_depth,
    elevation,
    space_name,
)
from rcc4all_runner.nodes.light_exposure.light_exposure import (
    LightExposureResult,
    light_exposure,
)
from rcc4all_runner.nodes.opening_surface.opening_surface import (
    OpeningSurface,
    OpeningSurfaceInputs,
    OpeningSurfaceSettings,
    opening_surface,
)
from rcc4all_runner.util.geometry import build_geometry_cache, cache_mesh, resolve_mesh

# --- helpers ----------------------------------------------------------------------


def _context(models: dict[str, Any] | None = None) -> ExecutionContext:
    return ExecutionContext(
        models=models or {"main": cast(Any, object())}, node_outputs={}
    )


def _run(
    settings: LightExposureSettings,
    inputs: LightExposureInputs,
    context: ExecutionContext,
) -> LightExposureResult:
    return asyncio.run(light_exposure(settings, inputs, context))


def _box(translation: list[float], extents: list[float]) -> trimesh.Trimesh:
    mesh = trimesh.creation.box(extents=extents)
    mesh.apply_translation(translation)
    return mesh


def _cache_box(
    context: ExecutionContext,
    express_id: int,
    translation: list[float],
    extents: list[float],
) -> str:
    cache_mesh(context, _box(translation, extents), express_id=express_id)
    return _ref(express_id)


def _opening(
    express_id: int,
    geometry_key: str | None,
    space_ref: str | None,
    *,
    selected: Literal["front", "back"] | None = None,
    error: str | None = None,
) -> OpeningSurface:
    return OpeningSurface(
        express_id=_ref(express_id),
        host_express_id=_ref(9000 + express_id),
        geometry_key=geometry_key,
        result_type="caps",
        adjacent_space_ref=space_ref,
        selected_surface=selected,
        error=error,
    )


def _plane_of(cap: trimesh.Trimesh, centroid: list[float] | None) -> CapPlane:
    center = np.asarray(centroid, dtype=np.float64) if centroid else None
    return cap_plane(cap, center, None)


def _tilted_cap(
    normal: list[float] | np.ndarray, offset: float = 3.0
) -> tuple[trimesh.Trimesh, list[float]]:
    """A planar square cap with the given outward normal, offset along it.

    Returns (cap mesh, space centroid) — the centroid sits half a unit behind
    the cap so ``cap_plane`` orients the normal away from the space.
    """
    unit = np.asarray(normal, dtype=np.float64)
    unit = unit / np.linalg.norm(unit)
    reference = (
        np.array([1.0, 0.0, 0.0]) if abs(unit[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    )
    u = np.cross(reference, unit)
    u = u / np.linalg.norm(u)
    v = np.cross(unit, u)
    corners = [
        a * u + b * v + offset * unit for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))
    ]
    cap = trimesh.Trimesh(vertices=corners, faces=[[0, 1, 2], [0, 2, 3]], process=False)
    return cap, ((offset - 0.5) * unit).tolist()


def _room(footprint: Polygon, area: float) -> Room:
    return Room(
        spaces=[],
        footprint=footprint,
        floor_area=area,
        complete=True,
    )


# --- required-ratio ladder ---------------------------------------------------------


def test_ladder_overhang_base_below_first_bound() -> None:
    settings = LightExposureSettings()

    assert required_ratio_from_overhang(settings, 0.0) == pytest.approx(0.12)
    assert required_ratio_from_overhang(settings, 1.5) == pytest.approx(0.12)


def test_ladder_overhang_first_stage() -> None:
    settings = LightExposureSettings()

    # Above bound 1 the ratio rises straight to ratio 2.
    assert required_ratio_from_overhang(settings, 1.6) == pytest.approx(0.15)
    # Exactly on bound 2 is still ratio 2 without extras (strictly greater).
    assert required_ratio_from_overhang(settings, 3.0) == pytest.approx(0.15)


def test_ladder_overhang_second_stage_started_steps_and_rounding() -> None:
    settings = LightExposureSettings()

    # 0.5 m beyond bound 2 starts the first extra step: 0.15 + 0.02 -> 0.17.
    assert required_ratio_from_overhang(settings, 3.5) == pytest.approx(0.17)
    # 2.3 m beyond bound 2 start three steps: 0.15 + 0.06 -> 0.21.
    assert required_ratio_from_overhang(settings, 5.3) == pytest.approx(0.21)


def test_ladder_overhang_bonus_disabled_keeps_standard_ratio() -> None:
    settings = LightExposureSettings(overhang_bonus_enabled=False)

    assert required_ratio_from_overhang(settings, 0.0) == pytest.approx(0.12)
    assert required_ratio_from_overhang(settings, 1.6) == pytest.approx(0.12)
    assert required_ratio_from_overhang(settings, 5.3) == pytest.approx(0.12)


def test_ladder_room_depth_extra_bins_started_intervals() -> None:
    settings = LightExposureSettings()

    assert room_depth_extra(settings, 5.0) == 0.0
    # Any positive remainder starts the next interval (Java 0.9999 binning).
    assert room_depth_extra(settings, 5.5) == pytest.approx(0.01)
    assert room_depth_extra(settings, 6.0) == pytest.approx(0.01)
    assert room_depth_extra(settings, 6.0002) == pytest.approx(0.02)


def test_ladder_room_depth_increase_disabled_adds_nothing() -> None:
    settings = LightExposureSettings(room_depth_increase_enabled=False)

    assert room_depth_extra(settings, 5.0) == 0.0
    assert room_depth_extra(settings, 6.0) == 0.0
    assert room_depth_extra(settings, 7.0002) == 0.0


def test_ladder_level_for_combines_overhang_and_depth() -> None:
    settings = LightExposureSettings()

    assert level_for(settings, 3.5, 6.0) == pytest.approx(0.18)
    assert level_for(settings, 0.0, 4.9) == pytest.approx(0.12)


def test_settings_drop_legacy_overhang_ratio1() -> None:
    """Pre-existing workflows carrying the removed ratio 1 still load."""
    settings = LightExposureSettings.model_validate(
        {"overhang_ratio1": 0.125, "required_ratio": 0.2}
    )

    assert settings.required_ratio == pytest.approx(0.2)


# --- sweep angles and light directions ---------------------------------------------


def test_sweep_angles_default_ascend_by_absolute_angle() -> None:
    angles = sweep_angles(LightExposureSettings())

    assert angles[:5] == [0.0, -1.0, 1.0, -2.0, 2.0]
    assert angles[-2:] == [-30.0, 30.0]
    assert len(angles) == 61


def test_sweep_angles_step_not_dividing_range() -> None:
    settings = LightExposureSettings(horizontal_angle=10.0, angle_step=3.0)

    assert sweep_angles(settings) == [0.0, -3.0, 3.0, -6.0, 6.0, -9.0, 9.0]


def test_light_directions_horizontal_cap_uses_cap_normal() -> None:
    cap = trimesh.Trimesh(
        vertices=[[-1, -1, 3], [1, -1, 3], [1, 1, 3], [-1, 1, 3]],
        faces=[[0, 1, 2], [0, 2, 3]],
        process=False,
    )
    plane = _plane_of(cap, [0, 0, 1.5])

    directions = light_directions(plane, LightExposureSettings())

    assert len(directions) == 1
    angle, direction = directions[0]
    assert angle == 0.0
    assert np.allclose(direction, plane.normal, atol=1e-9)
    assert np.allclose(direction, [0.0, 0.0, 1.0])


def test_light_directions_near_horizontal_cap_uses_cap_normal() -> None:
    """A horizontal cap's light direction is its own dominant normal (the
    opening-surface perpendicular), not the world +Z axis."""
    normal = [0.02, 0.0, 0.9998]
    cap, centroid = _tilted_cap(normal)
    plane = _plane_of(cap, centroid)

    assert abs(float(plane.normal[2])) >= 0.999
    directions = light_directions(plane, LightExposureSettings())

    assert len(directions) == 1
    assert directions[0][0] == 0.0
    assert np.allclose(directions[0][1], plane.normal, atol=1e-9)
    assert not np.allclose(directions[0][1], [0.0, 0.0, 1.0])


def test_light_directions_tilted_cap_stays_at_vertical_angle_elevation() -> None:
    """Skylight regression: a tilted cap (25-degree-pitch roof, normal 65
    degrees above the XY plane) keeps every light direction at exactly
    vertical_angle elevation above the global XY plane — 45 degrees, not the
    cap elevation plus 45."""
    normal = [0.0, -math.sin(math.radians(25.0)), math.cos(math.radians(25.0))]
    cap, centroid = _tilted_cap(normal)
    plane = _plane_of(cap, centroid)

    directions = light_directions(
        plane, LightExposureSettings(vertical_angle=45.0, angle_step=30.0)
    )

    assert [angle for angle, _ in directions] == [0.0, -30.0, 30.0]
    for _, direction in directions:
        assert direction[2] == pytest.approx(math.sqrt(0.5), abs=1e-9)
        assert np.linalg.norm(direction) == pytest.approx(1.0, abs=1e-9)
    # The straight direction anchors on the cap normal's horizontal azimuth.
    assert np.allclose(
        directions[0][1], [0.0, -math.sqrt(0.5), math.sqrt(0.5)], atol=1e-9
    )


def test_light_directions_vertical_cap_tilts_up_from_normal() -> None:
    cap = trimesh.Trimesh(
        vertices=[[1, 0, 0], [3, 0, 0], [3, 0, 2], [1, 0, 2]],
        faces=[[0, 1, 2], [0, 2, 3]],
        process=False,
    )
    plane = _plane_of(cap, [2, 5, 1])

    directions = light_directions(
        plane, LightExposureSettings(vertical_angle=45.0, angle_step=30.0)
    )

    assert [angle for angle, _ in directions] == [0.0, -30.0, 30.0]
    expected = np.array([0.0, -np.sqrt(0.5), np.sqrt(0.5)])
    assert np.allclose(directions[0][1], expected, atol=1e-9)


# --- cap plane ---------------------------------------------------------------------


def test_cap_plane_normal_points_away_from_space() -> None:
    cap = trimesh.Trimesh(
        vertices=[[-1, -1, 3], [1, -1, 3], [1, 1, 3], [-1, 1, 3]],
        faces=[[0, 1, 2], [0, 2, 3]],
        process=False,
    )

    plane = _plane_of(cap, [0, 0, 1.5])

    assert np.allclose(plane.normal, [0.0, 0.0, 1.0])
    assert plane.area == pytest.approx(4.0)
    assert plane.vertical is False


def test_cap_plane_normal_independent_of_winding() -> None:
    flipped = trimesh.Trimesh(
        vertices=[[-1, -1, 3], [1, -1, 3], [1, 1, 3], [-1, 1, 3]],
        faces=[[0, 2, 1], [0, 3, 2]],
        process=False,
    )

    plane = _plane_of(flipped, [0, 0, 1.5])

    assert np.allclose(plane.normal, [0.0, 0.0, 1.0])


def test_cap_plane_vertical_cap_in_wall_plane() -> None:
    cap = trimesh.Trimesh(
        vertices=[[1, 0, 0], [3, 0, 0], [3, 0, 2], [1, 0, 2]],
        faces=[[0, 1, 2], [0, 2, 3]],
        process=False,
    )

    plane = _plane_of(cap, [2, 5, 1])

    assert np.allclose(plane.normal, [0.0, -1.0, 0.0])
    assert plane.vertical is True


def test_cap_plane_selected_surface_decides_when_centroid_on_plane() -> None:
    cap = trimesh.Trimesh(
        vertices=[[-1, -1, 3], [1, -1, 3], [1, 1, 3], [-1, 1, 3]],
        faces=[[0, 1, 2], [0, 2, 3]],
        process=False,
    )

    front = cap_plane(cap, None, "front")
    back = cap_plane(cap, None, "back")

    assert np.allclose(front.normal, [0.0, 0.0, -1.0])
    assert np.allclose(back.normal, [0.0, 0.0, 1.0])


def test_cap_plane_degenerate_cap_raises() -> None:
    line_cap = trimesh.Trimesh(
        vertices=[[0, 0, 0], [1, 0, 0], [2, 0, 0]],
        faces=[[0, 1, 2]],
        process=False,
    )

    with pytest.raises(Exception, match="no faces with positive area"):
        _plane_of(line_cap, [0.5, 1.0, 0.0])


def test_cap_plane_empty_cap_raises() -> None:
    empty = trimesh.Trimesh(vertices=[], faces=[], process=False)

    with pytest.raises(Exception, match="no faces"):
        _plane_of(empty, None)


# --- opening exposure --------------------------------------------------------------


def _horizontal_cap(z: float = 1.0) -> trimesh.Trimesh:
    return trimesh.Trimesh(
        vertices=[[-1, -1, z], [1, -1, z], [1, 1, z], [-1, 1, z]],
        faces=[[0, 1, 2], [0, 2, 3]],
        process=False,
    )


def test_opening_exposure_no_obstacles_full_area() -> None:
    plane = _plane_of(_horizontal_cap(), [0, 0, 0])

    exposure = opening_exposure(LightExposureSettings(), plane, [], 0.0)

    assert exposure.clear_area == pytest.approx(4.0)
    assert list(exposure.levels) == [pytest.approx(0.12)]
    best = exposure.levels[0.12]
    assert best.visible_area == pytest.approx(4.0)
    assert best.angle == 0.0
    assert best.overhang == 0.0
    assert exposure.errors == []


def test_opening_exposure_overhang_obstacle_raises_level() -> None:
    # Vertical window (light domes skip the overhang check): a slab hangs 2 m
    # above the window top and projects 4 m past the facade.
    cap, centroid = _tilted_cap([0, -1, 0], 3.0)
    plane = _plane_of(cap, centroid)
    obstacle = Obstacle(
        reference=_ref(50),
        mesh=_box([0, -5, 3.5], [4, 4, 1]),
        counts_as_overhang=True,
    )

    exposure = opening_exposure(LightExposureSettings(), plane, [obstacle], 0.0)

    # The projected slab is 4 m past bound 2, so one started extra step starts:
    # 0.15 + 0.02 = level 0.17. It sits beyond the 2 m clear-view prism (normal
    # [0,-1,0], clear view is horizontal), so the straight view stays free; only
    # the 75 m light prisms catch it and raise the ladder, shadowing most of the
    # cap at the darkest angle.
    best = exposure.levels[0.17]
    assert best.overhang == pytest.approx(4.0)
    assert best.visible_area == pytest.approx(1.0, abs=1e-5)
    assert exposure.clear_area == pytest.approx(4.0)


def test_opening_exposure_light_dome_skips_overhang_ladder() -> None:
    """A horizontal light dome never raises the overhang ladder (OIB 3.9.1.3)."""
    plane = _plane_of(_horizontal_cap(z=1.0), [0, 0, 0])
    obstacle = Obstacle(
        reference=_ref(50),
        mesh=_box([0, 0, 4.0], [4, 4, 1]),
        counts_as_overhang=True,
    )

    exposure = opening_exposure(LightExposureSettings(), plane, [obstacle], 0.0)

    # The light dome skips the overhang check, so a slab directly above it leaves
    # the ladder at the base level even though the light prisms still catch it.
    assert list(exposure.levels) == [pytest.approx(0.12)]
    assert exposure.levels[0.12].overhang == pytest.approx(0.0)


def test_xy_footprint_preserves_concave_geometry() -> None:
    """The plan-view footprint is a triangle union, never a convex hull.

    A concave element (an L-shaped slab) must keep its notch; the convex hull
    would fill it and over-estimate the footprint, hence the overhang reach.
    This guards the reference's ``getFootprintOfTriangleMesh`` behaviour.
    """
    polygon = Polygon([(0, 0), (2, 0), (2, 1), (1, 1), (1, 2), (0, 2)])
    mesh = trimesh.creation.extrude_polygon(polygon, height=1.0)

    footprint = xy_footprint(mesh)

    assert footprint.area == pytest.approx(polygon.area, abs=1e-6)
    assert polygon.convex_hull.area > footprint.area


def test_opening_exposure_obstructs_but_not_the_ladder() -> None:
    plane = _plane_of(_horizontal_cap(z=1.0), [0, 0, 0])
    obstacle = Obstacle(
        reference=_ref(50),
        # Spans 1.5..2.5 m above the cap: inside the 2 m clear-view prism.
        mesh=_box([0.5, 0.5, 2.0], [1, 1, 1]),
        counts_as_overhang=False,
    )

    exposure = opening_exposure(LightExposureSettings(), plane, [obstacle], 0.0)

    assert list(exposure.levels) == [pytest.approx(0.12)]
    best = exposure.levels[0.12]
    assert best.overhang == 0.0
    # The obstacle shadows a quarter of the cap but never raises the ladder.
    assert 0.0 < best.visible_area < 4.0
    assert exposure.clear_area == pytest.approx(3.0, abs=0.05)


def test_opening_exposure_obstacle_beyond_clear_view_keeps_clear_area() -> None:
    plane = _plane_of(_horizontal_cap(z=1.0), [0, 0, 0])
    obstacle = Obstacle(
        reference=_ref(50),
        mesh=_box([0, 0, 10.0], [4, 4, 2]),
        counts_as_overhang=True,
    )

    exposure = opening_exposure(LightExposureSettings(), plane, [obstacle], 0.0)

    # Outside the 2 m clear-view prism the straight view stays free; the angled
    # 75 m prisms still see it, so areas drop below the full cap.
    assert exposure.clear_area == pytest.approx(4.0)
    assert all(entry.visible_area < 4.0 for entry in exposure.levels.values())


def test_opening_exposure_grazing_light_yields_zero_area() -> None:
    cap = trimesh.Trimesh(
        vertices=[[1, 0, 0], [3, 0, 0], [3, 0, 2], [1, 0, 2]],
        faces=[[0, 1, 2], [0, 2, 3]],
        process=False,
    )
    plane = _plane_of(cap, [2, 5, 1])
    settings = LightExposureSettings(vertical_angle=90.0)

    exposure = opening_exposure(settings, plane, [], 0.0)

    assert list(exposure.levels) == [pytest.approx(0.12)]
    assert exposure.levels[0.12] == AngleExposure(
        angle=0.0, visible_area=0.0, overhang=0.0
    )


def test_opening_exposure_room_depth_extra_raises_level() -> None:
    plane = _plane_of(_horizontal_cap(), [0, 0, 0])

    exposure = opening_exposure(LightExposureSettings(), plane, [], 6.0)

    assert list(exposure.levels) == [pytest.approx(0.13)]
    assert exposure.levels[0.13].visible_area == pytest.approx(4.0)


# --- room depth --------------------------------------------------------------------


def test_room_depth_vertical_cap_casts_into_room() -> None:
    cap = trimesh.Trimesh(
        vertices=[[0, 0, 0], [2, 0, 0], [2, 0, 2], [0, 0, 2]],
        faces=[[0, 1, 2], [0, 2, 3]],
        process=False,
    )
    centroid = np.array([1.0, 2.5, 1.0])
    plane = cap_plane(cap, centroid, None)
    room = _room(Polygon([(-1, 0), (3, 0), (3, 5), (-1, 5)]), 20.0)

    assert room_depth(plane, cap, room, centroid) == pytest.approx(5.0)


def test_room_depth_tilted_cap_max_over_outline_edges() -> None:
    tilted = trimesh.Trimesh(
        vertices=[[0.5, 1, 1], [1.5, 1, 1], [1.5, 3, 3], [0.5, 3, 3]],
        faces=[[0, 1, 2], [0, 2, 3]],
        process=False,
    )
    plane = _plane_of(tilted, [1.0, 2.0, 0.0])
    room = _room(Polygon([(0, 0), (2, 0), (2, 4), (0, 4)]), 8.0)

    # Outward from the y=1 edge the footprint reaches 1 m; from y=3 also 1 m;
    # from the x edges only 0.5 m.
    assert room_depth(plane, tilted, room, None) == pytest.approx(1.0)


def test_room_depth_missing_footprint_contributes_nothing() -> None:
    cap = trimesh.Trimesh(
        vertices=[[0, 0, 0], [2, 0, 0], [2, 0, 2], [0, 0, 2]],
        faces=[[0, 1, 2], [0, 2, 3]],
        process=False,
    )
    centroid = np.array([1.0, 2.5, 1.0])
    plane = cap_plane(cap, centroid, None)
    incomplete = Room(spaces=[], footprint=None, floor_area=0.0, complete=False)

    assert room_depth(plane, cap, incomplete, centroid) == 0.0


def test_room_depth_casts_missing_the_room_report_miss_distance() -> None:
    cap = trimesh.Trimesh(
        vertices=[[0, 0, 0], [2, 0, 0], [2, 0, 2], [0, 0, 2]],
        faces=[[0, 1, 2], [0, 2, 3]],
        process=False,
    )
    centroid = np.array([1.0, 2.5, 1.0])
    plane = cap_plane(cap, centroid, None)
    far_away = _room(Polygon([(10, 10), (12, 10), (12, 12), (10, 12)]), 4.0)

    assert room_depth(plane, cap, far_away, centroid) == DEPTH_MISS


# --- room merging ------------------------------------------------------------------


class _FakeEntity:
    """Minimal ifcopenshell-like entity for the boundary-plane fakes."""

    def __init__(self, entity_type: str, express_id: int, **attrs: Any) -> None:
        self._type = entity_type
        self._id = express_id
        for name, value in attrs.items():
            setattr(self, name, value)

    def is_a(self, name: str) -> bool:
        return name == self._type

    def id(self) -> int:
        return self._id


class _FakeModel:
    """A model that only answers IfcRelSpaceBoundary queries."""

    def __init__(self, rels: list[Any]) -> None:
        self._rels = rels

    def by_type(self, name: str) -> list[Any]:
        return list(self._rels) if name == "IfcRelSpaceBoundary" else []


def _boundary_rel(space_id: int, x: float) -> _FakeEntity:
    """An element-less boundary on the wall plane y = 0 at (x, 0, 0)."""
    return _element_rel(space_id, x, None)


def _element_rel(space_id: int, x: float, element: Any) -> _FakeEntity:
    """A boundary on the wall plane y = 0 at (x, 0, 0), bound to ``element``."""
    direction = _FakeEntity("IfcDirection", 0, DirectionRatios=[0.0, 1.0, 0.0])
    location = _FakeEntity("IfcCartesianPoint", 0, Coordinates=[x, 0.0, 0.0])
    position = _FakeEntity("IfcAxis2Placement3D", 0, Location=location, Axis=direction)
    plane = _FakeEntity("IfcPlane", 0, Position=position)
    connection = _FakeEntity(
        "IfcConnectionSurfaceGeometry", 0, SurfaceOnRelatingElement=plane
    )
    space = _FakeEntity("IfcSpace", space_id, ObjectPlacement=None)
    return _FakeEntity(
        "IfcRelSpaceBoundary",
        0,
        RelatedBuildingElement=element,
        RelatingSpace=space,
        ConnectionGeometry=connection,
    )


def _virtual_rel(space_id: int, virtual_id: int, x: float) -> _FakeEntity:
    """A boundary to an ``IfcVirtualElement`` (an open interior connection)."""
    return _element_rel(space_id, x, _FakeEntity("IfcVirtualElement", virtual_id))


def _wall_rel(space_id: int, wall_id: int, x: float) -> _FakeEntity:
    """A boundary to a real ``IfcWall`` (a closed boundary)."""
    return _element_rel(space_id, x, _FakeEntity("IfcWall", wall_id))


def test_merge_rooms_overlapping_volumes_merge() -> None:
    context = _context()
    _cache_box(context, 100, [0, 0, 0], [2, 2, 2])
    _cache_box(context, 101, [1, 0, 0], [2, 2, 2])

    rooms = merge_rooms(context, [_ref(100), _ref(101)])

    assert len(rooms) == 1
    assert sorted(rooms[0].references) == [_ref(100), _ref(101)]
    assert rooms[0].complete is True
    assert rooms[0].floor_area == pytest.approx(6.0)


def test_merge_rooms_disjoint_spaces_stay_separate() -> None:
    context = _context()
    _cache_box(context, 100, [0, 0, 0], [2, 2, 2])
    _cache_box(context, 101, [10, 10, 0], [2, 2, 2])

    rooms = merge_rooms(context, [_ref(100), _ref(101)])

    assert len(rooms) == 2
    assert all(room.complete for room in rooms)
    assert all(room.floor_area == pytest.approx(4.0) for room in rooms)


def test_merge_rooms_stacked_spaces_stay_separate() -> None:
    context = _context()
    _cache_box(context, 100, [0, 0, 0.5], [2, 2, 1])
    _cache_box(context, 101, [0, 0, 5.5], [2, 2, 1])

    rooms = merge_rooms(context, [_ref(100), _ref(101)])

    assert len(rooms) == 2


def test_merge_rooms_unresolvable_space_is_incomplete() -> None:
    context = _context()

    rooms = merge_rooms(context, [_ref(999)])

    assert len(rooms) == 1
    assert rooms[0].complete is False
    assert rooms[0].floor_area == 0.0


def test_merge_rooms_virtual_boundary_merges_adjacent_spaces() -> None:
    rels = [_boundary_rel(100, 0.5), _boundary_rel(101, 0.6)]
    context = _context({"main": cast(Any, _FakeModel(rels))})
    # Face-touching boxes on both sides of the y = 0 wall plane: no volume
    # overlap, so only the shared element-less boundary merges them.
    _cache_box(context, 100, [0, -1, 0], [2, 2, 2])
    _cache_box(context, 101, [0, 1, 0], [2, 2, 2])

    rooms = merge_rooms(context, [_ref(100), _ref(101)])

    assert len(rooms) == 1
    assert rooms[0].complete is True
    assert rooms[0].floor_area == pytest.approx(8.0)


def test_merge_rooms_boundary_origins_apart_stay_separate() -> None:
    rels = [_boundary_rel(100, 0.5), _boundary_rel(101, 5.5)]
    context = _context({"main": cast(Any, _FakeModel(rels))})
    _cache_box(context, 100, [0, -1, 0], [2, 2, 2])
    _cache_box(context, 101, [0, 1, 0], [2, 2, 2])

    rooms = merge_rooms(context, [_ref(100), _ref(101)])

    assert len(rooms) == 2


def test_merge_rooms_space_entry_carries_bounds_and_centroid() -> None:
    context = _context()
    _cache_box(context, 100, [3, 4, 1], [2, 2, 2])

    (room,) = merge_rooms(context, [_ref(100)])
    entry = room.spaces[0]

    assert entry.mesh is not None
    assert entry.bottom == pytest.approx(0.0)
    assert entry.top == pytest.approx(2.0)
    assert entry.centroid is not None
    assert np.allclose(entry.centroid, [3, 4, 1])


def test_merge_rooms_shared_virtual_element_merges_adjacent_spaces() -> None:
    """Bug 1: an ``IfcVirtualElement`` boundary is open — not skipped.

    Two face-touching spaces (no volume overlap) bound the same virtual
    element; the shared virtual element merges them even though the boundary
    carries a related element.
    """
    rels = [_virtual_rel(100, 500, 0.5), _virtual_rel(101, 500, 0.6)]
    context = _context({"main": cast(Any, _FakeModel(rels))})
    _cache_box(context, 100, [0, -1, 0], [2, 2, 2])
    _cache_box(context, 101, [0, 1, 0], [2, 2, 2])

    rooms = merge_rooms(context, [_ref(100), _ref(101)])

    assert len(rooms) == 1
    assert rooms[0].complete is True
    assert rooms[0].floor_area == pytest.approx(8.0)


def test_merge_rooms_windowless_connector_joins_by_bfs() -> None:
    """Bug 2: a windowless connector (not a seed) is pulled in through open boundaries.

    A (100) and C (102) are the opening-bearing seeds; B (101) is a windowless
    connector between them. BFS from the seeds must reach B through the shared
    virtual elements, so all three form one room.
    """
    rels = [
        _virtual_rel(100, 500, 0.5),  # A <-> B
        _virtual_rel(101, 500, 0.6),
        _virtual_rel(101, 501, 2.5),  # B <-> C
        _virtual_rel(102, 501, 2.6),
    ]
    context = _context({"main": cast(Any, _FakeModel(rels))})
    _cache_box(context, 100, [0, -1, 0], [2, 2, 2])
    _cache_box(context, 101, [0, 1, 0], [2, 2, 2])
    _cache_box(context, 102, [0, 3, 0], [2, 2, 2])

    rooms = merge_rooms(context, [_ref(100), _ref(102)])

    assert len(rooms) == 1
    assert sorted(int(s.reference.rsplit(":", 1)[-1]) for s in rooms[0].spaces) == [
        100,
        101,
        102,
    ]
    assert rooms[0].complete is True


def test_merge_rooms_disconnected_open_clusters_stay_separate() -> None:
    """Two open-boundary clusters with no connection stay two rooms."""
    rels = [
        _virtual_rel(100, 500, 0.5),
        _virtual_rel(101, 500, 0.6),
        _virtual_rel(200, 600, 0.5),
        _virtual_rel(201, 600, 0.6),
    ]
    context = _context({"main": cast(Any, _FakeModel(rels))})
    _cache_box(context, 100, [0, -1, 0], [2, 2, 2])
    _cache_box(context, 101, [0, 1, 0], [2, 2, 2])
    _cache_box(context, 200, [10, -1, 0], [2, 2, 2])
    _cache_box(context, 201, [10, 1, 0], [2, 2, 2])

    rooms = merge_rooms(context, [_ref(100), _ref(101), _ref(200), _ref(201)])

    assert sorted(len(room.spaces) for room in rooms) == [2, 2]
    assert sorted(
        sorted(int(s.reference.rsplit(":", 1)[-1]) for s in room.spaces)
        for room in rooms
    ) == [[100, 101], [200, 201]]


def test_merge_rooms_real_wall_boundary_does_not_merge() -> None:
    """A boundary to a real building element (a wall) is closed: never merges."""
    rels = [_wall_rel(100, 700, 0.5), _wall_rel(101, 700, 0.6)]
    context = _context({"main": cast(Any, _FakeModel(rels))})
    _cache_box(context, 100, [0, -1, 0], [2, 2, 2])
    _cache_box(context, 101, [0, 1, 0], [2, 2, 2])

    rooms = merge_rooms(context, [_ref(100), _ref(101)])

    assert len(rooms) == 2


# --- summary helpers ----------------------------------------------------------------


def test_summary_elevation_of_unit_directions() -> None:
    up = np.array([0.0, 0.0, 1.0])
    across = np.array([1.0, 0.0, 0.0])
    diagonal = np.array([1.0, 0.0, 1.0]) / np.sqrt(2.0)

    assert elevation(up) == pytest.approx(90.0)
    assert elevation(across) == pytest.approx(0.0)
    assert elevation(diagonal) == pytest.approx(45.0)


def _exposure(levels: dict[float, float]) -> OpeningExposure:
    """A minimal exposure carrying level → visible area pairs."""
    return OpeningExposure(
        clear_area=1.0,
        errors=[],
        levels={
            level: AngleExposure(angle=0.0, visible_area=area, overhang=0.0)
            for level, area in levels.items()
        },
    )


def _contribution(
    express_id: int,
    levels: dict[float, float],
    depth: float = 5.0,
) -> Contribution:
    """A minimal contribution for room-check tests."""
    return Contribution(
        reference=_ref(express_id),
        exposure=_exposure(levels),
        depth=depth,
        best_level=min(levels),
    )


def test_summary_deciding_depth_is_max_over_used() -> None:
    contributions = [
        _contribution(1, {0.10: 3.0}, depth=6.0),
        _contribution(2, {0.12: 2.0}, depth=4.0),
    ]

    # The deepest used opening decides the room depth.
    assert deciding_depth([contributions[0]], contributions) == pytest.approx(6.0)
    assert deciding_depth([contributions[1]], contributions) == pytest.approx(4.0)
    assert deciding_depth(contributions, contributions) == pytest.approx(6.0)


def test_summary_deciding_depth_fallbacks() -> None:
    contributions = [
        _contribution(1, {0.10: 3.0}, depth=5.0),
        _contribution(2, {0.12: 1.0}, depth=3.0),
    ]

    # Without a used set (floor area not determinable) the max depth wins.
    assert deciding_depth([], contributions) == pytest.approx(5.0)
    assert deciding_depth([], []) is None


# --- room check (greedy used set) ---------------------------------------------------


def test_roomcheck_stops_at_the_smallest_passing_prefix() -> None:
    contributions = [
        _contribution(1, {0.12: 2.0, 0.15: 2.5}, depth=6.0),
        _contribution(2, {0.12: 0.5}, depth=4.0),
    ]

    check = check_room(contributions, floor_area=10.0)

    assert check.passed is True
    assert check.level == pytest.approx(0.12)
    assert check.exposed_area == pytest.approx(2.0)
    assert check.ratio == pytest.approx(0.2)
    assert [(used.index, used.level) for used in check.used] == [(0, 0.12)]


def test_roomcheck_orders_contributors_by_level_then_area() -> None:
    contributions = [
        _contribution(1, {0.12: 2.0}, depth=6.0),
        _contribution(2, {0.12: 0.8}, depth=4.0),
        _contribution(3, {0.12: 5.0}, depth=3.0),
    ]

    check = check_room(contributions, floor_area=20.0)

    # Sorted (contributing level asc, area desc): the biggest area alone
    # reaches 0.12 * 20 = 2.4.
    assert check.passed is True
    assert check.level == pytest.approx(0.12)
    assert [used.index for used in check.used] == [2]
    assert check.exposed_area == pytest.approx(5.0)


def test_roomcheck_used_level_is_the_contributing_entry_level() -> None:
    # At walk level 0.12 opening 1's best entry at or below is its 0.10 one;
    # the pass is carried by opening 2's 0.12 entry (the last added).
    contributions = [
        _contribution(1, {0.10: 3.0, 0.12: 1.0}, depth=5.0),
        _contribution(2, {0.12: 2.0}, depth=4.0),
    ]

    check = check_room(contributions, floor_area=32.0)

    assert check.passed is True
    assert check.level == pytest.approx(0.12)
    assert [(used.index, used.level) for used in check.used] == [(0, 0.10), (1, 0.12)]
    assert check.exposed_area == pytest.approx(5.0)


def test_roomcheck_skips_zero_area_entries() -> None:
    contributions = [
        _contribution(1, {0.12: 0.0, 0.14: 2.0}, depth=5.0),
        _contribution(2, {0.12: 1.0}, depth=4.0),
    ]

    check = check_room(contributions, floor_area=20.0)

    # The 0.0 entry never contributes; the room passes at 0.14 with both.
    assert check.passed is True
    assert check.level == pytest.approx(0.14)
    assert [(used.index, used.level) for used in check.used] == [(1, 0.12), (0, 0.14)]
    assert check.exposed_area == pytest.approx(3.0)


def test_roomcheck_failed_reports_the_closest_attempt() -> None:
    contributions = [
        _contribution(1, {0.12: 2.0}, depth=5.0),
        _contribution(2, {0.13: 5.0}, depth=4.0),
    ]

    check = check_room(contributions, floor_area=100.0)

    assert check.passed is False
    # Closest attempt: 0.13 (ratio-to-level distance -0.055 beats -0.095).
    assert check.level == pytest.approx(0.13)
    assert check.exposed_area == pytest.approx(7.0)
    assert [used.index for used in check.used] == [0, 1]


def test_roomcheck_forced_openings_lift_the_deciding_level() -> None:
    contributions = [
        _contribution(1, {0.12: 3.0}, depth=5.0),
        _contribution(2, {0.13: 2.0}, depth=4.0),
    ]

    # Without forcing, opening 1 alone passes at 0.12; forcing opening 2
    # makes 0.12 an invalid walk level (it cannot contribute there).
    check = check_room(contributions, floor_area=20.0, forced=frozenset({1}))

    assert check.passed is True
    assert check.level == pytest.approx(0.13)
    assert [(used.index, used.level) for used in check.used] == [(0, 0.12), (1, 0.13)]
    assert check.exposed_area == pytest.approx(5.0)


def test_roomoutcome_escalates_to_the_smallest_own_level_candidate() -> None:
    contributions = [
        _contribution(1, {0.12: 3.0}, depth=5.0),  # used, obstructed
        _contribution(2, {0.14: 2.0}, depth=4.0),
        _contribution(3, {0.13: 1.0}, depth=3.0),
    ]
    calls: list[tuple[int, float]] = []

    def evaluate(index: int, level: float) -> str:
        calls.append((index, level))
        return "passed" if index == 2 else "obstructed"

    outcome = room_outcome(contributions, 20.0, 1, evaluate)

    assert outcome.planar_failed is False
    assert outcome.planar_passed == 1
    # Round 0 evaluated opening 1 at 0.12; the candidate with the smallest
    # own level (opening 3 at 0.13, before opening 2 at 0.14) joined next.
    assert calls == [(0, 0.12), (2, 0.13)]
    assert [(used.index, used.level) for used in outcome.check.used] == [
        (0, 0.12),
        (2, 0.13),
    ]
    assert outcome.check.exposed_area == pytest.approx(4.0)


def test_roomoutcome_statuses_are_sticky_across_rounds() -> None:
    contributions = [
        _contribution(1, {0.13: 3.0, 0.14: 3.5}, depth=5.0),
        _contribution(2, {0.14: 2.0}, depth=4.0),
    ]
    calls: list[tuple[int, float]] = []

    def evaluate(index: int, level: float) -> str:
        calls.append((index, level))
        return "passed" if index == 1 else "obstructed"

    outcome = room_outcome(contributions, 20.0, 1, evaluate)

    assert outcome.planar_failed is False
    # The redone round uses opening 1's 0.14 entry (not its round-0 0.13
    # one), but its status stays from round 0 — no second evaluation.
    assert calls == [(0, 0.13), (1, 0.14)]
    assert [(used.index, used.level) for used in outcome.check.used] == [
        (0, 0.14),
        (1, 0.14),
    ]


def test_roomoutcome_discards_rounds_whose_redone_check_fails() -> None:
    contributions = [
        _contribution(1, {0.12: 3.0}, depth=5.0),  # used round 0, obstructed
        _contribution(2, {0.14: 0.1}, depth=4.0),  # own level 0.14: too small
        _contribution(3, {0.16: 0.5}, depth=3.0),  # own level 0.16: too small
    ]
    calls: list[int] = []

    def evaluate(index: int, level: float) -> str:
        calls.append(index)
        return "obstructed"

    outcome = room_outcome(contributions, 25.0, 1, evaluate)

    assert outcome.planar_failed is True
    assert outcome.planar_passed == 0
    # Both candidates' redone checks failed (their levels outrun the room), so
    # neither was evaluated; the round-0 outcome stands.
    assert calls == [0]
    assert outcome.check.level == pytest.approx(0.12)
    assert [(used.index, used.level) for used in outcome.check.used] == [(0, 0.12)]


def test_roomoutcome_ratio_failed_room_stays_failed() -> None:
    """Forcing only restricts the pass, so no redone round rescues a failed
    ratio check; the candidates are exhausted and round 0 is reported."""
    contributions = [
        _contribution(1, {0.12: 1.0}, depth=5.0),
        _contribution(2, {0.14: 1.0}, depth=4.0),
    ]

    outcome = room_outcome(contributions, 100.0, 1, lambda index, level: "obstructed")

    assert outcome.check.passed is False
    assert outcome.check.level == pytest.approx(0.12)
    assert outcome.check.exposed_area == pytest.approx(1.0)
    assert outcome.planar_passed == 0
    assert outcome.planar_failed is True


def test_roomoutcome_planar_disabled_runs_round_zero_only() -> None:
    contributions = [_contribution(1, {0.12: 3.0}, depth=5.0)]

    outcome = room_outcome(contributions, 20.0, 0, lambda index, level: "passed")

    assert outcome.check.passed is True
    assert outcome.planar_required == 0
    assert outcome.planar_passed == 0
    assert outcome.planar_failed is False


# --- planar clear view --------------------------------------------------------------


def _vertical_window_cap(
    z0: float = 0.0, height: float = 2.0, width: float = 2.0
) -> trimesh.Trimesh:
    """A vertical window cap in the y = 0 plane, x- and z-aligned."""
    return trimesh.Trimesh(
        vertices=[
            [-width / 2, 0.0, z0],
            [width / 2, 0.0, z0],
            [width / 2, 0.0, z0 + height],
            [-width / 2, 0.0, z0 + height],
        ],
        faces=[[0, 1, 2], [0, 2, 3]],
        process=False,
    )


def _planar_contribution(
    cap: trimesh.Trimesh,
    plane: CapPlane,
    obstacles: tuple[Obstacle, ...] = (),
    space_ref: str | None = None,
) -> Contribution:
    """A contribution whose 0.12-level entry exposes the full cap outline."""
    return Contribution(
        reference=_ref(1),
        exposure=OpeningExposure(
            clear_area=plane.outline.area,
            errors=[],
            levels={
                0.12: AngleExposure(
                    angle=0.0,
                    visible_area=plane.outline.area,
                    overhang=0.0,
                    visible=plane.outline,
                )
            },
        ),
        depth=5.0,
        best_level=0.12,
        plane=plane,
        obstacles=obstacles,
        window_xy=window_outline(cap),
        space_ref=space_ref or _ref(100),
    )


def _sink(errors: list[tuple[str, str]]):
    def add_error(reference: str, error: str) -> None:
        errors.append((reference, error))

    return add_error


def test_polygons_from_geometry_drops_hairline_fragments() -> None:
    """Sub-tolerance disconnected fragments never reach extrusions or exports.

    Shadow-boundary intersections can leave hairline leftovers (opening 1442 on
    the real model: a ~1 µm wide, 2.9e-07 m² fragment next to the real exposed
    polygon); those must not be extruded into degenerate sight-slab solids.
    """
    real = Polygon([(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)])
    hairline = Polygon([(2.0, 0.0), (3.0, 0.0), (3.0, 1e-07), (2.0, 1e-07)])

    assert hairline.area < 1e-6
    kept = polygons_from_geometry(MultiPolygon([real, hairline]))
    assert len(kept) == 1
    assert kept[0].equals(real)
    assert polygons_from_geometry(hairline) == []
    assert polygons_from_geometry(MultiPolygon([hairline, Polygon()])) == []
    assert polygons_from_geometry(None) == []


def test_planar_z_extent_follows_the_cap_frame() -> None:
    cap = _vertical_window_cap()
    plane = _plane_of(cap, [0.0, -0.5, 1.0])

    extent = z_extent(plane, plane.outline)

    assert extent == pytest.approx((0.0, 2.0))


def test_planar_sight_band_is_a_thin_strip_on_a_vertical_cap() -> None:
    cap = _vertical_window_cap()
    plane = _plane_of(cap, [0.0, -0.5, 1.0])

    band = sight_band(plane, plane.outline, height=1.2)

    # A 1 cm strip at z = 1.2 over the 2 m cap width.
    assert band is not None
    assert band.area == pytest.approx(2.0 * 0.01, rel=1e-6)
    assert z_extent(plane, band) == pytest.approx((1.2, 1.21))


def test_planar_dome_is_unsuitable() -> None:
    cap, centroid = _tilted_cap(normal=[0.0, 0.0, 1.0])
    plane = _plane_of(cap, centroid)
    contribution = _planar_contribution(cap, plane)
    errors: list[tuple[str, str]] = []

    result = planar_check(
        LightExposureSettings(), contribution, 0.12, 0.0, _sink(errors)
    )

    assert result.status == "unsuitable"
    assert result.slab is None
    assert errors == []


def test_planar_sight_height_above_the_cap_is_wrong_elevation() -> None:
    cap = _vertical_window_cap()
    plane = _plane_of(cap, [0.0, -0.5, 1.0])
    contribution = _planar_contribution(cap, plane)
    errors: list[tuple[str, str]] = []

    result = planar_check(
        LightExposureSettings(planar_clear_view_height=2.5),
        contribution,
        0.12,
        0.0,
        _sink(errors),
    )

    assert result.status == "wrong_elevation"
    assert result.slab is None
    assert errors == []


def test_planar_transom_window_is_wrong_elevation() -> None:
    cap = _vertical_window_cap(z0=1.5, height=1.0)
    plane = _plane_of(cap, [0.0, -0.5, 2.0])
    contribution = _planar_contribution(cap, plane)
    errors: list[tuple[str, str]] = []

    result = planar_check(
        LightExposureSettings(), contribution, 0.12, 0.0, _sink(errors)
    )

    assert result.status == "wrong_elevation"
    assert result.slab is None


def test_planar_zero_exposure_at_the_used_level_is_obstructed() -> None:
    cap = _vertical_window_cap()
    plane = _plane_of(cap, [0.0, -0.5, 1.0])
    contribution = _planar_contribution(cap, plane)
    contribution.exposure.levels[0.12] = AngleExposure(
        angle=0.0, visible_area=0.0, overhang=0.0
    )
    errors: list[tuple[str, str]] = []

    result = planar_check(
        LightExposureSettings(), contribution, 0.12, 0.0, _sink(errors)
    )

    assert result.status == "obstructed"
    assert result.slab is None
    assert errors == []


def test_planar_clear_window_passes() -> None:
    cap = _vertical_window_cap()
    plane = _plane_of(cap, [0.0, -0.5, 1.0])
    contribution = _planar_contribution(cap, plane)
    errors: list[tuple[str, str]] = []

    result = planar_check(
        LightExposureSettings(), contribution, 0.12, 0.0, _sink(errors)
    )

    assert result.status == "passed"
    assert errors == []
    # Slab volume = band area * extrusion length (2 m * 1 cm * 6 m).
    assert result.slab is not None
    assert result.slab.volume == pytest.approx(2.0 * 0.01 * 6.0, rel=1e-3)


def test_planar_box_at_sight_height_obstructs() -> None:
    cap = _vertical_window_cap()
    plane = _plane_of(cap, [0.0, -0.5, 1.0])
    obstacle = Obstacle(
        reference=_ref(50),
        mesh=_box([0.0, 2.0, 1.25], [3.0, 2.0, 1.0]),
        counts_as_overhang=False,
    )
    contribution = _planar_contribution(cap, plane, obstacles=(obstacle,))
    errors: list[tuple[str, str]] = []

    result = planar_check(
        LightExposureSettings(), contribution, 0.12, 0.0, _sink(errors)
    )

    assert result.status == "obstructed"
    assert errors == []


def test_planar_box_beyond_the_distance_passes() -> None:
    cap = _vertical_window_cap()
    plane = _plane_of(cap, [0.0, -0.5, 1.0])
    obstacle = Obstacle(
        reference=_ref(50),
        mesh=_box([0.0, 7.0, 1.25], [3.0, 1.0, 1.0]),
        counts_as_overhang=False,
    )
    contribution = _planar_contribution(cap, plane, obstacles=(obstacle,))
    errors: list[tuple[str, str]] = []

    result = planar_check(
        LightExposureSettings(), contribution, 0.12, 0.0, _sink(errors)
    )

    assert result.status == "passed"


def test_planar_box_below_the_band_passes() -> None:
    cap = _vertical_window_cap()
    plane = _plane_of(cap, [0.0, -0.5, 1.0])
    obstacle = Obstacle(
        reference=_ref(50),
        mesh=_box([0.0, 2.0, 0.5], [3.0, 2.0, 0.5]),
        counts_as_overhang=False,
    )
    contribution = _planar_contribution(cap, plane, obstacles=(obstacle,))
    errors: list[tuple[str, str]] = []

    result = planar_check(
        LightExposureSettings(), contribution, 0.12, 0.0, _sink(errors)
    )

    assert result.status == "passed"


def _flooring_context(*, via_storey: bool) -> tuple[ExecutionContext, str]:
    """A synthetic model with one FLOORING covering near the window cap."""
    model = ifcopenshell.file()
    space = model.create_entity(
        "IfcSpace", GlobalId="1y$yN$DPH95gqWMb$mqAOV", Name="Room"
    )
    covering = model.create_entity(
        "IfcCovering", GlobalId="2y$yN$DPH95gqWMb$mqAOV", PredefinedType="FLOORING"
    )
    if via_storey:
        storey = model.create_entity(
            "IfcBuildingStorey", GlobalId="3y$yN$DPH95gqWMb$mqAOV", Name="EG"
        )
        aggregates = model.create_entity("IfcRelAggregates")
        aggregates.RelatingObject = storey
        aggregates.RelatedObjects = [space]
        containment = model.create_entity("IfcRelContainedInSpatialStructure")
        containment.RelatingStructure = storey
        containment.RelatedElements = [covering]
    else:
        boundary = model.create_entity("IfcRelSpaceBoundary")
        boundary.RelatingSpace = space
        boundary.RelatedBuildingElement = covering
    context = ExecutionContext(models={"main": cast(Any, model)}, node_outputs={})
    # A floor screed: 4 x 4 m plate, 5 cm thick, top at z = 0.05.
    cache_mesh(
        context, _box([0.0, 0.0, 0.025], [4.0, 4.0, 0.05]), express_id=covering.id()
    )
    return context, _ref(space.id())


def test_floor_resolver_matches_flooring_bounded_to_the_space() -> None:
    context, space_ref = _flooring_context(via_storey=False)
    cap = _vertical_window_cap()
    plane = _plane_of(cap, [0.0, -0.5, 1.0])
    contribution = _planar_contribution(cap, plane, space_ref=space_ref)
    resolver = FloorResolver(context)

    elevation = resolver.elevation(contribution, bottom=0.0, top=3.0)

    assert elevation == pytest.approx(0.05)


def test_floor_resolver_matches_flooring_via_the_storey() -> None:
    context, space_ref = _flooring_context(via_storey=True)
    cap = _vertical_window_cap()
    plane = _plane_of(cap, [0.0, -0.5, 1.0])
    contribution = _planar_contribution(cap, plane, space_ref=space_ref)
    resolver = FloorResolver(context)

    elevation = resolver.elevation(contribution, bottom=0.0, top=3.0)

    assert elevation == pytest.approx(0.05)


def test_floor_resolver_falls_back_to_the_space_bottom() -> None:
    context, _space_ref = _flooring_context(via_storey=False)
    cap = _vertical_window_cap()
    plane = _plane_of(cap, [0.0, -0.5, 1.0])
    # No covering near this cap: it sits far to the side.
    contribution = _planar_contribution(cap, plane, space_ref=_ref(999))
    resolver = FloorResolver(context)

    elevation = resolver.elevation(contribution, bottom=0.3, top=3.0)

    assert elevation == pytest.approx(0.3)


# --- node-level --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("clear_view_distance", 0.0),
        ("clear_view_distance", -1.0),
        ("light_incidence_distance", 0.0),
        ("angle_step", 0.0),
        ("vertical_angle", -1.0),
        ("vertical_angle", 90.5),
        ("horizontal_angle", -5.0),
        ("horizontal_angle", 86.0),
        ("required_ratio", 0.0),
        ("required_ratio", 1.5),
        ("overhang_ratio2", 0.0),
        ("overhang_bound1", 4.0),
        ("overhang_bound2", 1.0),
        ("overhang_ratio2", 0.11),
        ("overhang_extra_distance", 0.0),
        ("overhang_extra_ratio", -0.01),
        ("room_depth_limit", -1.0),
        ("room_depth_interval", 0.0),
        ("room_depth_extra_ratio", -0.001),
        ("planar_clear_view_distance", 0.0),
        ("planar_clear_view_height", -1.0),
        ("planar_min_passed_windows", 0),
    ],
)
def test_node_rejects_invalid_settings(field: str, value: float) -> None:
    payload: dict[str, Any] = {field: value}
    settings = LightExposureSettings(**payload)

    with pytest.raises(ValueError):
        _run(settings, LightExposureInputs(openings=[], obstacles=[]), _context())


def test_node_disabled_bonus_groups_skip_validation() -> None:
    """Overhang/room-depth/planar settings are unchecked while disabled."""
    settings = LightExposureSettings(
        overhang_bonus_enabled=False,
        room_depth_increase_enabled=False,
        planar_clear_view_enabled=False,
        overhang_bound1=10.0,
        overhang_extra_distance=0.0,
        room_depth_interval=0.0,
        planar_clear_view_distance=0.0,
        planar_clear_view_height=-1.0,
        planar_min_passed_windows=0,
    )

    result = _run(settings, LightExposureInputs(openings=[], obstacles=[]), _context())

    assert result.summary_space_count == 0


def test_node_requires_adjacent_space_ref() -> None:
    inputs = LightExposureInputs(openings=[_opening(1, "gen:win", None)], obstacles=[])

    with pytest.raises(ValueError, match="adjacent_space_ref"):
        _run(LightExposureSettings(), inputs, _context())


def test_node_empty_openings_report_zero_counts() -> None:
    result = _run(
        LightExposureSettings(),
        LightExposureInputs(openings=[], obstacles=[]),
        _context(),
    )

    assert result.summary_space_count == 0
    assert result.summary_passed_count == 0
    assert result.summary_failed_count == 0
    assert result.summary_planar_passed_count == 0
    assert result.summary_planar_failed_count == 0
    assert result.elements == []
    assert result.errors == []


def test_node_error_openings_are_reported_and_skipped() -> None:
    inputs = LightExposureInputs(
        openings=[
            _opening(1, None, _ref(100), error="retrieval failed"),
            _opening(2, None, _ref(100)),
        ],
        obstacles=[],
    )

    result = _run(LightExposureSettings(), inputs, _context())

    assert [entry.reference for entry in result.errors] == [_ref(1), _ref(2)]
    assert result.errors[0].error == "retrieval failed"
    assert result.errors[1].error == "no opening surface geometry"
    assert result.elements == []


def test_node_missing_cap_geometry_reports_error() -> None:
    context = _context()
    space_ref = _cache_box(context, 200, [0, 0, 1.5], [8, 5, 3])
    inputs = LightExposureInputs(
        openings=[_opening(1, "gen:gone", space_ref)], obstacles=[]
    )

    result = _run(LightExposureSettings(), inputs, context)

    assert [entry.error for entry in result.errors] == [
        "cap geometry not found in the cache"
    ]
    assert result.elements == []


def test_node_unresolvable_space_fails_room_with_missing_check() -> None:
    context = _context()
    cache_mesh(context, _horizontal_cap(z=1.0), object_id="win")
    inputs = LightExposureInputs(
        openings=[_opening(1, "gen:win", _ref(555))], obstacles=[]
    )

    result = _run(LightExposureSettings(), inputs, context)

    assert result.summary_space_count == 1
    assert result.summary_failed_count == 1
    assert result.failed_space_express_ids == [_ref(555)]
    assert result.summary_planar_failed_count == 1
    check = result.elements[0].checks[0]
    assert check.missing is True
    assert check.passed is False
    # The planar check is missing alongside the ratio check.
    planar = result.elements[0].checks[1]
    assert planar.key == "planar_clear_view"
    assert planar.missing is True
    assert planar.passed is False
    # The opening still gets its exposure, with room depth 0.
    assert result.openings[0].exposed_area == pytest.approx(4.0)
    assert result.openings[0].required_ratio == pytest.approx(0.12)
    # Without a check nothing was counted towards one; no planar status.
    assert result.openings[0].used_for_check is False
    assert result.openings[0].planar_clear_view is None


def test_node_room_passes_when_ratio_reached() -> None:
    context = _context()
    space_ref = _cache_box(context, 200, [0, 0, 1.5], [8, 4, 3])
    cache_mesh(context, _horizontal_cap(z=3.0), object_id="win")
    inputs = LightExposureInputs(
        openings=[_opening(1, "gen:win", space_ref, selected="back")],
        obstacles=[],
    )

    result = _run(
        LightExposureSettings(planar_clear_view_enabled=False), inputs, context
    )

    assert result.summary_space_count == 1
    assert result.summary_passed_count == 1
    assert result.passed_space_express_ids == [space_ref]
    assert result.summary_planar_passed_count == 0
    assert result.summary_planar_failed_count == 0
    element = result.elements[0]
    assert element.failed is False
    assert element.floor_area == pytest.approx(32.0)
    assert element.exposed_area == pytest.approx(4.0)
    assert element.ratio == pytest.approx(0.125)
    assert element.required_ratio == pytest.approx(0.12)
    assert len(element.checks) == 1
    assert element.planar_passed_windows is None
    check = element.checks[0]
    assert check.key == "light_exposure_ratio"
    assert check.passed is True
    assert check.expected_value == "12%"
    assert check.actual_value == "12.5%"
    assert check.unit == "%"
    # The single opening's area carried the pass.
    assert result.openings[0].used_for_check is True
    assert result.openings[0].planar_clear_view is None


def test_node_shared_opening_caps_get_distinct_export_keys() -> None:
    """One opening element shared by two spaces emits one cap per space.

    Both caps carry the same express id (the opening element's), so the export
    geometry keys must disambiguate the two instances — a key built from the
    express id alone collides in the geometry cache (real model: openings
    2385/2393/2394/3380/7867 of
    Testmodell-WindowClassificationForExposureRule.ifc each bind two spaces).
    """
    context = _context()
    space_a = _cache_box(context, 200, [0, 0, 1.5], [8, 4, 3])
    space_b = _cache_box(context, 201, [0, 10, 1.5], [8, 4, 3])
    # Two caps of the same opening element 1, one per adjacent space.
    cache_mesh(context, _horizontal_cap(z=3.0), object_id="win_a")
    cap_b = _horizontal_cap(z=3.0)
    cap_b.apply_translation([0.0, 10.0, 0.0])
    cache_mesh(context, cap_b, object_id="win_b")
    inputs = LightExposureInputs(
        openings=[
            _opening(1, "gen:win_a", space_a, selected="back"),
            _opening(1, "gen:win_b", space_b, selected="back"),
        ],
        obstacles=[],
    )

    result = _run(
        LightExposureSettings(planar_clear_view_enabled=False), inputs, context
    )

    # No export soft errors (the pre-fix collision raised ValueError).
    assert result.errors == []
    assert result.summary_space_count == 2
    assert result.summary_passed_count == 2
    assert [opening.express_id for opening in result.openings] == [
        _ref(1),
        _ref(1),
    ]
    # Each cap instance got its own export geometry keys.
    clear = [opening.clear_prism_key for opening in result.openings]
    light = [opening.light_prism_key for opening in result.openings]
    assert all(key is not None for key in clear)
    assert all(key is not None for key in light)
    assert clear[0] != clear[1]
    assert light[0] != light[1]
    for key in (clear[0], clear[1]):
        resolve_mesh(context, cast(str, key))


def test_node_room_fails_when_ratio_missed() -> None:
    context = _context()
    space_ref = _cache_box(context, 200, [0, 0, 1.5], [10, 10, 3])
    cache_mesh(context, _horizontal_cap(z=3.0), object_id="win")
    inputs = LightExposureInputs(
        openings=[_opening(1, "gen:win", space_ref, selected="back")],
        obstacles=[],
    )

    result = _run(LightExposureSettings(), inputs, context)

    assert result.summary_failed_count == 1
    assert result.failed_space_express_ids == [space_ref]
    assert result.summary_planar_passed_count == 0
    assert result.summary_planar_failed_count == 1
    element = result.elements[0]
    assert element.failed is True
    assert element.floor_area == pytest.approx(100.0)
    assert element.exposed_area == pytest.approx(4.0)
    assert element.ratio == pytest.approx(0.04)
    assert element.required_ratio == pytest.approx(0.12)
    check = element.checks[0]
    assert check.passed is False
    assert check.expected_value == "12%"
    assert check.actual_value == "4%"
    # The planar check runs alongside and fails on the horizontal cap.
    assert element.planar_passed_windows == 0
    assert element.planar_required_windows == 1
    planar = element.checks[1]
    assert planar.key == "planar_clear_view"
    assert planar.passed is False
    assert planar.expected_value == "1"
    assert planar.actual_value == "0"
    # The opening still counted towards the failed room's reported level.
    assert result.openings[0].used_for_check is True
    # A horizontal cap cannot provide a sight band at the sight height.
    assert result.openings[0].planar_clear_view == "unsuitable"


def test_node_used_flags_follow_the_deciding_level() -> None:
    context = _context()
    space_ref = _cache_box(context, 200, [0, 0, 1.5], [7, 4, 3])
    # Two vertical windows on the south wall (y=-2): cap A at x=-1.5, cap B at x=2.
    cap_a = trimesh.Trimesh(
        vertices=[[-2.5, -2, 0.5], [-0.5, -2, 0.5], [-0.5, -2, 2.5], [-2.5, -2, 2.5]],
        faces=[[0, 1, 2], [0, 2, 3]],
        process=False,
    )
    cache_mesh(context, cap_a, object_id="win_a")
    cap_b = trimesh.Trimesh(
        vertices=[[1, -2, 0.5], [3, -2, 0.5], [3, -2, 2.5], [1, -2, 2.5]],
        faces=[[0, 1, 2], [0, 2, 3]],
        process=False,
    )
    cache_mesh(context, cap_b, object_id="win_b")
    # A slab projecting 4 m past the facade over cap B only (overhang 4.0: past
    # bound 2, one step). The slab is a same-building overhang-only element, so
    # it casts no shadow: cap B keeps its full 4.0 m², but only at level 0.17.
    _cache_box(context, 50, [2, -4, 3.5], [2.4, 4, 1])
    inputs = LightExposureInputs(
        openings=[
            _opening(1, "gen:win_a", space_ref, selected="back"),
            _opening(2, "gen:win_b", space_ref, selected="back"),
        ],
        obstacles=[_ref(50)],
        overhang_obstacles=[_ref(50)],
    )

    result = _run(
        LightExposureSettings(planar_clear_view_enabled=False), inputs, context
    )

    by_ref = {opening.express_id: opening for opening in result.openings}
    assert by_ref["main:expr:1"].required_ratio == pytest.approx(0.12)
    assert by_ref["main:expr:1"].exposed_area == pytest.approx(4.0)
    assert by_ref["main:expr:2"].required_ratio == pytest.approx(0.17)
    assert by_ref["main:expr:2"].exposed_area == pytest.approx(4.0)
    # The room decides at 0.12 on cap A's area alone (4/28 ≈ 14%): cap A
    # counted, cap B — full area, but only at level 0.17 — did not.
    assert result.elements[0].failed is False
    assert result.elements[0].required_ratio == pytest.approx(0.12)
    assert result.elements[0].exposed_area == pytest.approx(4.0)
    assert len(result.elements[0].checks) == 1
    assert result.elements[0].planar_passed_windows is None
    assert by_ref["main:expr:1"].used_for_check is True
    assert by_ref["main:expr:2"].used_for_check is False
    assert by_ref["main:expr:1"].planar_clear_view is None


def test_node_overhang_raises_required_ratio() -> None:
    context = _context()
    space_ref = _cache_box(context, 200, [0, 0, 1.5], [8, 5, 3])
    # A vertical window on the south wall (y=-2.5) under a slab that projects
    # 4 m past the facade. Bound to both lists and same-building, so it is
    # overhang-only: it raises the ladder but casts no shadow, leaving the whole
    # cap exposed.
    cap = trimesh.Trimesh(
        vertices=[[-1, -2.5, 0.5], [1, -2.5, 0.5], [1, -2.5, 2.5], [-1, -2.5, 2.5]],
        faces=[[0, 1, 2], [0, 2, 3]],
        process=False,
    )
    cache_mesh(context, cap, object_id="win")
    _cache_box(context, 50, [0, -4.5, 3.5], [4, 4, 1])
    inputs = LightExposureInputs(
        openings=[_opening(1, "gen:win", space_ref, selected="back")],
        obstacles=[_ref(50)],
        overhang_obstacles=[_ref(50)],
    )

    result = _run(LightExposureSettings(), inputs, context)

    opening = result.openings[0]
    assert opening.overhang_distance == pytest.approx(4.0)
    # 1.0 m beyond bound 2 starts one extra step: 0.15 + 0.02 -> 0.17.
    assert opening.required_ratio == pytest.approx(0.17)
    # The slab casts no shadow: the cap stays fully exposed, yet the raised
    # required ratio (0.17) is far above the room's 10% real ratio, so the
    # check fails. The vertical window still has a free 1.2 m sight band.
    assert opening.exposed_area == pytest.approx(4.0, abs=1e-9)
    assert opening.used_for_check is True
    assert opening.planar_clear_view == "passed"
    element = result.elements[0]
    assert element.failed is True
    assert element.required_ratio == pytest.approx(0.17)
    assert element.checks[0].expected_value == "17%"
    assert element.planar_passed_windows == 1
    assert element.checks[1].key == "planar_clear_view"
    assert element.checks[1].passed is True
    assert element.checks[1].expected_value == "1"
    assert element.checks[1].actual_value == "1"
    assert result.summary_planar_failed_count == 0


def test_node_same_building_overhang_is_exclusive_of_light_obstruction() -> None:
    context = _context()
    space_ref = _cache_box(context, 200, [0, 0, 1.5], [8, 4, 3])
    # A vertical window on the south wall (y=-2) under a projecting slab bound
    # to BOTH lists and same-building (unresolvable → same): it counts only as
    # overhang, so it is removed from the light-obstruction set and casts no
    # shadow.
    cap = trimesh.Trimesh(
        vertices=[[-1, -2, 0.5], [1, -2, 0.5], [1, -2, 2.5], [-1, -2, 2.5]],
        faces=[[0, 1, 2], [0, 2, 3]],
        process=False,
    )
    cache_mesh(context, cap, object_id="win")
    _cache_box(context, 50, [0, -4, 3.5], [4, 4, 1])
    inputs = LightExposureInputs(
        openings=[_opening(1, "gen:win", space_ref, selected="back")],
        obstacles=[_ref(50)],
        overhang_obstacles=[_ref(50)],
    )

    result = _run(
        LightExposureSettings(planar_clear_view_enabled=False), inputs, context
    )

    opening = result.openings[0]
    # Removed from light obstruction: the cap is fully exposed.
    assert opening.exposed_area == pytest.approx(4.0)
    # ... but still raises the overhang ladder.
    assert opening.overhang_distance == pytest.approx(4.0)
    assert opening.required_ratio == pytest.approx(0.17)
    assert result.errors == []


def test_node_non_watertight_obstacle_is_reported_and_skipped() -> None:
    context = _context()
    space_ref = _cache_box(context, 200, [0, 0, 1.5], [8, 4, 3])
    cache_mesh(context, _horizontal_cap(z=3.0), object_id="win")
    triangle = trimesh.Trimesh(
        vertices=[[0, 0, 3.5], [1, 0, 3.5], [0.5, 1, 3.5]],
        faces=[[0, 1, 2]],
        process=False,
    )
    cache_mesh(context, triangle, object_id="bad")
    inputs = LightExposureInputs(
        openings=[_opening(1, "gen:win", space_ref, selected="back")],
        obstacles=["gen:bad"],
    )

    result = _run(
        LightExposureSettings(planar_clear_view_enabled=False), inputs, context
    )

    assert [entry.reference for entry in result.errors] == ["gen:bad"]
    assert result.errors[0].error == "non-watertight"
    # Without the obstacle the room sees the full cap.
    assert result.summary_passed_count == 1
    assert result.summary_planar_passed_count == 0
    assert result.summary_planar_failed_count == 0
    assert result.openings[0].exposed_area == pytest.approx(4.0)


def test_node_vertical_cap_with_vertical_light_fails_at_zero_exposure() -> None:
    context = _context()
    space_ref = _cache_box(context, 200, [2, 2.5, 1.5], [4, 5, 3])
    cap = trimesh.Trimesh(
        vertices=[[1, 0, 0], [3, 0, 0], [3, 0, 2], [1, 0, 2]],
        faces=[[0, 1, 2], [0, 2, 3]],
        process=False,
    )
    cache_mesh(context, cap, object_id="win")
    inputs = LightExposureInputs(
        openings=[_opening(1, "gen:win", space_ref)], obstacles=[]
    )

    result = _run(LightExposureSettings(vertical_angle=90.0), inputs, context)

    assert result.summary_failed_count == 1
    assert result.openings[0].exposed_area == pytest.approx(0.0)
    element = result.elements[0]
    assert element.ratio == pytest.approx(0.0)
    assert element.checks[0].actual_value == "0%"
    assert element.checks[0].expected_value == "12%"
    # Zero exposure: the opening never joins a used set, so the planar
    # check reports 0 of 1 windows without a per-opening status.
    assert result.openings[0].planar_clear_view is None
    assert element.planar_passed_windows == 0
    assert element.checks[1].key == "planar_clear_view"
    assert element.checks[1].expected_value == "1"
    assert element.checks[1].actual_value == "0"
    assert element.checks[1].passed is False
    assert result.summary_planar_failed_count == 1


def test_node_vertical_window_passes_both_checks_by_default() -> None:
    """The planar check runs out of the box and adds a second check entry."""
    context = _context()
    space_ref = _cache_box(context, 200, [0, 2, 1.5], [8, 4, 3])
    cache_mesh(context, _vertical_window_cap(), object_id="win")
    inputs = LightExposureInputs(
        openings=[_opening(1, "gen:win", space_ref)], obstacles=[]
    )

    result = _run(LightExposureSettings(), inputs, context)

    assert result.errors == []
    assert result.summary_space_count == 1
    assert result.summary_passed_count == 1
    assert result.summary_failed_count == 0
    assert result.summary_planar_passed_count == 1
    assert result.summary_planar_failed_count == 0
    element = result.elements[0]
    assert element.failed is False
    assert element.floor_area == pytest.approx(32.0)
    assert element.exposed_area == pytest.approx(4.0)
    assert element.ratio == pytest.approx(0.125)
    assert element.required_ratio == pytest.approx(0.12)
    assert element.planar_passed_windows == 1
    assert element.planar_required_windows == 1
    ratio, planar = element.checks
    assert ratio.key == "light_exposure_ratio"
    assert ratio.passed is True
    assert planar.key == "planar_clear_view"
    assert planar.check_parameter == "planar clear view windows"
    assert planar.expected_value == "1"
    assert planar.actual_value == "1"
    assert planar.passed is True
    opening = result.openings[0]
    assert opening.used_for_check is True
    assert opening.planar_clear_view == "passed"
    assert opening.planar_prism_key is not None


def test_node_planar_obstruction_beyond_the_clear_view_fails_the_room() -> None:
    """A blocking box outside the clear-view prism but inside the sight slab.

    The box sits 5.6 to 6.0 m in front of the window: beyond the 5.0 m clear
    view (the exposure stays intact) but within the 6.0 m sight slab — it
    blocks the sight band at the 1.2 m sight height.
    """
    context = _context()
    space_ref = _cache_box(context, 200, [0, 2, 1.5], [8, 4, 3])
    cache_mesh(context, _vertical_window_cap(), object_id="win")
    _cache_box(context, 50, [0, -5.8, 1.7], [3.0, 0.4, 1.0])
    inputs = LightExposureInputs(
        openings=[_opening(1, "gen:win", space_ref)], obstacles=[_ref(50)]
    )

    result = _run(
        LightExposureSettings(clear_view_distance=5.0, overhang_bonus_enabled=False),
        inputs,
        context,
    )

    assert result.errors == []
    # The ratio check passes untouched: the box is beyond the clear view.
    assert result.openings[0].exposed_area == pytest.approx(4.0)
    assert result.openings[0].required_ratio == pytest.approx(0.12)
    assert result.openings[0].used_for_check is True
    # ... but it blocks the sight band at the sight height.
    assert result.openings[0].planar_clear_view == "obstructed"
    assert result.openings[0].planar_prism_key is not None
    assert result.summary_passed_count == 0
    assert result.summary_failed_count == 1
    assert result.summary_planar_passed_count == 0
    assert result.summary_planar_failed_count == 1
    element = result.elements[0]
    assert element.failed is True
    assert element.ratio == pytest.approx(0.125)
    assert element.checks[0].passed is True
    assert element.checks[1].key == "planar_clear_view"
    assert element.checks[1].passed is False
    assert element.checks[1].expected_value == "1"
    assert element.checks[1].actual_value == "0"


def test_node_planar_escalation_adds_a_clear_window() -> None:
    """A blocked window passes the ratio alone; the clear one joins after it.

    Window A (3.0 m², blocked at the sight height by a box beyond the clear
    view) passes the room's ratio on its own; the planar requirement then
    forces the small clear window B (0.5 m²) into the used set.
    """
    context = _context()
    space_ref = _cache_box(context, 200, [0, 2, 1.5], [5, 4, 3])
    window_a = trimesh.Trimesh(
        vertices=[
            [-1.5, 0.0, 0.0],
            [0.0, 0.0, 0.0],
            [0.0, 0.0, 2.0],
            [-1.5, 0.0, 2.0],
        ],
        faces=[[0, 1, 2], [0, 2, 3]],
        process=False,
    )
    cache_mesh(context, window_a, object_id="win_a")
    window_b = trimesh.Trimesh(
        vertices=[
            [0.1, 0.0, 0.0],
            [0.35, 0.0, 0.0],
            [0.35, 0.0, 2.0],
            [0.1, 0.0, 2.0],
        ],
        faces=[[0, 1, 2], [0, 2, 3]],
        process=False,
    )
    cache_mesh(context, window_b, object_id="win_b")
    _cache_box(context, 50, [-0.75, -5.8, 1.7], [1.6, 0.4, 1.0])
    inputs = LightExposureInputs(
        openings=[
            _opening(1, "gen:win_a", space_ref),
            _opening(2, "gen:win_b", space_ref),
        ],
        obstacles=[_ref(50)],
    )

    result = _run(LightExposureSettings(overhang_bonus_enabled=False), inputs, context)

    assert result.errors == []
    by_ref = {opening.express_id: opening for opening in result.openings}
    assert by_ref["main:expr:1"].exposed_area == pytest.approx(3.0)
    assert by_ref["main:expr:2"].exposed_area == pytest.approx(0.5)
    # Both windows ended up used: B joined A through the planar escalation.
    assert by_ref["main:expr:1"].used_for_check is True
    assert by_ref["main:expr:2"].used_for_check is True
    assert by_ref["main:expr:1"].planar_clear_view == "obstructed"
    assert by_ref["main:expr:2"].planar_clear_view == "passed"
    # The room passes both checks with both windows' area exposed.
    assert result.summary_passed_count == 1
    assert result.summary_planar_passed_count == 1
    element = result.elements[0]
    assert element.failed is False
    assert element.exposed_area == pytest.approx(3.5)
    assert element.ratio == pytest.approx(0.175)
    assert element.required_ratio == pytest.approx(0.12)
    assert element.planar_passed_windows == 1
    assert element.checks[1].passed is True
    assert element.checks[1].expected_value == "1"
    assert element.checks[1].actual_value == "1"


def test_node_column_in_front_obstructs_planar_clear_view() -> None:
    """A tall, narrow column in front of a window blocks its sight band.

    Mirrors Stütze-003 (#4144) in front of Fenster-004 (GUID 2j1$Nj, opening
    4603) on Testmodell-WindowClassificationForExposureRule.ifc: the 0.30 x
    0.30 x 4 m column stands 2.15 m out on the exterior side — beyond the 2 m
    clear view (so it does not reduce the exposed area) but inside the 6 m
    planar sight distance — so the planar check must report it as obstructed.
    Regression guard for the 'column not found' report when IfcColumn is bound
    as an obstacle.
    """
    context = _context()
    space_ref = _cache_box(context, 200, [0, 2, 1.5], [5, 4, 3])
    # A 2 x 2 m vertical window cap in the y = 0 plane, z 0-2.
    cap = trimesh.Trimesh(
        vertices=[
            [-1.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [1.0, 0.0, 2.0],
            [-1.0, 0.0, 2.0],
        ],
        faces=[[0, 1, 2], [0, 2, 3]],
        process=False,
    )
    cache_mesh(context, cap, object_id="win")
    # The column: 0.30 x 0.30 x 4 m, 2.15 m out on the exterior (-Y) side.
    _cache_box(context, 50, [0.0, -2.15, 2.0], [0.3, 0.3, 4.0])
    inputs = LightExposureInputs(
        openings=[_opening(1, "gen:win", space_ref)],
        obstacles=[_ref(50)],
    )

    result = _run(LightExposureSettings(), inputs, context)

    assert result.errors == []
    assert result.openings[0].planar_clear_view == "obstructed"


# --- real model --------------------------------------------------------------------

_REAL_MODEL = MODELS_ROOT / "specific" / "Testmodell-LightExposureSmall.ifc"
_WINDOW_CLASSIFICATION_MODEL = (
    MODELS_ROOT / "specific" / "Testmodell-WindowClassificationForExposureRule.ifc"
)


@dataclass
class _RealPipeline:
    """A run of opening_surface → light_exposure on the real test model."""

    context: ExecutionContext
    result: LightExposureResult


@pytest.fixture(scope="module")
def real_pipeline() -> _RealPipeline:
    model = ifcopenshell.open(str(_REAL_MODEL))
    context = ExecutionContext(
        ifc_model=cast(Any, model),
        node_outputs={},
        geometry_cache=build_geometry_cache(model),
    )
    # Columns double as obstacles: Stütze-005 stands right in front of the
    # Fenster-005 cap on Wand-012 and must split its light entry area. Every
    # host is bound as a light obstacle; only the horizontal covering elements
    # (slabs, roofs) are also overhang candidates. Because they are
    # same-building overhang elements, the exclusive rule demotes them to
    # overhang-only (no light obstruction) — walls and columns stay genuine
    # light/planar obstructors.
    hosts = [
        f"main:expr:{entity.id()}"
        for entity_type in ("IfcWall", "IfcSlab", "IfcRoof", "IfcColumn")
        for entity in model.by_type(entity_type)
    ]
    overhang = [
        f"main:expr:{entity.id()}"
        for entity_type in ("IfcSlab", "IfcRoof")
        for entity in model.by_type(entity_type)
    ]
    spaces = [f"main:expr:{entity.id()}" for entity in model.by_type("IfcSpace")]
    surfaces = asyncio.run(
        opening_surface(
            OpeningSurfaceSettings(output_type="caps", space_surface="opposite"),
            OpeningSurfaceInputs(express_ids=hosts, space_express_ids=spaces),
            context,
        )
    )
    result = asyncio.run(
        light_exposure(
            LightExposureSettings(),
            LightExposureInputs(
                openings=surfaces.openings,
                obstacles=hosts,
                overhang_obstacles=overhang,
            ),
            context,
        )
    )
    return _RealPipeline(context=context, result=result)


@pytest.fixture(scope="module")
def real_result(real_pipeline: _RealPipeline) -> LightExposureResult:
    return real_pipeline.result


def test_real_model_checks_both_rooms_and_they_pass(
    real_result: LightExposureResult,
) -> None:
    # Opening 2555 carries no filled product and no opening-void space
    # boundary, so it is reported (instead of resolving via the host wall).
    assert {error.reference for error in real_result.errors} == {"main:expr:2555"}
    assert {error.error for error in real_result.errors} == {
        "no adjacent space bounds this opening"
    }
    assert real_result.summary_space_count == 2
    assert real_result.summary_passed_count == 2
    assert real_result.summary_failed_count == 0
    assert real_result.summary_planar_passed_count == 2
    assert real_result.summary_planar_failed_count == 0
    assert real_result.failed_space_express_ids == []
    assert len(real_result.passed_space_express_ids) == 2
    floors = sorted(element.floor_area or 0.0 for element in real_result.elements)
    assert floors == pytest.approx([48.53, 56.4], abs=0.05)
    for element in real_result.elements:
        ratio, planar = element.checks
        assert element.failed is False
        assert ratio.key == "light_exposure_ratio"
        assert ratio.unit == "%"
        assert ratio.passed is True
        assert planar.key == "planar_clear_view"
        assert planar.passed is True
        assert planar.expected_value == "1"
        # Both rooms clear the sight band requirement (each passes ≥ 1 window).
        assert int(planar.actual_value) >= 1
        assert element.exposed_area > 0.0
        assert element.ratio + 1e-9 >= element.required_ratio


def test_real_model_reports_exposure_per_opening(
    real_result: LightExposureResult,
) -> None:
    assert len(real_result.openings) == 16
    assert all(
        opening.exposed_area is not None and opening.exposed_area >= 0.0
        for opening in real_result.openings
    )
    assert all(
        opening.surface_area is not None and opening.surface_area > 0.0
        for opening in real_result.openings
    )
    # The bound walls and columns act as light obstructions: some openings
    # carry an overhang (from the slab/roof candidates), and some are fully
    # shadowed by a wall.
    assert any(
        (opening.overhang_distance or 0.0) > 1.0 for opening in real_result.openings
    )
    # ... and some openings are fully shadowed by them.
    assert any(opening.exposed_area == 0.0 for opening in real_result.openings)


def test_real_model_opening_exposure_reference_values(
    real_result: LightExposureResult,
) -> None:
    """Documented obstruction cases on the real model.

    - Opening 1871 (Fenster-005, Wand-012): the 0.30 m column Stütze-005
      stands 0.95 m in front of the cap's middle — the light entry area must
      be split by it (2.25 - 0.30 x 1.5 = 1.80 m²), at every sweep angle
      (the 4 m column shadows the full cap height), so the straightest
      angle wins the tie.
    - Opening 1432 (Fenster-004, Wand-017): the canopy slab Decke-004 is a
      same-building overhang element bound to both lists, so the exclusive
      rule demotes it to overhang-only — it casts no shadow and the full
      2.25 m² cap stays exposed. The wall piece Wand-015 still ends 2.06 m
      in front of the facade (beyond the 2.0 m clear view) and blocks the
      6 m planar sight band (see the planar status test).
    - Opening 2069 (Fenster-005, Wand-013): nothing reaches its 2 m clear
      view, so the full cap area stays exposed.
    """
    by_ref = {opening.express_id: opening for opening in real_result.openings}
    split = by_ref["main:expr:1871"]
    assert split.surface_area == pytest.approx(2.25, abs=0.01)
    assert split.exposed_area == pytest.approx(1.80, abs=0.01)
    assert split.best_angle == pytest.approx(0.0)
    canopy = by_ref["main:expr:1432"]
    assert canopy.surface_area == pytest.approx(2.25, abs=0.01)
    assert canopy.exposed_area == pytest.approx(2.25, abs=0.01)
    assert canopy.best_angle == pytest.approx(14.0)
    clear = by_ref["main:expr:2069"]
    assert clear.surface_area == pytest.approx(2.25, abs=0.01)
    assert clear.exposed_area == pytest.approx(2.25, abs=0.01)
    assert clear.best_angle == pytest.approx(-24.0)


def test_real_model_caches_export_geometry(
    real_pipeline: _RealPipeline,
) -> None:
    """The prisms and exposed areas are cached and keyed per opening."""
    context = real_pipeline.context
    result = real_pipeline.result
    assert {error.reference for error in result.errors} == {"main:expr:2555"}
    assert {error.error for error in result.errors} == {
        "no adjacent space bounds this opening"
    }
    for opening in result.openings:
        exposed = opening.exposed_area or 0.0
        # Both prisms are always exported.
        assert opening.clear_prism_key is not None
        assert opening.light_prism_key is not None
        clear_prism = resolve_mesh(context, opening.clear_prism_key)
        # Clear-view prism volume = cap area * clear_view_distance (2.0 m).
        assert clear_prism.volume == pytest.approx(
            (opening.surface_area or 0.0) * 2.0, rel=1e-3
        )
        light_prism = resolve_mesh(context, opening.light_prism_key)
        assert light_prism.volume > 0.0
        if exposed > 0.0:
            assert opening.exposed_geometry_key is not None
            exposed_mesh = resolve_mesh(context, opening.exposed_geometry_key)
            assert exposed_mesh.area == pytest.approx(exposed, rel=1e-3)
        else:
            # A fully-shadowed opening has no exposed area mesh.
            assert opening.exposed_geometry_key is None
        # Every sight slab component is a real solid: the exposed geometry's
        # hairline fragments (shadow-boundary leftovers) are dropped before
        # the band is extruded. A column may legitimately split a band into
        # several pieces (1871's threads around Stütze-005), but no
        # degenerate sliver survives.
        if opening.planar_prism_key is not None:
            slab = resolve_mesh(context, opening.planar_prism_key)
            for component in slab.split(only_watertight=False):
                assert component.volume > 1e-6

    # 1432's exposed geometry carries a ~1 µm wide hairline fragment next to
    # the real area (an intersection leftover at a shadow boundary): its slab
    # must be exactly the one solid of the real band polygon.
    by_ref = {opening.express_id: opening for opening in result.openings}
    slab_key = by_ref["main:expr:1432"].planar_prism_key
    assert slab_key is not None
    slab_1432 = resolve_mesh(context, slab_key)
    assert slab_1432.body_count == 1


def test_real_model_room_ratios_match_reference_run(
    real_result: LightExposureResult,
) -> None:
    ratios = sorted(element.ratio for element in real_result.elements)
    exposed = sorted(element.exposed_area for element in real_result.elements)

    # Room 1160 decides at 0.14 (no escalation) and room 2258 at 0.15; the
    # overhang footprint method raises some windows' levels, shifting both the
    # deciding level and the ratio sum.
    assert ratios == pytest.approx([0.18975, 0.22492], abs=1e-3)
    assert exposed == pytest.approx([10.702, 10.916], abs=0.02)


def test_real_model_opening_levels_and_prism_data(
    real_result: LightExposureResult,
) -> None:
    """Per-opening level tables and prism facts flow into the results."""
    by_ref = {opening.express_id: opening for opening in real_result.openings}
    for opening in real_result.openings:
        # Levels: at least one, ascending and distinct.
        assert opening.levels
        ratios = [level.required_ratio for level in opening.levels]
        assert ratios == sorted(ratios)
        assert len(set(ratios)) == len(ratios)
        # The reported level is among them and carries the reported area.
        assert opening.required_ratio in set(ratios)
        best = next(
            level
            for level in opening.levels
            if level.required_ratio == opening.required_ratio
        )
        assert best.area == pytest.approx(opening.exposed_area or 0.0, abs=1e-6)
        # Prism facts: the settings' extrusion lengths and direction elevations.
        assert opening.clear_prism is not None
        assert opening.light_prism is not None
        assert opening.clear_prism.length == pytest.approx(2.0)
        assert opening.light_prism.length == pytest.approx(75.0)
        assert 0.0 <= (opening.clear_prism.vertical_angle or 0.0) <= 90.0
        assert 0.0 <= (opening.light_prism.vertical_angle or 0.0) <= 90.0

    # Vertical window: clear view along the normal (0°), light incidence at 45°.
    window = by_ref["main:expr:1871"]
    assert window.clear_prism is not None
    assert window.clear_prism.vertical_angle == pytest.approx(0.0)
    assert window.light_prism is not None
    assert window.light_prism.vertical_angle == pytest.approx(45.0)
    # Tilted skylight (25° roof): clear view at 65°, light incidence at 45°.
    skylight = by_ref["main:expr:667"]
    assert skylight.clear_prism is not None
    assert skylight.clear_prism.vertical_angle == pytest.approx(65.0)
    assert skylight.light_prism is not None
    assert skylight.light_prism.vertical_angle == pytest.approx(45.0)
    # Light dome: both prisms extrude straight up (90°).
    dome = by_ref["main:expr:2620"]
    assert dome.clear_prism is not None
    assert dome.clear_prism.vertical_angle == pytest.approx(90.0)
    assert dome.light_prism is not None
    assert dome.light_prism.vertical_angle == pytest.approx(90.0)

    # Level cardinality: one entry per distinct overhang level of the opening.
    assert len(by_ref["main:expr:679"].levels) == 1  # no overhang: base level only
    assert len(by_ref["main:expr:1432"].levels) == 4  # canopy reaches through 4 steps
    assert len(by_ref["main:expr:1853"].levels) == 4
    assert len(by_ref["main:expr:691"].levels) == 1  # no overhang on the roof window


def test_real_model_rooms_carry_names_and_deciding_depth(
    real_result: LightExposureResult,
) -> None:
    """Room space names resolve and the deciding depth follows the rule."""
    by_room = {element.express_ids[0]: element for element in real_result.elements}
    room1 = by_room["main:expr:1160"]
    room2 = by_room["main:expr:2258"]

    # Space names are the IfcSpace Names, never raw references.
    assert room1.space_names == ["A.1.1.W04.01"]
    assert room2.space_names == ["A.1.1.W04.01"]

    # Deciding depth: the deepest used opening — every kept opening genuinely
    # bounds the room, so the room depth is the maximum used depth, not merely
    # the opening at the room's own ratio.
    for room in (room1, room2):
        deciding = [
            opening.room_depth or 0.0
            for opening in real_result.openings
            if opening.adjacent_space_ref in room.express_ids and opening.used_for_check
        ]
        assert deciding
        assert room.room_depth == pytest.approx(max(deciding), abs=1e-6)

    # Room 1's deepest used opening (1432, depth 6.2255) carries the deciding
    # level; room 2's deepest (2651, the larger roof window, depth 7.553) does.
    # On this model the deepest used opening coincides with the last-added one.
    assert room1.required_ratio == pytest.approx(0.14, abs=1e-6)
    assert room1.room_depth == pytest.approx(6.2255, abs=0.01)
    assert room2.required_ratio == pytest.approx(0.15, abs=1e-6)
    assert room2.room_depth == pytest.approx(7.5531, abs=0.01)


def test_real_model_used_flags_follow_the_deciding_level(
    real_result: LightExposureResult,
) -> None:
    """Used flags: the final escalation round's used set."""
    by_room = {element.express_ids[0]: element for element in real_result.elements}
    used = {
        room_ref: [
            opening.express_id.rsplit(":", 1)[-1]
            for opening in real_result.openings
            if opening.adjacent_space_ref in element.express_ids
            and opening.used_for_check
        ]
        for room_ref, element in by_room.items()
    }

    # Room 1160 decides at 0.14 on 1432's clear band alone; the other six
    # openings join at their own levels (no planar escalation is needed at the
    # deciding level, so the used set stays at those six).
    assert used["main:expr:1160"] == [
        "1432",
        "667",
        "691",
        "679",
        "703",
        "817",
    ]
    # Room 2258 decides at 0.15 without escalation: the walk stops at 2651
    # (2636 carries the same level with less area), and 1853/1871's clear
    # bands already meet the planar requirement.
    assert used["main:expr:2258"] == ["1853", "1871", "2069", "2620", "2648", "2651"]


def test_real_model_planar_statuses(real_result: LightExposureResult) -> None:
    """Planar clear view statuses follow the opening types on the real model."""
    by_ref = {opening.express_id: opening for opening in real_result.openings}

    # Vertical windows with a free sight band at the 1.2 m sight height. 1871's
    # band threads around the column Stütze-005: its strip is already missing
    # from the exposed geometry the band is sliced from.
    assert by_ref["main:expr:1432"].planar_clear_view == "passed"
    assert by_ref["main:expr:1853"].planar_clear_view == "passed"
    assert by_ref["main:expr:1871"].planar_clear_view == "passed"
    # Windows whose sight band is blocked within the 6 m sight slab: the wall
    # piece Wand-015 crosses 2069's band 4.4 m out — beyond the 2 m clear view,
    # so only the planar check sees it.
    assert by_ref["main:expr:2069"].planar_clear_view == "obstructed"
    # Tilted roof windows sit fully above the 1.2 m sight height.
    for ref in ("667", "679", "691", "703", "817"):
        assert by_ref[f"main:expr:{ref}"].planar_clear_view == "wrong_elevation"
    # Horizontal light domes cannot provide a horizontal sight band.
    for ref in ("2620", "2648", "2651"):
        assert by_ref[f"main:expr:{ref}"].planar_clear_view == "unsuitable"
    # Openings outside every used set were never evaluated.
    for ref in ("1442", "2247", "2041", "2636"):
        assert by_ref[f"main:expr:{ref}"].planar_clear_view is None
    # Sight slabs exist exactly for the openings with a sight band.
    for opening in real_result.openings:
        if opening.planar_clear_view in ("passed", "obstructed"):
            assert opening.planar_prism_key is not None
        else:
            assert opening.planar_prism_key is None


def test_real_model_space_name_resolution(real_pipeline: _RealPipeline) -> None:
    context = real_pipeline.context

    # A resolvable space yields its Name.
    assert space_name(context, "main:expr:1160") == "A.1.1.W04.01"
    # Unresolvable or malformed references fall back to the reference string.
    assert space_name(context, "main:expr:999999") == "main:expr:999999"
    assert space_name(context, "not-a-reference") == "not-a-reference"


@pytest.fixture(scope="module")
def window_classification_pipeline() -> _RealPipeline:
    """Full opening_surface → light_exposure run on the map-classification model."""
    model = ifcopenshell.open(str(_WINDOW_CLASSIFICATION_MODEL))
    context = ExecutionContext(
        ifc_model=cast(Any, model),
        node_outputs={},
        geometry_cache=build_geometry_cache(model),
    )
    hosts = [
        f"main:expr:{entity.id()}"
        for entity_type in ("IfcWall", "IfcSlab", "IfcRoof", "IfcColumn")
        for entity in model.by_type(entity_type)
    ]
    overhang = [
        f"main:expr:{entity.id()}"
        for entity_type in ("IfcSlab", "IfcRoof")
        for entity in model.by_type(entity_type)
    ]
    spaces = [f"main:expr:{entity.id()}" for entity in model.by_type("IfcSpace")]
    surfaces = asyncio.run(
        opening_surface(
            OpeningSurfaceSettings(output_type="caps", space_surface="opposite"),
            OpeningSurfaceInputs(express_ids=hosts, space_express_ids=spaces),
            context,
        )
    )
    result = asyncio.run(
        light_exposure(
            LightExposureSettings(),
            LightExposureInputs(
                openings=surfaces.openings,
                obstacles=hosts,
                overhang_obstacles=overhang,
            ),
            context,
        )
    )
    return _RealPipeline(context=context, result=result)


def test_window_classification_overhang_footprint_reference(
    window_classification_pipeline: _RealPipeline,
) -> None:
    """Overhang ladder matches the Java plan-view footprint-union reference.

    The two ground-truth windows sit under the concave slab Decke-002 (the
    overhang element). The triangle-union footprint (never a convex hull) gives
    the reference reach; the tie-break keeps the largest prism by area.
    """
    result = window_classification_pipeline.result
    # Openings 7595 / 8321 carry no filled product and no opening-void space
    # boundary, so they are reported (instead of resolving via the host wall).
    assert {error.reference for error in result.errors} == {
        "main:expr:7595",
        "main:expr:8321",
    }
    assert {error.error for error in result.errors} == {
        "no adjacent space bounds this opening"
    }
    by_ref = {opening.express_id: opening for opening in result.openings}

    # 1Xqxbw (opening 8088, host Wand-008 8078): the prism reaches 1.6 m past
    # the facade, climbing the ladder through three levels.
    fenster_003 = by_ref["main:expr:8088"]
    assert fenster_003.overhang_distance == pytest.approx(1.6, abs=0.02)
    assert fenster_003.required_ratio == pytest.approx(0.20)
    assert fenster_003.best_angle == pytest.approx(0.0)
    levels = {
        round(level.required_ratio, 2): level.area for level in fenster_003.levels
    }
    assert list(levels) == [0.17, 0.20, 0.22]
    # Tie-break: 0.20 and 0.22 both fill the full cap (2.25 m²); the ladder
    # keysteps at the largest-area level rather than the furthest reach.
    assert levels[0.20] == pytest.approx(2.25, abs=0.02)
    assert levels[0.22] == pytest.approx(2.25, abs=0.02)

    # 2WBjRlv (opening 8169, host Wand-010 8144): the slab reaches 5.2 m past
    # the facade, past the far bound, so the opening starts at step 0.26.
    fenster_006 = by_ref["main:expr:8169"]
    assert fenster_006.overhang_distance == pytest.approx(5.2, abs=0.02)
    assert fenster_006.required_ratio == pytest.approx(0.26)
    assert [round(level.required_ratio, 2) for level in fenster_006.levels] == [
        pytest.approx(0.26)
    ]


def test_window_classification_room_depth_is_max_used_and_clips_hairline(
    window_classification_pipeline: _RealPipeline,
) -> None:
    """Room depth is the max used depth; hairline windows are dropped.

    In room A.1.1.W03.01 the fully-shadowed window DFenst-009 (opening 3554,
    surviving intersection ~1.7e-6 m²) was the last-used opening and therefore
    decided the room depth at its own 7.222 m. With the exposed-area epsilon the
    residue clamps to zero, it leaves the used set, and the room depth becomes
    the max used depth (Tür-004, 7.796). Room A.1.1.W02.07's failed-cast
    sentinel (DEPTH_MISS = 100.0) is gone once the door's boundaries resolve
    against the filled product instead of its long host wall.
    """
    result = window_classification_pipeline.result
    by_ref = {opening.express_id: opening for opening in result.openings}

    room = next(
        element
        for element in result.elements
        if element.space_names == ["A.1.1.W03.01"]
    )
    used_depths = [
        opening.room_depth
        for opening in result.openings
        if opening.used_for_check
        and opening.adjacent_space_ref in room.express_ids
        and opening.room_depth is not None
    ]
    assert used_depths
    assert room.room_depth == pytest.approx(max(used_depths), abs=1e-9)
    assert room.room_depth == pytest.approx(7.796, abs=0.01)

    hairline = by_ref["main:expr:3554"]
    assert hairline.used_for_check is False
    assert hairline.exposed_area == 0.0

    w02_07 = next(
        element
        for element in result.elements
        if element.space_names == ["A.1.1.W02.07"]
    )
    assert w02_07.room_depth == pytest.approx(3.53, abs=0.01)
    for opening in result.openings:
        if opening.used_for_check and opening.adjacent_space_ref in w02_07.express_ids:
            assert opening.room_depth is None or opening.room_depth < 99.0


def test_window_classification_shared_opening_sides_are_attributed_separately(
    window_classification_pipeline: _RealPipeline,
) -> None:
    """A shared interior opening's planar result stays on its own side.

    One opening element (door Tür-002, express id 3394) binds two spaces
    (W02.04 and W02.06), so it emits one cap per adjacent space. The planar
    sight slab is computed directionally per cap: each side points away from
    its own adjacent space. An express-id-keyed lookup used to collapse the two
    sides, so the W02.06 side reported the W02.04 side's slab (pointing back
    into W02.06). The lookup must be keyed by express id + adjacent space so
    each side keeps its own slab.
    """
    result = window_classification_pipeline.result
    # Openings 7595 / 8321 carry no filled product and no opening-void space
    # boundary, so they are reported (instead of resolving via the host wall).
    assert {error.reference for error in result.errors} == {
        "main:expr:7595",
        "main:expr:8321",
    }
    assert {error.error for error in result.errors} == {
        "no adjacent space bounds this opening"
    }

    # Every sight slab must carry its own adjacent space in its export key —
    # never a shared-opening sibling's space. (Pre-fix, 3394's W02.06 side
    # carried the key ..._main:expr:7003_planar_prism.)
    for opening in result.openings:
        if opening.planar_prism_key is None:
            continue
        assert opening.adjacent_space_ref is not None
        own_ref = opening.adjacent_space_ref.rsplit(":", 1)[-1]
        assert f"main:expr:{own_ref}_planar_prism" in opening.planar_prism_key

    # The door 3394 has exactly one cap per bound space.
    sides = [
        opening for opening in result.openings if opening.express_id == "main:expr:3394"
    ]
    assert len(sides) == 2
    assert {opening.adjacent_space_ref for opening in sides} == {
        "main:expr:7003",
        "main:expr:8061",
    }
    # At most one side carries a slab — the other side's room does not use the
    # door, and the used side's slab is keyed to its OWN adjacent space.
    slabbed = [opening for opening in sides if opening.planar_prism_key is not None]
    assert len(slabbed) == 1
    prism_key = slabbed[0].planar_prism_key
    assert prism_key is not None
    assert "main:expr:7003_planar_prism" in prism_key
    assert slabbed[0].adjacent_space_ref == "main:expr:7003"


@pytest.fixture(scope="module")
def window_classification_context() -> ExecutionContext:
    """The map-classification test model with its geometry cache (once)."""
    model = ifcopenshell.open(str(_WINDOW_CLASSIFICATION_MODEL))
    return ExecutionContext(
        ifc_model=cast(Any, model),
        node_outputs={},
        geometry_cache=build_geometry_cache(model),
    )


def _express_ids(room: Room) -> list[int]:
    return sorted(int(s.reference.rsplit(":", 1)[-1]) for s in room.spaces)


def test_sub_model_connector_spaces_join_by_open_boundaries(
    window_classification_context: ExecutionContext,
) -> None:
    """Connector spaces join the room through open boundaries.

    The opening-bearing spaces W02.01 (6446), W02.03 (6994) and W02.04 (7003)
    seed the merge; W02.02 (6968) and W02.05 (7012) are pulled in through the
    shared ``IfcVirtualElement`` boundaries.
    """
    rooms = merge_rooms(
        window_classification_context,
        [_ref(6446), _ref(6994), _ref(7003)],
    )

    assert len(rooms) == 1
    assert _express_ids(rooms[0]) == [6446, 6968, 6994, 7003, 7012]
    assert rooms[0].complete is True


def test_sub_model_other_w02_spaces_stay_separate(
    window_classification_context: ExecutionContext,
) -> None:
    """W02.06 (8061) and W02.07 (7986) are closed off from the W02.01-05 suite.

    Seeding every W02 space (as a full run would when each carries an opening)
    must keep the five-room cluster at [6446, 6968, 6994, 7003, 7012] and the two
    neighbouring spaces separate — they share only real walls and closed
    boundaries, never an open connection.
    """
    rooms = merge_rooms(
        window_classification_context,
        [
            _ref(6446),
            _ref(6968),
            _ref(6994),
            _ref(7003),
            _ref(7012),
            _ref(8061),
            _ref(7986),
        ],
    )
    room_ids = sorted(_express_ids(room) for room in rooms)

    assert [6446, 6968, 6994, 7003, 7012] in room_ids
    assert [8061] in room_ids
    assert [7986] in room_ids
    assert len(rooms) == 3
