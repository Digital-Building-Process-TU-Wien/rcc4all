"""Unit tests for the adjacent-space lookup in ``util/spaces.py``."""

from __future__ import annotations

import math
from typing import Any

import ifcopenshell
import numpy as np
import pytest
import trimesh
from ifcopenshell.util.placement import get_local_placement
from shapely.geometry import Polygon

from rcc4all_runner.nodes.base import ExecutionContext
from rcc4all_runner.util.spaces import (
    OpeningProbeFrame,
    bound_space_ids_by_slug,
    build_space_boundary_map,
    resolve_adjacent_sides,
    resolve_facing_sides,
    resolve_sides_by_geometry,
)

# --- fakes ----------------------------------------------------------------------


class _FakeDirection:
    def __init__(self, ratios: list[float]) -> None:
        self.DirectionRatios = ratios


class _FakePoint:
    def __init__(self, coords: list[float]) -> None:
        self.Coordinates = coords


class _FakePlacement3D:
    """An IfcAxis2Placement3D with optional Axis (defaults to global Z)."""

    def __init__(self, ratios: list[float] | None = None) -> None:
        self.Location = _FakePoint([0.0, 0.0, 0.0])
        self.Axis = None if ratios is None else _FakeDirection(ratios)
        self.RefDirection = _FakeDirection([1.0, 0.0, 0.0])


class _FakePlane:
    def __init__(self, ratios: list[float] | None = None) -> None:
        self.Position = _FakePlacement3D(ratios)

    def is_a(self, name: str) -> bool:
        return name == "IfcPlane"


class _FakeBoundedPlane:
    """An IfcCurveBoundedPlane whose BasisSurface is the plane."""

    def __init__(self, ratios: list[float]) -> None:
        self.BasisSurface = _FakePlane(ratios)

    def is_a(self, name: str) -> bool:
        return name == "IfcCurveBoundedPlane"


class _FakeConnectionGeometry:
    def __init__(
        self,
        surface: Any,
        related_surface: Any = None,
    ) -> None:
        self.SurfaceOnRelatingElement = surface
        self.SurfaceOnRelatedElement = related_surface


class _FakeSpace:
    def __init__(self, express_id: int, placement: Any = None) -> None:
        self._id = express_id
        self.ObjectPlacement = placement

    def id(self) -> int:
        return self._id


class _FakeLocalPlacement:
    """An IfcLocalPlacement rotating local +X onto the given direction."""

    def __init__(self, ratios: list[float]) -> None:
        self.PlacementRelTo = None
        self.RelativePlacement = _FakeAxis2Placement3D(ratios)

    def is_a(self, name: str | None = None) -> bool | str:
        return "IfcLocalPlacement" if name is None else name == "IfcLocalPlacement"


class _FakeAxis2Placement3D:
    def __init__(
        self,
        ratios: list[float] | None = None,
        axis_ratios: list[float] | None = None,
    ) -> None:
        self.Location = _FakePoint([0.0, 0.0, 0.0])
        # Axis and RefDirection are optional in an IfcAxis2Placement3D; a None
        # stands for "defaulted by the resolver" (global +Z / local +X).
        self.Axis = None if axis_ratios is None else _FakeDirection(axis_ratios)
        self.RefDirection = None if ratios is None else _FakeDirection(ratios)

    def is_a(self, name: str | None = None) -> bool | str:
        return "IfcAxis2Placement3D" if name is None else name == "IfcAxis2Placement3D"


class _FakeAxis2Placement2D:
    """An IfcAxis2Placement2D: 2D location + optional RefDirection in the XY plane."""

    def __init__(self, ratios: list[float] | None = None) -> None:
        self.Location = _FakePoint([0.0, 0.0])
        self.RefDirection = None if ratios is None else _FakeDirection(ratios)

    def is_a(self, name: str | None = None) -> bool | str:
        return "IfcAxis2Placement2D" if name is None else name == "IfcAxis2Placement2D"


class _FakeLocalPlacement2D:
    def __init__(self, ratios: list[float] | None = None) -> None:
        self.PlacementRelTo = None
        self.RelativePlacement = _FakeAxis2Placement2D(ratios)

    def is_a(self, name: str | None = None) -> bool | str:
        return "IfcLocalPlacement" if name is None else name == "IfcLocalPlacement"


class _FakeElement:
    def __init__(self, express_id: int) -> None:
        self._id = express_id

    def id(self) -> int:
        return self._id


class _FakeBoundary:
    def __init__(
        self,
        element: _FakeElement,
        space: _FakeSpace,
        geometry: _FakeConnectionGeometry | None,
    ) -> None:
        self.RelatedBuildingElement = element
        self.RelatingSpace = space
        self.ConnectionGeometry = geometry


class _FakeModel:
    def __init__(self, boundaries: list[Any]) -> None:
        self._boundaries = boundaries

    def by_type(self, entity_type: str) -> list[Any]:
        return self._boundaries if entity_type == "IfcRelSpaceBoundary" else []


class _FakeNotPlane:
    def is_a(self, name: str) -> bool:
        return False


def _boundary(
    element_id: int,
    space_id: int,
    ratios: list[float],
    placement: Any = None,
) -> _FakeBoundary:
    return _FakeBoundary(
        _FakeElement(element_id),
        _FakeSpace(space_id, placement),
        _FakeConnectionGeometry(_FakeBoundedPlane(ratios)),
    )


# --- local placement matrix -------------------------------------------------


def test_placement_matrix_axis2placement3d_rotates_local_x() -> None:
    """An IfcAxis2Placement3D maps local +X onto the given RefDirection."""
    placement = _FakeLocalPlacement([0.0, 1.0, 0.0])
    matrix = get_local_placement(placement)
    assert matrix.shape == (4, 4)
    np.testing.assert_array_almost_equal(matrix[3], [0, 0, 0, 1])
    # Local +X (1,0,0) should map onto RefDirection (0,1,0): first column = [0, 1, 0].
    np.testing.assert_array_almost_equal(matrix[:3, 0], [0, 1, 0])


def test_placement_matrix_axis2placement2d_is_not_identity() -> None:
    """An IfcAxis2Placement2D yields a real transform, not an identity fallback.

    Regression test for B-A: the matrix used to only recognise
    ``IfcAxis2Placement3D``, so a valid 2D-placed element silently degraded to
    identity (position/rotation lost). A 2D RefDirection of +Y rotates local X
    onto +Y while Z stays global.
    """
    placement = _FakeLocalPlacement2D([0.0, 1.0])
    matrix = get_local_placement(placement)
    assert matrix.shape == (4, 4)
    # Not the identity fallback.
    assert not np.allclose(matrix, np.eye(4))
    # Local X maps to RefDirection (world +Y): first column = [0, 1, 0].
    np.testing.assert_array_almost_equal(matrix[:3, 0], [0, 1, 0])
    # Local Z stays global +Z.
    np.testing.assert_array_almost_equal(matrix[:3, 2], [0, 0, 1])


def test_placement_matrix_axis2placement2d_defaults_to_identity_rotation() -> None:
    """A 2D placement without RefDirection rotates by 0 (local X = world +X)."""
    placement = _FakeLocalPlacement2D(None)
    matrix = get_local_placement(placement)
    np.testing.assert_array_almost_equal(matrix[:3, :3], np.eye(3))
    np.testing.assert_array_almost_equal(matrix[3], [0, 0, 0, 1])


def test_placement_matrix_none_returns_identity() -> None:
    """A missing placement yields the 4x4 identity."""
    matrix = get_local_placement(None)
    assert matrix.shape == (4, 4)
    np.testing.assert_array_almost_equal(matrix, np.eye(4))


def test_placement_matrix_axis2placement3d_none_axis_and_refdirection() -> None:
    """F4 regression: an ``IfcAxis2Placement3D`` may omit ``Axis`` and
    ``RefDirection`` (both optional in IFC). The hand-rolled matrix dereferenced
    the bare ``None`` (``AttributeError``); the ifcopenshell resolver defaults
    them to global +Z and local +X and yields a valid matrix instead."""
    placement = _FakeLocalPlacement(None)
    matrix = get_local_placement(placement)
    assert matrix.shape == (4, 4)
    # Rotation is the identity (z=+Z, x=+X), location the origin.
    np.testing.assert_array_almost_equal(matrix[:3, :3], np.eye(3))
    np.testing.assert_array_almost_equal(matrix[3], [0, 0, 0, 1])


# --- build_space_boundary_map ---------------------------------------------------


def test_boundary_map_rotates_local_normal_into_world() -> None:
    """A boundary normal stored in the space's local frame is rotated to world."""
    # Space placement maps local +X onto world +Y: the plane's local +X normal
    # (0, 1, 0) is the world direction toward the space.
    placement = _FakeLocalPlacement([0.0, 1.0, 0.0])
    model = _FakeModel([_boundary(10, 20, [1.0, 0.0, 0.0], placement)])

    mapping = build_space_boundary_map(model)

    assert set(mapping) == {10}
    space, normal = mapping[10][0]
    assert space.id() == 20
    np.testing.assert_allclose(normal, [0.0, 1.0, 0.0], atol=1e-9)


def test_boundary_map_keeps_axis_of_space_without_placement() -> None:
    model = _FakeModel([_boundary(10, 20, [0.0, 0.0, 1.0])])

    mapping = build_space_boundary_map(model)

    np.testing.assert_allclose(mapping[10][0][1], [0.0, 0.0, 1.0], atol=1e-9)


def test_boundary_map_skips_non_planar_and_missing_geometry() -> None:
    curved = _boundary(10, 20, [0.0, 0.0, 1.0])
    curved.ConnectionGeometry.SurfaceOnRelatingElement.BasisSurface = _FakeNotPlane()
    no_geometry = _FakeBoundary(_FakeElement(11), _FakeSpace(21), None)
    no_element = _FakeBoundary(None, _FakeSpace(22), None)  # type: ignore[arg-type]
    no_space = _FakeBoundary(_FakeElement(13), None, None)  # type: ignore[arg-type]
    model = _FakeModel([curved, no_geometry, no_element, no_space])

    assert build_space_boundary_map(model) == {}


def test_boundary_map_falls_back_to_surface_on_related_element() -> None:
    boundary = _FakeBoundary(
        _FakeElement(10),
        _FakeSpace(20),
        _FakeConnectionGeometry(
            None, related_surface=_FakeBoundedPlane([1.0, 0.0, 0.0])
        ),
    )

    mapping = build_space_boundary_map(_FakeModel([boundary]))

    np.testing.assert_allclose(mapping[10][0][1], [1.0, 0.0, 0.0], atol=1e-9)


def test_boundary_map_defaults_missing_plane_axis_to_global_z() -> None:
    boundary = _boundary(10, 20, [1.0, 0.0, 0.0])
    boundary.ConnectionGeometry.SurfaceOnRelatingElement.BasisSurface.Position.Axis = (
        None
    )

    mapping = build_space_boundary_map(_FakeModel([boundary]))

    np.testing.assert_allclose(mapping[10][0][1], [0.0, 0.0, 1.0], atol=1e-9)


# --- resolve_facing_sides ---------------------------------------------------------


def test_resolve_sides_positive_side() -> None:
    boundaries = [(_FakeSpace(20), np.array([0.0, 0.0, 1.0]))]

    sides = resolve_facing_sides(boundaries, {20}, np.array([0.0, 0.0, 1.0]))

    assert len(sides) == 1
    np.testing.assert_allclose(sides[0][0], [0.0, 0.0, 1.0], atol=1e-9)
    assert sides[0][1].id() == 20


def test_resolve_sides_negative_side() -> None:
    boundaries = [(_FakeSpace(20), np.array([-1.0, 0.0, 0.0]))]

    sides = resolve_facing_sides(boundaries, {20}, np.array([1.0, 0.0, 0.0]))

    assert len(sides) == 1
    np.testing.assert_allclose(sides[0][0], [-1.0, 0.0, 0.0], atol=1e-9)


def test_resolve_sides_is_independent_of_the_axis_sign() -> None:
    boundaries = [(_FakeSpace(20), np.array([-1.0, 0.0, 0.0]))]

    flipped = resolve_facing_sides(boundaries, {20}, np.array([-2.0, 0.0, 0.0]))

    assert len(flipped) == 1
    np.testing.assert_allclose(flipped[0][0], [-1.0, 0.0, 0.0], atol=1e-9)


def test_resolve_sides_both_sides() -> None:
    boundaries = [
        (_FakeSpace(20), np.array([0.0, 0.0, 1.0])),
        (_FakeSpace(21), np.array([0.0, 0.0, -1.0])),
    ]

    sides = resolve_facing_sides(boundaries, {20, 21}, np.array([0.0, 0.0, 1.0]))

    assert len(sides) == 2
    by_space = {side[1].id(): side[0] for side in sides}
    np.testing.assert_allclose(by_space[20], [0.0, 0.0, 1.0], atol=1e-9)
    np.testing.assert_allclose(by_space[21], [0.0, 0.0, -1.0], atol=1e-9)


def test_resolve_sides_entry_order_follows_boundary_order() -> None:
    boundaries = [
        (_FakeSpace(21), np.array([0.0, 0.0, -1.0])),
        (_FakeSpace(20), np.array([0.0, 0.0, 1.0])),
    ]

    sides = resolve_facing_sides(boundaries, {20, 21}, np.array([0.0, 0.0, 1.0]))

    assert [side[1].id() for side in sides] == [21, 20]


def test_resolve_sides_no_side_for_parallel_boundaries() -> None:
    # A boundary on the host's end face is perpendicular to the side axis and
    # never selects a side.
    boundaries = [(_FakeSpace(20), np.array([0.0, 1.0, 0.0]))]

    sides = resolve_facing_sides(boundaries, {20}, np.array([0.0, 0.0, 1.0]))

    assert sides == []


def test_resolve_sides_ignores_boundaries_of_other_spaces() -> None:
    boundaries = [(_FakeSpace(20), np.array([0.0, 0.0, 1.0]))]

    sides = resolve_facing_sides(boundaries, {99}, np.array([0.0, 0.0, 1.0]))

    assert sides == []


def test_resolve_sides_no_side_without_boundaries() -> None:
    sides = resolve_facing_sides([], {20}, np.array([1.0, 0.0, 0.0]))

    assert sides == []


def test_resolve_sides_no_side_for_degenerate_axis() -> None:
    boundaries = [(_FakeSpace(20), np.array([1.0, 0.0, 0.0]))]

    sides = resolve_facing_sides(boundaries, {20}, np.array([0.0, 0.0, 0.0]))

    assert sides == []


def test_resolve_sides_multiple_spaces_same_side() -> None:
    boundaries = [
        (_FakeSpace(20), np.array([0.0, 0.0, 1.0])),
        (_FakeSpace(21), np.array([0.0, 0.0, 1.0])),
    ]

    sides = resolve_facing_sides(boundaries, {20, 21}, np.array([0.0, 0.0, 1.0]))

    assert len(sides) == 1
    assert sides[0][1].id() == 20


# --- bound_space_ids_by_slug ------------------------------------------------------


def test_bound_space_ids_by_slug_empty_when_nothing_bound() -> None:
    assert bound_space_ids_by_slug([], node="test_node") == {}


def test_bound_space_ids_by_slug_groups_by_slug() -> None:
    ids = bound_space_ids_by_slug(
        ["main:expr:1", "other:expr:2", "main:expr:3"], node="test_node"
    )

    assert ids == {"main": {1, 3}, "other": {2}}


def test_bound_space_ids_by_slug_rejects_non_element_references() -> None:
    with pytest.raises(ValueError, match="test_node requires IFC element references"):
        bound_space_ids_by_slug(["gen:some-object"], node="test_node")


# --- resolve_sides_by_geometry -----------------------------------------------------

# Probe frame shared by the tests: the opening sits at the origin, its thickness
# axis is +X, its width axis +Y. The probes span x in [0.17, 0.57] (and their
# mirror) and y in [-0.7, 0.7] (half width 0.5 + 0.2 margin).
_PROBE_AXIS = np.array([1.0, 0.0, 0.0])
_PROBE_LONG_AXIS = np.array([0.0, 1.0, 0.0])
_PROBE_CENTER = np.zeros(3)
_PROBE_HALF_WIDTH = 0.5
_PROBE_HALF_THICKNESS = 0.15


def _space_context(*meshes: tuple[int, trimesh.Trimesh]) -> ExecutionContext:
    """An execution context whose geometry cache holds the given space meshes."""
    cache = {f"main:expr:{space_id}": mesh for space_id, mesh in meshes}
    return ExecutionContext(models={"main": ifcopenshell.file()}, geometry_cache=cache)


def _empty_context() -> ExecutionContext:
    """An execution context with an empty geometry cache (and no model use)."""
    return ExecutionContext(models={"main": ifcopenshell.file()})


def _box_mesh(x0: float, x1: float, y0: float, y1: float) -> trimesh.Trimesh:
    """An axis-aligned box mesh spanning x0..x1, y0..y1 in plan (3 m tall)."""
    mesh = trimesh.creation.box(extents=[x1 - x0, y1 - y0, 3.0])
    mesh.apply_translation([(x0 + x1) / 2.0, (y0 + y1) / 2.0, 1.5])
    return mesh


def _resolve_geometry_sides(
    context: ExecutionContext,
    boundaries: list[tuple[Any, np.ndarray]],
    space_ids: set[int],
    axis: np.ndarray = _PROBE_AXIS,
    long_axis: np.ndarray = _PROBE_LONG_AXIS,
) -> dict[int, np.ndarray]:
    return resolve_sides_by_geometry(
        context,
        "main",
        boundaries,
        space_ids,
        axis,
        long_axis,
        _PROBE_CENTER,
        _PROBE_HALF_WIDTH,
        _PROBE_HALF_THICKNESS,
    )


def test_geometry_side_single_side() -> None:
    """A room whose footprint lies on the +axis side resolves to +axis."""
    context = _space_context((20, _box_mesh(0.3, 3.0, -1.0, 1.0)))
    boundaries = [(_FakeSpace(20), np.array([1.0, 0.0, 0.0]))]

    verdict = _resolve_geometry_sides(context, boundaries, {20})

    assert set(verdict) == {20}
    np.testing.assert_allclose(verdict[20], [1.0, 0.0, 0.0], atol=1e-9)


def test_geometry_side_overrides_flipped_normal() -> None:
    """The door-37284 pattern: an L-shaped room on -X whose boundary normal
    points +X (away from the room). The footprint decides, not the normal."""
    body = _box_mesh(-3.0, -0.3, -1.0, 1.0)
    arm = _box_mesh(-3.0, -2.4, 1.0, 3.0)  # distant L-arm, outside the probes
    mesh = trimesh.util.concatenate([body, arm])
    context = _space_context((20, mesh))
    boundaries = [(_FakeSpace(20), np.array([1.0, 0.0, 0.0]))]  # flipped

    verdict = _resolve_geometry_sides(context, boundaries, {20})

    np.testing.assert_allclose(verdict[20], [-1.0, 0.0, 0.0], atol=1e-9)


def test_geometry_side_both_sides_larger_area_wins() -> None:
    """A space covering both sides resolves to the side with the larger
    probe intersection."""
    main = _box_mesh(0.3, 3.0, -1.0, 1.0)
    sliver = _box_mesh(-0.3, -0.2, -0.1, 0.1)  # small piece on -X
    mesh = trimesh.util.concatenate([main, sliver])
    context = _space_context((20, mesh))
    boundaries = [(_FakeSpace(20), np.array([1.0, 0.0, 0.0]))]

    verdict = _resolve_geometry_sides(context, boundaries, {20})

    np.testing.assert_allclose(verdict[20], [1.0, 0.0, 0.0], atol=1e-9)


def test_geometry_side_both_sides_tie_is_undecided() -> None:
    """A space surrounding the opening hits both probes alike: no verdict
    (the caller falls back to the normal-based side)."""
    context = _space_context((20, _box_mesh(-3.0, 3.0, -1.0, 1.0)))
    boundaries = [(_FakeSpace(20), np.array([1.0, 0.0, 0.0]))]

    assert _resolve_geometry_sides(context, boundaries, {20}) == {}


def test_geometry_side_without_cached_mesh() -> None:
    """No mesh in the geometry cache: no verdict (the fallback decides)."""
    context = _empty_context()
    boundaries = [(_FakeSpace(20), np.array([1.0, 0.0, 0.0]))]

    assert _resolve_geometry_sides(context, boundaries, {20}) == {}


def test_geometry_side_beyond_probe_reach() -> None:
    """A room starting past the probe depth: no verdict."""
    context = _space_context((20, _box_mesh(2.0, 5.0, -1.0, 1.0)))
    boundaries = [(_FakeSpace(20), np.array([1.0, 0.0, 0.0]))]

    assert _resolve_geometry_sides(context, boundaries, {20}) == {}


def test_geometry_side_ignores_unbound_spaces() -> None:
    """A boundary whose space is not bound is never consulted."""
    context = _space_context((20, _box_mesh(0.3, 3.0, -1.0, 1.0)))
    boundaries = [(_FakeSpace(20), np.array([1.0, 0.0, 0.0]))]

    assert _resolve_geometry_sides(context, boundaries, {99}) == {}


def test_geometry_side_sloped_wall() -> None:
    """An axis not parallel to a coordinate axis: the oriented probe
    rectangles still hit the room on the correct side."""
    angle = math.radians(30.0)
    axis = np.array([math.cos(angle), math.sin(angle), 0.0])
    long_axis = np.array([-math.sin(angle), math.cos(angle), 0.0])
    # A 2 m box whose near face sits 0.5 m from the opening centre along +axis.
    mesh = trimesh.creation.box(extents=[2.0, 2.0, 3.0])
    mesh.apply_transform(trimesh.transformations.rotation_matrix(angle, [0, 0, 1]))
    mesh.apply_translation(axis * 1.5 + np.array([0.0, 0.0, 1.5]))
    context = _space_context((20, mesh))
    boundaries = [(_FakeSpace(20), axis)]

    verdict = _resolve_geometry_sides(context, boundaries, {20}, axis, long_axis)

    np.testing.assert_allclose(verdict[20], axis, atol=1e-9)


def test_geometry_side_vertical_axis() -> None:
    """A vertical axis (a horizontal opening) degenerates the XY probes: no
    verdict."""
    context = _space_context((20, _box_mesh(-3.0, 3.0, -1.0, 1.0)))
    boundaries = [(_FakeSpace(20), np.array([0.0, 0.0, 1.0]))]

    verdict = _resolve_geometry_sides(
        context, boundaries, {20}, np.array([0.0, 0.0, 1.0]), _PROBE_LONG_AXIS
    )

    assert verdict == {}


def test_geometry_side_degenerate_axes() -> None:
    """Zero-length axis or long axis: no verdict, no probing."""
    context = _space_context((20, _box_mesh(0.3, 3.0, -1.0, 1.0)))
    boundaries = [(_FakeSpace(20), np.array([1.0, 0.0, 0.0]))]

    assert _resolve_geometry_sides(context, boundaries, {20}, np.zeros(3)) == {}
    assert (
        _resolve_geometry_sides(context, boundaries, {20}, _PROBE_AXIS, np.zeros(3))
        == {}
    )


def test_geometry_side_footprint_cache_memoises() -> None:
    """Misses are memoised, and a cached footprint decides without the
    geometry cache."""
    context = _empty_context()
    boundaries = [(_FakeSpace(20), np.array([1.0, 0.0, 0.0]))]
    cache: dict[tuple[str, int], Polygon | None] = {}

    # First call: no mesh → no verdict; the miss is recorded.
    assert (
        resolve_sides_by_geometry(
            context,
            "main",
            boundaries,
            {20},
            _PROBE_AXIS,
            _PROBE_LONG_AXIS,
            _PROBE_CENTER,
            _PROBE_HALF_WIDTH,
            _PROBE_HALF_THICKNESS,
            cache,
        )
        == {}
    )
    assert cache == {("main", 20): None}

    # A cached footprint decides without touching the geometry cache.
    cache = {("main", 20): Polygon([(0.3, -1.0), (3.0, -1.0), (3.0, 1.0), (0.3, 1.0)])}
    verdict = resolve_sides_by_geometry(
        context,
        "main",
        boundaries,
        {20},
        _PROBE_AXIS,
        _PROBE_LONG_AXIS,
        _PROBE_CENTER,
        _PROBE_HALF_WIDTH,
        _PROBE_HALF_THICKNESS,
        cache,
    )
    np.testing.assert_allclose(verdict[20], [1.0, 0.0, 0.0], atol=1e-9)


def test_adjacent_sides_same_side_opposite_normals_yields_one_entry() -> None:
    """F1 regression: two spaces on the SAME side of the host whose boundary
    normals are stored with opposite signs (one pointing away). A normal-vote
    dedup that runs before the geometric verdict would emit two entries on the
    same physical side (or drop one); deduplicating by the *resolved* side
    collapses them to exactly one."""
    context = _space_context(
        (20, _box_mesh(0.3, 3.0, -1.0, 1.0)),
        (21, _box_mesh(0.3, 3.0, -2.0, 2.0)),
    )
    boundaries = [
        (_FakeSpace(20), np.array([1.0, 0.0, 0.0])),
        (_FakeSpace(21), np.array([-1.0, 0.0, 0.0])),  # opposite sign, same body
    ]
    frame = OpeningProbeFrame(
        _PROBE_LONG_AXIS, _PROBE_CENTER, _PROBE_HALF_WIDTH, _PROBE_HALF_THICKNESS
    )

    sides = resolve_adjacent_sides(
        context, "main", boundaries, {20, 21}, _PROBE_AXIS, frame
    )

    assert len(sides) == 1
    np.testing.assert_allclose(sides[0][0], [1.0, 0.0, 0.0], atol=1e-9)
    assert sides[0][1].id() == 20


def test_adjacent_sides_opposite_sides_each_emits_an_entry() -> None:
    """F1 regression: two spaces on OPPOSITE sides with one flanking normal
    inverted. The old ordering dropped the geometrically-verdict side entirely
    before it could override the wrong normal vote; ``resolve_adjacent_sides``
    keeps one entry per resolved side."""
    context = _space_context(
        (20, _box_mesh(0.3, 3.0, -1.0, 1.0)),  # +X
        (21, _box_mesh(-3.0, -0.3, -1.0, 1.0)),  # -X
    )
    boundaries = [
        (_FakeSpace(20), np.array([1.0, 0.0, 0.0])),
        (_FakeSpace(21), np.array([1.0, 0.0, 0.0])),  # away-from-room stored normal
    ]
    frame = OpeningProbeFrame(
        _PROBE_LONG_AXIS, _PROBE_CENTER, _PROBE_HALF_WIDTH, _PROBE_HALF_THICKNESS
    )

    sides = resolve_adjacent_sides(
        context, "main", boundaries, {20, 21}, _PROBE_AXIS, frame
    )

    assert len(sides) == 2
    by_space = {side[1].id(): side[0] for side in sides}
    np.testing.assert_allclose(by_space[20], [1.0, 0.0, 0.0], atol=1e-9)
    np.testing.assert_allclose(by_space[21], [-1.0, 0.0, 0.0], atol=1e-9)
