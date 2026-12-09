from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal, cast

import numpy as np
import trimesh
from pydantic import Field
from shapely.geometry import Polygon

from rcc4all_runner.nodes.base import ExecutionContext, NodeModel, node
from rcc4all_runner.nodes.bcf_output.harmonized import (
    HarmonizedCheckResult,
    HarmonizedElement,
)
from rcc4all_runner.util.geometry import cache_mesh, expr_key, resolve_mesh
from rcc4all_runner.util.references import ElementRef, parse_element_refs

ElementCategory = Literal["2d", "1d", "pipe_fittings"]
ComparisonMethod = Literal[
    "greater_than_lower",
    "less_than_upper",
    "inside_interval",
    "outside_interval",
]

_DEG = 180.0 / math.pi
_AXIS_RADIUS = 0.02  # metres — thickness of the 1D helper-axis representation
# Minimum eigenvalue ratio (lambda1/lambda2) of the vertex covariance for a
# 1D element's longitudinal axis to count as measurable. Below it the element
# has no dominant elongation direction (e.g. a stub shorter than its diameter).
_AXIS_MIN_EIGENVALUE_RATIO = 5.0
# Pipe-fitting tracing: slice step as a fraction of the start socket's radius,
# and the maximum distance between a slice group's centroid and the trace head
# for the group to count as a continuation of the traced tube.
_FITTING_STEP_RADIUS_FACTOR = 0.5
_FITTING_SLICE_MAX_GROUP_DISTANCE_FACTOR = 2.0
# Two boundary loops belong to the same socket when their centroids are closer
# than this factor times the larger loop radius (real fittings model the wall
# thickness, so each socket mouth has an inner and an outer ring).
_FITTING_SOCKET_CLUSTER_FACTOR = 1.5
# A slice whose radius exceeds this factor times the median of recent slice
# radii is contaminated by a junction or miter corner; its centroid is marked
# and excluded from the sag profile (cutting the trace there instead would
# wrongly split bends with horizontal exit tangents into separate legs).
_FITTING_CONTAMINATION_RATIO = 1.25
_FITTING_MAX_TRACE_STEPS = 2000


class TiltOfComponentsSettings(NodeModel):
    element_category: ElementCategory = Field(
        default="2d",
        title="Element category",
        description=(
            "'2d' measures the two largest flat surfaces (walls & slabs); "
            "'1d' measures the longitudinal axis of elongated elements "
            "(beams, columns, pipes, ducts); 'pipe_fittings' traces the pipe "
            "path of fittings (bends, tees, reducers) between their sockets "
            "and checks slope and sag per traced path."
        ),
    )
    comparison_method: ComparisonMethod = Field(
        default="greater_than_lower",
        title="Comparison method",
        description=(
            "How the measured tilt is checked against the limits. "
            "'greater_than_lower' / 'less_than_upper' use the single lower / upper "
            "limit; 'inside_interval' / 'outside_interval' use the interval barriers."
        ),
    )
    lower_limit: float = Field(
        default=0.0,
        title="Lower limit (°)",
        description="Tilt is flagged when it exceeds this value (comparison_method = greater_than_lower).",
    )
    upper_limit: float = Field(
        default=90.0,
        title="Upper limit (°)",
        description="Tilt is flagged when it is below this value (comparison_method = less_than_upper).",
    )
    interval_lower: float = Field(
        default=0.0,
        title="Interval lower (°)",
        description="Lower barrier used for inside_interval / outside_interval.",
    )
    interval_upper: float = Field(
        default=90.0,
        title="Interval upper (°)",
        description="Upper barrier used for inside_interval / outside_interval.",
    )
    horizontal_separation_angle: float = Field(
        default=5.0,
        title="Horizontal separation angle (°)",
        description=(
            "Maximum horizontal angle deviation between two triangles to still count "
            "as the same surface. Used to merge the facets of curved / round objects. "
            "Only used by the 2d category."
        ),
    )
    sag_tolerance: float = Field(
        default=0.001,
        title="Sag tolerance (m)",
        description=(
            "Maximum depth of a local dip (sag) along a traced fitting path "
            "before it is flagged. Only used by the pipe_fittings category."
        ),
    )
    tolerance: float = Field(
        default=0.1,
        title="Tolerance (°)",
        description="Shared tolerance added/subtracted to the limits when flagging.",
    )


class TiltOfComponentsInputs(NodeModel):
    express_ids: list[str] = Field(
        title="Express IDs",
        description=(
            "Qualified element references (`<slug>:expr:<id>`) to measure. Bind "
            "ifc_element_filter output here."
        ),
    )


# The result models are the harmonized check schema shared with other checking
# nodes (e.g. loi_check). Keeping these aliases lets this node read the same
# data shape while exposing a single source of truth for downstream consumers
# like bcf_output.
TiltCheck = HarmonizedCheckResult
TiltsElement = HarmonizedElement


class TiltOfComponentsResult(NodeModel):
    summary_element_count: int = Field(
        title="Element count",
        description="Number of elements processed.",
    )
    summary_passed_count: int = Field(
        title="Passed count",
        description="Number of checked elements with no flagged surface/axis.",
    )
    summary_failed_count: int = Field(
        title="Failed count",
        description="Number of checked elements with at least one flagged surface/axis.",
    )
    summary_check_count: int = Field(
        title="Check count",
        description="Total number of surface/axis checks across all elements.",
    )
    passed_express_ids: list[str] = Field(
        default=[],
        title="Passed express IDs",
        description="Qualified references of elements whose checks all passed. Only elements with at least one check are included.",
    )
    failed_express_ids: list[str] = Field(
        default=[],
        title="Failed express IDs",
        description="Qualified references of elements with at least one flagged check. Only elements with at least one check are included.",
    )
    elements: list[TiltsElement] = Field(
        default=[],
        title="Elements",
        description="Ordered list of elements with their tilt checks.",
    )


@node()
async def tilt_of_components(
    settings: TiltOfComponentsSettings,
    inputs: TiltOfComponentsInputs,
    context: ExecutionContext,
) -> TiltOfComponentsResult:
    _validate_settings(settings)

    if settings.horizontal_separation_angle < 0:
        raise ValueError("horizontal_separation_angle must not be negative.")

    elements: list[TiltsElement] = []

    for element in parse_element_refs(inputs.express_ids, node="tilt_of_components"):
        reference = element.reference
        class_name = _resolve_class_name(context, element)
        mesh = _resolve_composed_mesh(context, element)

        if mesh is None or len(mesh.faces) == 0:
            elements.append(
                TiltsElement(
                    express_ids=[reference],
                    class_name=class_name,
                    failed=False,
                    checks=[],
                )
            )
            continue

        checks = _compute_checks(
            settings,
            mesh,
            context=context,
            reference=reference,
        )
        element_failed = any(not check.passed for check in checks)

        elements.append(
            TiltsElement(
                express_ids=[reference],
                class_name=class_name,
                failed=element_failed,
                checks=checks,
            )
        )

    checked = [element for element in elements if element.checks]
    passed_express_ids = [
        ref for element in checked if not element.failed for ref in element.express_ids
    ]
    failed_express_ids = [
        ref for element in checked if element.failed for ref in element.express_ids
    ]

    return TiltOfComponentsResult(
        summary_element_count=len(elements),
        summary_passed_count=len(passed_express_ids),
        summary_failed_count=len(failed_express_ids),
        summary_check_count=sum(len(element.checks) for element in elements),
        passed_express_ids=passed_express_ids,
        failed_express_ids=failed_express_ids,
        elements=elements,
    )


def _validate_settings(settings: TiltOfComponentsSettings) -> None:
    if (
        settings.comparison_method in ("inside_interval", "outside_interval")
        and settings.interval_lower > settings.interval_upper
    ):
        raise ValueError("interval_lower must be less than or equal to interval_upper.")
    if settings.comparison_method == "greater_than_lower" and settings.lower_limit < 0:
        raise ValueError("lower_limit must not be negative for this comparison method.")
    if settings.comparison_method == "less_than_upper" and settings.upper_limit < 0:
        raise ValueError("upper_limit must not be negative for this comparison method.")
    if settings.sag_tolerance < 0:
        raise ValueError("sag_tolerance must not be negative.")


def _resolve_class_name(context: ExecutionContext, element: ElementRef) -> str:
    """Resolve the IFC class of a parsed element reference; 'unknown' if missing."""
    try:
        entity = context.resolve_model(element.slug).by_id(element.express_id)
        return entity.is_a()
    except RuntimeError:
        return "unknown"


def _resolve_composed_mesh(
    context: ExecutionContext, element: ElementRef
) -> trimesh.Trimesh | None:
    """Resolve the mesh used to measure a parsed element reference.

    The element's own tessellated Body mesh is used when available. Otherwise the
    element is treated as an assembly: the Body meshes of all its aggregated
    component parts (recursively through ``IfcRelAggregates``) are merged into a
    single combined mesh. Returns ``None`` when nothing usable is found.
    """
    try:
        try:
            mesh = resolve_mesh(context, element.reference)
            if len(mesh.faces) > 0:
                return mesh
        except ValueError:
            pass

        entity = context.resolve_model(element.slug).by_id(element.express_id)
        parts = _collect_descendant_meshes(context, entity, set(), element.slug)
        if not parts:
            return None

        vertex_offsets = np.cumsum([0] + [len(part.vertices) for part in parts[:-1]])
        vertices = np.concatenate([part.vertices for part in parts])
        faces = np.concatenate(
            [
                part.faces + offset
                for part, offset in zip(parts, vertex_offsets, strict=True)
            ]
        )
        return trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    except (AttributeError, RuntimeError, TypeError, ValueError):
        return None


def _collect_descendant_meshes(
    context: ExecutionContext,
    entity: Any,
    seen: set[int],
    model_slug: str,
) -> list[trimesh.Trimesh]:
    """Collect Body meshes from an element's aggregated component sub-tree.

    Depth-first: for each ``IfcRelAggregates`` child, its own Body mesh is used
    when present; otherwise traversal continues into the child's own aggregation.
    ``seen`` guards against shared parts and decomposition cycles.
    """
    collected: list[trimesh.Trimesh] = []
    relationships = getattr(entity, "IsDecomposedBy", None) or []
    for relationship in relationships:
        try:
            if relationship.is_a() != "IfcRelAggregates":
                continue
            parts = relationship.RelatedObjects or []
        except (AttributeError, RuntimeError):
            continue
        for part in parts:
            try:
                part_id = part.id()
            except (AttributeError, RuntimeError):
                continue
            if part_id in seen:
                continue
            seen.add(part_id)
            try:
                mesh = resolve_mesh(context, expr_key(model_slug, part_id))
                if len(mesh.faces) > 0:
                    collected.append(mesh)
                    continue
            except ValueError:
                pass
            collected.extend(
                _collect_descendant_meshes(context, part, seen, model_slug)
            )
    return collected


def _compute_checks(
    settings: TiltOfComponentsSettings,
    mesh: trimesh.Trimesh,
    *,
    context: ExecutionContext,
    reference: str,
) -> list[TiltCheck]:
    vertices = np.asarray(mesh.vertices, dtype=np.float64)
    faces = np.asarray(mesh.faces, dtype=np.int64)

    if settings.element_category == "2d":
        normals = _face_normals(vertices, faces)
        return _checks_2d(
            settings,
            vertices,
            faces,
            normals,
            context,
            reference,
        )
    if settings.element_category == "pipe_fittings":
        return _checks_fittings(
            settings,
            mesh,
            context=context,
            reference=reference,
        )
    return _checks_1d(
        settings,
        vertices,
        context,
        reference,
    )


def _checks_2d(
    settings: TiltOfComponentsSettings,
    vertices: np.ndarray,
    faces: np.ndarray,
    normals: np.ndarray,
    context: ExecutionContext,
    reference: str,
) -> list[TiltCheck]:
    separation = settings.horizontal_separation_angle / _DEG
    groups = _group_surfaces(normals, separation)
    areas = [_surface_area(vertices, faces, group) for group in groups]

    ordered = sorted(
        zip(areas, groups, strict=True), key=lambda item: item[0], reverse=True
    )
    largest_two = [group for _, group in ordered[:2]]

    checks: list[TiltCheck] = []
    for surface_index, group in enumerate(largest_two):
        angles_rad = np.arccos(np.clip(-normals[group, 2], -1.0, 1.0))
        tilt = float(angles_rad.mean() * _DEG)
        if tilt > 90.1:
            tilt = 180.0 - tilt
        tilt = round(tilt, 2)

        passed = not _is_flagged(settings, tilt)
        if not passed:
            cache_mesh(
                context=context,
                mesh=_build_submesh(vertices, faces, group),
                key=f"inter:tilt_surface_{reference}_{surface_index}",
            )

        checks.append(
            TiltCheck(
                key=f"surface_{surface_index}",
                check_parameter="angle",
                expected_value=_expected_text(settings),
                actual_value=_format_tilt(tilt),
                unit="deg",
                passed=passed,
            )
        )
    return checks


def _checks_1d(
    settings: TiltOfComponentsSettings,
    vertices: np.ndarray,
    context: ExecutionContext,
    reference: str,
) -> list[TiltCheck]:
    """Measure the tilt of an elongated element via its principal axis (PCA).

    The longitudinal axis is the principal component (direction of greatest
    spread) of the element's mesh vertices. This is independent of how the
    surface is tessellated, so it also works for open tube meshes such as
    pipes exported without end caps. If the vertices have no dominant
    elongation direction (e.g. a stub shorter than its diameter), the axis is
    not measurable: the element is flagged with ``actual_value="unmeasurable"``.
    """
    center = vertices.mean(axis=0)
    centered = vertices - center
    covariance = centered.T @ centered / len(vertices)
    eigenvalues, eigenvectors = np.linalg.eigh(covariance)  # ascending order

    if eigenvalues[1] > 0.0:
        ratio = eigenvalues[2] / eigenvalues[1]
    elif eigenvalues[2] > 0.0:
        ratio = math.inf  # collinear vertices: axis is still well defined
    else:
        ratio = 0.0  # all vertices coincide: nothing to measure

    if ratio < _AXIS_MIN_EIGENVALUE_RATIO:
        return [
            TiltCheck(
                key="axis",
                check_parameter="angle",
                expected_value=_expected_text(settings),
                actual_value="unmeasurable",
                unit="deg",
                passed=False,
            )
        ]

    axis = eigenvectors[:, 2]
    tilt = round(math.degrees(math.asin(min(1.0, abs(axis[2])))), 2)

    passed = not _is_flagged(settings, tilt)
    if not passed:
        half_extent = float(np.abs(centered @ axis).max())
        point_a = center - axis * half_extent
        point_b = center + axis * half_extent
        cache_mesh(
            context=context,
            mesh=_build_axis_line(point_a, point_b),
            key=f"inter:tilt_axis_{reference}",
        )

    return [
        TiltCheck(
            key="axis",
            check_parameter="angle",
            expected_value=_expected_text(settings),
            actual_value=_format_tilt(tilt),
            unit="deg",
            passed=passed,
        )
    ]


# --- pipe fittings: traced paths (slope + sag) --------------------------------


@dataclass
class _Socket:
    """An opening of a fitting: boundary loops clustered around one pipe end."""

    centroid: np.ndarray
    radius: float
    normal: np.ndarray


@dataclass
class _TracedPath:
    """A traced pipe path between two sockets, or a socket and a junction.

    ``usable`` marks the points that form the sag profile: socket centroids and
    junction snap points are excluded (their height is a clustering artifact,
    not a measured profile point), and so are slices contaminated by a junction
    or miter corner.
    """

    points: np.ndarray  # (n, 3)
    usable: np.ndarray  # (n,)


def _checks_fittings(
    settings: TiltOfComponentsSettings,
    mesh: trimesh.Trimesh,
    *,
    context: ExecutionContext,
    reference: str,
) -> list[TiltCheck]:
    """Measure slope and sag of a pipe fitting along its traced pipe paths.

    Sockets are found from the mesh's boundary loops; the pipe axis between
    them is traced by slicing the mesh with planes perpendicular to the local
    direction (no flow direction is read — the check is direction-agnostic).
    Each traced path yields two checks: the slope between its endpoints and
    the depth of any interior dip (sag), which an endpoint-based slope cannot
    see. Fittings without boundary loops (e.g. capped meshes) or whose paths
    cannot be traced are flagged with ``actual_value="unmeasurable"``.
    """
    paths = _trace_fitting_paths(mesh)
    if not paths:
        return [
            TiltCheck(
                key="path",
                check_parameter="angle",
                expected_value=_expected_text(settings),
                actual_value="unmeasurable",
                unit="deg",
                passed=False,
            )
        ]

    checks: list[TiltCheck] = []
    for index, path in enumerate(paths):
        slope = _path_slope(path.points)
        dip = _dip_depth(path.points, path.usable)
        slope_passed = not _is_flagged(settings, slope)
        sag_passed = dip <= settings.sag_tolerance
        if not (slope_passed and sag_passed):
            cache_mesh(
                context=context,
                mesh=_build_path_tube(path.points),
                key=f"inter:tilt_path_{reference}_{index}",
            )
        checks.append(
            TiltCheck(
                key=f"path_{index}_slope",
                check_parameter="angle",
                expected_value=_expected_text(settings),
                actual_value=_format_tilt(slope),
                unit="deg",
                passed=slope_passed,
            )
        )
        checks.append(
            TiltCheck(
                key=f"path_{index}_sag",
                check_parameter="dip depth",
                expected_value=f"less than or equal to {settings.sag_tolerance:g} m",
                actual_value=str(round(dip, 4)),
                unit="m",
                passed=sag_passed,
            )
        )
    return checks


def _trace_fitting_paths(mesh: trimesh.Trimesh) -> list[_TracedPath]:
    """Trace the pipe path from every socket of a fitting mesh.

    Sockets are traced sequentially; a trace stops when it reaches another
    socket, touches a previously traced path (junction), or leaves the mesh.
    A socket already covered by a recorded path is skipped, so a two-socket
    fitting yields one path (not a duplicate reverse trace).
    """
    loops = _boundary_loops(mesh)
    if not loops:
        return []
    sockets = _cluster_sockets(loops)

    paths: list[_TracedPath] = []
    for socket in sockets:
        traced = _trace_from_socket(
            mesh, socket, sockets, [path.points for path in paths]
        )
        if traced is not None:
            paths.append(traced)
    return paths


def _boundary_loops(mesh: trimesh.Trimesh) -> list[np.ndarray]:
    """Closed boundary loops (edges of the open mesh) as point arrays."""
    outline = mesh.outline()
    return [outline.vertices[entity.points] for entity in outline.entities]


def _cluster_sockets(loops: list[np.ndarray]) -> list[_Socket]:
    """Group boundary loops into sockets by centroid proximity."""
    clusters: list[list[np.ndarray]] = []
    for points in loops:
        centroid = points.mean(axis=0)
        radius = float(np.max(np.linalg.norm(points - centroid, axis=1)))
        for cluster in clusters:
            cluster_points = np.vstack(cluster)
            cluster_centroid = cluster_points.mean(axis=0)
            cluster_radius = float(
                np.max(np.linalg.norm(cluster_points - cluster_centroid, axis=1))
            )
            if float(np.linalg.norm(cluster_centroid - centroid)) < (
                _FITTING_SOCKET_CLUSTER_FACTOR * max(cluster_radius, radius)
            ):
                cluster.append(points)
                break
        else:
            clusters.append([points])

    sockets: list[_Socket] = []
    for cluster in clusters:
        points = np.vstack(cluster)
        centroid = points.mean(axis=0)
        radius = float(np.max(np.linalg.norm(points - centroid, axis=1)))
        # smallest singular vector = normal of the socket plane
        _, _, vh = np.linalg.svd(points - centroid, full_matrices=False)
        sockets.append(_Socket(centroid=centroid, radius=radius, normal=vh[-1]))
    return sockets


def _trace_from_socket(
    mesh: trimesh.Trimesh,
    socket: _Socket,
    sockets: list[_Socket],
    recorded: list[np.ndarray],
) -> _TracedPath | None:
    """Trace the tube axis from one socket inward.

    The trace advances by plane cuts perpendicular to the local direction; the
    direction is re-estimated from the last chord, so bends are followed. Stops
    at another socket (snap), at a recorded path (junction), or when the mesh
    ends. Returns ``None`` when the socket is already covered or nothing usable
    is traced.
    """
    head = socket.centroid.copy()
    radius = socket.radius

    for polyline in recorded:
        if _point_polyline_distance(head, polyline) < radius:
            return None

    step = _FITTING_STEP_RADIUS_FACTOR * radius
    direction = _initial_direction(mesh, socket, step)
    if direction is None:
        return None

    points: list[np.ndarray] = [head.copy()]
    contaminated: list[bool] = [False]
    radii: list[float] = []

    for _ in range(_FITTING_MAX_TRACE_STEPS):
        group = _slice_group(mesh, head + step * direction, direction, head, radius)
        if group is None:
            break
        new_head, new_radius = group
        contaminated.append(
            bool(radii)
            and new_radius > _FITTING_CONTAMINATION_RATIO * float(np.median(radii))
        )
        radii.append(new_radius)

        chord = new_head - head
        if float(np.linalg.norm(chord)) < 1e-9:
            break
        direction = chord / np.linalg.norm(chord)
        head, radius = new_head, new_radius
        points.append(head.copy())

        reached = _reached_socket(head, socket, sockets, step)
        if reached is not None:
            points.append(reached)
            contaminated.append(False)
            return _finish_path(points, contaminated, endpoint_snap=True)

        contact = _polyline_contact(head, radius, recorded)
        if contact is not None:
            points.append(contact)
            contaminated.append(True)
            return _finish_path(points, contaminated, endpoint_snap=True)

    if len(points) < 2:
        return None
    return _finish_path(points, contaminated, endpoint_snap=False)


def _initial_direction(
    mesh: trimesh.Trimesh, socket: _Socket, step: float
) -> np.ndarray | None:
    """Inward starting direction: the socket-plane normal sign that slices the mesh."""
    for candidate in (socket.normal, -socket.normal):
        if (
            _slice_group(
                mesh,
                socket.centroid + step * candidate,
                candidate,
                socket.centroid,
                socket.radius,
            )
            is not None
        ):
            return candidate
    return None


def _finish_path(
    points: list[np.ndarray],
    contaminated: list[bool],
    *,
    endpoint_snap: bool,
) -> _TracedPath | None:
    """Assemble a traced path and its sag-usable point mask."""
    if len(points) < 2:
        return None
    raw = np.asarray(contaminated, dtype=bool)
    # junction / corner contamination also taints the neighbouring points
    dilated = raw.copy()
    dilated[1:] |= raw[:-1]
    dilated[:-1] |= raw[1:]
    usable = ~dilated
    usable[0] = False  # socket centroid: snap reference, not a profile point
    if endpoint_snap:
        usable[-1] = False
    return _TracedPath(points=np.asarray(points), usable=usable)


def _slice_group(
    mesh: trimesh.Trimesh,
    origin: np.ndarray,
    normal: np.ndarray,
    head: np.ndarray,
    head_radius: float,
) -> tuple[np.ndarray, float] | None:
    """Cut the mesh with a plane; return the (centroid, radius) of the segment
    group nearest to ``head``.

    Returns ``None`` when the plane misses the mesh or the nearest group is too
    far from the head (the trace has left the tube). Grouping by shared
    endpoints isolates the traced tube's cross-section from other branches cut
    by the same plane.
    """
    segments = cast(
        np.ndarray,
        trimesh.intersections.mesh_plane(
            mesh, plane_normal=normal, plane_origin=origin
        ),
    )
    if len(segments) == 0:
        return None

    best: tuple[np.ndarray, float] | None = None
    best_distance = float("inf")
    for group in _cluster_segments(segments):
        points = np.vstack(group)
        centroid = points.mean(axis=0)
        distance = float(np.linalg.norm(centroid - head))
        if distance < best_distance:
            best_distance = distance
            best = (
                centroid,
                float(np.max(np.linalg.norm(points - centroid, axis=1))),
            )
    if best is None or best_distance > (
        _FITTING_SLICE_MAX_GROUP_DISTANCE_FACTOR * head_radius + 1e-9
    ):
        return None
    return best


def _cluster_segments(segments: np.ndarray) -> list[list[np.ndarray]]:
    """Group plane-cut segments into connected components by shared endpoints."""
    groups: list[list[np.ndarray]] = []
    for segment in segments:
        merged: list[np.ndarray] | None = None
        remaining: list[list[np.ndarray]] = []
        for group in groups:
            points = np.vstack(group)
            touches = (
                float(np.min(np.linalg.norm(points - segment[0], axis=1))) < 1e-6
                or float(np.min(np.linalg.norm(points - segment[1], axis=1))) < 1e-6
            )
            if not touches:
                remaining.append(group)
            elif merged is None:
                group.append(segment)
                merged = group
                remaining.append(group)
            else:
                merged.extend(group)
        groups = remaining
        if merged is None:
            groups.append([segment])
    return groups


def _reached_socket(
    head: np.ndarray, start: _Socket, sockets: list[_Socket], step: float
) -> np.ndarray | None:
    """Centroid of another socket once the trace head reaches its mouth."""
    for socket in sockets:
        if socket is start:
            continue
        if float(np.linalg.norm(head - socket.centroid)) < max(
            1.5 * step, socket.radius
        ):
            return socket.centroid.copy()
    return None


def _point_polyline_distance(point: np.ndarray, polyline: np.ndarray) -> float:
    return float(np.min(np.linalg.norm(polyline - point, axis=1)))


def _polyline_contact(
    head: np.ndarray, radius: float, polylines: list[np.ndarray]
) -> np.ndarray | None:
    """Nearest vertex of a recorded path within one radius of the head."""
    for polyline in polylines:
        distances = np.linalg.norm(polyline - head, axis=1)
        index = int(np.argmin(distances))
        if float(distances[index]) < radius:
            return polyline[index].copy()
    return None


def _path_slope(points: np.ndarray) -> float:
    """Direction-agnostic slope between the path endpoints (degrees)."""
    start, end = points[0], points[-1]
    run = float(np.hypot(end[0] - start[0], end[1] - start[1]))
    rise = abs(float(end[2] - start[2]))
    return round(math.degrees(math.atan2(rise, run)), 2)


def _dip_depth(points: np.ndarray, usable: np.ndarray) -> float:
    """Depth (m) of the deepest interior local minimum below both-side maxima.

    Only usable (uncontaminated, non-snap) points form the profile; a dip needs
    at least one usable point on each side. Tessellation noise below the sag
    tolerance is absorbed by the comparison in the caller.
    """
    indices = np.flatnonzero(usable)
    if len(indices) < 3:
        return 0.0
    z = points[indices, 2]
    left_max = np.maximum.accumulate(z)
    right_max = np.maximum.accumulate(z[::-1])[::-1]
    depth = np.minimum(left_max, right_max) - z
    return round(max(0.0, float(depth[1:-1].max())), 4)


def _build_path_tube(points: np.ndarray) -> trimesh.Trimesh:
    """Thin helper tube swept along a traced path."""
    deduped = [points[0]]
    for point in points[1:]:
        if float(np.linalg.norm(point - deduped[-1])) > 1e-9:
            deduped.append(point)
    if len(deduped) == 1:
        return _build_axis_line(points[0], points[-1])
    try:
        angles = np.linspace(0.0, 2.0 * math.pi, 8, endpoint=False)
        polygon = Polygon(
            _AXIS_RADIUS * np.column_stack([np.cos(angles), np.sin(angles)])
        )
        return trimesh.creation.sweep_polygon(polygon, np.asarray(deduped))
    except Exception:
        return _build_axis_line(deduped[0], deduped[-1])


def _face_normals(vertices: np.ndarray, faces: np.ndarray) -> np.ndarray:
    v0 = vertices[faces[:, 0]]
    v1 = vertices[faces[:, 1]]
    v2 = vertices[faces[:, 2]]
    cross = np.cross(v1 - v0, v2 - v0)
    lengths = np.linalg.norm(cross, axis=1)
    normals = np.zeros_like(cross)
    np.divide(cross, lengths[:, None], out=normals, where=lengths[:, None] > 0)
    return normals


def _surface_area(vertices: np.ndarray, faces: np.ndarray, group: list[int]) -> float:
    return float(_triangle_areas(vertices, faces, group).sum())


def _triangle_areas(
    vertices: np.ndarray, faces: np.ndarray, group: list[int]
) -> np.ndarray:
    v0 = vertices[faces[group, 0]]
    v1 = vertices[faces[group, 1]]
    v2 = vertices[faces[group, 2]]
    cross = np.cross(v1 - v0, v2 - v0)
    return 0.5 * np.linalg.norm(cross, axis=1)


def _group_surfaces(normals: np.ndarray, separation_rad: float) -> list[list[int]]:
    count = normals.shape[0]
    used = np.zeros(count, dtype=bool)
    groups: list[list[int]] = []

    for start in range(count):
        if used[start]:
            continue
        used[start] = True
        group: list[int] = []
        stack = [start]
        while stack:
            current = stack.pop()
            group.append(current)
            cur_normal = normals[current]
            cur_z = abs(cur_normal[2])
            for candidate in range(count):
                if used[candidate]:
                    continue
                cand_normal = normals[candidate]
                same_vertical = abs(cur_normal[2] - cand_normal[2]) < 0.001
                if cur_z < 0.99 and same_vertical:
                    angle = _angle_2d(cur_normal, cand_normal)
                    if angle < separation_rad:
                        used[candidate] = True
                        stack.append(candidate)
                else:
                    if _angle_3d(cur_normal, cand_normal) < math.pi / 180.0:
                        used[candidate] = True
                        stack.append(candidate)
        groups.append(group)
    return groups


def _angle_2d(a: np.ndarray, b: np.ndarray) -> float:
    cross = a[0] * b[1] - a[1] * b[0]
    dot = a[0] * b[0] + a[1] * b[1]
    return abs(math.atan2(cross, dot))


def _angle_3d(a: np.ndarray, b: np.ndarray) -> float:
    dot = float(np.clip(np.dot(a, b), -1.0, 1.0))
    return math.acos(dot)


def _format_tilt(tilt: float) -> str:
    """Render a tilt angle (already rounded to 2 dp) as a string."""
    return str(tilt)


def _expected_text(settings: TiltOfComponentsSettings) -> str:
    def _format(value: float) -> str:
        return format(value, ".10g")

    if settings.comparison_method == "greater_than_lower":
        return f"less than or equal to {_format(settings.lower_limit)}"
    if settings.comparison_method == "less_than_upper":
        return f"greater than or equal to {_format(settings.upper_limit)}"
    if settings.comparison_method == "inside_interval":
        return (
            f"outside {_format(settings.interval_lower)} and "
            f"{_format(settings.interval_upper)}"
        )
    return f"inside {_format(settings.interval_lower)} and {_format(settings.interval_upper)}"


def _is_flagged(settings: TiltOfComponentsSettings, tilt: float) -> bool:
    tol = settings.tolerance
    if settings.comparison_method == "greater_than_lower":
        return tilt > settings.lower_limit + tol
    if settings.comparison_method == "less_than_upper":
        return tilt < settings.upper_limit - tol
    if settings.comparison_method == "inside_interval":
        return (tilt > settings.interval_lower - tol) and (
            tilt < settings.interval_upper + tol
        )
    # outside_interval
    return (tilt < settings.interval_lower - tol) or (
        tilt > settings.interval_upper + tol
    )


def _build_submesh(
    vertices: np.ndarray, faces: np.ndarray, group: list[int]
) -> trimesh.Trimesh:
    return trimesh.Trimesh(vertices=vertices, faces=faces[group], process=False)


def _build_axis_line(point_a: np.ndarray, point_b: np.ndarray) -> trimesh.Trimesh:
    direction = point_b - point_a
    height = float(np.linalg.norm(direction))
    if height <= 1e-12:
        direction = np.array([0.0, 0.0, 1.0])
        height = 1.0
    direction = direction / np.linalg.norm(direction)

    cylinder = trimesh.creation.cylinder(radius=_AXIS_RADIUS, height=height, sections=8)

    from trimesh.transformations import rotation_matrix

    z_axis = np.array([0.0, 0.0, 1.0])
    axis = np.cross(z_axis, direction)
    axis_norm = float(np.linalg.norm(axis))
    if axis_norm > 1e-12:
        axis = axis / axis_norm
        angle = math.acos(float(np.clip(np.dot(z_axis, direction), -1.0, 1.0)))
        cylinder.apply_transform(rotation_matrix(angle, axis))
    elif float(np.dot(z_axis, direction)) < 0:
        cylinder.apply_translation([0.0, 0.0, height])

    cylinder.apply_translation((point_a + point_b) / 2.0)
    return cylinder
