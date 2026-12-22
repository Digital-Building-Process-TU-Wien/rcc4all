from __future__ import annotations

import asyncio
import importlib
from pathlib import Path
from typing import Any, Literal

import ifcopenshell
import ifcopenshell.geom
import numpy as np
import pytest
import trimesh
from pydantic import ValidationError

from rcc4all_runner.nodes.base import ExecutionContext
from rcc4all_runner.nodes.get_element_creation_position_door.get_element_creation_position_door import (
    ElementRotation,
    GetElementCreationPositionDoorInputs,
    GetElementCreationPositionDoorResult,
    GetElementCreationPositionDoorSettings,
    _center_position,  # pyright: ignore[reportPrivateUsage]
    _clip_edge,  # pyright: ignore[reportPrivateUsage]
    _clip_opening_to_wall_polygon,  # pyright: ignore[reportPrivateUsage]
    _collect_descendant_shapes,  # pyright: ignore[reportPrivateUsage]
    _extract_4_corners,  # pyright: ignore[reportPrivateUsage]
    _get_composed_body_mesh,  # pyright: ignore[reportPrivateUsage]
    _get_element_centroid,  # pyright: ignore[reportPrivateUsage]
    _get_footprint_points,  # pyright: ignore[reportPrivateUsage]
    _get_rotation_angles,  # pyright: ignore[reportPrivateUsage]
    _get_thickness_info,  # pyright: ignore[reportPrivateUsage]
    _line_intersection_2d,  # pyright: ignore[reportPrivateUsage]
    _round_position,  # pyright: ignore[reportPrivateUsage]
    _sort_polygon_ccw,  # pyright: ignore[reportPrivateUsage]
    get_element_creation_position_door,
)
from rcc4all_runner.util.curved_host import (  # pyright: ignore[reportPrivateUsage]
    _curved_host_analysis,
    _curved_host_at_cutter,
)
from rcc4all_runner.util.geometry import (
    GEOMETRY_LIBRARY,
    build_geometry_cache,
    reshape_flat,
)
from rcc4all_runner.util.openings import build_opening_to_wall_map
from rcc4all_runner.util.references import expr_key
from rcc4all_runner.util.spaces import (
    build_space_boundary_map,
    opening_space_boundaries,
)

door_node_module = importlib.import_module(
    "rcc4all_runner.nodes.get_element_creation_position_door."
    "get_element_creation_position_door"
)

TEST_DATA_DIR = (
    Path(__file__).resolve().parents[5] / "tests" / "testdata" / "models" / "buildings"
)


@pytest.fixture
def test_model_with_door() -> ifcopenshell.file:
    """Load a real IFC model with doors that have geometry."""
    ifc_path = TEST_DATA_DIR / "CustomTestModel-EscapeRouteAnalysis-ZDB-v3.ifc"
    return ifcopenshell.open(str(ifc_path))


@pytest.fixture
def context(test_model_with_door: ifcopenshell.file) -> ExecutionContext:
    return ExecutionContext(ifc_model=test_model_with_door, node_outputs={})


def test_get_element_creation_position_door_p7_center(
    context: ExecutionContext,
) -> None:
    """Test P7 center point extraction for a single door using centroid method."""
    door = context.ifc_model.by_type("IfcDoor")[0]
    express_id = door.id()

    result = asyncio.run(
        get_element_creation_position_door(
            GetElementCreationPositionDoorSettings(point_index=7),
            GetElementCreationPositionDoorInputs(
                express_ids=[f"main:expr:{express_id}"]
            ),
            context,
        )
    )

    assert isinstance(result, GetElementCreationPositionDoorResult)
    assert len(result.elements) == 1
    assert result.elements[0].express_id == f"main:expr:{express_id}"
    assert result.elements[0].point_index == 7
    # Centroid returns 3D coordinates [x, y, z]
    assert len(result.elements[0].position) == 3
    assert all(isinstance(coord, float) for coord in result.elements[0].position)


def test_get_element_creation_position_door_multiple_doors(
    context: ExecutionContext,
) -> None:
    """Test processing multiple doors at once."""
    all_doors = context.ifc_model.by_type("IfcDoor")
    express_ids = [door.id() for door in all_doors]

    result = asyncio.run(
        get_element_creation_position_door(
            GetElementCreationPositionDoorSettings(point_index=7),
            GetElementCreationPositionDoorInputs(
                express_ids=[f"main:expr:{id}" for id in express_ids]
            ),
            context,
        )
    )

    assert len(result.elements) == len(all_doors)
    # All IDs should be present
    result_ids = {int(elem.express_id.split(":")[-1]) for elem in result.elements}
    assert set(express_ids) == result_ids
    # All should have point_index 7
    assert all(elem.point_index == 7 for elem in result.elements)


def test_get_element_creation_position_door_centroid_returns_3d_point(
    context: ExecutionContext,
) -> None:
    """Test that centroid method returns proper 3D coordinates."""
    all_doors = context.ifc_model.by_type("IfcDoor")
    express_ids = [door.id() for door in all_doors[:3]]  # Test first 3 doors

    result = asyncio.run(
        get_element_creation_position_door(
            GetElementCreationPositionDoorSettings(point_index=7),
            GetElementCreationPositionDoorInputs(
                express_ids=[f"main:expr:{id}" for id in express_ids]
            ),
            context,
        )
    )

    # All doors with geometry should return positions
    assert len(result.elements) > 0
    for elem in result.elements:
        assert len(elem.position) == 3
        # Coordinates should be reasonable (not NaN or infinite)
        assert all(coord == coord for coord in elem.position)  # NaN check
        assert all(abs(coord) < 1e6 for coord in elem.position)  # Reasonable bounds


def test_get_element_creation_position_door_empty_input(
    context: ExecutionContext,
) -> None:
    """Test with empty express_ids list."""
    result = asyncio.run(
        get_element_creation_position_door(
            GetElementCreationPositionDoorSettings(point_index=7),
            GetElementCreationPositionDoorInputs(express_ids=[]),
            context,
        )
    )

    assert len(result.elements) == 0


def test_get_element_creation_position_door_invalid_express_id(
    context: ExecutionContext,
) -> None:
    """Unknown express IDs are reported as errors, not silently skipped."""
    result = asyncio.run(
        get_element_creation_position_door(
            GetElementCreationPositionDoorSettings(point_index=7),
            GetElementCreationPositionDoorInputs(
                express_ids=["main:expr:99999999", "main:expr:88888888"]
            ),
            context,
        )
    )

    # No elements, but one error entry per unknown ID
    assert result.elements == []
    assert [error.express_id for error in result.errors] == [
        "main:expr:99999999",
        "main:expr:88888888",
    ]
    assert all(error.error == "element not found" for error in result.errors)
    assert all(error.element_type is None for error in result.errors)


def test_get_element_creation_position_door_mixed_valid_invalid(
    context: ExecutionContext,
) -> None:
    """Test that valid IDs are processed even with invalid IDs in the list."""
    door = context.ifc_model.by_type("IfcDoor")[0]
    valid_id = door.id()

    result = asyncio.run(
        get_element_creation_position_door(
            GetElementCreationPositionDoorSettings(point_index=7),
            GetElementCreationPositionDoorInputs(
                express_ids=[
                    f"main:expr:{valid_id}",
                    "main:expr:99999999",
                    "main:expr:88888888",
                ]
            ),
            context,
        )
    )

    # Only the valid ID should be processed
    assert len(result.elements) == 1
    assert result.elements[0].express_id == f"main:expr:{valid_id}"

    # The invalid IDs are reported as errors
    assert len(result.errors) == 2
    assert all(error.error == "element not found" for error in result.errors)


def test_get_element_creation_position_door_malformed_reference_errors_per_element(
    context: ExecutionContext,
) -> None:
    """A malformed reference is a per-element error entry, not a whole-run abort.

    Previously ``parse_element_refs`` parsed the entire list up front and raised
    on the first bad reference, failing the whole run. Now each input is parsed
    on its own, so a bad string is recorded as an error while valid IDs still
    resolve.
    """
    door = context.ifc_model.by_type("IfcDoor")[0]
    valid_id = door.id()

    result = asyncio.run(
        get_element_creation_position_door(
            GetElementCreationPositionDoorSettings(point_index=7),
            GetElementCreationPositionDoorInputs(
                express_ids=[
                    "main:expr:abc",  # malformed ID portion
                    f"main:expr:{valid_id}",  # valid -> still processed
                    "gen:12345",  # not an IFC element reference
                ]
            ),
            context,
        )
    )

    # The valid element is still processed.
    assert len(result.elements) == 1
    assert result.elements[0].express_id == f"main:expr:{valid_id}"

    # Both malformed/non-element inputs become per-element error entries.
    assert len(result.errors) == 2
    assert all(error.element_type is None for error in result.errors)
    for error in result.errors:
        assert error.error == "invalid element reference"
    assert [error.express_id for error in result.errors] == [
        "main:expr:abc",
        "gen:12345",
    ]


def test_get_element_creation_position_door_not_a_door(
    context: ExecutionContext,
) -> None:
    """Non-door/wall entities are skipped in side modes (P1-P6) but still
    yield their centroid in center mode (P7)."""
    space = context.ifc_model.by_type("IfcSpace")[0]

    # Side mode: unsupported entity types are reported as errors
    result_side = asyncio.run(
        get_element_creation_position_door(
            GetElementCreationPositionDoorSettings(point_index=1),
            GetElementCreationPositionDoorInputs(
                express_ids=[f"main:expr:{space.id()}"]
            ),
            context,
        )
    )
    assert result_side.elements == []
    assert len(result_side.errors) == 1
    assert result_side.errors[0].error == "unsupported element type"
    assert result_side.errors[0].element_type == "IfcSpace"

    # Center mode: any element type yields its centroid
    result_center = asyncio.run(
        get_element_creation_position_door(
            GetElementCreationPositionDoorSettings(point_index=7),
            GetElementCreationPositionDoorInputs(
                express_ids=[f"main:expr:{space.id()}"]
            ),
            context,
        )
    )
    assert len(result_center.elements) == 1
    entry = result_center.elements[0]
    assert entry.element_type == "IfcSpace"
    centroid = _get_element_centroid(space, model=context.ifc_model)
    assert centroid is not None
    assert entry.position == _round_position(centroid)


def test_get_element_creation_position_door_all_corners(
    context: ExecutionContext,
) -> None:
    """Test all corner points (P1-P4) for a door opening."""
    door = context.ifc_model.by_type("IfcDoor")[0]
    express_id = door.id()

    # Test all 5 points (P1-P4, P7)
    all_positions = {}
    for point_index in [1, 2, 3, 4, 7]:
        result = asyncio.run(
            get_element_creation_position_door(
                GetElementCreationPositionDoorSettings(point_index=point_index),  # pyright: ignore[reportArgumentType]
                GetElementCreationPositionDoorInputs(
                    express_ids=[f"main:expr:{express_id}"]
                ),
                context,
            )
        )
        assert len(result.elements) == 1
        assert result.elements[0].point_index == point_index
        all_positions[point_index] = result.elements[0].position

    # P7 (centroid) should be approximately the average of P1-P4
    p1_p4 = np.array([all_positions[i] for i in [1, 2, 3, 4]])
    centroid_expected = p1_p4.mean(axis=0).tolist()
    p7_actual = all_positions[7]

    # Check that centroid is close to average of corners (within 1cm)
    for i in range(3):
        assert abs(centroid_expected[i] - p7_actual[i]) < 0.01


def test_get_element_creation_position_door_p5_p6_midpoints(
    context: ExecutionContext,
) -> None:
    """Test P5 and P6 midpoint calculation for a door opening."""
    door = context.ifc_model.by_type("IfcDoor")[0]
    express_id = door.id()

    # Get all corner points and midpoints
    all_positions = {}
    for point_index in [1, 2, 3, 4, 5, 6]:
        result = asyncio.run(
            get_element_creation_position_door(
                GetElementCreationPositionDoorSettings(point_index=point_index),  # pyright: ignore[reportArgumentType]
                GetElementCreationPositionDoorInputs(
                    express_ids=[f"main:expr:{express_id}"]
                ),
                context,
            )
        )
        assert len(result.elements) == 1
        all_positions[point_index] = result.elements[0].position

    p1 = np.array(all_positions[1])
    p2 = np.array(all_positions[2])
    p3 = np.array(all_positions[3])
    p4 = np.array(all_positions[4])
    p5 = np.array(all_positions[5])
    p6 = np.array(all_positions[6])

    # P5 should be midpoint between P1 and P2
    p5_expected = (p1 + p2) / 2
    for i in range(3):
        assert abs(p5[i] - p5_expected[i]) < 0.01  # Within 1cm

    # P6 should be midpoint between P3 and P4
    p6_expected = (p3 + p4) / 2
    for i in range(3):
        assert abs(p6[i] - p6_expected[i]) < 0.01  # Within 1cm


def test_thickness_detection_equal(
    context: ExecutionContext,
) -> None:
    """Test thickness detection when opening thickness == wall thickness."""
    door = context.ifc_model.by_type("IfcDoor")[0]
    express_id = door.id()

    # Find opening and wall
    opening = None
    for rel in context.ifc_model.by_type("IfcRelFillsElement"):
        if rel.RelatedBuildingElement and rel.RelatedBuildingElement.id() == express_id:
            opening = rel.RelatingOpeningElement
            break

    assert opening is not None

    wall = None
    for rel in context.ifc_model.by_type("IfcRelVoidsElement"):
        if rel.RelatedOpeningElement and rel.RelatedOpeningElement.id() == opening.id():
            wall = rel.RelatingBuildingElement
            break

    assert wall is not None

    # Get bottom vertices directly (world coordinates)
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    settings.set("weld-vertices", True)
    settings.set("context-types", ["Body"])

    opening_shape = ifcopenshell.geom.create_shape(settings, opening)
    opening_verts = np.array(opening_shape.geometry.verts).reshape((-1, 3))  # pyright: ignore[reportAttributeAccessIssue]
    min_z = opening_verts[:, 2].min()
    opening_bottom = opening_verts[np.isclose(opening_verts[:, 2], min_z, atol=0.001)]

    wall_shape = ifcopenshell.geom.create_shape(settings, wall)
    wall_verts = np.array(wall_shape.geometry.verts).reshape((-1, 3))  # pyright: ignore[reportAttributeAccessIssue]
    min_z = wall_verts[:, 2].min()
    wall_bottom = wall_verts[np.isclose(wall_verts[:, 2], min_z, atol=0.001)]

    # Get thickness info (direct from bottom vertices)
    thickness_info = _get_thickness_info(
        opening_bottom,
        wall_bottom,
        tolerance=0.01,
    )

    # Both thicknesses should be detected
    assert thickness_info.opening_thickness > 0.0
    assert thickness_info.wall_thickness is not None
    assert thickness_info.wall_thickness > 0.0

    # In test model, opening and wall have similar thickness (~30cm)
    # With 1% tolerance, should not need clipping
    assert thickness_info.needs_clipping is False


def test_thickness_detection_wall_not_found(
    context: ExecutionContext,
) -> None:
    """Test thickness detection when wall is not found."""
    door = context.ifc_model.by_type("IfcDoor")[0]
    express_id = door.id()

    # Find opening
    opening = None
    for rel in context.ifc_model.by_type("IfcRelFillsElement"):
        if rel.RelatedBuildingElement and rel.RelatedBuildingElement.id() == express_id:
            opening = rel.RelatingOpeningElement
            break

    assert opening is not None

    # Get bottom vertices directly (world coordinates)
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    settings.set("weld-vertices", True)
    settings.set("context-types", ["Body"])

    opening_shape = ifcopenshell.geom.create_shape(settings, opening)
    opening_verts = np.array(opening_shape.geometry.verts).reshape((-1, 3))  # pyright: ignore[reportAttributeAccessIssue]
    min_z = opening_verts[:, 2].min()
    opening_bottom = opening_verts[np.isclose(opening_verts[:, 2], min_z, atol=0.001)]

    # Get thickness info with wall_bottom_vertices=None
    # Without a wall, we cannot compute opening thickness (no wall axis for projection)
    thickness_info = _get_thickness_info(
        opening_bottom,
        None,  # No wall
        tolerance=0.01,
    )

    # Opening thickness is 0.0 when no wall is available (cannot project onto wall axis)
    assert thickness_info.opening_thickness == 0.0

    # Wall thickness should be None
    assert thickness_info.wall_thickness is None

    # No clipping needed (no wall to clip to)
    assert thickness_info.needs_clipping is False


def test_build_opening_to_wall_map(
    context: ExecutionContext,
) -> None:
    """Test building opening-to-wall mapping."""
    mapping = build_opening_to_wall_map(context.ifc_model)

    # Should have at least one mapping (test model has doors)
    assert len(mapping) > 0

    # All values should be IfcWall entities
    for opening_id, wall in mapping.items():
        assert isinstance(opening_id, int)
        assert wall.is_a("IfcWall")


def test_clip_opening_to_wall_polygon(
    context: ExecutionContext,
) -> None:
    """Test vertex clipping using Sutherland-Hodgman polygon clipping (2D intersection-based)."""
    door = context.ifc_model.by_type("IfcDoor")[0]
    express_id = door.id()

    # Find opening and wall
    opening = None
    for rel in context.ifc_model.by_type("IfcRelFillsElement"):
        if rel.RelatedBuildingElement and rel.RelatedBuildingElement.id() == express_id:
            opening = rel.RelatingOpeningElement
            break

    assert opening is not None

    wall = None
    for rel in context.ifc_model.by_type("IfcRelVoidsElement"):
        if rel.RelatedOpeningElement and rel.RelatedOpeningElement.id() == opening.id():
            wall = rel.RelatingBuildingElement
            break

    assert wall is not None

    # Get bottom vertices (world coordinates)
    import ifcopenshell.geom

    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    settings.set("weld-vertices", True)
    settings.set("context-types", ["Body"])

    opening_shape = ifcopenshell.geom.create_shape(settings, opening)
    opening_verts = np.array(opening_shape.geometry.verts).reshape((-1, 3))  # pyright: ignore[reportAttributeAccessIssue]  # pyright: ignore[reportAttributeAccessIssue]
    min_z = opening_verts[:, 2].min()
    opening_bottom = opening_verts[np.isclose(opening_verts[:, 2], min_z, atol=0.001)]

    wall_shape = ifcopenshell.geom.create_shape(settings, wall)
    wall_verts = np.array(wall_shape.geometry.verts).reshape((-1, 3))  # pyright: ignore[reportAttributeAccessIssue]
    min_z = wall_verts[:, 2].min()
    wall_bottom = wall_verts[np.isclose(wall_verts[:, 2], min_z, atol=0.001)]

    # Clip vertices (Sutherland-Hodgman, no placement matrix needed)
    clipped_verts = _clip_opening_to_wall_polygon(
        opening_bottom,
        wall_bottom,
    )

    # Clipped vertices should be valid 3D coordinates (can be fewer than input)
    assert len(clipped_verts) >= 3  # At least a triangle

    # All vertices should be valid 3D coordinates
    assert clipped_verts.shape == (len(clipped_verts), 3)
    assert not np.any(np.isnan(clipped_verts))
    assert not np.any(np.isinf(clipped_verts))

    # Validate: all clipped vertices should be within wall rectangle (2D point-in-polygon test)
    # Simple approach: project onto wall axes and check bounds
    wall_center = wall_bottom.mean(axis=0)
    wall_centered = wall_bottom - wall_center
    _U, _S, Vh = np.linalg.svd(wall_centered, full_matrices=False)
    length_axis = Vh[0]
    thickness_axis = Vh[1]

    # Wall bounds
    wall_length_proj = wall_centered @ length_axis
    wall_thickness_proj = wall_centered @ thickness_axis
    wall_length_min, wall_length_max = (
        float(wall_length_proj.min()),
        float(wall_length_proj.max()),
    )
    wall_thickness_min, wall_thickness_max = (
        float(wall_thickness_proj.min()),
        float(wall_thickness_proj.max()),
    )

    # Check all clipped vertices are within bounds (with 2mm tolerance for numerical precision)
    clipped_centered = clipped_verts - wall_center
    for i in range(len(clipped_verts)):
        length_coord = float(clipped_centered[i] @ length_axis)
        thickness_coord = float(clipped_centered[i] @ thickness_axis)
        assert wall_length_min - 0.002 <= length_coord <= wall_length_max + 0.002
        assert (
            wall_thickness_min - 0.002 <= thickness_coord <= wall_thickness_max + 0.002
        )


def test_get_rotation_angles_with_placement(context: ExecutionContext) -> None:
    """Test rotation angle extraction from element placement."""
    door = context.ifc_model.by_type("IfcDoor")[0]

    if door.ObjectPlacement:
        rotation = _get_rotation_angles(door.ObjectPlacement)

        assert "rotation_x" in rotation
        assert "rotation_y" in rotation
        assert "rotation_z" in rotation

        for _key, value in rotation.items():
            assert 0.0 <= value <= 360.0
            assert isinstance(value, float)


def test_get_element_creation_position_door_includes_rotation(
    context: ExecutionContext,
) -> None:
    """Test that rotation is included in result when placement is available."""
    door = context.ifc_model.by_type("IfcDoor")[0]
    express_id = door.id()

    result = asyncio.run(
        get_element_creation_position_door(
            GetElementCreationPositionDoorSettings(point_index=7),
            GetElementCreationPositionDoorInputs(
                express_ids=[f"main:expr:{express_id}"]
            ),
            context,
        )
    )

    assert len(result.elements) == 1
    if door.ObjectPlacement:
        assert result.elements[0].rotation is not None
        assert isinstance(result.elements[0].rotation, ElementRotation)
        assert hasattr(result.elements[0].rotation, "rotation_x")
        assert hasattr(result.elements[0].rotation, "rotation_y")
        assert hasattr(result.elements[0].rotation, "rotation_z")
    else:
        assert result.elements[0].rotation is None


def test_get_rotation_angles_no_placement() -> None:
    """Test rotation extraction with None placement returns zeros."""
    rotation = _get_rotation_angles(None)

    assert rotation["rotation_x"] == 0.0
    assert rotation["rotation_y"] == 0.0
    assert rotation["rotation_z"] == 0.0


def test_get_element_creation_position_door_25887_rotation(
    context: ExecutionContext,
) -> None:
    """Test rotation extraction for door 25887 (180° Z-rotation)."""
    result = asyncio.run(
        get_element_creation_position_door(
            GetElementCreationPositionDoorSettings(point_index=7),
            GetElementCreationPositionDoorInputs(express_ids=["main:expr:25887"]),
            context,
        )
    )

    assert len(result.elements) == 1
    assert result.elements[0].rotation is not None
    # Door 25887 has RefDirection [-1, 0, 0] = 180° rotation around Z
    assert result.elements[0].rotation.rotation_x == 0.0
    assert result.elements[0].rotation.rotation_y == 0.0
    assert result.elements[0].rotation.rotation_z == 180.0


# =============================================================================
# HELPER FUNCTION TESTS
# =============================================================================


class TestRoundPosition:
    """Tests for _round_position helper function."""

    def test_round_position_3_decimals(self) -> None:
        """Test rounding to 3 decimal places (millimeter precision)."""
        position = [1.234567, 2.999999, 3.000444]
        result = _round_position(position)
        assert result == [1.235, 3.0, 3.0]

    def test_round_position_already_rounded(self) -> None:
        """Test position already at 3 decimals remains unchanged."""
        position = [1.0, 2.5, 3.125]
        result = _round_position(position)
        assert result == [1.0, 2.5, 3.125]

    def test_round_position_negative_coordinates(self) -> None:
        """Test rounding with negative coordinates."""
        position = [-1.234567, -2.999999, 0.000444]
        result = _round_position(position)
        assert result == [-1.235, -3.0, 0.0]


class TestExtract4Corners:
    """Tests for _extract_4_corners helper function (PCA/OBB-based corner extraction)."""

    def test_extract_4_corners_exact_4_vertices(self) -> None:
        """Test with exactly 4 vertices (rectangle)."""
        vertices = np.array(
            [
                [0, 0, 0],
                [2, 0, 0],
                [2, 1, 0],
                [0, 1, 0],
            ]
        )
        corners = _extract_4_corners(vertices)
        assert corners.shape == (4, 3)
        # All original vertices should be preserved (order may vary)
        for corner in corners:
            assert any(np.allclose(corner, v) for v in vertices)

    def test_extract_4_corners_more_than_4_vertices(self) -> None:
        """Test with >4 vertices (OBB should find 4 outer corners)."""
        theta = np.linspace(0, 2 * np.pi, 8, endpoint=False)
        vertices = np.column_stack(
            [
                2 * np.cos(theta),
                1 * np.sin(theta),
                np.zeros(8),
            ]
        )
        corners = _extract_4_corners(vertices)
        assert corners.shape == (4, 3)
        # Corners should form a bounding box around the ellipse

    def test_extract_4_corners_less_than_4_vertices(self) -> None:
        """Test with <4 vertices (should still return 4 corners via OBB)."""
        vertices = np.array(
            [
                [0, 0, 0],
                [1, 0, 0],
                [0.5, 0.5, 0],
            ]
        )
        corners = _extract_4_corners(vertices)
        assert corners.shape == (4, 3)

    def test_extract_4_corners_collinear_points(self) -> None:
        """Test with collinear points (degenerate case)."""
        vertices = np.array(
            [
                [0, 0, 0],
                [1, 0, 0],
                [2, 0, 0],
                [3, 0, 0],
            ]
        )
        corners = _extract_4_corners(vertices)
        assert corners.shape == (4, 3)
        assert not np.any(np.isnan(corners))

    def test_extract_4_corners_rotated_rectangle(self) -> None:
        """Test with rotated rectangle (45 degrees)."""
        angle = np.pi / 4
        rotation = np.array(
            [
                [np.cos(angle), -np.sin(angle)],
                [np.sin(angle), np.cos(angle)],
            ]
        )
        vertices = np.array(
            [
                [0, 0],
                [2, 0],
                [2, 1],
                [0, 1],
            ]
        )
        rotated = (rotation @ vertices.T).T
        vertices_3d = np.column_stack([rotated, np.zeros(4)])

        corners = _extract_4_corners(vertices_3d)
        assert corners.shape == (4, 3)


class TestGetFootprintPoints:
    """Tests for _get_footprint_points helper function."""

    def test_get_footprint_points_4_vertices_axis_aligned(self) -> None:
        """Test footprint points for axis-aligned rectangle."""
        vertices = np.array(
            [
                [0, 0, 0],
                [2, 0, 0],
                [2, 1, 0],
                [0, 1, 0],
            ]
        )
        points = _get_footprint_points(vertices, None)

        # Should have all 7 points
        assert len(points) == 7
        for i in range(1, 8):
            assert i in points
            assert len(points[i]) == 3

    def test_get_footprint_points_p7_is_centroid(self) -> None:
        """Test that P7 is the centroid of P1-P4."""
        vertices = np.array(
            [
                [0, 0, 0],
                [4, 0, 0],
                [4, 2, 0],
                [0, 2, 0],
            ]
        )
        points = _get_footprint_points(vertices, None)

        p1, p2, p3, p4 = (
            np.array(points[1]),
            np.array(points[2]),
            np.array(points[3]),
            np.array(points[4]),
        )
        p7 = np.array(points[7])

        expected_centroid = (p1 + p2 + p3 + p4) / 4
        np.testing.assert_array_almost_equal(p7, expected_centroid, decimal=5)

    def test_get_footprint_points_p5_is_midpoint_p1_p2(self) -> None:
        """Test that P5 is the midpoint between P1 and P2."""
        vertices = np.array(
            [
                [0, 0, 0],
                [4, 0, 0],
                [4, 2, 0],
                [0, 2, 0],
            ]
        )
        points = _get_footprint_points(vertices, None)

        p1 = np.array(points[1])
        p2 = np.array(points[2])
        p5 = np.array(points[5])

        expected_midpoint = (p1 + p2) / 2
        np.testing.assert_array_almost_equal(p5, expected_midpoint, decimal=5)

    def test_get_footprint_points_p6_is_midpoint_p3_p4(self) -> None:
        """Test that P6 is the midpoint between P3 and P4."""
        vertices = np.array(
            [
                [0, 0, 0],
                [4, 0, 0],
                [4, 2, 0],
                [0, 2, 0],
            ]
        )
        points = _get_footprint_points(vertices, None)

        p3 = np.array(points[3])
        p4 = np.array(points[4])
        p6 = np.array(points[6])

        expected_midpoint = (p3 + p4) / 2
        np.testing.assert_array_almost_equal(p6, expected_midpoint, decimal=5)

    def test_get_footprint_points_less_than_4_vertices_raises(self) -> None:
        """Fewer than 4 bottom vertices cannot yield footprint points."""
        vertices = np.array(
            [
                [0, 0, 0],
                [1, 0, 0],
                [0.5, 0.5, 0],
            ]
        )
        with pytest.raises(ValueError, match="at least 4 bottom vertices"):
            _get_footprint_points(vertices, None)

    def test_get_footprint_points_degenerate_footprint_raises(self) -> None:
        """A zero-thickness footprint raises the documented ValueError.

        All four vertices sit on one line parallel to the front axis (the
        default local +Y), so every vertex projects to the same value: one
        side would be empty and the front/back argmin/argmax would fail with
        a raw numpy error. The guard raises instead, and the per-element
        error handling reports it.
        """
        vertices = np.array(
            [
                [0, 0.5, 0],
                [1, 0.5, 0],
                [2, 0.5, 0],
                [3, 0.5, 0],
            ]
        )
        with pytest.raises(ValueError, match="degenerate footprint"):
            _get_footprint_points(vertices, None)


class TestThicknessInfoDegenerateWall:
    """Regression tests for the degenerate-wall guard in _get_thickness_info.

    A host wall with fewer than 3 bottom vertices used to crash the whole
    run: the SVD's Vh has no second row for a single vertex, so Vh[1] raised
    an uncaught IndexError. The guard routes such walls into the documented
    per-element clip error instead (needs_clipping=True).
    """

    def test_single_bottom_vertex_routes_to_clipping(self) -> None:
        """One bottom vertex: previously an IndexError crashed the run."""
        opening = np.array(
            [
                [0.0, 0.0, 0.0],
                [1.0, 0.0, 0.0],
                [1.0, 0.2, 0.0],
                [0.0, 0.2, 0.0],
            ]
        )
        wall = np.array([[0.5, 0.1, 0.0]])
        info = _get_thickness_info(opening, wall)
        assert info.needs_clipping
        assert info.wall_thickness == 0.0

    def test_two_bottom_vertices_route_to_clipping(self) -> None:
        """Two bottom vertices: no reliable thickness axis either."""
        opening = np.array(
            [
                [0.0, 0.0, 0.0],
                [1.0, 0.0, 0.0],
                [1.0, 0.2, 0.0],
                [0.0, 0.2, 0.0],
            ]
        )
        wall = np.array([[0.0, 0.0, 0.0], [5.0, 0.0, 0.0]])
        info = _get_thickness_info(opening, wall)
        assert info.needs_clipping
        assert info.wall_thickness == 0.0


class TestLineIntersection2d:
    """Tests for _line_intersection_2d helper function."""

    def test_line_intersection_2d_intersecting_lines(self) -> None:
        """Test intersection of two crossing lines."""
        p1, p2 = np.array([0, 0]), np.array([2, 2])
        a1, a2 = np.array([0, 2]), np.array([2, 0])

        intersection = _line_intersection_2d(p1, p2, a1, a2)

        assert len(intersection) == 2
        np.testing.assert_array_almost_equal(intersection, [1, 1], decimal=5)

    def test_line_intersection_2d_parallel_lines(self) -> None:
        """Test parallel lines (should return p1 as fallback)."""
        p1, p2 = np.array([0, 0]), np.array([2, 0])
        a1, a2 = np.array([0, 1]), np.array([2, 1])

        intersection = _line_intersection_2d(p1, p2, a1, a2)

        np.testing.assert_array_almost_equal(intersection, p1, decimal=5)

    def test_line_intersection_2d_perpendicular_lines(self) -> None:
        """Test perpendicular lines intersecting at origin."""
        p1, p2 = np.array([-1, 0]), np.array([1, 0])
        a1, a2 = np.array([0, -1]), np.array([0, 1])

        intersection = _line_intersection_2d(p1, p2, a1, a2)

        np.testing.assert_array_almost_equal(intersection, [0, 0], decimal=5)


class TestClipEdge:
    """Tests for _clip_edge helper function (Sutherland-Hodgman edge clipping)."""

    def test_clip_edge_point_inside(self) -> None:
        """Test clipping when all points are inside the clip edge."""
        # Edge from (0,0) to (0,3) - edge_vec=(0,3), normal=(-3,0) points to negative X
        # Points with x <= 0 are "inside" (dot product >= 0)
        subject = [
            np.array([-1.0, 0.0]),
            np.array([-2.0, 0.0]),
            np.array([-2.0, 1.0]),
            np.array([-1.0, 1.0]),
        ]
        edge_start = np.array([0.0, 0.0])
        edge_end = np.array([0.0, 3.0])

        result = _clip_edge(subject, edge_start, edge_end)

        assert len(result) == 4

    def test_clip_edge_point_outside(self) -> None:
        """Test clipping when points are outside the clip edge."""
        # Edge from (0,0) to (0,2) - normal points to negative X
        # Points with x > 0 are "outside"
        subject = [
            np.array([1.0, 0.0]),
            np.array([2.0, 0.0]),
            np.array([2.0, 1.0]),
            np.array([1.0, 1.0]),
        ]
        edge_start = np.array([0.0, 0.0])
        edge_end = np.array([0.0, 2.0])

        result = _clip_edge(subject, edge_start, edge_end)

        assert len(result) == 0  # All points outside, empty result

    def test_clip_edge_empty_input(self) -> None:
        """Test clipping with empty subject list."""
        result = _clip_edge([], np.array([0.0, 0.0]), np.array([1.0, 0.0]))
        assert len(result) == 0


class TestSortPolygonCcw:
    """Tests for _sort_polygon_ccw helper function."""

    def test_sort_polygon_ccw_clockwise_input(self) -> None:
        """Test sorting clockwise polygon to counter-clockwise."""
        vertices = np.array(
            [
                [0, 0, 0],
                [0, 1, 0],
                [1, 1, 0],
                [1, 0, 0],
            ]
        )
        sorted_vertices = _sort_polygon_ccw(vertices)
        assert sorted_vertices.shape == vertices.shape

    def test_sort_polygon_ccw_already_ccw(self) -> None:
        """Test sorting already CCW polygon."""
        vertices = np.array(
            [
                [0, 0, 0],
                [1, 0, 0],
                [1, 1, 0],
                [0, 1, 0],
            ]
        )
        sorted_vertices = _sort_polygon_ccw(vertices)
        assert sorted_vertices.shape == vertices.shape

    def test_sort_polygon_ccw_less_than_3_vertices(self) -> None:
        """Test sorting with <3 vertices returns copy."""
        vertices = np.array(
            [
                [0, 0, 0],
                [1, 0, 0],
            ]
        )
        sorted_vertices = _sort_polygon_ccw(vertices)
        np.testing.assert_array_almost_equal(sorted_vertices, vertices)


class TestMultilayerWallAggregates:
    """Tests for walls with IfcRelAggregates children (no own Body geometry)."""

    @pytest.fixture
    def realworld_model(self) -> ifcopenshell.file:
        """Load RealWorldTestModel with multilayered walls."""
        ifc_path = TEST_DATA_DIR / "RealWorldTestModel-EscapeRouteAnalysis-ZDB-v5.ifc"
        return ifcopenshell.open(str(ifc_path))

    @pytest.fixture
    def context(self, realworld_model: ifcopenshell.file) -> ExecutionContext:
        return ExecutionContext(ifc_model=realworld_model, node_outputs={})

    def test_multilayer_wall_door_position(self, context: ExecutionContext) -> None:
        """Test door position extraction for a door in a multilayer wall (IfcRelAggregates).

        Door GloballyId: 0oncCaDYb5JRd2G9UQrNES (Tür-002)
        Wall #94031 (Wand-002) has no own Body geometry.
        Its children [33364, 33411, 33458, 33425] have Body geometry via IfcRelAggregates.
        """
        door = context.ifc_model.by_id(34470)  # GloballyId 0oncCaDYb5JRd2G9UQrNES
        assert door.GlobalId == "0oncCaDYb5JRd2G9UQrNES"

        result = asyncio.run(
            get_element_creation_position_door(
                GetElementCreationPositionDoorSettings(point_index=7),
                GetElementCreationPositionDoorInputs(
                    express_ids=[f"main:expr:{door.id()}"]
                ),
                context,
            )
        )

        assert len(result.elements) == 1
        elem = result.elements[0]
        assert elem.element_type == "IfcDoor"
        assert elem.position is not None
        assert len(elem.position) == 3
        assert all(isinstance(v, float) for v in elem.position)

    def test_multilayer_wall_door_all_points(self, context: ExecutionContext) -> None:
        """Test all 7 footprint points for a door in a multilayer wall."""
        door = context.ifc_model.by_id(34470)

        point_indices: list[Literal[1, 2, 3, 4, 5, 6, 7]] = [1, 2, 3, 4, 5, 6, 7]
        for point_index in point_indices:
            result = asyncio.run(
                get_element_creation_position_door(
                    GetElementCreationPositionDoorSettings(point_index=point_index),
                    GetElementCreationPositionDoorInputs(
                        express_ids=[f"main:expr:{door.id()}"]
                    ),
                    context,
                )
            )

            assert len(result.elements) == 1
            elem = result.elements[0]
            assert elem.point_index == point_index
            assert elem.position is not None
            assert len(elem.position) == 3

    def test_multilayer_wall_composed_geometry_direct(self) -> None:
        """Directly test _collect_descendant_shapes and _get_composed_body_mesh."""
        ifc_path = TEST_DATA_DIR / "RealWorldTestModel-EscapeRouteAnalysis-ZDB-v5.ifc"
        model = ifcopenshell.open(str(ifc_path))
        wall = model.by_id(94031)  # Wand-002, no own Body geometry

        # Wall has no Body geometry itself
        settings = ifcopenshell.geom.settings()
        settings.set("use-world-coords", True)
        settings.set("context-types", ["Body"])
        with pytest.raises(RuntimeError):
            ifcopenshell.geom.create_shape(settings, wall)  # pyright: ignore[reportArgumentType]

        # _collect_descendant_shapes finds all 4 children
        children = _collect_descendant_shapes(wall, set())
        assert len(children) == 4

        # _get_composed_body_mesh creates a valid composed mesh
        composed = _get_composed_body_mesh(wall)
        assert composed is not None
        assert len(composed.faces) > 0

        # Bottom vertices should exist and be >= 4
        vertices = composed.vertices
        min_z = float(vertices[:, 2].min())
        bottom_mask = np.isclose(vertices[:, 2], min_z, atol=0.001)
        bottom_vertices = vertices[bottom_mask]
        assert len(bottom_vertices) >= 4

    def test_wall_centroid_with_model_param(self) -> None:
        """Test that _get_element_centroid returns valid bottom vertices with model param."""
        ifc_path = TEST_DATA_DIR / "RealWorldTestModel-EscapeRouteAnalysis-ZDB-v5.ifc"
        model = ifcopenshell.open(str(ifc_path))
        wall = model.by_id(94031)

        # Without model param: the composed-mesh path is skipped, and this
        # wall has no own Body geometry (its aggregated children carry it),
        # so every fallback yields nothing. Pinned against the real model.
        centroid_no_model, bottom_vertices_no_model, min_z_no_model = (
            _get_element_centroid(wall, return_bottom_vertices=True, model=None)
        )
        assert centroid_no_model is None
        assert bottom_vertices_no_model is None
        assert min_z_no_model is None

        # With model param: should get composed geometry from children
        centroid, bottom_vertices, min_z = _get_element_centroid(
            wall, return_bottom_vertices=True, model=model
        )
        assert centroid is not None
        assert bottom_vertices is not None
        assert len(bottom_vertices) >= 4
        assert min_z is not None

    def test_door_with_multilayer_wall_clipping(
        self, context: ExecutionContext
    ) -> None:
        """Test that clipping works correctly for door in multilayer wall."""
        door = context.ifc_model.by_id(34470)

        result = asyncio.run(
            get_element_creation_position_door(
                GetElementCreationPositionDoorSettings(point_index=1),
                GetElementCreationPositionDoorInputs(
                    express_ids=[f"main:expr:{door.id()}"]
                ),
                context,
            )
        )

        assert len(result.elements) == 1
        # P1 should be a valid corner (not the raw opening centroid)
        elem = result.elements[0]
        assert elem.position is not None
        assert all(isinstance(v, float) for v in elem.position)


# =============================================================================
# GEOMETRY CACHE INTEGRATION
# =============================================================================


def test_uses_geometry_cache_instead_of_create_shape(
    context: ExecutionContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Body geometry is served from the shared cache; create_shape is not re-run.

    The workflow builds a full Body geometry cache up front
    (build_geometry_cache). This node should reuse it instead of re-tessellating
    every door/opening/wall. Monkeypatching create_shape to raise proves the
    cache path is taken (no regenerate, no fallback for cached elements).
    """
    context.geometry_cache = build_geometry_cache(context.ifc_model, slug="main")
    all_doors = context.ifc_model.by_type("IfcDoor")

    calls = {"n": 0}

    def boom(*args: object, **kwargs: object) -> None:
        calls["n"] += 1
        raise AssertionError("ifcopenshell.geom.create_shape should not be called")

    monkeypatch.setattr(ifcopenshell.geom, "create_shape", boom)

    result = asyncio.run(
        get_element_creation_position_door(
            GetElementCreationPositionDoorSettings(point_index=7),
            GetElementCreationPositionDoorInputs(
                express_ids=[f"main:expr:{d.id()}" for d in all_doors]
            ),
            context,
        )
    )

    # Every door was fully served from the cache → no create_shape, no skip.
    assert calls["n"] == 0
    assert len(result.elements) == len(all_doors)
    assert all(len(elem.position) == 3 for elem in result.elements)


def test_get_element_centroid_prefers_cached_mesh(
    context: ExecutionContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    """_get_element_centroid returns the cached mesh footprint without create_shape.

    This covers multi-element walls too: the cache key of an aggregation parent
    is synthesized by _merge_decomposed_parents, so reading it here avoids
    re-tessellating every child.
    """
    wall = context.ifc_model.by_type("IfcWall")[0]
    key = expr_key("main", wall.id())
    # 1x1x1 box centered at origin → bottom corners centroid [0, 0, -0.5]
    context.geometry_cache = {key: trimesh.creation.box()}

    calls = {"n": 0}

    def boom(*args: object, **kwargs: object) -> None:
        calls["n"] += 1
        raise AssertionError("ifcopenshell.geom.create_shape should not be called")

    monkeypatch.setattr(ifcopenshell.geom, "create_shape", boom)

    result = _get_element_centroid(
        wall,
        return_bottom_vertices=True,
        slug="main",
        geometry_cache=context.geometry_cache,
    )

    assert calls["n"] == 0
    assert result is not None
    centroid, bottom_vertices, min_z = result
    assert centroid is not None
    assert bottom_vertices is not None
    assert centroid[0] == 0.0
    assert centroid[1] == 0.0
    assert centroid[2] == -0.5
    assert min_z == -0.5
    assert bottom_vertices.shape == (4, 3)


# =============================================================================
# ADJACENT-SPACE SIDE SELECTION
# =============================================================================
# Model facts (CustomTestModel v3): wall 28175 (Wand-001) spans x in
# [2.538, 2.838]. Space 33929 (A_1_F00_A02_03) lies on its +X side, space 32910
# (A_1_F00_A01_01) on its -X side. Door 28699 fills an opening in that wall
# (width ~2 m along Y, thickness along X).


def _run_door_node(
    context: ExecutionContext,
    express_ids: list[str],
    space_express_ids: list[str] | None,
    point_index: Literal[1, 2, 3, 4, 5, 6, 7],
) -> GetElementCreationPositionDoorResult:
    return asyncio.run(
        get_element_creation_position_door(
            GetElementCreationPositionDoorSettings(point_index=point_index),
            GetElementCreationPositionDoorInputs(
                express_ids=express_ids, space_express_ids=space_express_ids
            ),
            context,
        )
    )


def test_space_selection_faces_matched_space(context: ExecutionContext) -> None:
    """Bound space 33929 moves P1/P2/P5 to the wall's +X face facing it:
    P1 is the left corner seen from the door looking toward the space."""
    cases: list[tuple[Literal[1, 2, 3, 4, 5, 6, 7], list[float]]] = [
        (1, [2.839, 0.971, 0.0]),
        (2, [2.839, -1.029, 0.0]),
        (3, [2.537, -1.029, 0.0]),
        (4, [2.537, 0.971, 0.0]),
        (5, [2.839, -0.029, 0.0]),
        (6, [2.537, -0.029, 0.0]),
    ]
    for point_index, expected in cases:
        result = _run_door_node(
            context, ["main:expr:28699"], ["main:expr:33929"], point_index
        )

        assert len(result.elements) == 1
        entry = result.elements[0]
        assert entry.position == expected
        assert entry.selected_surface == "front"
        assert entry.adjacent_space_ref == "main:expr:33929"
        assert entry.rotation is not None
        assert entry.rotation.rotation_z == 270.0


def test_center_mode_ignores_bound_space(context: ExecutionContext) -> None:
    """P7 (center) is independent of the bound space input: one entry, no
    surface marker, no adjacent-space reference."""
    result = _run_door_node(context, ["main:expr:28699"], ["main:expr:33929"], 7)

    assert len(result.elements) == 1
    entry = result.elements[0]
    assert entry.position == [2.688, -0.029, 0.0]
    assert entry.selected_surface is None
    assert entry.adjacent_space_ref is None


def test_space_surface_opposite_is_rejected() -> None:
    """The removed 'opposite' option (and the whole now-dead space_surface
    field) fails validation loudly instead of silently returning wrong-side
    points; re-save the workflow from the editor to migrate it."""
    with pytest.raises(ValidationError, match="space_surface"):
        GetElementCreationPositionDoorSettings.model_validate(
            {"point_index": 1, "space_surface": "opposite"}
        )


def test_space_selection_skips_elements_without_adjacent_space(
    context: ExecutionContext,
) -> None:
    """A door whose wall no bound space bounds is skipped entirely."""
    # Space 26496 (A_1_F-1_A01_02) is in the basement, not adjacent to Wand-001.
    result = _run_door_node(context, ["main:expr:28699"], ["main:expr:26496"], 1)

    assert result.elements == []


def test_space_selection_emits_one_entry_per_side_with_spaces_on_both_sides(
    context: ExecutionContext,
) -> None:
    """Spaces on both sides of the wall yield one entry per side, each with
    its own space reference and the points facing it."""
    result = _run_door_node(
        context,
        ["main:expr:28699"],
        ["main:expr:33929", "main:expr:32910"],
        1,
    )

    assert len(result.elements) == 2
    by_space = {entry.adjacent_space_ref: entry for entry in result.elements}
    assert set(by_space) == {"main:expr:33929", "main:expr:32910"}

    facing_33929 = by_space["main:expr:33929"]  # +X side of wall 28175
    assert facing_33929.position == [2.839, 0.971, 0.0]
    assert facing_33929.selected_surface == "front"
    assert facing_33929.rotation is not None
    assert facing_33929.rotation.rotation_z == 270.0

    facing_32910 = by_space["main:expr:32910"]  # -X side
    assert facing_32910.position == [2.537, -1.029, 0.0]
    assert facing_32910.selected_surface == "front"
    assert facing_32910.rotation is not None
    assert facing_32910.rotation.rotation_z == 270.0


def test_center_mode_with_spaces_on_both_sides_yields_one_entry(
    context: ExecutionContext,
) -> None:
    """P7 (center) ignores the space input entirely: even with spaces on both
    sides of the host there is exactly one entry, without space references."""
    result = _run_door_node(
        context,
        ["main:expr:28699"],
        ["main:expr:33929", "main:expr:32910"],
        7,
    )

    assert len(result.elements) == 1
    entry = result.elements[0]
    assert tuple(entry.position) == (2.688, -0.029, 0.0)
    assert entry.selected_surface is None
    assert entry.adjacent_space_ref is None


def test_center_mode_ignores_bound_empty_space_list(
    context: ExecutionContext,
) -> None:
    """A bound but empty space list only filters side points (P1-P6); center
    mode (P7) ignores the space input and still returns one entry per element."""
    result = _run_door_node(context, ["main:expr:28699", "main:expr:28175"], [], 7)

    assert len(result.elements) == 2
    for entry in result.elements:
        assert entry.selected_surface is None
        assert entry.adjacent_space_ref is None


def test_space_selection_wall_branch_faces_matched_space(
    context: ExecutionContext,
) -> None:
    """A wall as host element selects the side facing the bound space too."""
    for space_ref, expected_x in (
        ("main:expr:33929", 2.838),
        ("main:expr:32910", 2.538),
    ):
        result = _run_door_node(context, ["main:expr:28175"], [space_ref], 5)

        assert len(result.elements) == 1
        entry = result.elements[0]
        assert entry.position[0] == expected_x
        assert entry.position[1] == -0.579
        assert entry.selected_surface == "front"
        assert entry.adjacent_space_ref == space_ref
        assert entry.rotation is not None
        assert entry.rotation.rotation_z == 90.0


def test_space_selection_bound_empty_list_skips_every_element(
    context: ExecutionContext,
) -> None:
    """A bound but empty space list keeps the selection active: no space can
    match, so every element is skipped."""
    result = _run_door_node(context, ["main:expr:28699", "main:expr:28175"], [], 1)

    assert result.elements == []


def test_space_selection_inert_without_bound_spaces(context: ExecutionContext) -> None:
    """An unbound space input keeps the default (placement-based) side, which
    for a door follows the door's positive Y-axis (here +X, anti-parallel to
    the opening's -X axis) rather than the opening's axis."""
    result = _run_door_node(context, ["main:expr:28699"], None, 1)

    assert len(result.elements) == 1
    entry = result.elements[0]
    assert entry.position == [2.839, 0.971, 0.0]
    assert entry.selected_surface is None
    assert entry.adjacent_space_ref is None


def test_footprint_points_are_room_anchored_and_clockwise(
    context: ExecutionContext,
) -> None:
    """P1 is the left corner of the front side for an observer looking along
    the front direction (toward the bound space), P1-P4 run clockwise, and
    P1/P2/P5 always sit on the space-facing side while P3/P4/P6 sit on the
    opposite side — in every space scenario, including the unbound default."""
    # View direction per emitted side: from the door toward the bound space.
    # Model facts: space 33929 lies on the +X side of wall 28175, space 32910
    # on the -X side; the unbound default follows the door's positive Y-axis,
    # which points toward +X for door 28699 (the opening's -X axis is ignored).
    views: dict[str | None, tuple[float, float]] = {
        "main:expr:33929": (1.0, 0.0),
        "main:expr:32910": (-1.0, 0.0),
        None: (1.0, 0.0),
    }

    for space_refs in (
        None,
        ["main:expr:33929"],
        ["main:expr:32910"],
        ["main:expr:33929", "main:expr:32910"],
    ):
        points: dict[str | None, dict[int, list[float]]] = {}
        for point_index in (1, 2, 3, 4, 5, 6):
            result = _run_door_node(
                context, ["main:expr:28699"], space_refs, point_index
            )
            assert result.errors == []
            assert result.elements
            for entry in result.elements:
                points.setdefault(entry.adjacent_space_ref, {})[point_index] = (
                    entry.position
                )

        expected_sides: set[str | None] = (
            {None} if space_refs is None else set(space_refs)
        )
        assert set(points) == expected_sides

        for space_ref, per_index in points.items():
            vx, vy = views[space_ref]
            p = {i: np.array(per_index[i]) for i in range(1, 7)}
            centroid = np.mean([p[1], p[2], p[3], p[4]], axis=0)
            view = np.array([vx, vy, 0.0])
            left = np.array([-vy, vx, 0.0])  # view direction rotated 90° CCW

            # P1 -> P2 -> P3 -> P4 runs clockwise in plan view: the signed
            # (shoelace) area of the corner ring is negative.
            ring = [p[1], p[2], p[3], p[4]]
            signed_area = sum(
                ring[i][0] * ring[(i + 1) % 4][1] - ring[(i + 1) % 4][0] * ring[i][1]
                for i in range(4)
            )
            assert signed_area < 0

            # P1 is the LEFT corner for the observer looking along the view.
            assert float((p[1] - centroid) @ left) > 0

            # P1/P2/P5 describe the space-facing side, P3/P4/P6 the opposite.
            for index in (1, 2, 5):
                assert float((p[index] - centroid) @ view) > 0
            for index in (3, 4, 6):
                assert float((p[index] - centroid) @ view) < 0


def test_door_axis_parallel_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    """The default door-placement split only runs when the door's positive Y-axis
    runs (near-)parallel to the opening's through-wall axis; parallel and
    anti-parallel are both accepted, a strongly tilted direction is rejected."""

    def _fake_placement_matrix(placement: Any) -> np.ndarray:
        # placement carries the Y-direction of the element's placement as a tuple.
        m = np.eye(4)
        m[0:3, 1] = np.asarray(placement, dtype=np.float64)
        return m

    monkeypatch.setattr(door_node_module, "get_local_placement", _fake_placement_matrix)

    class _Fake:
        def __init__(self, vec: tuple[float, float, float]) -> None:
            self.ObjectPlacement = vec

    # Parallel (same direction)
    assert door_node_module._door_axis_parallel_to_opening(
        _Fake((1, 0, 0)), _Fake((1, 0, 0))
    )
    # Anti-parallel (180°): abs() accepts it, front/back just flips
    assert door_node_module._door_axis_parallel_to_opening(
        _Fake((1, 0, 0)), _Fake((-1, 0, 0))
    )
    # Perpendicular (90°): the split would be a guess -> rejected
    assert not door_node_module._door_axis_parallel_to_opening(
        _Fake((1, 0, 0)), _Fake((0, 1, 0))
    )
    # Degenerate zero vector -> rejected
    assert not door_node_module._door_axis_parallel_to_opening(
        _Fake((0, 0, 0)), _Fake((1, 0, 0))
    )


# =============================================================================
# CENTER MODE (P7) FALLBACKS
# =============================================================================


def test_center_position_door_without_opening_falls_back_to_own_geometry(
    test_model_with_door: ifcopenshell.file,
) -> None:
    """A door without a resolvable opening uses its own footprint centroid
    instead of being skipped.

    The maps are now built per model (F2), so the "no opening" case is set up
    for real: the door's ``IfcRelFillsElement`` is stripped from a fresh copy of
    the file, leaving a door whose own model's door->opening map omits it.
    """
    door = test_model_with_door.by_type("IfcDoor")[0]
    for rel in list(test_model_with_door.by_type("IfcRelFillsElement")):
        if rel.RelatedBuildingElement == door:
            test_model_with_door.remove(rel)

    position = _center_position(door, test_model_with_door, "main", None, {})

    assert position == _get_element_centroid(door)


def test_center_mode_non_door_element_returns_own_centroid(
    context: ExecutionContext,
) -> None:
    """Center mode returns the centroid of any element type, not just doors
    and walls."""
    column = context.ifc_model.by_id(33909)
    assert column.is_a("IfcColumn")

    result = _run_door_node(context, ["main:expr:33909"], None, 7)

    assert len(result.elements) == 1
    entry = result.elements[0]
    assert entry.element_type == "IfcColumn"
    centroid = _get_element_centroid(column)
    assert centroid is not None
    assert entry.position == _round_position(centroid)
    assert entry.selected_surface is None
    assert entry.adjacent_space_ref is None


def test_center_mode_no_geometry_emits_error(context: ExecutionContext) -> None:
    """Elements without any tessellatable geometry are reported as errors in
    center mode (no centroid available)."""
    # IfcVirtualElement 99276 has no representation and no aggregated children.
    result = _run_door_node(context, ["main:expr:99276"], None, 7)

    assert result.elements == []
    assert len(result.errors) == 1
    error = result.errors[0]
    assert error.error == "no tessellatable geometry"
    assert error.element_type == "IfcVirtualElement"
    assert error.point_index == 7


# =============================================================================
# ERROR REPORTING (no silent skips or fallbacks)
# =============================================================================


def _empty_map(_model: Any) -> dict[int, Any]:
    """A stand-in for the opening/wall maps without any entries."""
    return {}


def test_side_mode_door_without_opening_emits_error(
    context: ExecutionContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A door without an associated opening is reported as an error in side
    modes instead of being skipped."""
    monkeypatch.setattr(door_node_module, "build_door_to_opening_map", _empty_map)

    result = _run_door_node(context, ["main:expr:28699"], None, 1)

    assert result.elements == []
    assert len(result.errors) == 1
    error = result.errors[0]
    assert error.error == "door has no associated opening"
    assert error.element_type == "IfcDoor"
    assert error.point_index == 1


def test_side_mode_fewer_than_4_bottom_vertices_emits_error(
    context: ExecutionContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An opening without 4 bottom vertices is reported as an error instead of
    falling back to the centroid."""

    def fake_centroid(source: Any, *args: Any, **kwargs: Any) -> Any:
        if source.is_a("IfcOpeningElement"):
            return (
                [0.0, 0.0, 0.0],
                np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.5, 0.5, 0.0]]),
                0.0,
            )
        return door_node_module._get_element_centroid(source, *args, **kwargs)

    monkeypatch.setattr(door_node_module, "_get_element_centroid", fake_centroid)

    result = _run_door_node(context, ["main:expr:28699"], None, 1)

    assert result.elements == []
    assert len(result.errors) == 1
    error = result.errors[0]
    assert error.error == "fewer than 4 bottom vertices"
    assert error.element_type == "IfcDoor"


def test_side_mode_door_without_wall_resolves_via_own_boundaries(
    context: ExecutionContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An opening without a hosting wall is no longer an error: the door's own
    space boundaries resolve the side (door-first cascade)."""
    monkeypatch.setattr(door_node_module, "build_opening_to_wall_map", _empty_map)

    result = _run_door_node(context, ["main:expr:28699"], ["main:expr:33929"], 1)

    assert len(result.elements) == 1
    entry = result.elements[0]
    assert entry.position == [2.839, 0.971, 0.0]
    assert entry.selected_surface == "front"
    assert entry.adjacent_space_ref == "main:expr:33929"
    assert result.errors == []


def test_side_mode_door_without_any_space_boundary_emits_error(
    context: ExecutionContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In room mode a door whose door, opening and wall chain carries no space
    boundary at all is reported as an error instead of being silently skipped."""

    def empty_boundary_map(_model: Any) -> dict[int, list[Any]]:
        return {}

    monkeypatch.setattr(
        door_node_module, "build_space_boundary_map", empty_boundary_map
    )

    result = _run_door_node(context, ["main:expr:28699"], ["main:expr:33929"], 1)

    assert result.elements == []
    assert len(result.errors) == 1
    error = result.errors[0]
    assert error.error == "no adjacent space bounds this door"
    assert error.element_type == "IfcDoor"
    assert error.point_index == 1


def test_opening_space_boundaries_cascade() -> None:
    """The door product's boundaries win, then the opening void's; the host
    wall is never consulted; an empty chain yields []."""

    class _FakeEntity:
        def __init__(self, express_id: int) -> None:
            self._id = express_id

        def id(self) -> int:
            return self._id

    door = _FakeEntity(1)
    opening = _FakeEntity(2)
    door_bounds: list[tuple[Any, np.ndarray]] = [("door", np.zeros(3))]
    opening_bounds: list[tuple[Any, np.ndarray]] = [("opening", np.zeros(3))]
    wall_bounds: list[tuple[Any, np.ndarray]] = [("wall", np.zeros(3))]

    full_map = {1: door_bounds, 2: opening_bounds, 3: wall_bounds}
    # The door's own boundaries take precedence.
    assert opening_space_boundaries(full_map, opening, [door]) is door_bounds
    # An empty list at door level falls through to the opening.
    assert (
        opening_space_boundaries({1: [], 2: opening_bounds}, opening, [door])
        is opening_bounds
    )
    # An empty door list never consults the host wall: an empty chain resolves
    # to no boundaries even when the wall carries boundaries.
    assert opening_space_boundaries({3: wall_bounds}, opening, [door]) == []
    # A missing door product is tolerated: the opening's entries still count.
    assert opening_space_boundaries({2: opening_bounds}, opening, []) is opening_bounds
    assert opening_space_boundaries({}, opening, [door]) == []


def test_space_selection_door_boundaries_win_over_wall(
    context: ExecutionContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The door's own space boundaries take precedence: the host wall is never
    consulted once the door has boundaries, so a space bound only at the wall
    is ignored."""

    def door_plus_wall_map(model: Any) -> dict[int, list[Any]]:
        real = build_space_boundary_map(model)
        # The door keeps only space 33929; the wall keeps both spaces.
        door_bounds = [b for b in real[28699] if b[0].id() == 33929]
        return {28699: door_bounds, 28175: real[28175]}

    monkeypatch.setattr(
        door_node_module, "build_space_boundary_map", door_plus_wall_map
    )

    result = _run_door_node(
        context, ["main:expr:28699"], ["main:expr:33929", "main:expr:32910"], 1
    )

    # The door's boundaries win: only 33929 matches; the wall-only 32910 is
    # ignored even though the wall is bounded by it.
    assert len(result.elements) == 1
    entry = result.elements[0]
    assert entry.adjacent_space_ref == "main:expr:33929"
    assert entry.position == [2.839, 0.971, 0.0]
    assert result.errors == []


def test_space_selection_opening_boundaries_between_door_and_wall(
    context: ExecutionContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without door-level boundaries the opening void's boundaries are used."""

    def opening_only_map(model: Any) -> dict[int, list[Any]]:
        real = build_space_boundary_map(model)
        # The opening void carries the door's records; door and wall have none.
        return {28193: real[28699]}

    monkeypatch.setattr(door_node_module, "build_space_boundary_map", opening_only_map)

    result = _run_door_node(
        context, ["main:expr:28699"], ["main:expr:33929", "main:expr:32910"], 1
    )

    assert len(result.elements) == 2
    assert {e.adjacent_space_ref for e in result.elements} == {
        "main:expr:33929",
        "main:expr:32910",
    }
    assert result.errors == []


def test_space_selection_wall_boundary_does_not_fallback_to_wall(
    context: ExecutionContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A boundary that only the host wall carries no longer resolves the door:
    the door and opening void carry no boundary, so the element is reported as
    an error instead of falling back to the wall."""

    def wall_only_map(model: Any) -> dict[int, list[Any]]:
        real = build_space_boundary_map(model)
        # Only the wall carries boundaries; door and opening have none.
        return {28175: real[28175]}

    monkeypatch.setattr(door_node_module, "build_space_boundary_map", wall_only_map)

    result = _run_door_node(
        context, ["main:expr:28699"], ["main:expr:33929", "main:expr:32910"], 1
    )

    assert result.elements == []
    assert len(result.errors) == 1
    error = result.errors[0]
    assert error.error == "no adjacent space bounds this door"
    assert error.element_type == "IfcDoor"


# =============================================================================
# DEGENERATE WALL CLIPPING (per-element errors instead of run failures)
# =============================================================================


def _force_needs_clipping(*args: Any, **kwargs: Any) -> Any:
    """Stand-in for _get_thickness_info that always demands clipping."""
    return door_node_module.ThicknessInfo(
        opening_thickness=0.3, wall_thickness=0.2, needs_clipping=True
    )


_THREE_BOTTOM_VERTICES = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.5, 1.0, 0.0]])


def _degenerate_clip(*args: Any, **kwargs: Any) -> np.ndarray:
    """Stand-in for _clip_opening_to_wall_polygon returning 3 vertices."""
    return _THREE_BOTTOM_VERTICES


def test_clip_opening_to_wall_polygon_can_degenerate_to_triangle() -> None:
    """A wall diamond whose upper-right edge cuts off three corners of the
    opening square clips the footprint to a single triangle (3 vertices).
    This is the degeneracy that makes _get_footprint_points raise — the node
    must report it per element instead of crashing."""
    wall_bottom = np.array(
        [
            [1.05, -0.15, 0.0],
            [-0.15, 1.05, 0.0],
            [-1.35, -0.15, 0.0],
            [-0.15, -1.35, 0.0],
        ]
    )
    opening_bottom = np.array(
        [
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [1.0, 1.0, 0.0],
            [0.0, 1.0, 0.0],
        ]
    )

    clipped = _clip_opening_to_wall_polygon(opening_bottom, wall_bottom)

    assert len(clipped) == 3


def test_side_mode_degenerate_clip_affects_only_affected_door(
    context: ExecutionContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Forced degenerate clips turn wall-hosted doors into per-element errors
    (with the underlying reason) while other doors still resolve."""
    # Door 28699 fills an opening in wall 28175 (test-model facts above).
    opening_a = next(
        rel.RelatingOpeningElement
        for rel in context.ifc_model.by_type("IfcRelFillsElement")
        if rel.RelatedBuildingElement is not None
        and rel.RelatedBuildingElement.id() == 28699
    )
    # A second door that also fills an opening, unaffected by the forced clip.
    door_b = next(
        rel.RelatedBuildingElement
        for rel in context.ifc_model.by_type("IfcRelFillsElement")
        if rel.RelatedBuildingElement is not None
        and rel.RelatedBuildingElement.id() != 28699
    )

    # Keep door 28699's host wall; every other opening loses its wall, so
    # only door 28699 can reach the (forced-degenerate) clip.
    real_wall_map = build_opening_to_wall_map(context.ifc_model)

    def _fake_build_opening_to_wall_map(_ifc_model: Any) -> dict[int, Any]:
        return {opening_a.id(): real_wall_map[opening_a.id()]}

    monkeypatch.setattr(
        door_node_module,
        "build_opening_to_wall_map",
        _fake_build_opening_to_wall_map,
    )
    monkeypatch.setattr(door_node_module, "_get_thickness_info", _force_needs_clipping)
    monkeypatch.setattr(
        door_node_module, "_clip_opening_to_wall_polygon", _degenerate_clip
    )

    result = _run_door_node(
        context, ["main:expr:28699", f"main:expr:{door_b.id()}"], None, 1
    )

    # The wall-hosted door is reported per element with the underlying reason.
    assert len(result.errors) == 1
    error = result.errors[0]
    assert error.express_id == "main:expr:28699"
    assert error.element_type == "IfcDoor"
    assert error.point_index == 1
    assert error.error == "footprint points cannot be computed"
    # The unaffected door still produces its result.
    assert len(result.elements) == 1
    assert result.elements[0].express_id == f"main:expr:{door_b.id()}"


def test_center_mode_degenerate_clip_emits_per_door_error(
    context: ExecutionContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Center mode (P7) reports a degenerate clip per element instead of
    failing the run; elements without an opening still resolve."""
    monkeypatch.setattr(door_node_module, "_get_thickness_info", _force_needs_clipping)
    monkeypatch.setattr(
        door_node_module, "_clip_opening_to_wall_polygon", _degenerate_clip
    )

    # Door 28699 (hosted by wall 28175) hits the degenerate clip; wall 28175
    # itself has no opening and resolves from its own footprint.
    result = _run_door_node(context, ["main:expr:28699", "main:expr:28175"], None, 7)

    assert len(result.errors) == 1
    error = result.errors[0]
    assert error.express_id == "main:expr:28699"
    assert error.element_type == "IfcDoor"
    assert error.point_index == 7
    assert error.error == "footprint points cannot be computed"
    assert len(result.elements) == 1
    assert result.elements[0].express_id == "main:expr:28175"
    assert result.elements[0].element_type == "IfcWall"


def test_side_mode_wall_clip_value_error_emits_per_door_error(
    context: ExecutionContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A host wall whose footprint cannot be clipped (fewer than 4 bottom
    vertices) is reported per element with the underlying reason."""

    def raising_clip(*args: Any, **kwargs: Any) -> np.ndarray:
        raise door_node_module._ReasonedError(  # pyright: ignore[reportPrivateUsage]
            door_node_module._ERROR_WALL_CLIPPING_FAILED,  # pyright: ignore[reportPrivateUsage]
            "Wall must have at least 4 bottom vertices, got 2",
        )

    monkeypatch.setattr(door_node_module, "_get_thickness_info", _force_needs_clipping)
    monkeypatch.setattr(door_node_module, "_clip_opening_to_wall_polygon", raising_clip)

    result = _run_door_node(context, ["main:expr:28699"], None, 1)

    assert result.elements == []
    assert len(result.errors) == 1
    error = result.errors[0]
    assert error.express_id == "main:expr:28699"
    assert error.error == "wall clipping failed"


# =============================================================================
# GEOMETRIC SIDE RESOLUTION (flipped boundary normals)
# =============================================================================
# Model facts (CustomTestModel v3): door 37284 fills opening 37339 in wall
# 37282, whose two faces lie at y = -4.129 (south) and y = -3.979 (north).
# Office 46370 touches the opening's SOUTH face; storage room 46419 the NORTH
# face. The model stores the boundary normals pointing AWAY from the rooms
# (export anomaly: 18/162 door boundaries), so the normal vote puts the front
# on the wrong side. With the spaces' meshes in the geometry cache, the
# geometric resolver (resolve_sides_by_geometry) decides from the spaces' plan
# footprints instead and corrects the side.


def _tessellate_body(model: ifcopenshell.file, express_id: int) -> trimesh.Trimesh:
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    settings.set("weld-vertices", True)
    settings.set("context_types", ["Body"])  # pyright: ignore[reportArgumentType]
    # create_shape's stubbed return is a union without .geometry; binding to Any
    # mirrors the production helper (see get_element_creation_position_door.py).
    shape: Any = ifcopenshell.geom.create_shape(
        settings, model.by_id(express_id), geometry_library=GEOMETRY_LIBRARY
    )
    geometry = shape.geometry
    return reshape_flat(geometry.verts, geometry.faces)


@pytest.fixture(scope="module")
def side_fix_meshes() -> dict[str, trimesh.Trimesh]:
    """The wall, opening and both spaces' meshes, tessellated once per module."""
    model = ifcopenshell.open(
        str(TEST_DATA_DIR / "CustomTestModel-EscapeRouteAnalysis-ZDB-v3.ifc")
    )
    return {
        expr_key("main", express_id): _tessellate_body(model, express_id)
        for express_id in (37282, 37339, 46370, 46419)
    }


@pytest.fixture
def side_fix_context(
    test_model_with_door: ifcopenshell.file,
    side_fix_meshes: dict[str, trimesh.Trimesh],
) -> ExecutionContext:
    return ExecutionContext(
        ifc_model=test_model_with_door,
        node_outputs={},
        geometry_cache=dict(side_fix_meshes),
    )


def test_space_selection_geometry_overrides_flipped_normal_south_space(
    side_fix_context: ExecutionContext,
) -> None:
    """Door 37284 bound to office 46370 (south side): the boundary normal
    points away from the room, so the normal vote faces north. The geometric
    resolver decides from the space's footprint and faces south: P1-P4 follow
    the corner convention (P1 = left corner looking toward the room, P1→P4
    clockwise from above), P5/P6 the front/back edge midpoints."""
    cases: list[tuple[Literal[1, 2, 3, 4, 5, 6, 7], list[float]]] = [
        (1, [0.888, -4.129, 3.4]),
        (2, [-0.112, -4.129, 3.4]),
        (3, [-0.112, -3.979, 3.4]),
        (4, [0.888, -3.979, 3.4]),
        (5, [0.388, -4.129, 3.4]),
        (6, [0.388, -3.979, 3.4]),
    ]
    for point_index, expected in cases:
        result = _run_door_node(
            side_fix_context, ["main:expr:37284"], ["main:expr:46370"], point_index
        )

        assert len(result.elements) == 1
        entry = result.elements[0]
        assert entry.position == expected
        assert entry.selected_surface == "front"
        assert entry.adjacent_space_ref == "main:expr:46370"
        assert entry.rotation is not None
        assert entry.rotation.rotation_z == 180.0


def test_space_selection_geometry_overrides_flipped_normal_north_space(
    side_fix_context: ExecutionContext,
) -> None:
    """The mirror case: storage room 46419 lies on the NORTH side; its
    boundary normal points away too (south), so the normal vote faces south.
    The geometric resolver faces north."""
    cases: list[tuple[Literal[1, 2, 3, 4, 5, 6, 7], list[float]]] = [
        (1, [-0.112, -3.979, 3.4]),
        (2, [0.888, -3.979, 3.4]),
        (3, [0.888, -4.129, 3.4]),
        (4, [-0.112, -4.129, 3.4]),
        (5, [0.388, -3.979, 3.4]),
        (6, [0.388, -4.129, 3.4]),
    ]
    for point_index, expected in cases:
        result = _run_door_node(
            side_fix_context, ["main:expr:37284"], ["main:expr:46419"], point_index
        )

        assert len(result.elements) == 1
        entry = result.elements[0]
        assert entry.position == expected
        assert entry.selected_surface == "front"
        assert entry.adjacent_space_ref == "main:expr:46419"
        assert entry.rotation is not None
        assert entry.rotation.rotation_z == 180.0


def test_space_selection_two_spaces_opposite_sides_each_emits_an_entry(
    side_fix_context: ExecutionContext,
) -> None:
    """F1 regression: office 46370 (south) and storage 46419 (north) bound
    together. One inverted boundary normal would previously drop a side before
    the geometric verdict was consulted (they vote the same sign), or
    duplicate when both sat on one side. Each resolved side must emit exactly
    one entry, facing its own matched space, with the two positions on
    opposite wall faces."""
    result = _run_door_node(
        side_fix_context,
        ["main:expr:37284"],
        ["main:expr:46370", "main:expr:46419"],
        1,
    )

    assert len(result.elements) == 2
    refs = {entry.adjacent_space_ref for entry in result.elements}
    assert refs == {"main:expr:46370", "main:expr:46419"}
    for entry in result.elements:
        assert entry.selected_surface == "front"
        assert entry.rotation is not None
    # One entry on each wall face: south (office, y ≈ -4.129) and north (storage,
    # y ≈ -3.979).
    ys = {round(entry.position[1], 3) for entry in result.elements}
    assert ys == {-4.129, -3.979}


def test_secondary_model_door_resolves_its_own_model_maps(
    test_model_with_door: ifcopenshell.file,
) -> None:
    """F2 regression: a door from a secondary model must resolve its opening
    and host wall in THAT model, not the main one. The maps were built once
    from ``context.ifc_model`` (main), so a secondary-model door either missed
    its opening or resolved the wrong (main) entity. Here ``other`` is a copy
    of the test file with every ``IfcRelFillsElement``/``IfcRelVoidsElement``
    stripped: door 37284 exists in both models, but only ``main`` still links it
    to an opening. The node must report the secondary door as having no
    associated opening, never fall back to the main model's map."""
    other = ifcopenshell.open(
        str(TEST_DATA_DIR / "CustomTestModel-EscapeRouteAnalysis-ZDB-v3.ifc")
    )
    for rel in other.by_type("IfcRelFillsElement"):
        other.remove(rel)
    for rel in other.by_type("IfcRelVoidsElement"):
        other.remove(rel)

    ctx = ExecutionContext(
        models={"main": test_model_with_door, "other": other},
        node_outputs={},
    )

    # The same door express id is present in both models.
    main_door = test_model_with_door.by_id(37284)
    other_door = other.by_id(37284)
    assert main_door is not None
    assert other_door is not None
    assert main_door.is_a("IfcDoor")
    assert other_door.is_a("IfcDoor")

    # The main-model door still links to its opening, so it resolves.
    main_result = _run_door_node(ctx, ["main:expr:37284"], None, 1)
    assert len(main_result.elements) == 1

    # The secondary-model door: its own model has no fills, so no opening.
    other_result = _run_door_node(ctx, ["other:expr:37284"], None, 1)
    assert other_result.elements == []


def test_space_selection_wall_without_boundaries_stays_silent(
    context: ExecutionContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F6.1: a wall with no space boundaries at all stays an intentional
    silent skip in room-side mode — no result entry and no error entry."""

    def _empty_boundary_map(_model: Any) -> dict[int, Any]:
        return {}

    monkeypatch.setattr(
        door_node_module, "build_space_boundary_map", _empty_boundary_map
    )

    result = _run_door_node(context, ["main:expr:28175"], ["main:expr:33929"], 1)

    assert result.elements == []
    assert result.errors == []


@pytest.mark.parametrize(
    ("express_id", "expected_element_type"),
    [
        ("main:expr:28699", "IfcDoor"),
        ("main:expr:28175", "IfcWall"),
    ],
)
def test_space_selection_non_parallel_space_direction_emits_error(
    context: ExecutionContext,
    monkeypatch: pytest.MonkeyPatch,
    express_id: str,
    expected_element_type: str,
) -> None:
    """F6.2: a resolved room side whose direction is not parallel to the
    placement's local Y axis is reported as a per-element error instead of a
    silent skip (door and wall branches share the room-side resolution)."""
    space = context.ifc_model.by_id(33929)

    def _perpendicular_sides(*args: Any, **kwargs: Any) -> list[tuple[np.ndarray, Any]]:
        return [(np.array([0.0, 0.0, 1.0]), space)]

    monkeypatch.setattr(
        door_node_module, "resolve_adjacent_sides", _perpendicular_sides
    )

    result = _run_door_node(context, [express_id], ["main:expr:33929"], 1)

    assert result.elements == []
    assert len(result.errors) == 1
    error = result.errors[0]
    assert error.error == "space direction not parallel to opening"
    assert error.element_type == expected_element_type
    assert error.point_index == 1


# =============================================================================
# CURVED-WALL DETECTION (step 3a)
# =============================================================================
# Doors in a round (faceted) host wall are reported per element until the
# curved footprint path lands: the gate replaces the silent flat-wall OBB
# degradation with the "curved wall door placement not yet supported" error.


def _round_wall_mesh(
    center: tuple[float, float, float] = (0.0, 0.0, 0.0),
    r_min: float = 1.0,
    r_max: float = 1.2,
    height: float = 3.0,
    sections: int = 180,
) -> trimesh.Trimesh:
    """A faceted full-ring wall (round wall) centred at ``center``.

    The inner and outer cylinder bands are the curved regions (their facet
    normals span 360°; the 2° facet step keeps each band one smooth region,
    like the opening_surface tests' ``_sector_wall_mesh`` — without the
    boolean wedge cut). The top/bottom rings stay flat.
    """
    wall = trimesh.creation.annulus(
        r_min=r_min, r_max=r_max, height=height, sections=sections
    )
    wall.apply_translation(center)
    return wall


def _cutter_box(extents: list[float], center: list[float]) -> trimesh.Trimesh:
    """A box cutter centred at ``center``."""
    cutter = trimesh.creation.box(extents=extents)
    cutter.apply_translation(center)
    return cutter


def test_curved_host_analysis_round_wall_is_curved() -> None:
    """A faceted round wall yields curved regions with a dominant area share."""
    analysis = _curved_host_analysis(_round_wall_mesh())
    assert analysis is not None
    assert analysis.curved_bounds  # the cylinder bands are curved regions
    # Inner+outer cylinder bands dominate the flat top/bottom rings.
    assert analysis.curved_area / analysis.total_area >= 0.25


def test_curved_host_at_cutter_round_wall_reaches_cutter() -> None:
    """A cutter inside the round wall's band triggers the curved detection."""
    analysis = _curved_host_analysis(_round_wall_mesh())
    cutter = _cutter_box([0.3, 0.5, 0.8], [1.1, 0.0, 0.0])
    assert analysis is not None
    assert _curved_host_at_cutter(analysis, cutter.vertices) is True


def test_curved_host_at_cutter_flat_wall_is_not_curved() -> None:
    """A flat box wall has no curved regions and stays on the flat path."""
    analysis = _curved_host_analysis(trimesh.creation.box(extents=[2.0, 1.4, 0.3]))
    assert analysis is not None
    assert analysis.curved_bounds == []
    cutter = _cutter_box([0.3, 0.5, 0.8], [0.0, 0.0, 0.0])
    assert _curved_host_at_cutter(analysis, cutter.vertices) is False


def test_curved_host_at_cutter_small_curved_share_is_rejected() -> None:
    """A mostly-flat wall with a small rounded portion stays on the flat path:
    the curved area share (h / (h + (r_max - r_min)) ≈ 0.09) is below the 25%
    minimum, exactly like ``_curved_host_caps``' share gate."""
    wall = _round_wall_mesh(r_min=0.5, r_max=1.5, height=0.1)
    analysis = _curved_host_analysis(wall)
    assert analysis is not None
    assert analysis.curved_bounds  # curved regions exist...
    assert analysis.curved_area / analysis.total_area < 0.25  # ...but stay minor
    cutter = _cutter_box([0.3, 0.5, 0.05], [1.0, 0.0, 0.0])
    assert _curved_host_at_cutter(analysis, cutter.vertices) is False


def test_curved_host_at_cutter_cutter_away_from_curve_is_rejected() -> None:
    """A cutter far from the round wall does not trigger the detection."""
    analysis = _curved_host_analysis(_round_wall_mesh())
    cutter = _cutter_box([0.3, 0.5, 0.8], [10.0, 10.0, 10.0])
    assert analysis is not None
    assert _curved_host_at_cutter(analysis, cutter.vertices) is False


def test_curved_host_analysis_empty_mesh_is_none() -> None:
    """An empty mesh has no analysis, and detection stays False for it."""
    assert _curved_host_analysis(trimesh.Trimesh()) is None
    assert _curved_host_at_cutter(None, np.zeros((1, 3))) is False


def test_curved_wall_door_side_mode_reports_not_yet_supported(
    context: ExecutionContext,
) -> None:
    """A door in a round (faceted) host wall is reported per element instead of
    silently degrading to the flat-wall OBB path. Wall 28175 (Wand-001) hosts
    door 28699; its host mesh is replaced with a round wall whose curved
    surface reaches the opening's cutter."""
    wall = context.ifc_model.by_id(28175)
    context.geometry_cache[expr_key("main", wall.id())] = _round_wall_mesh(
        center=(2.688, 0.0, 1.0)
    )

    result = _run_door_node(context, ["main:expr:28699"], None, 1)

    assert result.elements == []
    assert len(result.errors) == 1
    error = result.errors[0]
    assert error.error == "curved wall door placement not yet supported"
    assert error.element_type == "IfcDoor"
    assert error.point_index == 1


def test_curved_wall_door_center_mode_reports_not_yet_supported(
    context: ExecutionContext,
) -> None:
    """The center mode (P7) gates curved-wall doors the same way."""
    wall = context.ifc_model.by_id(28175)
    context.geometry_cache[expr_key("main", wall.id())] = _round_wall_mesh(
        center=(2.688, 0.0, 1.0)
    )

    result = _run_door_node(context, ["main:expr:28699"], None, 7)

    assert result.elements == []
    assert len(result.errors) == 1
    error = result.errors[0]
    assert error.error == "curved wall door placement not yet supported"
    assert error.element_type == "IfcDoor"
    assert error.point_index == 7
