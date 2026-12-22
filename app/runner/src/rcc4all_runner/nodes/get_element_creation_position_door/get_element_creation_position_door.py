from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal, TypeAlias, overload

import ifcopenshell
import ifcopenshell.geom
import numpy as np
import trimesh
from ifcopenshell.util.placement import get_local_placement
from pydantic import Field
from shapely.geometry.base import BaseGeometry

from rcc4all_runner.nodes.base import ExecutionContext, NodeModel, node
from rcc4all_runner.util.curved_host import (  # pyright: ignore[reportPrivateUsage]
    _curved_host_analysis,
    _curved_host_at_cutter,
)
from rcc4all_runner.util.geometry import GEOMETRY_LIBRARY
from rcc4all_runner.util.openings import (
    build_door_to_opening_map,
    build_opening_to_wall_map,
)
from rcc4all_runner.util.references import ElementRef, expr_key, parse_element_ref
from rcc4all_runner.util.spaces import (
    OpeningProbeFrame,
    bound_space_ids_by_slug,
    build_space_boundary_map,
    opening_space_boundaries,
    resolve_adjacent_sides,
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
# Y axis (the front/back split axis) before the space selection may re-anchor
# the front side; below this the split would be a guess and the element is skipped.
_LOCAL_Y_PARALLEL_COS = 0.9

# Fixed public error reasons reported in ElementPositionError.error. The web UI
# maps these exact values to localized messages; keep them stable and free of
# dynamic details (tests and README document the same set).
_ERROR_INVALID_REFERENCE = "invalid element reference"
_ERROR_SPACE_DIRECTION_NOT_PARALLEL = "space direction not parallel to opening"
_ERROR_WALL_CLIPPING_FAILED = "wall clipping failed"
_ERROR_FOOTPRINT_POINTS = "footprint points cannot be computed"
_ERROR_DEGENERATE_FOOTPRINT = "degenerate footprint"
_ERROR_GEOMETRY_FAILED = "geometry processing failed"


# A door whose host wall presents a curved (faceted) surface at its opening is
# placed on a reconstructed annular-sector footprint. This error is the fallback
# when that reconstruction is impossible (e.g. an unreconstructable sector), so
# the door is reported per element instead of silently degrading to the flat-wall
# OBB path (which loses the curvature and yields geometrically wrong points
# without an error).
_CURVED_WALL_DOOR_ERROR = "curved wall door footprint cannot be reconstructed"


class _ReasonedError(ValueError):
    """A helper failure that carries its fixed public reason.

    The ValueError message stays the detailed diagnostic text used by helper
    tests; ``reason`` is the fixed value stored in ``ElementPositionError.error``.
    """

    def __init__(self, reason: str, detail: str | None = None) -> None:
        super().__init__(detail if detail is not None else reason)
        self.reason = reason


def _exception_reason(error: ValueError) -> str:
    """The fixed public reason for an exception caught in a node branch."""
    if isinstance(error, _ReasonedError):
        return error.reason
    return _ERROR_GEOMETRY_FAILED


class GetElementCreationPositionDoorSettings(NodeModel):
    point_index: Literal[1, 2, 3, 4, 5, 6, 7] = Field(
        default=7,
        title="Point index",
        description=(
            "Which footprint point to return: 1-4 = corners (P1 is the left "
            "corner of the front side as seen by an observer looking along the "
            "front direction — the space-facing side when space express IDs "
            "are bound, the placement opening direction otherwise — then "
            "clockwise in plan view), 5-6 = midpoints, 7 = centroid. Point 7 "
            "is independent of the space input: exactly one entry per element."
        ),
    )


class GetElementCreationPositionDoorInputs(NodeModel):
    express_ids: list[str] = Field(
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
    selected_surface: Literal["front"] | None = Field(
        default=None,
        title="Selected surface",
        description=(
            "Which footprint side the point describes with space selection "
            "active: always 'front' (the side facing the entry's matched "
            "adjacent space). None when space selection is inactive."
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
            "Fixed failure reason: 'invalid element reference', 'element not "
            "found', 'unsupported element type' (side modes accept doors and "
            "walls only), 'door has no associated opening', 'no adjacent "
            "space bounds this door' (space-side resolution), 'door "
            "direction not parallel to opening' (default door-placement "
            "split), 'space direction not parallel to opening' (room-side "
            "resolution), 'no tessellatable geometry', 'fewer than 4 bottom "
            "vertices', 'no object placement', 'degenerate footprint', "
            "'wall clipping failed', 'footprint points cannot be computed', "
            "'curved wall door footprint cannot be reconstructed' "
            "or 'geometry processing failed'."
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

    full_matrix = get_local_placement(placement)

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
    element: Any, seen: set[int]
) -> list[tuple[np.ndarray, np.ndarray]]:
    """
    Collects Body meshes of all aggregated child elements (recursively).

    Inspired by tilt_of_components._collect_descendant_meshes.

    Args:
        element: IFC entity (IfcWall or similar)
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
            collected.extend(_collect_descendant_shapes(part, seen))
    return collected


def _get_composed_body_mesh(element: Any) -> trimesh.Trimesh | None:
    """
    Builds a composed mesh from all aggregated children of an element.

    Inspired by tilt_of_components._resolve_composed_mesh.

    Args:
        element: IFC entity (IfcWall or similar)

    Returns:
        Merged trimesh or None if no children with geometry found
    """
    children = _collect_descendant_shapes(element, set())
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


def _tessellate_body_mesh(element: Any) -> trimesh.Trimesh | None:
    """The element's Body mesh via ``create_shape``, or None when unavailable.

    Same tessellation settings as the centroid fallback chain (world coords,
    welded vertices, Body context); used where the full mesh — not just its
    footprint — is needed (curved-wall detection).
    """
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    settings.set("weld-vertices", True)
    settings.set("context-types", ["Body"])
    try:
        mesh = _mesh_from_shape(settings, element)
    except Exception:
        return None
    if mesh is None:
        return None
    vertices, faces = mesh
    return trimesh.Trimesh(vertices=vertices, faces=faces, process=False)


def _door_host_and_cutter_meshes(
    context: ExecutionContext,
    slug: str,
    wall: Any,
    opening: Any,
) -> tuple[trimesh.Trimesh | None, trimesh.Trimesh | None]:
    """The host wall and opening cutter meshes for curved-host analysis.

    ``host`` = the curved wall, ``cutter`` = the opening void. Falls back from
    the geometry cache to a Body tessellation and, for multi-layer walls with
    no body of their own, to the composed body mesh. Either may be ``None`` when
    no geometry is available, so callers must tolerate a missing mesh.
    """
    host_mesh = context.geometry_cache.get(expr_key(slug, wall.id()))
    if host_mesh is None or len(host_mesh.faces) == 0:
        host_mesh = _tessellate_body_mesh(wall)
        if host_mesh is None:
            host_mesh = _get_composed_body_mesh(wall)
    cutter_mesh = context.geometry_cache.get(expr_key(slug, opening.id()))
    if cutter_mesh is None or len(cutter_mesh.faces) == 0:
        cutter_mesh = _tessellate_body_mesh(opening)
    return host_mesh, cutter_mesh


def _door_host_is_curved(
    context: ExecutionContext,
    slug: str,
    wall: Any,
    opening: Any,
) -> bool:
    """Whether the door's host wall presents a curved surface at the opening.

    Curved-wall detection gate: the host mesh carries a genuinely curved
    surface region (area share >= ``_CURVED_HOST_MIN_SHARE``) whose bounding
    box reaches the opening's cutter. The curved footprint path is not
    implemented yet, so the node reports such doors per element instead of
    silently degrading to the flat-wall OBB path.

    A missing host or cutter mesh is tolerated: the caller keeps the existing
    flat-wall path (no error), matching the node's geometry-availability
    fallbacks.
    """
    host_mesh, cutter_mesh = _door_host_and_cutter_meshes(context, slug, wall, opening)
    if host_mesh is None or cutter_mesh is None:
        return False
    analysis = _curved_host_analysis(host_mesh)
    if analysis is None:
        return False
    return _curved_host_at_cutter(
        analysis, np.asarray(cutter_mesh.vertices, dtype=np.float64)
    )


def _bottom_vertices(vertices: np.ndarray) -> np.ndarray | None:
    """The vertices at the mesh floor (``min_z`` + tolerance), or ``None``."""
    if len(vertices) == 0:
        return None
    min_z = float(vertices[:, 2].min())
    return vertices[np.isclose(vertices[:, 2], min_z, atol=FOOTPRINT_Z_TOLERANCE)]


def _circle_fit_centre(pts2: np.ndarray) -> tuple[float, float]:
    """The centre of a least-squares circle fit on planar ``pts2`` (N,2)."""
    matrix = np.column_stack([2 * pts2[:, 0], 2 * pts2[:, 1], np.ones(len(pts2))])
    rhs = (pts2**2).sum(axis=1)
    solution, *_ = np.linalg.lstsq(matrix, rhs, rcond=None)
    return float(solution[0]), float(solution[1])


def _angular_extent(angles: np.ndarray) -> tuple[float, float] | None:
    """``(start, end)`` of the smallest circular arc covering all ``angles``.

    Wrap-safe (handles the ±180° seam by measuring every angle from the angle
    just after the largest gap, then taking the forward span). Returns ``None``
    when fewer than two angles are given.
    """
    if len(angles) < 2:
        return None
    sorted_angles = np.sort(np.asarray(angles, dtype=np.float64))
    gaps = np.diff(np.concatenate([sorted_angles, [sorted_angles[0] + 2 * np.pi]]))
    gap_index = int(np.argmax(gaps))
    start = float(
        sorted_angles[(gap_index + 1) % len(sorted_angles)]
    )
    span = float(
        ((np.asarray(angles, dtype=np.float64) - start) % (2 * np.pi)).max()
    )
    return start, start + span


def _curved_sector_corners(
    context: ExecutionContext,
    slug: str,
    wall: Any,
    opening: Any,
) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    """The four planar bottom corners of an annular-sector door opening.

    A door in a curved (faceted) host wall is a radial wedge: its opening is a
    slice through the wall band, so the flat-wall OBB footprint cannot
    reproduce it. This reconstructs the annular-sector footprint the opening
    actually spans: the wall centre (least-squares circle fit on the wall's
    bottom ring), the outer/inner radii from the host wall band within the
    opening's angular span, and the jamb angular span from the outer-arc
    vertices.

    Returns ``(corners, centre, centroid)``:
    - ``corners`` — the four corners ``outer[a0], outer[a1], inner[a0],
      inner[a1]`` in world coordinates at the opening floor (``z = min_z``);
    - ``centre`` — the fitted wall centre ``(cx, cy)``, used to place P5/P6 on
      the arc (their angular bisector) rather than on the jamb chord;
    - ``centroid`` — the centre point of the sector at the wall band mid-depth
      (radial) on the angular bisector (the P7 point).

    Returns ``None`` when the sector cannot be reconstructed (degenerate
    geometry, missing mesh, or an unmeasurable wall band) — the caller then
    keeps the curved-wall error.
    """
    host_mesh, cutter_mesh = _door_host_and_cutter_meshes(context, slug, wall, opening)
    if host_mesh is None or cutter_mesh is None or len(cutter_mesh.faces) == 0:
        return None

    host_vertices = np.asarray(host_mesh.vertices, dtype=np.float64)
    cutter_vertices = np.asarray(cutter_mesh.vertices, dtype=np.float64)
    host_bottom = _bottom_vertices(host_vertices)
    cutter_bottom = _bottom_vertices(cutter_vertices)
    if host_bottom is None or cutter_bottom is None:
        return None
    if len(host_bottom) < 3 or len(cutter_bottom) < 3:
        return None

    centre_x, centre_y = _circle_fit_centre(host_bottom[:, :2])
    centre = np.array([centre_x, centre_y])
    cutter_radii = np.linalg.norm(cutter_bottom[:, :2] - centre, axis=1)
    outer = cutter_radii > 0.5 * cutter_radii.max()
    if int(outer.sum()) < 2:
        return None
    angles = np.arctan2(
        cutter_bottom[outer][:, 1] - centre_y,
        cutter_bottom[outer][:, 0] - centre_x,
    )
    extent = _angular_extent(angles)
    if extent is None:
        return None
    angle_start, angle_end = extent

    # The sector is bounded by the host wall band, not the (possibly proud or
    # recessed) opening cutter arc: the outer/inner radii are the host wall's
    # outer/inner surface within the opening's angular span — the curved-wall
    # analogue of the flat-wall clip-to-host-slab footprint, and the same
    # wall-bounding intent as the opening_surface node's host-plane clip.
    host_radii = np.linalg.norm(host_bottom[:, :2] - centre, axis=1)
    host_angles = np.arctan2(host_bottom[:, 1] - centre_y, host_bottom[:, 0] - centre_x)
    angular_span = (angle_end - angle_start) % (2 * np.pi)
    in_span = (host_angles - angle_start) % (2 * np.pi) <= angular_span + 0.05
    if int(in_span.sum()) < 2:
        return None
    r_out = float(host_radii[in_span].max())
    r_in = float(host_radii[in_span].min())

    z = float(cutter_bottom[:, 2].min())
    corners = np.array(
        [
            [centre_x + r_out * np.cos(angle_start), centre_y + r_out * np.sin(angle_start), z],
            [centre_x + r_out * np.cos(angle_end), centre_y + r_out * np.sin(angle_end), z],
            [centre_x + r_in * np.cos(angle_start), centre_y + r_in * np.sin(angle_start), z],
            [centre_x + r_in * np.cos(angle_end), centre_y + r_in * np.sin(angle_end), z],
        ]
    )
    centroid = _annular_sector_centroid(
        centre, r_out, r_in, angle_start, angle_end, z
    )
    return corners, centre, centroid


def _annular_sector_centroid(
    centre: np.ndarray,
    r_out: float,
    r_in: float,
    angle_start: float,
    angle_end: float,
    z: float,
) -> np.ndarray:
    """The centre point of an annular sector at the wall band mid-depth.

    The door's curved (wedge) opening spans a radial band from ``r_in`` to
    ``r_out`` over the jamb angles ``angle_start``..``angle_end``. Its centre
    point is taken at the radial mid-depth ``(r_in + r_out) / 2`` on the
    angular bisector of the sector — the wall band's mid-plane (radial), not the
    area-weighted centroid. Returns ``[x, y, z]``.
    """
    r_mid = 0.5 * (r_out + r_in)
    bisector = 0.5 * (angle_start + angle_end)
    return np.array(
        [
            centre[0] + r_mid * np.cos(bisector),
            centre[1] + r_mid * np.sin(bisector),
            z,
        ]
    )


def _arc_midpoint(
    p_a: np.ndarray,
    p_b: np.ndarray,
    centre: np.ndarray,
) -> np.ndarray | None:
    """The midpoint of the circle arc between two same-radius corners.

    ``p_a`` and ``p_b`` are the two corner points of one (outer or inner) face
    of an annular sector; both lie on a circle of the same radius about
    ``centre``. The arc midpoint sits on the angular bisector of the two
    position vectors, i.e. on the arc itself rather than on the chord between
    the corners, at that shared radius.

    Returns ``[x, y, z]`` (``z`` taken from ``p_a``), or ``None`` when the two
    corners are diametrically opposed (their direction vectors cancel), which is
    not a valid door wedge — the caller then keeps the chord midpoint.
    """
    va = np.array([p_a[0] - centre[0], p_a[1] - centre[1]])
    vb = np.array([p_b[0] - centre[0], p_b[1] - centre[1]])
    direction = va + vb
    length = float(np.linalg.norm(direction))
    if length < 1e-9:
        return None
    direction = direction / length
    radius = 0.5 * (float(np.linalg.norm(va)) + float(np.linalg.norm(vb)))
    return np.array(
        [
            centre[0] + radius * direction[0],
            centre[1] + radius * direction[1],
            p_a[2],
        ]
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
    # (also works for Curve2D, Axis, etc. without a 3D mesh).
    # Limitation: the bbox rectangle is world-axis-aligned, so for rotated
    # elements P1-P6 are an approximation (the front/back split in
    # _get_footprint_points runs along the placement-local axis); P7 (the
    # bbox center) stays correct for centrally symmetric shapes.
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

    # === fallback for IfcRelAggregates children (composed geometry) ===
    # The centroid/footprint math is shared with the geometry-cache path:
    # _footprint_from_mesh consumes the raw triangulated mesh and fills in the
    # composed-mesh centroid when there are fewer than 4 bottom vertices.
    if model is not None:
        try:
            composed = _get_composed_body_mesh(element)
            if composed is not None and len(composed.faces) > 0:
                return _footprint_from_mesh(
                    composed.vertices,
                    composed.faces,
                    return_bottom_vertices,
                )
        except Exception:
            pass
    # === END composed fallback ===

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

    The points are anchored to the footprint's front side: P1/P2/P5 describe
    the front side (the space-facing side when a front axis is given, the
    placement opening direction otherwise), P3/P4/P6 the opposite back side.
    An observer standing at the element and looking along the front axis sees
    P1 as the left corner of the front side; P1 -> P2 -> P3 -> P4 then runs
    clockwise in plan view.

    Args:
        bottom_vertices: N x 3 array of bottom vertices in world coordinates
        placement: IfcLocalPlacement of the element (IfcWall or IfcOpeningElement)
        front_axis: Unit vector in the placement's local frame pointing toward the
            front side. Defaults to the local +Y axis (the opening direction).
            Pass the space-facing direction to make the space-facing side front.

    Returns:
        Dictionary with point indices as keys and [x, y, z] world coordinates as values:
        - P1: left corner of the front side (observer looking along the front axis)
        - P2: right corner of the front side
        - P3: right corner of the back side
        - P4: left corner of the back side
        - P5: midpoint between P1 and P2 (front side)
        - P6: midpoint between P3 and P4 (back side)
        - P7: centroid (center point)

    Raises:
        ValueError: When the bottom vertices are not exactly 4, or when the
            footprint is degenerate (every bottom vertex projects to the same
            position along the front axis, e.g. a zero-thickness footprint).
    """
    if len(bottom_vertices) < 4:
        raise _ReasonedError(
            _ERROR_FOOTPRINT_POINTS,
            "footprint points need at least 4 bottom vertices, "
            f"got {len(bottom_vertices)}",
        )

    # 1. Compute the full placement matrix
    full_matrix = get_local_placement(placement)

    # 2. Inverse matrix for world → local transform
    inv_matrix = np.linalg.inv(full_matrix)

    # 3. Transform all vertices into local space
    ones = np.ones((len(bottom_vertices), 1))
    verts_homogeneous = np.hstack([bottom_vertices, ones])
    local_verts_homogeneous = (inv_matrix @ verts_homogeneous.T).T
    local_verts_array = local_verts_homogeneous[:, :3]

    # 4. >4 vertices: should not occur anymore (OBB in _get_element_centroid)
    if len(bottom_vertices) > 4:
        raise _ReasonedError(
            _ERROR_FOOTPRINT_POINTS,
            "footprint points expect exactly 4 bottom vertices, "
            f"got {len(bottom_vertices)}",
        )

    # =====================================================================
    # Room-anchored corner assignment
    # =====================================================================
    # P1-P4 are anchored to the front axis (the local Y-axis / opening
    # direction by default, or an explicit space-facing direction): P1/P2/P5
    # describe the front side, P3/P4/P6 the back side — always. An observer
    # standing at the element and looking along the front axis sees P1 as the
    # left corner of the front side; P1 -> P2 -> P3 -> P4 runs clockwise in
    # plan view.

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

    # Zero-thickness footprint: every vertex projects to the same value, so
    # one side would be empty and the argmin/argmax below would fail with a
    # raw numpy error. Raise a documented ValueError instead; the per-element
    # error handling reports it (parity between door and wall branches).
    if not front_mask.any() or not back_mask.any():
        raise _ReasonedError(
            _ERROR_DEGENERATE_FOOTPRINT,
            "degenerate footprint: bottom vertices do not span both sides "
            "of the front axis",
        )

    # Left/right for the observer looking along the front axis: the world
    # lateral axis is the front direction crossed with world up (the
    # observer's right). A vertical front axis (degenerate footprint) falls
    # back to the placement's local X axis in world coordinates.
    rotation = full_matrix[:3, :3]
    front_world = rotation @ axis
    front_world = front_world / np.linalg.norm(front_world)
    lateral = np.cross(front_world, np.array([0.0, 0.0, 1.0]))
    if np.linalg.norm(lateral) < 1e-9:
        lateral = rotation @ np.array([1.0, 0.0, 0.0])

    front_verts = bottom_vertices[front_mask]
    back_verts = bottom_vertices[back_mask]
    front_lateral = front_verts @ lateral
    back_lateral = back_verts @ lateral

    # P1 = left corner of the front, P2 = right corner of the front,
    # P3 = right corner of the back, P4 = left corner of the back.
    p1_world = front_verts[int(front_lateral.argmin())]
    p2_world = front_verts[int(front_lateral.argmax())]
    p3_world = back_verts[int(back_lateral.argmax())]
    p4_world = back_verts[int(back_lateral.argmin())]
    # =====================================================================

    # 5. Compute P5 and P6 (midpoints of the corner pairs, world coordinates)
    p5_world = [float((p1_world[i] + p2_world[i]) / 2) for i in range(3)]
    p6_world = [float((p3_world[i] + p4_world[i]) / 2) for i in range(3)]

    # 6. Return all points (P7 = centroid of the 4 corners)
    return {
        1: [float(c) for c in p1_world],  # P1: left corner of the front side
        2: [float(c) for c in p2_world],  # P2: right corner of the front side
        3: [float(c) for c in p3_world],  # P3: right corner of the back side
        4: [float(c) for c in p4_world],  # P4: left corner of the back side
        5: p5_world,  # P5: midpoint P1-P2 (front side)
        6: p6_world,  # P6: midpoint P3-P4 (back side)
        7: [
            float((p1_world[0] + p2_world[0] + p3_world[0] + p4_world[0]) / 4),
            float((p1_world[1] + p2_world[1] + p3_world[1] + p4_world[1]) / 4),
            float((p1_world[2] + p2_world[2] + p3_world[2] + p4_world[2]) / 4),
        ],  # centroid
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

    # Door->opening and opening->wall maps are built per element model (slug),
    # not once from the main model: a door from a secondary model must resolve
    # its opening/wall in *that* model, not the main one. Memoized per slug.
    lookup_map_cache: dict[str, tuple[dict[int, Any], dict[int, Any]]] = {}
    # Space selection is active when the space input is bound (not None). A
    # bound-empty list keeps it active: no space can match, so every element
    # is skipped and the result is empty. In center mode the space input is
    # ignored entirely.
    space_refs = inputs.space_express_ids
    selection_active = not is_center and space_refs is not None
    space_ids_by_slug: dict[str, set[int]] = {}
    if space_refs is not None and not is_center:
        space_ids_by_slug = bound_space_ids_by_slug(
            space_refs, node="get_element_creation_position_door"
        )
    boundary_maps: dict[str, dict[int, list[tuple[Any, np.ndarray]]]] = {}
    # Per-run memo of wall bottom vertices keyed by (slug, wall id): many
    # doors share one host wall, and the footprint derivation behind it is
    # not covered by the geometry cache.
    wall_footprint_cache: dict[tuple[str, int], np.ndarray | None] = {}
    # Per-run memo of the adjacent spaces' plan footprints ((slug, space id) ->
    # footprint, None when the space has no cached mesh): several openings of
    # one space project it only once.
    space_footprint_cache: dict[tuple[str, int], BaseGeometry | None] = {}

    elements = []
    errors: list[ElementPositionError] = []

    def _record_error(
        element_ref: ElementRef, element_type: str | None, reason: str
    ) -> None:
        """Collect one failure; the element is omitted from `elements`."""
        errors.append(
            ElementPositionError(
                express_id=element_ref.reference,
                element_type=element_type,
                point_index=settings.point_index,
                error=reason,
            )
        )

    for raw_reference in inputs.express_ids:
        try:
            element_ref = parse_element_ref(
                raw_reference, node="get_element_creation_position_door"
            )
        except ValueError:
            # A malformed reference becomes a per-element error entry instead of
            # aborting the whole run: each input is parsed on its own, so one
            # bad string no longer fails every other element.
            _record_error(
                ElementRef(reference=raw_reference, slug="", express_id=0),
                None,
                _ERROR_INVALID_REFERENCE,
            )
            continue

        try:
            model = context.resolve_model(element_ref.slug)
            entity = model.by_id(element_ref.express_id)
        except (RuntimeError, ValueError):
            _record_error(element_ref, None, "element not found")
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
            if entity.is_a("IfcDoor"):
                door_to_opening_map, opening_to_wall_map = _lookup_maps(
                    model, element_ref.slug, lookup_map_cache
                )
                door_opening = door_to_opening_map.get(entity.id())
                door_wall = (
                    opening_to_wall_map.get(door_opening.id())
                    if door_opening is not None
                    else None
                )
                if (
                    door_opening is not None
                    and door_wall is not None
                    and _door_host_is_curved(
                        context, element_ref.slug, door_wall, door_opening
                    )
                ):
                    sector = _curved_sector_corners(
                        context, element_ref.slug, door_wall, door_opening
                    )
                    if sector is None:
                        _record_error(
                            element_ref,
                            _element_type_label(entity),
                            _CURVED_WALL_DOOR_ERROR,
                        )
                        continue
                    _, _, sector_centroid = sector
                    # Center mode (P7): the reconstructed sector's centre point
                    # at the wall band mid-depth (radial) on the angular
                    # bisector. This bypasses the wedge/keil _get_element_centroid
                    # fallback, whose 3D mesh centroid is geometrically wrong
                    # for a wedge opening.
                    position = [float(c) for c in sector_centroid]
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
            try:
                position = _center_position(
                    entity,
                    model,
                    element_ref.slug,
                    context.geometry_cache,
                    lookup_map_cache,
                    wall_footprint_cache,
                )
            except ValueError as exc:
                # Degenerate clipped/opening geometry (e.g. a wall clip that
                # leaves fewer than 4 bottom vertices): report it per element
                # instead of failing the whole run.
                _record_error(
                    element_ref, _element_type_label(entity), _exception_reason(exc)
                )
                continue
            if position is None:
                _record_error(
                    element_ref,
                    _element_type_label(entity),
                    "no tessellatable geometry",
                )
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

            # Get opening from this element's model's map (a secondary-model
            # door must find its opening in its own model, not the main one).
            door_to_opening_map, opening_to_wall_map = _lookup_maps(
                model, element_ref.slug, lookup_map_cache
            )
            opening = door_to_opening_map.get(entity.id())
            if opening is None:
                _record_error(
                    element_ref, element_type, "door has no associated opening"
                )
                continue

            # Curved-wall handling for every side mode (P1-P6), checked before
            # the 4-vertex footprint gate: a door in a curved host wall gets
            # its annular-sector footprint reconstructed here. The opening of a
            # curved host is often a wedge/fanned base with fewer than 4 bottom
            # vertices, so the check must not sit inside the
            # ``len(bottom_vertices) >= 4`` branch.
            wall = opening_to_wall_map.get(opening.id())
            is_curved = False
            sector_centre: np.ndarray | None = None
            if wall is not None and _door_host_is_curved(
                context, element_ref.slug, wall, opening
            ):
                sector = _curved_sector_corners(
                    context, element_ref.slug, wall, opening
                )
                if sector is None:
                    _record_error(element_ref, element_type, _CURVED_WALL_DOOR_ERROR)
                    continue
                sector_corners, sector_centre, _ = sector
                # A curved host's opening is a wedge/fanned base with fewer
                # than 4 bottom vertices, so the reconstructed annular-sector
                # corners take its place as the footprint; the flat-wall
                # OBB clipping/thickness step is skipped because the footprint
                # already follows the real curve.
                bottom_vertices = sector_corners
                min_z = float(bottom_vertices[:, 2].min())
                is_curved = True
            else:
                centroid, bottom_vertices, min_z = _get_element_centroid(
                    opening,
                    return_bottom_vertices=True,
                    model=model,
                    slug=element_ref.slug,
                    geometry_cache=context.geometry_cache,
                )
                if centroid is None or bottom_vertices is None or min_z is None:
                    _record_error(element_ref, element_type, "no tessellatable geometry")
                    continue

            # For openings with 4+ vertices, support all 7 points (P1-P7)
            if len(bottom_vertices) >= 4 and opening.ObjectPlacement:
                # Wall clipping and footprint extraction can raise ValueError
                # on degenerate geometry (e.g. an opening corner exactly on
                # the wall face line clips the footprint to fewer than 4
                # vertices). Record it as a per-element error instead of
                # failing the whole run.
                try:
                    # === Thickness detection & clipping (flat hosts only) ===
                    # The curved-wall gate above substitutes the reconstructed
                    # annular-sector footprint, so this OBB clipping/thickness
                    # step runs only for flat hosts.
                    if not is_curved and wall is not None:
                        wall_bottom_vertices = _wall_bottom_vertices_cached(
                            wall,
                            element_ref.slug,
                            model,
                            context.geometry_cache,
                            wall_footprint_cache,
                        )

                        thickness_info = _get_thickness_info(
                            bottom_vertices,
                            wall_bottom_vertices,
                            tolerance=0.01,
                        )

                        if (
                            thickness_info.needs_clipping
                            and wall_bottom_vertices is not None
                        ):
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
                        if element_ref.slug not in boundary_maps:
                            boundary_maps[element_ref.slug] = build_space_boundary_map(
                                model
                            )
                        # Door-first cascade: the door product's own boundaries,
                        # then the opening void's. The host wall is never used —
                        # the model records opening boundaries against the filled
                        # product, not the host, so a wall spanning several rooms
                        # must not over-assign a door. A door whose own boundaries
                        # exist resolves without the opening.
                        boundaries = opening_space_boundaries(
                            boundary_maps[element_ref.slug], opening, [entity]
                        )
                        if not boundaries:
                            # Neither the door nor the opening void carries a
                            # space boundary: the side cannot be resolved.
                            _record_error(
                                element_ref,
                                element_type,
                                "no adjacent space bounds this door",
                            )
                            continue
                        side_specs = _resolve_space_sides(
                            context,
                            element_ref.slug,
                            bottom_vertices,
                            boundaries,
                            space_ids,
                            opening.ObjectPlacement,
                            space_footprint_cache,
                        )
                        if not side_specs:
                            # Room-side filter: no bound space matches the
                            # door's sides — a deliberate silent skip, not an
                            # error (matches opening_surface's semantics).
                            continue
                    else:
                        side_specs: list[_SideSpec] = [(None, None, None)]
                    # === End adjacent-space side selection ===

                    for front_axis, selected_surface, space in side_specs:
                        if front_axis is None:
                            # Default case (no space selection): anchor P1/P2 to
                            # the positive Y-axis of the DOOR's placement instead
                            # of the opening's. The door's Y is only meaningful as
                            # a front/back split when it runs (near-)parallel to
                            # the opening's through-wall axis; otherwise the split
                            # would be a guess and the element is skipped (parity
                            # with the space-selection guard).
                            if not _door_axis_parallel_to_opening(entity, opening):
                                _record_error(
                                    element_ref,
                                    element_type,
                                    "door direction not parallel to opening",
                                )
                                continue
                            ref_placement = entity.ObjectPlacement
                        else:
                            # Space selection stays anchored to the opening.
                            ref_placement = opening.ObjectPlacement
                        all_points = _get_footprint_points(
                            bottom_vertices, ref_placement, front_axis
                        )
                        # For a curved host the front/back faces are arcs, so
                        # P5/P6 must sit on the arc (angular bisector at the
                        # shared radius) rather than on the straight jamb chord
                        # the generic footprint computes. P1-P4 / P7 stay.
                        if is_curved and sector_centre is not None:
                            p5 = _arc_midpoint(
                                np.asarray(all_points[1]),
                                np.asarray(all_points[2]),
                                sector_centre,
                            )
                            p6 = _arc_midpoint(
                                np.asarray(all_points[3]),
                                np.asarray(all_points[4]),
                                sector_centre,
                            )
                            # Fall back to the chord midpoint on a degenerate
                            # (diametrically opposed) wedge.
                            if p5 is not None:
                                all_points[5] = [float(c) for c in p5]
                            if p6 is not None:
                                all_points[6] = [float(c) for c in p6]
                        # _get_footprint_points always returns keys 1-7 and
                        # point_index is a Literal[1..7]: direct lookup.
                        position = all_points[settings.point_index]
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
                except ValueError as exc:
                    _record_error(element_ref, element_type, _exception_reason(exc))
                    continue
            elif len(bottom_vertices) < 4:
                _record_error(element_ref, element_type, "fewer than 4 bottom vertices")
            else:
                _record_error(element_ref, element_type, "no object placement")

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
                _record_error(element_ref, element_type, "no tessellatable geometry")
                continue

            if len(bottom_vertices) >= 4 and entity.ObjectPlacement:
                try:
                    # === Adjacent-space side selection ===
                    if space_ids is not None:
                        if element_ref.slug not in boundary_maps:
                            boundary_maps[element_ref.slug] = build_space_boundary_map(
                                model
                            )
                        boundaries = boundary_maps[element_ref.slug].get(
                            entity.id(), []
                        )
                        side_specs = _resolve_space_sides(
                            context,
                            element_ref.slug,
                            bottom_vertices,
                            boundaries,
                            space_ids,
                            entity.ObjectPlacement,
                            space_footprint_cache,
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
                        position = all_points[settings.point_index]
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
                except ValueError as exc:
                    # Degenerate geometry (e.g. a zero-thickness footprint):
                    # report it per element instead of failing the whole run
                    # (parity with the door branch).
                    _record_error(element_ref, element_type, _exception_reason(exc))
                    continue
            elif len(bottom_vertices) < 4:
                _record_error(element_ref, element_type, "fewer than 4 bottom vertices")
            else:
                _record_error(element_ref, element_type, "no object placement")

        else:
            _record_error(
                element_ref, _element_type_label(entity), "unsupported element type"
            )
            continue

    return GetElementCreationPositionDoorResult(elements=elements, errors=errors)


# One resolved footprint side: the placement-local front axis, the emitted
# selected-surface marker, and the matched adjacent space. All three are None
# when space selection is inactive (the placement-based default side).
_SideSpec: TypeAlias = tuple[np.ndarray | None, Literal["front"] | None, Any]


def _resolve_space_sides(
    context: ExecutionContext,
    slug: str,
    bottom_vertices: np.ndarray,
    boundaries: list[tuple[Any, np.ndarray]],
    space_ids: set[int],
    placement: Any,
    footprint_cache: dict[tuple[str, int], BaseGeometry | None] | None = None,
) -> list[_SideSpec]:
    """The placement-local front axis per host side the given spaces bound.

    Returns one entry per matched side — ``(front_axis, selected_surface,
    space)``: the unit vector in the placement's local frame pointing toward
    that side, the entry's marker (always "front"), and the representative
    space of that side. Spaces on both sides yield two entries, one per side.
    An empty list skips the element: no given space bounds the host. When the
    resolved facing direction is not parallel to the placement's local Y axis
    the side resolution would be a guess, so a ``_ReasonedError`` is raised
    and reported as a per-element error.

    The reference axis is the footprint's short (thickness) axis from an SVD of
    the bottom vertices. A geometric verdict from the space's own plan footprint
    decides the side first and the boundary normal is only the fallback for a
    space without one (:func:`resolve_adjacent_sides`) — the boundary normal is
    not universally reliable (some exports store it pointing away from the
    space).
    """
    centered = bottom_vertices - bottom_vertices.mean(axis=0)
    _U, _S, Vh = np.linalg.svd(centered, full_matrices=False)
    axis = Vh[1]  # the footprint's short (thickness) axis
    long_axis = Vh[0]  # the footprint's long (width) axis
    center = bottom_vertices.mean(axis=0)
    along_axis = centered @ axis
    along_long = centered @ long_axis
    half_thickness = float((along_axis.max() - along_axis.min()) / 2.0)
    half_width = float((along_long.max() - along_long.min()) / 2.0)

    frame = OpeningProbeFrame(long_axis, center, half_width, half_thickness)
    sides = resolve_adjacent_sides(
        context,
        slug,
        boundaries,
        space_ids,
        axis,
        frame,
        footprint_cache,
    )
    to_local = get_local_placement(placement)[:3, :3].T
    resolved: list[_SideSpec] = []
    for direction, space in sides:
        local = to_local @ direction
        if abs(float(local[1])) < _LOCAL_Y_PARALLEL_COS:
            raise _ReasonedError(
                _ERROR_SPACE_DIRECTION_NOT_PARALLEL,
                "space direction is not parallel to the placement's local Y axis",
            )
        resolved.append((local, "front", space))
    return resolved


def _door_axis_parallel_to_opening(door: Any, opening: Any) -> bool:
    """Whether the door's placement-local +Y runs (near-)parallel to the opening's.

    Both world directions are derived from each element's placement hierarchy.
    ``abs(...)`` accepts parallel and anti-parallel alike (the front/back split
    direction is axis-aligned, its sign only flips which side is 'front'),
    mirroring the existing :data:`_LOCAL_Y_PARALLEL_COS` guard used by the
    space-selection path. A degenerate/zero direction, or a pair strongly tilted
    against one another, returns False so the caller skips the element rather
    than guessing a diagonal front/back cut of the opening footprint.
    """
    door_y = get_local_placement(getattr(door, "ObjectPlacement", None))[
        :3, :3
    ] @ np.array([0.0, 1.0, 0.0])
    opening_y = get_local_placement(getattr(opening, "ObjectPlacement", None))[
        :3, :3
    ] @ np.array([0.0, 1.0, 0.0])

    n_door = float(np.linalg.norm(door_y))
    n_opening = float(np.linalg.norm(opening_y))
    if n_door < 1e-10 or n_opening < 1e-10:
        return False
    similarity = float(np.dot(door_y, opening_y) / (n_door * n_opening))
    return abs(similarity) >= _LOCAL_Y_PARALLEL_COS


def _position_result(
    element_type: str,
    element_ref: ElementRef,
    point_index: int,
    position: list[float],
    rotation: ElementRotation | None,
    selected_surface: Literal["front"] | None = None,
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


def _wall_bottom_vertices_cached(
    wall: Any,
    slug: str,
    model: Any,
    geometry_cache: dict[str, trimesh.Trimesh] | None,
    cache: dict[tuple[str, int], np.ndarray | None],
) -> np.ndarray | None:
    """Wall bottom vertices with a per-run memo (many doors share a wall).

    The geometry cache already avoids re-tessellating, but the footprint
    derivation (bottom mask, OBB corner extraction) repeats for every door
    hosted by the same wall. ``None`` is cached too, so walls without
    geometry are not retried.
    """
    key = (slug, wall.id())
    if key not in cache:
        _, wall_bottom_vertices, _ = _get_element_centroid(
            wall,
            return_bottom_vertices=True,
            model=model,
            slug=slug,
            geometry_cache=geometry_cache,
        )
        cache[key] = wall_bottom_vertices
    return cache[key]


def _lookup_maps(
    model: Any,
    slug: str,
    cache: dict[str, tuple[dict[int, Any], dict[int, Any]]],
) -> tuple[dict[int, Any], dict[int, Any]]:
    """Per-model ``door->opening`` / ``opening->wall`` maps, memoized per slug.

    A door from a secondary model must resolve its opening and host wall in that
    model, not in the main one, so the maps are built from the element's own
    model (keyed by its slug) rather than once from ``context.ifc_model``.
    """
    if slug not in cache:
        cache[slug] = (
            build_door_to_opening_map(model),
            build_opening_to_wall_map(model),
        )
    return cache[slug]


def _center_position(
    entity: Any,
    model: Any,
    slug: str,
    geometry_cache: dict[str, trimesh.Trimesh] | None,
    lookup_map_cache: dict[str, tuple[dict[int, Any], dict[int, Any]]],
    wall_footprint_cache: dict[tuple[str, int], np.ndarray | None] | None = None,
) -> list[float] | None:
    """The center-mode (P7) position for one element.

    Doors take the centroid of their hosting opening — clipped to the wall
    thickness when the opening is over-thick, so the point stays on the wall
    mid-plane (the same refinement as the side-point path). Elements without
    an opening, and non-door elements, fall back to their own footprint
    centroid. Returns None when no geometry is available.
    """
    opening: Any = None
    door_to_opening_map: dict[int, Any] = {}
    opening_to_wall_map: dict[int, Any] = {}
    if entity.is_a("IfcDoor"):
        door_to_opening_map, opening_to_wall_map = _lookup_maps(
            model, slug, lookup_map_cache
        )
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
            if wall_footprint_cache is None:
                wall_footprint_cache = {}
            wall_bottom_vertices = _wall_bottom_vertices_cached(
                wall, slug, model, geometry_cache, wall_footprint_cache
            )

        thickness_info = _get_thickness_info(bottom_vertices, wall_bottom_vertices)
        if thickness_info.needs_clipping and wall_bottom_vertices is not None:
            bottom_vertices = _clip_opening_to_wall_polygon(
                bottom_vertices,
                wall_bottom_vertices,
            )

        all_points = _get_footprint_points(bottom_vertices, placement)
        return all_points[7]

    return centroid


# =============================================================================
# THICKNESS DETECTION & CLIPPING HELPERS (for Todo #2)
# =============================================================================


@dataclass
class ThicknessInfo:
    """Internal dataclass for thickness analysis results."""

    opening_thickness: float
    wall_thickness: float | None
    needs_clipping: bool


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

    if len(wall_bottom_vertices) < 3:
        # Degenerate wall footprint (1-2 bottom vertices): no reliable
        # thickness axis — a single vertex even leaves the SVD's Vh without
        # a second row (Vh[1] would be out of bounds and crash the run).
        # Route to the documented per-element error instead: needs_clipping
        # sends the element through the clip step, which raises the
        # ValueError for walls with fewer than 4 vertices.
        return ThicknessInfo(
            opening_thickness=0.0,
            wall_thickness=0.0,
            needs_clipping=True,
        )

    # One SVD serves both the wall thickness and the thickness axis: Vh[1] is
    # the thickness axis, and the wall thickness is the extent of the wall
    # vertices projected onto it.
    wall_center = wall_bottom_vertices.mean(axis=0)
    wall_centered = wall_bottom_vertices - wall_center
    _U, _S, Vh = np.linalg.svd(wall_centered, full_matrices=False)
    thickness_axis = Vh[1]

    wall_projections = wall_centered @ thickness_axis
    wall_thickness = max(0.0, float(wall_projections.max() - wall_projections.min()))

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
        raise _ReasonedError(
            _ERROR_WALL_CLIPPING_FAILED,
            f"Wall must have at least 4 bottom vertices, got {len(wall_bottom_vertices)}",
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
