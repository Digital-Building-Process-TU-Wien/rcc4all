"""Unit tests for the adjacent-space lookup in ``util/spaces.py``."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from rcc4all_runner.util.spaces import (
    bound_space_ids_by_slug,
    build_space_boundary_map,
    resolve_facing_sides,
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

    def is_a(self, name: str) -> bool:
        return name == "IfcLocalPlacement"


class _FakeAxis2Placement3D:
    def __init__(self, ratios: list[float]) -> None:
        self.Location = _FakePoint([0.0, 0.0, 0.0])
        self.Axis = _FakeDirection([0.0, 0.0, 1.0])
        self.RefDirection = _FakeDirection(ratios)

    def is_a(self, name: str) -> bool:
        return name == "IfcAxis2Placement3D"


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
