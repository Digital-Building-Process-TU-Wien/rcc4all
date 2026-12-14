from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal, overload

import ifcopenshell
import ifcopenshell.geom
import numpy as np
import trimesh
from pydantic import Field

from rcc4all_runner.nodes.base import ExecutionContext, NodeModel, node
from rcc4all_runner.util.geometry import GEOMETRY_LIBRARY
from rcc4all_runner.util.openings import (
    build_door_to_opening_map,
    build_opening_to_wall_map,
)
from rcc4all_runner.util.references import ElementRef, expr_key, parse_element_refs
from rcc4all_runner.util.spaces import (
    bound_space_ids_by_slug,
    build_space_boundary_map,
    resolve_facing_sides,
)

FOOTPRINT_Z_TOLERANCE = (
    0.001  # 1mm tolerance for floating-point comparison (bottom vertices, in meters)
)

# ifcopenshell.geom has incomplete type stubs. create_shape's member is partially
# unknown, so bind the entry points to Any once here; the many call sites below
# then don't each need their own pyright ignore.
_create_shape: Any = ifcopenshell.geom.create_shape  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
_iterator: Any = ifcopenshell.geom.iterator


def _mesh_from_shape(
    settings: Any, element: Any
) -> tuple[np.ndarray, np.ndarray] | None:
    """Builds (verts, faces) as (N,3) numpy arrays from an element via create_shape.

    Returns None when the shape has no verts/faces (empty geometry). The shape
    type from ifcopenshell is a union whose members expose .geometry at runtime;
    binding create_shape to Any above keeps this helper free of pyright ignores.
    """
    shape = _create_shape(settings, element, geometry_library=GEOMETRY_LIBRARY)
    geometry = shape.geometry
    if len(geometry.verts) == 0 or len(geometry.faces) == 0:
        return None
    return (
        np.array(geometry.verts).reshape((-1, 3)),
        np.array(geometry.faces).reshape((-1, 3)),
    )


def _round_position(position: list[float]) -> list[float]:
    """Rounds position coordinates to 3 decimals (millimeter precision)."""
    return [round(coord, 3) for coord in position]


# A resolved facing direction must run parallel to the opening's placement-local
# Y axis (the front/back split axis) before the space selection may flip the
# front side; below this the split would be a guess and the element is skipped.
_LOCAL_Y_PARALLEL_COS = 0.9


class GetElementCreationPositionDoorSettings(NodeModel):
    point_index: Literal[1, 2, 3, 4, 5, 6, 7] = Field(
        default=7,
        title="Point index",
        description=(
            "Which footprint point to return: 1-4 = corners (clockwise from "
            "closest to placement), 5-6 = midpoints, 7 = centroid. Point 7 is "
            "independent of the space input: exactly one entry per element."
        ),
    )
    space_surface: Literal["facing_space", "opposite"] = Field(
        default="facing_space",
        title="Space surface",
        description=(
            "Which footprint side the points describe when space express IDs are "
            "bound: the side facing the matched adjacent space ('facing_space', "
            "the default) or the opposite side ('opposite'). P1-P6 move to the "
            "selected side, P7 stays the centroid. Inert when the space input "
            "is unbound or point_index is 7 (center mode)."
        ),
    )
    space_surface: Literal["facing_space", "opposite"] = Field(
        default="facing_space",
        title="Space surface",
        description=(
            "Which footprint side the points describe when space express IDs are "
            "bound: the side facing the matched adjacent space ('facing_space', "
            "the default) or the opposite side ('opposite'). P1-P6 move to the "
            "selected side, P7 stays the centroid. Inert when the space input "
            "is unbound."
        ),
    )


class GetElementCreationPositionDoorInputs(NodeModel):
    express_ids: list[str] = Field(
        default=[],
        title="Express IDs",
        description="Qualified element references (`<slug>:expr:<id>`) to get positions from. Bind ifc_element_filter output here.",
    )
    space_express_ids: list[str] | None = Field(
        default=None,
        title="Space express IDs",
        description=(
            "Qualified space references (`<slug>:expr:<id>`) that select which "
            "footprint side the points describe. Bind ifc_element_filter output "
            "(spaces) here. A bound input activates the selection — even bound "
            "empty, in which case no space can match and every element is "
            "skipped (empty result); an unbound input (None) keeps the default "
            "(placement-based) side. Elements whose host no given space bounds "
            "are skipped; spaces on both sides yield one entry per side. Inert "
            "for point_index 7 (center mode): a bound space input neither "
            "filters nor duplicates the centroid entries."
        ),
    )


class ElementRotation(NodeModel):
    rotation_x: float = Field(
        title="Rotation X",
        description="Rotation about global X-axis in degrees (0-360).",
    )
    rotation_y: float = Field(
        title="Rotation Y",
        description="Rotation about global Y-axis in degrees (0-360).",
    )
    rotation_z: float = Field(
        title="Rotation Z",
        description="Rotation about global Z-axis in degrees (0-360).",
    )


class ElementPositionResult(NodeModel):
    element_type: str = Field(
        title="Element Type",
        description=(
            "IFC entity type (IfcDoor, IfcWall; any element type in center mode)."
        ),
    )
    express_id: str = Field(
        title="Express ID",
        description="The qualified element reference (`<slug>:expr:<id>`).",
    )
    point_index: int = Field(
        title="Point index",
        description="Which point was returned (1-4 for corners, 5-6 for midpoints, 7 for centroid). P1-P6 require at least 4 bottom vertices.",
    )
    position: list[float] = Field(
        title="Position",
        description=(
            "World coordinates [x, y, z] in meters (rounded to 3 decimals / "
            "millimeter precision)."
        ),
    )
    rotation: ElementRotation | None = Field(
        default=None,
        title="Rotation",
        description="Euler rotation angles (X, Y, Z) in degrees (0-360). None if Placement is unavailable.",
    )
    selected_surface: Literal["front", "back"] | None = Field(
        default=None,
        title="Selected surface",
        description=(
            "Which footprint side the point describes with space selection "
            "active: 'front' (the side facing the entry's matched adjacent "
            "space) or 'back' (the opposite side). None when space selection "
            "is inactive."
        ),
    )
    adjacent_space_ref: str | None = Field(
        default=None,
        title="Adjacent space",
        description=(
            "Qualified reference (`<slug>:expr:<id>`) of the matched adjacent "
            "space that selected this entry's side. With spaces on both sides "
            "one entry per side is emitted, each with its own space. None when "
            "space selection is inactive."
        ),
    )


class ElementPositionError(NodeModel):
    express_id: str = Field(
        title="Express ID",
        description=(
            "The qualified element reference (`<slug>:expr:<id>`) that could "
            "not be processed."
        ),
    )
    element_type: str | None = Field(
        default=None,
        title="Element type",
        description=(
            "IFC entity type when the element could be resolved; None for "
            "unknown references."
        ),
    )
    point_index: int = Field(
        title="Point index",
        description="The requested footprint point (1-7).",
    )
    error: str = Field(
        title="Error",
        description=(
            "Why the element was skipped: 'element not found', 'unsupported "
            "element type' (side modes accept doors and walls only), 'door has "
            "no associated opening', 'opening has no hosting wall' (space-side "
            "resolution), 'no tessellatable geometry', 'fewer than 4 bottom "
            "vertices' or 'no object placement'."
        ),
    )


class GetElementCreationPositionDoorResult(NodeModel):
    elements: list[ElementPositionResult] = Field(
        default=[],
        title="Elements",
        description=(
            "List of element positions for all successfully processed elements."
        ),
    )
    errors: list[ElementPositionError] = Field(
        default=[],
        title="Errors",
        description=(
            "Per-element failures; the affected elements are not part of `elements`."
        ),
    )


def _get_placement_matrix(placement: Any) -> np.ndarray:
    """
    Computes the full 4x4 transformation matrix from a placement hierarchy,
    resolving the PlacementRelTo chain recursively up to the root.

    Args:
        placement: IfcLocalPlacement or None

    Returns:
        4x4 numpy array (homogeneous transformation matrix)
    """
    if not placement:
        return np.identity(4)

    if placement.is_a("IfcLocalPlacement"):
        parent_matrix = _get_placement_matrix(placement.PlacementRelTo)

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


def _get_rotation_angles(placement: Any) -> dict[str, float]:
    """
    Extracts the 3 Euler rotation angles (X-Y-Z order) from a placement hierarchy.
    Angles are returned in degrees in the 0-360° range.

    Args:
        placement: IfcLocalPlacement or None

    Returns:
        Dictionary of angles in degrees:
        {
            "rotation_x": 0.0,  # rotation about global X-axis
            "rotation_y": 0.0,  # rotation about global Y-axis
            "rotation_z": 0.0,  # rotation about global Z-axis
        }
        If Placement is missing, all angles are returned as 0.0.
    """
    if not placement or not placement.is_a("IfcLocalPlacement"):
        return {"rotation_x": 0.0, "rotation_y": 0.0, "rotation_z": 0.0}

    full_matrix = _get_placement_matrix(placement)

    R = full_matrix[:3, :3]

    rotation_x = math.atan2(R[2, 1], R[2, 2])
    rotation_y = math.atan2(-R[2, 0], math.sqrt(R[1, 0] ** 2 + R[0, 0] ** 2))
    rotation_z = math.atan2(R[1, 0], R[0, 0])

    rotation_x_deg = math.degrees(rotation_x)
    rotation_y_deg = math.degrees(rotation_y)
    rotation_z_deg = math.degrees(rotation_z)

    def normalize_angle(angle: float) -> float:
        return angle % 360.0

    return {
        "rotation_x": round(normalize_angle(rotation_x_deg), 3),
        "rotation_y": round(normalize_angle(rotation_y_deg), 3),
        "rotation_z": round(normalize_angle(rotation_z_deg), 3),
    }


def _collect_descendant_shapes(
    element: Any, model: Any, seen: set[int]
) -> list[tuple[np.ndarray, np.ndarray]]:
    """
    Collects Body meshes of all aggregated child elements (recursively).

    Inspired by tilt_of_components._collect_descendant_meshes.

    Args:
        element: IFC entity (IfcWall or similar)
        model: IFC model instance
        seen: set of already processed express IDs (cycle guard)

    Returns:
        List of (verts, faces) tuples for concatenation
    """
    collected: list[tuple[np.ndarray, np.ndarray]] = []
    for rel in getattr(element, "IsDecomposedBy", []) or []:
        if not rel.is_a("IfcRelAggregates"):
            continue
        for part in rel.RelatedObjects or []:
            part_id = part.id()
            if part_id in seen:
                continue
            seen.add(part_id)
            try:
                settings = ifcopenshell.geom.settings()
                settings.set("use-world-coords", True)
                settings.set("context-types", ["Body"])
                mesh = _mesh_from_shape(settings, part)
                if mesh is not None:
                    collected.append(mesh)
            except Exception:
                pass
            collected.extend(_collect_descendant_shapes(part, model, seen))
    return collected


def _get_composed_body_mesh(element: Any, model: Any) -> trimesh.Trimesh | None:
    """
    Builds a composed mesh from all aggregated children of an element.

    Inspired by tilt_of_components._resolve_composed_mesh.

    Args:
        element: IFC entity (IfcWall or similar)
        model: IFC model instance

    Returns:
        Merged trimesh or None if no children with geometry found
    """
    children = _collect_descendant_shapes(element, model, set())
    if not children:
        return None
    verts_list, faces_list = zip(*children, strict=True)
    offsets = np.cumsum([0] + [len(v) for v in verts_list[:-1]])
    merged_verts = np.concatenate(verts_list)
    merged_faces = np.concatenate(
        [f + o for f, o in zip(faces_list, offsets, strict=True)]
    )
    return trimesh.Trimesh(
        np.asarray(merged_verts, dtype=np.float64),
        np.asarray(merged_faces, dtype=np.int64),
        process=False,
    )


def _footprint_from_mesh(
    vertices: np.ndarray,
    faces: np.ndarray | None,
    return_bottom_vertices: bool,
) -> list[float] | tuple[list[float] | None, np.ndarray | None, float | None]:
    """
    Derives (centroid, bottom_vertices, min_z) from raw triangulated geometry.

    Shared by the geometry-cache path and the create_shape fallback so the
    centroid/footprint math is identical regardless of source.
    """
    min_z = float(vertices[:, 2].min())
    bottom_mask = np.isclose(vertices[:, 2], min_z, atol=FOOTPRINT_Z_TOLERANCE)
    bottom_vertices = vertices[bottom_mask]

    # >4 vertices: OBB-based corner extraction (only 4 corners)
    if len(bottom_vertices) > 4:
        bottom_vertices = _extract_4_corners(bottom_vertices)

    # Need at least 4 points for a valid 2D centroid (rectangular opening)
    if len(bottom_vertices) >= 4:
        # 2D centroid from bottom corners (X, Y mean)
        centroid_x = float(bottom_vertices[:, 0].mean())
        centroid_y = float(bottom_vertices[:, 1].mean())
        centroid_z = min_z
    else:
        # Fallback: 3D mesh centroid if too few bottom points (<4)
        if faces is None or len(faces) == 0:
            return (None, None, None) if return_bottom_vertices else None  # type: ignore[return-value]
        mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
        centroid_x, centroid_y, centroid_z = (
            float(mesh.centroid[0]),
            float(mesh.centroid[1]),
            float(mesh.centroid[2]),
        )

    centroid = [centroid_x, centroid_y, centroid_z]
    if return_bottom_vertices:
        return centroid, bottom_vertices, min_z
    return centroid


def _extract_4_corners(bottom_vertices: np.ndarray) -> np.ndarray:
    """
    Extracts 4 outer corner points from N bottom vertices via PCA.
    Uses SVD to find the principal axes, builds an OBB (Oriented Bounding Box)
    around all vertices, and returns the 4 OBB corners as new bottom vertices.

    Args:
        bottom_vertices: N x 3 array of bottom vertices in world coordinates

    Returns:
        4 x 3 array of the 4 extracted corner points (world coordinates)
    """
    center = bottom_vertices.mean(axis=0)
    centered = bottom_vertices - center
    _U, _S, Vh = np.linalg.svd(centered, full_matrices=False)

    x_axis = Vh[0]  # principal axis (length)
    y_axis = Vh[1]  # secondary axis (thickness)

    # Project onto axes → min/max → 4 corners (centered coordinates!)
    x_proj = centered @ x_axis
    y_proj = centered @ y_axis

    local_corners = np.array(
        [
            [x_proj.min(), y_proj.min()],
            [x_proj.max(), y_proj.min()],
            [x_proj.max(), y_proj.max()],
            [x_proj.min(), y_proj.max()],
        ]
    )

    # Transform back to world coordinates
    corners_3d = np.zeros((4, 3))
    for i in range(4):
        corners_3d[i, :3] = (
            center + local_corners[i, 0] * x_axis + local_corners[i, 1] * y_axis
        )

    return corners_3d


@overload
def _get_element_centroid(
    element: Any,
    return_bottom_vertices: Literal[False] = ...,
    model: Any = None,
    *,
    slug: str | None = None,
    geometry_cache: dict[str, trimesh.Trimesh] | None = None,
) -> list[float] | None: ...


@overload
def _get_element_centroid(
    element: Any,
    return_bottom_vertices: Literal[True],
    model: Any = None,
    *,
    slug: str | None = None,
    geometry_cache: dict[str, trimesh.Trimesh] | None = None,
) -> tuple[list[float] | None, np.ndarray | None, float | None]: ...


def _get_element_centroid(
    element: Any,
    return_bottom_vertices: bool = False,
    model: Any = None,
    *,
    slug: str | None = None,
    geometry_cache: dict[str, trimesh.Trimesh] | None = None,
) -> list[float] | None | tuple[list[float] | None, np.ndarray | None, float | None]:
    """
    Computes the geometric centroid of an element as a 3D point.
    Uses the 2D-footprint method like Solibri: X,Y from bottom corners, Z at floor level.

    Args:
        element: IfcOpeningElement or IfcWall entity
        return_bottom_vertices: If True, returns (centroid, bottom_vertices) tuple
        model: IFC model instance (used for composed geometry via IfcRelAggregates)
        slug: Model slug for the geometry-cache key (<slug>:expr:<id>)
        geometry_cache: Shared workflow geometry cache. When the element's Body mesh
            is already cached it is reused instead of re-tessellating via create_shape.

    Returns:
        [x, y, z] in world coordinates (meters), or None if geometry is unavailable.
        If return_bottom_vertices is True, returns (centroid, bottom_vertices) tuple.
    """
    # Cache-first: the workflow already tessellated Body geometry for almost all
    # elements. Reuse it instead of re-running create_shape (the dominant cost for
    # door/wall/opening centroid extraction, and especially for multi-element walls
    # whose aggregate children would otherwise ALL be re-tessellated). Only fall
    # back to create_shape for elements that lack a cached Body mesh
    # (FootPrint/Axis/SurveyPoints-only geometries).
    if geometry_cache is not None and slug is not None:
        key = expr_key(slug, element.id())
        cached = geometry_cache.get(key)
        if cached is not None and len(cached.faces) > 0:
            try:
                return _footprint_from_mesh(
                    np.asarray(cached.vertices, dtype=np.float64),
                    np.asarray(cached.faces, dtype=np.int64),
                    return_bottom_vertices,
                )
            except Exception:
                pass  # Degenerate cached mesh → fall back to create_shape

    # Fallback chain for context-types: "Body" (3D) → "FootPrint" (2D) → "Axis" → "SurveyPoints"
    context_types_list = [["Body"], ["FootPrint"], ["Axis"], ["SurveyPoints"]]

    for context_types in context_types_list:
        settings = ifcopenshell.geom.settings()
        settings.set("use-world-coords", True)
        settings.set("weld-vertices", True)
        settings.set("context-types", context_types)

        try:
            mesh = _mesh_from_shape(settings, element)
            if mesh is None:
                continue  # Empty geometry → try next context type
            vertices, faces = mesh
            return _footprint_from_mesh(vertices, faces, return_bottom_vertices)

        except Exception:
            # Error with this context type → try next
            continue

    # All context types failed → fallback: bbox iterator
    # (also works for Curve2D, Axis, etc. without a 3D mesh)
    try:
        settings = ifcopenshell.geom.settings()
        settings.set("use-world-coords", True)
        settings.set("context-types", ["Body", "FootPrint", "Axis", "SurveyPoints"])

        iterator = _iterator(
            settings,
            [element],
            geometry_library=GEOMETRY_LIBRARY,
        )
        iterator.initialize()
        shape = iterator.get()

        if shape:
            bounds_min = iterator.bounds_min()  # point3 (x, y, z)
            bounds_max = iterator.bounds_max()  # point3 (x, y, z)

            # Centroid from bbox
            centroid_x = (bounds_min[0] + bounds_max[0]) / 2
            centroid_y = (bounds_min[1] + bounds_max[1]) / 2
            centroid_z = bounds_min[2]  # Bottom-Z

            # 4 bottom vertices from bbox (rectangle in X/Y, Z = min)
            bottom_vertices = np.array(
                [
                    [bounds_min[0], bounds_min[1], bounds_min[2]],
                    [bounds_max[0], bounds_min[1], bounds_min[2]],
                    [bounds_max[0], bounds_max[1], bounds_min[2]],
                    [bounds_min[0], bounds_max[1], bounds_min[2]],
                ]
            )

            centroid = [float(centroid_x), float(centroid_y), float(centroid_z)]

            if return_bottom_vertices:
                return centroid, bottom_vertices, centroid_z
            return centroid
    except Exception:
        # Iterator fallback also failed
        pass

    # === NEW: fallback for IfcRelAggregates children (composed geometry) ===
    if model is not None:
        try:
            composed = _get_composed_body_mesh(element, model)
            if composed is not None and len(composed.faces) > 0:
                vertices = composed.vertices
                min_z = float(vertices[:, 2].min())
                bottom_mask = np.isclose(
                    vertices[:, 2], min_z, atol=FOOTPRINT_Z_TOLERANCE
                )
                bottom_vertices = vertices[bottom_mask]

                if len(bottom_vertices) > 4:
                    bottom_vertices = _extract_4_corners(bottom_vertices)

                if len(bottom_vertices) >= 4:
                    centroid_x = bottom_vertices[:, 0].mean()
                    centroid_y = bottom_vertices[:, 1].mean()
                    centroid_z = min_z
                else:
                    centroid_x, centroid_y, centroid_z = composed.centroid

                centroid = [float(centroid_x), float(centroid_y), float(centroid_z)]

                if return_bottom_vertices:
                    return centroid, bottom_vertices, centroid_z
                return centroid
        except Exception:
            pass
    # === END NEW ===

    # All methods failed
    return (None, None, None) if return_bottom_vertices else None


def _get_footprint_points(
    bottom_vertices: np.ndarray,
    placement: Any,
    front_axis: np.ndarray | None = None,
) -> dict[int, list[float]]:
    """
    Calculates all 7 footprint points (P1-P4, P5-P6, P7) for an element with bottom vertices.

    Used for IfcWall and IfcOpeningElement (door openings).

    Args:
        bottom_vertices: N x 3 array of bottom vertices in world coordinates
        placement: IfcLocalPlacement of the element (IfcWall or IfcOpeningElement)
        front_axis: Unit vector in the placement's local frame pointing toward the
            front side. Defaults to the local +Y axis (the opening direction).
            Pass the space-facing direction to make the space-facing side front.

    Returns:
        Dictionary with point indices as keys and [x, y, z] world coordinates as values.
        Points are sorted clockwise in local coordinate system starting from P1:
        - P1: corner on the front side, lowest local X
        - P2: next corner clockwise
        - P3: next corner clockwise
        - P4: next corner clockwise
        - P5: midpoint between P1 and P2
        - P6: midpoint between P3 and P4
        - P7: centroid (center point)

    Raises:
        ValueError: When the bottom vertices are not exactly 4.
    """
    if len(bottom_vertices) < 4:
        raise ValueError(
            "footprint points need at least 4 bottom vertices, "
            f"got {len(bottom_vertices)}"
        )

    # 1. Compute the full placement matrix
    full_matrix = _get_placement_matrix(placement)

    # 2. Inverse matrix for world → local transform
    inv_matrix = np.linalg.inv(full_matrix)

    # 3. Transform all vertices into local space
    ones = np.ones((len(bottom_vertices), 1))
    verts_homogeneous = np.hstack([bottom_vertices, ones])
    local_verts_homogeneous = (inv_matrix @ verts_homogeneous.T).T
    local_verts_array = local_verts_homogeneous[:, :3]

    # 4. >4 vertices: should not occur anymore (OBB in _get_element_centroid)
    if len(bottom_vertices) > 4:
        raise ValueError(
            "footprint points expect exactly 4 bottom vertices, "
            f"got {len(bottom_vertices)}"
        )

    # Exactly 4 vertices: direct use with sorting
    # =====================================================================
    # OLD LOGIC (commented out) - placement-based assignment
    # =====================================================================
    # Find P1: corner with the smallest distance to Location (local origin)
    # def distance_to_origin(p: np.ndarray) -> float:
    #     return math.sqrt(p[0]**2 + p[1]**2)

    # Sort all 4 points by angle around the centroid (clockwise)
    # centroid_x = np.mean(local_verts_array[:, 0])
    # centroid_y = np.mean(local_verts_array[:, 1])

    # def angle_from_centroid(p: np.ndarray) -> float:
    #     return math.atan2(p[1] - centroid_y, p[0] - centroid_x)

    # Sort by angle (counter-clockwise), then reverse for clockwise
    # local_verts_sorted = sorted(local_verts_array, key=angle_from_centroid)
    # local_verts_sorted.reverse()  # Clockwise

    # Find P1 (corner closest to origin) and rotate the list
    # p1_index = min(range(4), key=lambda i: distance_to_origin(local_verts_sorted[i]))
    # local_verts_final = local_verts_sorted[p1_index:] + local_verts_sorted[:p1_index]
    # =====================================================================

    # =====================================================================
    # Y-axis-based assignment (opening direction)
    # =====================================================================
    # P1-P4 are assigned based on the front axis (the local Y-axis / opening
    # direction by default, or an explicit space-facing direction).
    # P1/P2 lie on the front (left/right by local X), P3/P4 on the back.
    # Clockwise order: P1 → P2 → P3 → P4

    if front_axis is None:
        axis = np.array([0.0, 1.0, 0.0])
    else:
        axis = np.asarray(front_axis, dtype=np.float64)
        axis_length = float(np.linalg.norm(axis))
        axis = axis / axis_length if axis_length > 1e-10 else np.array([0.0, 1.0, 0.0])

    # Front/back separation along the axis: projection > mean on the front
    projections = local_verts_array @ axis
    front_mask = projections > projections.mean()
    back_mask = ~front_mask

    front_verts = local_verts_array[front_mask]
    back_verts = local_verts_array[back_mask]

    # Assign corners in the local coordinate system:
    # P1 = lowest X on the front (left of the opening direction)
    # P2 = highest X on the front (right of the opening direction)
    # P3 = highest X on the back (right)
    # P4 = lowest X on the back (left)
    p1_local = front_verts[front_verts[:, 0].argmin()]
    p2_local = front_verts[front_verts[:, 0].argmax()]
    p3_local = back_verts[back_verts[:, 0].argmax()]
    p4_local = back_verts[back_verts[:, 0].argmin()]

    # List for clockwise assignment: P1 → P2 → P3 → P4
    local_verts_final = [p1_local, p2_local, p3_local, p4_local]
    # =====================================================================

    # 5. Compute P5 and P6 (midpoints)
    p1_local = local_verts_final[0]
    p2_local = local_verts_final[1]
    p3_local = local_verts_final[2]
    p4_local = local_verts_final[3]

    # P5 = midpoint between P1 and P2
    p5_local = np.array(
        [
            (p1_local[0] + p2_local[0]) / 2,
            (p1_local[1] + p2_local[1]) / 2,
            p1_local[2],
        ]
    )

    # P6 = midpoint between P3 and P4
    p6_local = np.array(
        [
            (p3_local[0] + p4_local[0]) / 2,
            (p3_local[1] + p4_local[1]) / 2,
            p3_local[2],
        ]
    )

    # 6. Helper: transform local coordinates back to world coordinates
    def to_world(local_point: np.ndarray) -> list[float]:
        lx, ly, lz = local_point[0], local_point[1], local_point[2]
        world = full_matrix @ np.array([lx, ly, lz, 1])
        return [float(world[0]), float(world[1]), float(world[2])]

    # 7. Return all points
    p1_world = to_world(p1_local)
    p2_world = to_world(p2_local)
    p3_world = to_world(p3_local)
    p4_world = to_world(p4_local)

    # P7 = centroid of the 4 corners (world coordinates)
    p7_world = [
        (p1_world[0] + p2_world[0] + p3_world[0] + p4_world[0]) / 4,
        (p1_world[1] + p2_world[1] + p3_world[1] + p4_world[1]) / 4,
        (p1_world[2] + p2_world[2] + p3_world[2] + p4_world[2]) / 4,
    ]

    return {
        1: p1_world,  # P1: corner closest to Location
        2: p2_world,  # P2: next clockwise
        3: p3_world,  # P3: next clockwise
        4: p4_world,  # P4: next clockwise
        5: to_world(p5_local),  # P5: midpoint P1-P2
        6: to_world(p6_local),  # P6: midpoint P3-P4
        7: p7_world,  # centroid
    }


@node()
async def get_element_creation_position_door(
    settings: GetElementCreationPositionDoorSettings,
    inputs: GetElementCreationPositionDoorInputs,
    context: ExecutionContext,
) -> GetElementCreationPositionDoorResult:
    if not inputs.express_ids:
        return GetElementCreationPositionDoorResult(elements=[])

    # Center mode (P7) is fully decoupled from the adjacent-space selection: a
    # bound space input neither filters nor duplicates the result — exactly one
    # centroid entry per processed element. The space maps are only built when
    # that selection can actually run.
    is_center = settings.point_index == 7

    # Build mappings once before the loop (O(n) instead of O(n²))
    door_to_opening_map = build_door_to_opening_map(context.ifc_model)
    opening_to_wall_map = build_opening_to_wall_map(context.ifc_model)
    # Space selection is active when the space input is bound (not None). A
    # bound-empty list keeps it active: no space can match, so every element
    # is skipped and the result is empty. In center mode the space input is
    # ignored entirely.
    space_refs = inputs.space_express_ids
    selection_active = not is_center and space_refs is not None
    space_ids_by_slug: dict[str, set[int]] = {}
    if selection_active and space_refs is not None:
        space_ids_by_slug = bound_space_ids_by_slug(
            space_refs, node="get_element_creation_position_door"
        )
    boundary_maps: dict[str, dict[int, list[tuple[Any, np.ndarray]]]] = {}

    elements = []
    errors: list[ElementPositionError] = []

    def _record_error(element_type: str | None, reason: str) -> None:
        """Collect one failure; the element is omitted from `elements`."""
        errors.append(
            ElementPositionError(
                express_id=element_ref.reference,
                element_type=element_type,
                point_index=settings.point_index,
                error=reason,
            )
        )

    for element_ref in parse_element_refs(
        inputs.express_ids, node="get_element_creation_position_door"
    ):
        try:
            model = context.resolve_model(element_ref.slug)
            entity = model.by_id(element_ref.express_id)
        except (RuntimeError, ValueError):
            _record_error(None, "element not found")
            continue

        placement = getattr(entity, "ObjectPlacement", None)
        rotation: ElementRotation | None = None
        if placement is not None:
            rotation_angles = _get_rotation_angles(placement)
            rotation = ElementRotation(
                rotation_x=rotation_angles["rotation_x"],
                rotation_y=rotation_angles["rotation_y"],
                rotation_z=rotation_angles["rotation_z"],
            )

        if is_center:
            # Center mode (P7): exactly one centroid entry per element, fully
            # independent of the bound space input — no filtering, no per-side
            # duplication. Doors take their center from the hosting opening
            # (kept robust against over-thick openings via wall clipping);
            # anything without an opening falls back to its own footprint
            # instead of being skipped.
            position = _center_position(
                entity,
                model,
                element_ref.slug,
                context.geometry_cache,
                door_to_opening_map,
                opening_to_wall_map,
            )
            if position is None:
                _record_error(_element_type_label(entity), "no tessellatable geometry")
                continue
            elements.append(
                _position_result(
                    _element_type_label(entity),
                    element_ref,
                    7,
                    position,
                    rotation,
                )
            )
            continue

        space_ids: set[int] | None = None
        if selection_active:
            space_ids = space_ids_by_slug.get(element_ref.slug, set())

        if entity.is_a("IfcDoor"):
            element_type = "IfcDoor"

            # Get opening from pre-built map (O(1) lookup)
            opening = door_to_opening_map.get(entity.id())
            if opening is None:
                _record_error(element_type, "door has no associated opening")
                continue

            centroid, bottom_vertices, min_z = _get_element_centroid(
                opening,
                return_bottom_vertices=True,
                model=model,
                slug=element_ref.slug,
                geometry_cache=context.geometry_cache,
            )
            if centroid is None or bottom_vertices is None or min_z is None:
                _record_error(element_type, "no tessellatable geometry")
                continue

            # For openings with 4+ vertices, support all 7 points (P1-P7)
            if len(bottom_vertices) >= 4 and opening.ObjectPlacement:
                # === Thickness detection & clipping ===
                wall = opening_to_wall_map.get(opening.id())
                wall_bottom_vertices = None
                if wall is not None:
                    _, wall_bottom_vertices, _ = _get_element_centroid(
                        wall,
                        return_bottom_vertices=True,
                        model=model,
                        slug=element_ref.slug,
                        geometry_cache=context.geometry_cache,
                    )

                thickness_info = _get_thickness_info(
                    bottom_vertices,
                    wall_bottom_vertices,
                    tolerance=0.01,
                )

                if thickness_info.needs_clipping and wall_bottom_vertices is not None:
                    bottom_vertices = _clip_opening_to_wall_polygon(
                        bottom_vertices,
                        wall_bottom_vertices,
                    )
                # === End thickness detection & clipping ===

                # === Adjacent-space side selection ===
                # One spec per resolved side: (front axis, selected-surface
                # marker, matched space). Without selection a single unmarked
                # spec — the placement-based default side.
                if space_ids is not None:
                    if wall is None:
                        _record_error(element_type, "opening has no hosting wall")
                        continue
                    if element_ref.slug not in boundary_maps:
                        boundary_maps[element_ref.slug] = build_space_boundary_map(
                            model
                        )
                    boundaries = boundary_maps[element_ref.slug].get(wall.id(), [])
                    side_specs = _resolve_space_sides(
                        bottom_vertices,
                        boundaries,
                        space_ids,
                        opening.ObjectPlacement,
                        settings.space_surface,
                    )
                    if not side_specs:
                        continue
                else:
                    side_specs: list[_SideSpec] = [(None, None, None)]
                # === End adjacent-space side selection ===

                for front_axis, selected_surface, space in side_specs:
                    all_points = _get_footprint_points(
                        bottom_vertices, opening.ObjectPlacement, front_axis
                    )
                    position = all_points.get(settings.point_index, centroid)
                    elements.append(
                        _position_result(
                            element_type,
                            element_ref,
                            settings.point_index,
                            position,
                            rotation,
                            selected_surface,
                            space,
                        )
                    )
            elif len(bottom_vertices) < 4:
                _record_error(element_type, "fewer than 4 bottom vertices")
            else:
                _record_error(element_type, "no object placement")

        elif entity.is_a("IfcWall"):
            element_type = "IfcWall"
            centroid, bottom_vertices, min_z = _get_element_centroid(
                entity,
                return_bottom_vertices=True,
                model=model,
                slug=element_ref.slug,
                geometry_cache=context.geometry_cache,
            )
            if centroid is None or bottom_vertices is None or min_z is None:
                _record_error(element_type, "no tessellatable geometry")
                continue

            if len(bottom_vertices) >= 4 and entity.ObjectPlacement:
                # === Adjacent-space side selection ===
                if space_ids is not None:
                    if element_ref.slug not in boundary_maps:
                        boundary_maps[element_ref.slug] = build_space_boundary_map(
                            model
                        )
                    boundaries = boundary_maps[element_ref.slug].get(entity.id(), [])
                    side_specs = _resolve_space_sides(
                        bottom_vertices,
                        boundaries,
                        space_ids,
                        entity.ObjectPlacement,
                        settings.space_surface,
                    )
                    if not side_specs:
                        continue
                else:
                    side_specs = [(None, None, None)]
                # === End adjacent-space side selection ===

                for front_axis, selected_surface, space in side_specs:
                    all_points = _get_footprint_points(
                        bottom_vertices, entity.ObjectPlacement, front_axis
                    )
                    position = all_points.get(settings.point_index, centroid)
                    elements.append(
                        _position_result(
                            element_type,
                            element_ref,
                            settings.point_index,
                            position,
                            rotation,
                            selected_surface,
                            space,
                        )
                    )
            elif len(bottom_vertices) < 4:
                _record_error(element_type, "fewer than 4 bottom vertices")
            else:
                _record_error(element_type, "no object placement")

        else:
            _record_error(_element_type_label(entity), "unsupported element type")
            continue

    return GetElementCreationPositionDoorResult(elements=elements, errors=errors)


# One resolved footprint side: the placement-local front axis, the emitted
# selected-surface marker, and the matched adjacent space. All three are None
# when space selection is inactive (the placement-based default side).
_SideSpec = tuple[np.ndarray | None, Literal["front", "back"] | None, Any]


def _resolve_space_sides(
    bottom_vertices: np.ndarray,
    boundaries: list[tuple[Any, np.ndarray]],
    space_ids: set[int],
    placement: Any,
    space_surface: Literal["facing_space", "opposite"],
) -> list[_SideSpec]:
    """The placement-local front axis per host side the given spaces bound.

    Returns one entry per matched side — ``(front_axis, selected_surface,
    space)``: the unit vector in the placement's local frame pointing toward
    that side (flipped for ``space_surface = "opposite"``, marked "back"), the
    entry's marker, and the representative space of that side. Spaces on both
    sides yield two entries, one per side. An empty list skips the element: no
    given space bounds the host, or the facing direction is not parallel to
    the placement's local Y axis, so the front/back flip would be a guess.

    The reference axis is the footprint's short (thickness) axis from an SVD of
    the bottom vertices; the space's boundary normal votes for a side when
    parallel to it.
    """
    centered = bottom_vertices - bottom_vertices.mean(axis=0)
    _U, _S, Vh = np.linalg.svd(centered, full_matrices=False)
    axis = Vh[1]  # the footprint's short (thickness) axis

    sides = resolve_facing_sides(boundaries, space_ids, axis)
    to_local = _get_placement_matrix(placement)[:3, :3].T
    marker: Literal["front", "back"] = (
        "front" if space_surface == "facing_space" else "back"
    )
    resolved: list[_SideSpec] = []
    for direction, space in sides:
        toward = direction if space_surface == "facing_space" else -direction
        local = to_local @ toward
        if abs(float(local[1])) < _LOCAL_Y_PARALLEL_COS:
            return []
        resolved.append((local, marker, space))
    return resolved


def _position_result(
    element_type: str,
    element_ref: ElementRef,
    point_index: int,
    position: list[float],
    rotation: ElementRotation | None,
    selected_surface: Literal["front", "back"] | None = None,
    space: Any = None,
) -> ElementPositionResult:
    """One result entry; the adjacent-space ref names the matched space."""
    return ElementPositionResult(
        element_type=element_type,
        express_id=element_ref.reference,
        point_index=point_index,
        position=_round_position(position),
        rotation=rotation,
        selected_surface=selected_surface,
        adjacent_space_ref=(
            expr_key(element_ref.slug, space.id()) if space is not None else None
        ),
    )


def _element_type_label(entity: Any) -> str:
    """The element_type label for a result entry.

    Doors and walls keep their stable base-type labels; any other element
    (center mode only) is reported by its IFC type name.
    """
    if entity.is_a("IfcDoor"):
        return "IfcDoor"
    if entity.is_a("IfcWall"):
        return "IfcWall"
    return entity.is_a()


def _center_position(
    entity: Any,
    model: Any,
    slug: str,
    geometry_cache: dict[str, trimesh.Trimesh] | None,
    door_to_opening_map: dict[int, Any],
    opening_to_wall_map: dict[int, Any],
) -> list[float] | None:
    """The center-mode (P7) position for one element.

    Doors take the centroid of their hosting opening — clipped to the wall
    thickness when the opening is over-thick, so the point stays on the wall
    mid-plane (the same refinement as the side-point path). Elements without
    an opening, and non-door elements, fall back to their own footprint
    centroid. Returns None when no geometry is available.
    """
    opening: Any = None
    if entity.is_a("IfcDoor"):
        opening = door_to_opening_map.get(entity.id())

    source = opening if opening is not None else entity
    centroid, bottom_vertices, min_z = _get_element_centroid(
        source,
        return_bottom_vertices=True,
        model=model,
        slug=slug,
        geometry_cache=geometry_cache,
    )
    if centroid is None or bottom_vertices is None or min_z is None:
        return None

    placement = getattr(source, "ObjectPlacement", None)
    if opening is not None and len(bottom_vertices) >= 4 and placement is not None:
        wall = opening_to_wall_map.get(opening.id())
        wall_bottom_vertices = None
        if wall is not None:
            _, wall_bottom_vertices, _ = _get_element_centroid(
                wall,
                return_bottom_vertices=True,
                model=model,
                slug=slug,
                geometry_cache=geometry_cache,
            )

        thickness_info = _get_thickness_info(bottom_vertices, wall_bottom_vertices)
        if thickness_info.needs_clipping and wall_bottom_vertices is not None:
            bottom_vertices = _clip_opening_to_wall_polygon(
                bottom_vertices,
                wall_bottom_vertices,
            )

        all_points = _get_footprint_points(bottom_vertices, placement)
        return all_points.get(7, centroid)

    return centroid


# One resolved footprint side: the placement-local front axis, the emitted
# selected-surface marker, and the matched adjacent space. All three are None
# when space selection is inactive (the placement-based default side).
_SideSpec = tuple[np.ndarray | None, Literal["front", "back"] | None, Any]


def _resolve_space_sides(
    bottom_vertices: np.ndarray,
    boundaries: list[tuple[Any, np.ndarray]],
    space_ids: set[int],
    placement: Any,
    space_surface: Literal["facing_space", "opposite"],
) -> list[_SideSpec]:
    """The placement-local front axis per host side the given spaces bound.

    Returns one entry per matched side — ``(front_axis, selected_surface,
    space)``: the unit vector in the placement's local frame pointing toward
    that side (flipped for ``space_surface = "opposite"``, marked "back"), the
    entry's marker, and the representative space of that side. Spaces on both
    sides yield two entries, one per side. An empty list skips the element: no
    given space bounds the host, or the facing direction is not parallel to
    the placement's local Y axis, so the front/back flip would be a guess.

    The reference axis is the footprint's short (thickness) axis from an SVD of
    the bottom vertices; the space's boundary normal votes for a side when
    parallel to it.
    """
    centered = bottom_vertices - bottom_vertices.mean(axis=0)
    _U, _S, Vh = np.linalg.svd(centered, full_matrices=False)
    axis = Vh[1]  # the footprint's short (thickness) axis

    sides = resolve_facing_sides(boundaries, space_ids, axis)
    to_local = _get_placement_matrix(placement)[:3, :3].T
    marker: Literal["front", "back"] = (
        "front" if space_surface == "facing_space" else "back"
    )
    resolved: list[_SideSpec] = []
    for direction, space in sides:
        toward = direction if space_surface == "facing_space" else -direction
        local = to_local @ toward
        if abs(float(local[1])) < _LOCAL_Y_PARALLEL_COS:
            return []
        resolved.append((local, marker, space))
    return resolved


def _position_result(
    element_type: str,
    element_ref: ElementRef,
    point_index: int,
    position: list[float],
    rotation: ElementRotation | None,
    selected_surface: Literal["front", "back"] | None = None,
    space: Any = None,
) -> ElementPositionResult:
    """One result entry; the adjacent-space ref names the matched space."""
    return ElementPositionResult(
        element_type=element_type,
        express_id=element_ref.reference,
        point_index=point_index,
        position=_round_position(position),
        rotation=rotation,
        selected_surface=selected_surface,
        adjacent_space_ref=(
            expr_key(element_ref.slug, space.id()) if space is not None else None
        ),
    )


# =============================================================================
# THICKNESS DETECTION & CLIPPING HELPERS (for Todo #2)
# =============================================================================


@dataclass
class ThicknessInfo:
    """Internal dataclass for thickness analysis results."""

    opening_thickness: float
    wall_thickness: float | None
    needs_clipping: bool


def _get_element_thickness_direct(bottom_vertices: np.ndarray) -> float:
    """
    Computes thickness directly from bottom vertices in world space.
    Uses SVD to determine the wall orientation.
    Thickness = actual extent along the thickness axis (not the SVD singular value!).

    Args:
        bottom_vertices: N x 3 array of bottom vertices in world coordinates

    Returns:
        Thickness in meters (always >= 0). Returns 0.0 if insufficient vertices.
    """
    if len(bottom_vertices) < 3:
        return 0.0

    try:
        # SVD for axis determination
        center = bottom_vertices.mean(axis=0)
        centered = bottom_vertices - center
        _U, _S, Vh = np.linalg.svd(centered, full_matrices=False)

        # Vh[0] = long axis, Vh[1] = thickness axis
        thickness_axis = Vh[1]

        # Actual thickness = projection of all vertices onto the thickness axis
        projections = centered @ thickness_axis
        thickness = float(projections.max() - projections.min())

        return max(0.0, thickness)

    except Exception:
        return 0.0


def _get_thickness_info(
    opening_bottom_vertices: np.ndarray,
    wall_bottom_vertices: np.ndarray | None,
    tolerance: float = 0.01,
) -> ThicknessInfo:
    """
    Determines thickness info for opening and wall directly from bottom vertices.

    The opening thickness is not computed from itself (SVD might find the wrong
    axis). Instead, the opening vertices are projected onto the wall thickness
    axis and the extent is measured there.

    Args:
        opening_bottom_vertices: N x 3 array of opening bottom vertices (world coordinates)
        wall_bottom_vertices: M x 3 array of wall bottom vertices (world coordinates) or None
        tolerance: Relative tolerance for thickness comparison (default: 1%)
    Returns:
        ThicknessInfo with needs_clipping flag (True if opening > wall * 1.01)
    """
    if wall_bottom_vertices is None or len(wall_bottom_vertices) == 0:
        return ThicknessInfo(
            opening_thickness=0.0,
            wall_thickness=None,
            needs_clipping=False,
        )

    # Compute wall thickness (SVD on wall bottom)
    wall_thickness = _get_element_thickness_direct(wall_bottom_vertices)

    # Determine wall thickness axis (SVD on wall bottom)
    wall_center = wall_bottom_vertices.mean(axis=0)
    wall_centered = wall_bottom_vertices - wall_center
    _U, _S, Vh = np.linalg.svd(wall_centered, full_matrices=False)
    thickness_axis = Vh[1]

    # Project opening extent onto the wall thickness axis
    opening_centered = opening_bottom_vertices - wall_center
    opening_proj = opening_centered @ thickness_axis
    opening_extent = float(opening_proj.max() - opening_proj.min())

    # needs_clipping = opening extends beyond wall thickness
    needs_clipping = opening_extent > wall_thickness * (1.0 + tolerance)

    return ThicknessInfo(
        opening_thickness=opening_extent,
        wall_thickness=wall_thickness,
        needs_clipping=needs_clipping,
    )


def _line_intersection_2d(
    p1: np.ndarray, p2: np.ndarray, a1: np.ndarray, a2: np.ndarray
) -> np.ndarray:
    """
    Computes the 2D intersection of line (p1,p2) with line (a1,a2).

    Parametric form:
        P = p1 + t * (p2 - p1)
        A = a1 + s * (a2 - a1)

    Solves P = A for t → substitute t in P.

    Args:
        p1, p2: endpoints of the first line (2D)
        a1, a2: endpoints of the second line (2D)

    Returns:
        np.ndarray([x, y]) - intersection point in 2D
    """
    x1, y1 = p1[0], p1[1]
    x2, y2 = p2[0], p2[1]
    x3, y3 = a1[0], a1[1]
    x4, y4 = a2[0], a2[1]

    denom = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    if abs(denom) < 1e-10:
        # Parallel lines → return p1
        return p1[:2].copy()

    t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / denom

    return np.array(
        [
            x1 + t * (x2 - x1),
            y1 + t * (y2 - y1),
        ]
    )


def _clip_edge(
    subject_list: list[np.ndarray], edge_start: np.ndarray, edge_end: np.ndarray
) -> list[np.ndarray]:
    """
    Sutherland-Hodgman: clip logic for a single wall edge.

    For each edge in the polygon:
    - Full Inside → keep corner
    - Inside → Outside → intersection point + corner
    - Outside → Inside → intersection point
    - Full Outside → nothing

    Args:
        subject_list: list of 2D vertices of the opening polygon
        edge_start, edge_end: start/end of the clip edge (wall edge)

    Returns:
        list of 2D vertices after clipping against this edge
    """
    output_list = []

    if len(subject_list) == 0:
        return output_list

    # Edge vector and normal vector (points inward)
    edge_vec = edge_end - edge_start
    edge_normal = np.array([-edge_vec[1], edge_vec[0]])

    def is_inside(point: np.ndarray) -> bool:
        # Point is inside if it lies on the "inner" side of the edge
        # Normal points inward (CCW) → dot product >= 0 means inside
        return np.dot(point - edge_start, edge_normal) >= 0

    for i in range(len(subject_list)):
        current = subject_list[i]
        previous = subject_list[(i - 1) % len(subject_list)]

        current_inside = is_inside(current)
        previous_inside = is_inside(previous)

        if current_inside:
            if not previous_inside:
                # Entry: compute intersection point
                intersection = _line_intersection_2d(
                    previous, current, edge_start, edge_end
                )
                output_list.append(intersection)
            output_list.append(current)
        elif previous_inside:
            # Exit: compute intersection point
            intersection = _line_intersection_2d(
                previous, current, edge_start, edge_end
            )
            output_list.append(intersection)

    return output_list


def _sort_polygon_ccw(vertices: np.ndarray) -> np.ndarray:
    """
    Sorts polygon vertices counter-clockwise around the centroid.

    Important for Sutherland-Hodgman: the clipping polygon must be correctly
    sorted (not crossed), otherwise incorrect edges are produced.

    Args:
        vertices: N x 3 array of vertices (world coordinates)

    Returns:
        N x 3 array of vertices sorted by angle (counter-clockwise)
    """
    if len(vertices) < 3:
        return vertices.copy()

    center = vertices.mean(axis=0)
    angles = np.arctan2(vertices[:, 1] - center[1], vertices[:, 0] - center[0])
    sorted_indices = np.argsort(angles)
    return vertices[sorted_indices]


def _clip_opening_to_wall_polygon(
    opening_bottom_vertices: np.ndarray,
    wall_bottom_vertices: np.ndarray,
) -> np.ndarray:
    """
    Clips the opening polygon against the wall rectangle via Sutherland-Hodgman.
    1. Sort both polygons counter-clockwise (important for correct edges!)
    2. Wall 4-corner rectangle as 2D (X/Y)
    3. Sutherland-Hodgman against each of the 4 wall edges (lines)
    4. Fallback if <4 opening vertices → return original
    5. Error if <4 wall vertices
    6. Fallback if no overlap → return original

    Args:
        opening_bottom_vertices: N x 3 array of opening bottom vertices (world coordinates)
        wall_bottom_vertices: M x 3 array of wall bottom vertices (world coordinates)

    Returns:
        N x 3 array of clipped vertices (world coordinates)

    Raises:
        ValueError: If wall has fewer than 4 bottom vertices.
    """
    # Wall < 4 → ValueError
    if len(wall_bottom_vertices) < 4:
        raise ValueError(
            f"Wall must have at least 4 bottom vertices, got {len(wall_bottom_vertices)}"
        )

    # <4 opening vertices → fallback (original)
    if len(opening_bottom_vertices) < 4:
        return opening_bottom_vertices.copy()

    # Sort both polygons counter-clockwise for correct edge order
    opening_sorted = _sort_polygon_ccw(opening_bottom_vertices)
    wall_sorted = _sort_polygon_ccw(wall_bottom_vertices)

    # Wall corners as a 2D rectangle (X/Y)
    wall_rect = wall_sorted[:, :2]

    # Start with sorted opening corners (2D)
    output_vertices = [v[:2].copy() for v in opening_sorted]

    # Sutherland-Hodgman against each of the 4 wall edges
    for i in range(4):
        p1 = wall_rect[i]
        p2 = wall_rect[(i + 1) % 4]
        output_vertices = _clip_edge(output_vertices, p1, p2)

    # Check if result is empty (no overlap)
    if len(output_vertices) == 0:
        return opening_bottom_vertices.copy()  # Fallback

    # Back to 3D (Z = ground level)
    z = min(opening_bottom_vertices[:, 2].min(), wall_bottom_vertices[:, 2].min())
    return np.column_stack([output_vertices, np.full(len(output_vertices), z)])
