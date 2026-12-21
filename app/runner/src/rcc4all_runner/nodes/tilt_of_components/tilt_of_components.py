from __future__ import annotations

import math
import sys
from collections import deque
from dataclasses import dataclass
from typing import Any, Literal, cast

import numpy as np
import trimesh
from pydantic import Field, FiniteFloat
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
    "exact_value",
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
            "limit; 'inside_interval' / 'outside_interval' use the interval barriers; "
            "'exact_value' uses the exact value."
        ),
    )
    lower_limit: FiniteFloat = Field(
        default=0.0,
        ge=0,
        title="Lower limit (°)",
        description="Tilt is flagged when it exceeds this value (comparison_method = greater_than_lower).",
    )
    upper_limit: FiniteFloat = Field(
        default=90.0,
        ge=0,
        title="Upper limit (°)",
        description="Tilt is flagged when it is below this value (comparison_method = less_than_upper).",
    )
    interval_lower: FiniteFloat = Field(
        default=0.0,
        ge=0,
        title="Interval lower (°)",
        description="Lower barrier used for inside_interval / outside_interval.",
    )
    interval_upper: FiniteFloat = Field(
        default=90.0,
        ge=0,
        title="Interval upper (°)",
        description="Upper barrier used for inside_interval / outside_interval.",
    )
    exact_value: FiniteFloat = Field(
        default=0.0,
        ge=0,
        title="Exact value (°)",
        description=(
            "Target value used by exact_value. The tilt is flagged when it deviates "
            "from this value by more than the tolerance."
        ),
    )
    horizontal_separation_angle: FiniteFloat = Field(
        default=5.0,
        ge=0,
        title="Horizontal separation angle (°)",
        description=(
            "Maximum horizontal angle deviation between two triangles to still count "
            "as the same surface. Used to merge the facets of curved / round objects. "
            "Only used by the 2d category."
        ),
    )
    sag_tolerance: FiniteFloat = Field(
        default=0.001,
        ge=0,
        title="Sag tolerance (m)",
        description=(
            "Maximum depth of a local dip (sag) along a traced fitting path "
            "before it is flagged. Only used by the pipe_fittings category."
        ),
    )
    tolerance: FiniteFloat = Field(
        default=0.1,
        ge=0,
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

    elements: list[TiltsElement] = []

    for element in parse_element_refs(inputs.express_ids, node="tilt_of_components"):
        reference = element.reference
        class_name = _resolve_class_name(context, element)
        mesh = _resolve_composed_mesh(context, element)

        if mesh is None or len(mesh.faces) == 0:
            if settings.element_category == "pipe_fittings":
                elements.append(
                    TiltsElement(
                        express_ids=[reference],
                        class_name=class_name,
                        failed=True,
                        checks=[_unmeasurable_check(settings)],
                    )
                )
            else:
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


@dataclass(frozen=True)
class _Socket:
    """An opening of a fitting: boundary loops clustered around one pipe end."""

    index: int
    centroid: np.ndarray
    radius: float
    normal: np.ndarray


@dataclass(frozen=True)
class _Loop:
    """A closed boundary loop of the open fitting mesh."""

    points: np.ndarray
    centroid: np.ndarray
    radius: float
    normal: np.ndarray
    planarity: float
    area: float


@dataclass(frozen=True)
class _TracedPath:
    """A traced pipe path between two sockets, or from a socket to a junction.

    ``end_socket`` is ``None`` when the trace stopped at a junction (a slice
    contaminated by a branch) instead of reaching another socket.
    """

    points: np.ndarray
    contaminated: np.ndarray
    start_socket: _Socket
    end_socket: _Socket | None


@dataclass(frozen=True)
class _ArmPath:
    """One arm of a fitting: from a socket to a junction, or between two sockets."""

    points: np.ndarray
    contaminated: np.ndarray
    socket: _Socket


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
    Two-socket fittings yield one socket-to-socket path. Fittings with more
    sockets yield one socket-to-junction arm per socket. Every socket must be
    covered by a completed trace; otherwise the fitting is flagged with
    ``actual_value="unmeasurable"``.
    """
    try:
        sockets = _detect_sockets(mesh)
        if sockets is None or len(sockets) < 2:
            return [_unmeasurable_check(settings)]

        if len(sockets) == 2:
            arms = _trace_two_socket_path(mesh, sockets)
        else:
            arms = _trace_junction_arms(mesh, sockets)
        if arms is None:
            return [_unmeasurable_check(settings)]
    except Exception as exc:
        print(
            f"tilt_of_components: fitting trace failed for {reference!r} "
            f"({type(exc).__name__}): {exc}",
            file=sys.stderr,
        )
        return [_unmeasurable_check(settings)]

    checks: list[TiltCheck] = []
    for index, arm in enumerate(arms):
        slope = _path_slope(arm.points)
        anchors, candidates = _path_masks(arm.contaminated)
        dip = _dip_depth(arm.points, anchors, candidates)

        slope_passed = not _is_flagged(settings, slope)
        sag_passed = dip is not None and dip <= settings.sag_tolerance + 1e-9
        if not (slope_passed and sag_passed):
            cache_mesh(
                context=context,
                mesh=_build_path_tube(arm.points),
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
                actual_value=_format_dip(dip),
                unit="m",
                passed=sag_passed,
            )
        )
    return checks


def _unmeasurable_check(settings: TiltOfComponentsSettings) -> TiltCheck:
    return TiltCheck(
        key="path",
        check_parameter="angle",
        expected_value=_expected_text(settings),
        actual_value="unmeasurable",
        unit="deg",
        passed=False,
    )


def _trace_two_socket_path(
    mesh: trimesh.Trimesh, sockets: list[_Socket]
) -> list[_ArmPath] | None:
    """Trace the single path between the two sockets of a simple fitting."""
    paths_by_pair: dict[tuple[int, int], _TracedPath] = {}
    for socket in sockets:
        path = _trace_from_socket(mesh, socket, sockets, stop_at_contamination=False)
        end = path.end_socket if path is not None else None
        if path is None or end is None:
            return None
        start = path.start_socket
        if start.index > end.index:
            path = _reverse_path(path)
        pair = (min(start.index, end.index), max(start.index, end.index))
        existing = paths_by_pair.get(pair)
        if existing is None or len(path.points) > len(existing.points):
            paths_by_pair[pair] = path

    if len(paths_by_pair) != 1:
        return None
    path = next(iter(paths_by_pair.values()))
    return [
        _ArmPath(
            points=path.points,
            contaminated=path.contaminated,
            socket=path.start_socket,
        )
    ]


def _trace_junction_arms(
    mesh: trimesh.Trimesh, sockets: list[_Socket]
) -> list[_ArmPath] | None:
    """Trace one arm per socket and stop at the first junction-contaminated slice."""
    traces: list[_TracedPath] = []
    for socket in sockets:
        trace = _trace_from_socket(mesh, socket, sockets, stop_at_contamination=True)
        if trace is None or trace.end_socket is not None or len(trace.points) < 2:
            return None
        traces.append(trace)

    junction = _junction_from_axes(traces)
    if junction is None:
        return None

    arms: list[_ArmPath] = []
    for trace in traces:
        points = np.vstack([trace.points, junction[None, :]])
        contaminated = np.concatenate([trace.contaminated, [False]])
        arms.append(
            _ArmPath(
                points=points,
                contaminated=contaminated,
                socket=trace.start_socket,
            )
        )
    return arms


def _reverse_path(path: _TracedPath) -> _TracedPath:
    return _TracedPath(
        points=path.points[::-1],
        contaminated=path.contaminated[::-1],
        start_socket=path.end_socket or path.start_socket,
        end_socket=path.start_socket,
    )


def _boundary_loops(mesh: trimesh.Trimesh) -> list[np.ndarray]:
    """Closed boundary loops (edges of the open mesh) as point arrays."""
    outline = mesh.outline()

    loops: list[np.ndarray] = []
    for entity in outline.entities:
        raw = np.asarray(outline.vertices[entity.points], dtype=np.float64)
        if len(raw) == 0:
            continue

        local_scale = float(np.max(np.ptp(raw, axis=0)))
        tolerance = max(1e-12, 1e-7 * local_scale)
        deduped = [raw[0]]
        for point in raw[1:]:
            if float(np.linalg.norm(point - deduped[-1])) > tolerance:
                deduped.append(point)
        if len(deduped) > 1 and (
            float(np.linalg.norm(deduped[0] - deduped[-1])) <= tolerance
        ):
            deduped.pop()
        loops.append(np.asarray(deduped, dtype=np.float64))
    return loops


def _loop_info(points: np.ndarray) -> _Loop | None:
    """Validate a boundary loop and compute its centroid, radius, and normal."""
    if len(points) < 3 or not bool(np.isfinite(points).all()):
        return None

    center = points.mean(axis=0)
    centered = points - center
    try:
        _, _, vh = np.linalg.svd(centered, full_matrices=False)
    except np.linalg.LinAlgError:
        return None

    normal = vh[-1]
    if not bool(np.isfinite(normal).all()) or float(np.linalg.norm(normal)) <= 1e-12:
        return None

    basis_u, basis_v = vh[0], vh[1]
    xy = np.column_stack([centered @ basis_u, centered @ basis_v])

    x = xy[:, 0]
    y = xy[:, 1]
    x_closed = np.concatenate([x, x[:1]])
    y_closed = np.concatenate([y, y[:1]])
    cross = x_closed[:-1] * y_closed[1:] - x_closed[1:] * y_closed[:-1]
    area2 = float(cross.sum())
    if abs(area2) <= 1e-12:
        centroid_2d = xy.mean(axis=0)
    else:
        centroid_x = float(
            ((x_closed[:-1] + x_closed[1:]) * cross).sum() / (3.0 * area2)
        )
        centroid_y = float(
            ((y_closed[:-1] + y_closed[1:]) * cross).sum() / (3.0 * area2)
        )
        centroid_2d = np.asarray([centroid_x, centroid_y])

    centroid = center + centroid_2d[0] * basis_u + centroid_2d[1] * basis_v
    radius = float(np.max(np.linalg.norm(points - centroid, axis=1)))
    if radius <= 1e-12:
        return None

    distances_to_plane = centered @ normal
    planarity = float(np.sqrt(np.mean(distances_to_plane**2)) / radius)
    if planarity > 0.2:
        return None

    area = abs(area2) / 2.0
    if area < 1e-6 * radius * radius:
        return None

    return _Loop(
        points=points,
        centroid=centroid,
        radius=radius,
        normal=normal,
        planarity=planarity,
        area=area,
    )


def _same_socket(
    loop: _Loop,
    cluster_centroid: np.ndarray,
    cluster_radius: float,
    cluster_normal: np.ndarray,
) -> bool:
    """Whether a boundary loop belongs to the same socket as a loop cluster."""
    max_radius = max(cluster_radius, loop.radius)
    centroid_distance = float(np.linalg.norm(loop.centroid - cluster_centroid))
    if centroid_distance > 1.5 * max_radius:
        return False
    if float(abs(np.dot(loop.normal, cluster_normal))) < math.cos(math.radians(20.0)):
        return False
    plane_distance = float(
        abs(np.dot(loop.centroid - cluster_centroid, cluster_normal))
    )
    if plane_distance > 0.25 * max_radius:
        return False

    nested = centroid_distance + min(cluster_radius, loop.radius) <= (
        max_radius + 0.25 * max_radius
    )
    coincident = centroid_distance <= 0.1 * max_radius
    return nested or coincident


def _detect_sockets(mesh: trimesh.Trimesh) -> list[_Socket] | None:
    """Cluster boundary loops into sockets.

    Inner and outer rings of the same socket are coplanar, coaxial, and nested;
    loops that merely have close centroids (e.g. the two mouths of a very short
    fitting) are deliberately kept apart.
    """
    loops = _boundary_loops(mesh)
    if not loops:
        return None

    infos: list[_Loop] = []
    for points in loops:
        info = _loop_info(points)
        if info is None:
            return None
        infos.append(info)
    infos.sort(key=lambda item: tuple(float(v) for v in item.centroid))

    clusters: list[list[_Loop]] = []
    for info in infos:
        best_cluster: list[_Loop] | None = None
        best_distance = float("inf")
        for cluster in clusters:
            cluster_centroid = np.asarray([loop.centroid for loop in cluster]).mean(
                axis=0
            )
            cluster_radius = max(loop.radius for loop in cluster)
            cluster_normal = np.asarray(
                [loop.normal * loop.area for loop in cluster]
            ).sum(axis=0)
            cluster_normal /= max(float(np.linalg.norm(cluster_normal)), 1e-12)
            if _same_socket(info, cluster_centroid, cluster_radius, cluster_normal):
                distance = float(np.linalg.norm(info.centroid - cluster_centroid))
                if distance < best_distance:
                    best_distance = distance
                    best_cluster = cluster
        if best_cluster is None:
            clusters.append([info])
        else:
            best_cluster.append(info)

    sockets: list[_Socket] = []
    for cluster in clusters:
        areas = np.asarray([loop.area for loop in cluster], dtype=np.float64)
        if float(areas.sum()) <= 0:
            return None
        centroid = np.average(
            np.asarray([loop.centroid for loop in cluster]), axis=0, weights=areas
        )
        radius = max(loop.radius for loop in cluster)
        normal = np.asarray([loop.normal * loop.area for loop in cluster]).sum(axis=0)
        normal_norm = float(np.linalg.norm(normal))
        if normal_norm <= 1e-12:
            return None
        sockets.append(
            _Socket(
                index=0,
                centroid=centroid,
                radius=radius,
                normal=normal / normal_norm,
            )
        )

    sockets.sort(key=lambda socket: tuple(float(v) for v in socket.centroid))
    return [
        _Socket(
            index=index,
            centroid=socket.centroid,
            radius=socket.radius,
            normal=socket.normal,
        )
        for index, socket in enumerate(sockets)
    ]


def _trace_from_socket(
    mesh: trimesh.Trimesh,
    socket: _Socket,
    sockets: list[_Socket],
    *,
    stop_at_contamination: bool = False,
) -> _TracedPath | None:
    """Trace the tube axis from one socket inward.

    The trace advances by plane cuts perpendicular to the local direction; the
    direction is re-estimated from the last chord, so bends are followed. A
    two-socket trace only completes when it reaches the other socket. A
    junction trace stops at the first slice contaminated by a branch and
    returns ``end_socket=None``.
    """
    head = socket.centroid.copy()
    radius = socket.radius
    nearest_distance = min(
        float(np.linalg.norm(other.centroid - socket.centroid))
        for other in sockets
        if other.index != socket.index
    )
    step = min(0.5 * radius, 0.5 * nearest_distance)

    direction = _initial_direction(mesh, socket, step)
    if direction is None:
        return None

    points: list[np.ndarray] = [head.copy()]
    contaminated: list[bool] = [False]
    radii_baseline: deque[float] = deque([socket.radius], maxlen=8)

    for _ in range(_FITTING_MAX_TRACE_STEPS):
        group = _slice_group(mesh, head + step * direction, direction, head, radius)
        if group is None:
            return None
        new_head, new_radius = group
        if new_radius <= 1e-12:
            return None

        baseline_median = float(np.median(radii_baseline))
        slice_contaminated = new_radius > _FITTING_CONTAMINATION_RATIO * baseline_median
        if stop_at_contamination and slice_contaminated:
            if len(points) < 2:
                return None
            return _TracedPath(
                points=np.asarray(points),
                contaminated=np.asarray(contaminated),
                start_socket=socket,
                end_socket=None,
            )

        contaminated.append(slice_contaminated)
        if not slice_contaminated:
            radii_baseline.append(new_radius)

        chord = new_head - head
        chord_norm = float(np.linalg.norm(chord))
        if chord_norm <= max(1e-12, 1e-9 * step):
            return None
        direction = chord / chord_norm
        head, radius = new_head, new_radius
        nearest_distance = min(
            float(np.linalg.norm(other.centroid - head))
            for other in sockets
            if other.index != socket.index
        )
        step = min(0.5 * socket.radius, 0.5 * radius, 0.5 * nearest_distance)
        points.append(head.copy())

        reached = _reached_socket(head, direction, radius, socket, sockets, step)
        if reached is None:
            continue
        end_socket, end_point = reached
        points.append(end_point)
        contaminated.append(False)
        return _TracedPath(
            points=np.asarray(points),
            contaminated=np.asarray(contaminated),
            start_socket=socket,
            end_socket=end_socket,
        )
    return None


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


def _reached_socket(
    head: np.ndarray,
    direction: np.ndarray,
    radius: float,
    start: _Socket,
    sockets: list[_Socket],
    step: float,
) -> tuple[_Socket, np.ndarray] | None:
    """Another socket once the trace head reaches its mouth from the inside."""
    for socket in sockets:
        if socket.index == start.index:
            continue
        vector = socket.centroid - head
        distance = float(np.linalg.norm(vector))
        if distance > max(1.5 * step, socket.radius):
            continue
        if float(np.dot(direction, vector)) <= 0.0:
            continue
        if max(radius, socket.radius) / min(radius, socket.radius) > 4.0:
            continue
        return socket, socket.centroid.copy()
    return None


def _group_centroid(
    group: list[np.ndarray], normal: np.ndarray
) -> tuple[np.ndarray, float]:
    """Area centroid and radius of a cross-section given its plane-cut segments.

    The area centroid is used instead of the point mean because mesh
    tessellation is rarely uniform around a section: a dense patch of vertices
    on one side biases a plain mean by a noticeable fraction of the radius,
    which would fake dips at the sag-tolerance scale.
    """
    points = np.vstack(group)
    loop = _chain_loop(np.asarray(group, dtype=np.float64))
    centroid = (
        _polygon_centroid(loop, normal) if loop is not None and len(loop) >= 3 else None
    )
    if centroid is None:
        centroid = points.mean(axis=0)
    radius = float(np.max(np.linalg.norm(points - centroid, axis=1)))
    return centroid, radius


def _chain_loop(segments: np.ndarray) -> np.ndarray | None:
    """Order plane-cut segments into a single closed loop by shared endpoints."""
    if len(segments) == 0:
        return None
    lengths = np.linalg.norm(segments[:, 1] - segments[:, 0], axis=1)
    positive_lengths = lengths[lengths > 0]
    if len(positive_lengths) == 0:
        return None
    tolerance = max(1e-12, 1e-7 * float(np.median(positive_lengths)))

    def key(point: np.ndarray) -> tuple[int, int, int]:
        return (
            round(float(point[0]) / tolerance),
            round(float(point[1]) / tolerance),
            round(float(point[2]) / tolerance),
        )

    adjacency: dict[tuple[int, int, int], list[tuple[int, int]]] = {}
    for index, segment in enumerate(segments):
        for end, point in enumerate(segment):
            adjacency.setdefault(key(point), []).append((index, end))

    order: list[np.ndarray] = [segments[0][0], segments[0][1]]
    used = {0}
    current = key(segments[0][1])
    start = key(segments[0][0])
    for _ in range(len(segments)):
        if current == start:
            return np.asarray(order, dtype=np.float64)
        candidates = [
            (index, end)
            for index, end in adjacency.get(current, [])
            if index not in used
        ]
        if not candidates:
            return None
        index, end = candidates[0]
        used.add(index)
        other = segments[index][1 - end]
        order.append(other)
        current = key(other)
    return None


def _polygon_centroid(points: np.ndarray, normal: np.ndarray) -> np.ndarray | None:
    """Area centroid of a closed planar polygon (shoelace in its own plane)."""
    center = points.mean(axis=0)
    seed = np.zeros(3)
    seed[int(np.argmin(np.abs(normal)))] = 1.0
    basis_u = np.cross(normal, seed)
    basis_u = basis_u / np.linalg.norm(basis_u)
    basis_v = np.cross(normal, basis_u)

    xy = np.column_stack([(points - center) @ basis_u, (points - center) @ basis_v])
    scale = float(np.max(np.abs(xy)))
    x = xy[:, 0]
    y = xy[:, 1]
    x_closed = np.concatenate([x, x[:1]])
    y_closed = np.concatenate([y, y[:1]])
    cross = x_closed[:-1] * y_closed[1:] - x_closed[1:] * y_closed[:-1]
    area2 = float(cross.sum())
    if abs(area2) <= max(1e-12, 1e-9 * scale * scale):
        return None
    centroid_x = float(((x_closed[:-1] + x_closed[1:]) * cross).sum() / (3.0 * area2))
    centroid_y = float(((y_closed[:-1] + y_closed[1:]) * cross).sum() / (3.0 * area2))
    return center + centroid_x * basis_u + centroid_y * basis_v


def _min_outline_distance(segments: np.ndarray, point: np.ndarray) -> float:
    """Distance from ``point`` to the closest point on any cut segment."""
    starts = segments[:, 0]
    vectors = segments[:, 1] - segments[:, 0]
    lengths_sq = np.einsum("ij,ij->i", vectors, vectors)
    safe = np.where(lengths_sq > 0.0, lengths_sq, 1.0)
    t = np.clip(np.einsum("ij,ij->i", point - starts, vectors) / safe, 0.0, 1.0)
    closest = starts + t[:, None] * vectors
    return float(np.min(np.linalg.norm(closest - point, axis=1)))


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
    by the same plane. Groups are ranked by how close their outline passes to
    the head, so a junction blob (main section merged with a branch cut) is
    still selected and flagged by its radius instead of aborting the trace.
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
        distance = _min_outline_distance(np.asarray(group, dtype=np.float64), head)
        if distance < best_distance:
            best_distance = distance
            best = _group_centroid(group, normal)
    if best is None or best_distance > (
        _FITTING_SLICE_MAX_GROUP_DISTANCE_FACTOR * head_radius + 1e-9
    ):
        return None
    return best


def _cluster_segments(segments: np.ndarray) -> list[list[np.ndarray]]:
    """Group plane-cut segments into connected components by shared endpoints."""
    if len(segments) == 0:
        return []

    lengths = np.linalg.norm(segments[:, 1] - segments[:, 0], axis=1)
    positive_lengths = lengths[lengths > 0]
    if len(positive_lengths) == 0:
        return [[segment] for segment in segments]
    tolerance = max(1e-12, 1e-7 * float(np.median(positive_lengths)))

    parent = list(range(len(segments)))

    def find(item: int) -> int:
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    def union(a: int, b: int) -> None:
        root_a, root_b = find(a), find(b)
        if root_a != root_b:
            parent[root_b] = root_a

    endpoint_map: dict[tuple[int, int, int], list[int]] = {}
    for index, segment in enumerate(segments):
        for endpoint in segment:
            key: tuple[int, int, int] = (
                round(float(endpoint[0]) / tolerance),
                round(float(endpoint[1]) / tolerance),
                round(float(endpoint[2]) / tolerance),
            )
            endpoint_map.setdefault(key, []).append(index)
    for indices in endpoint_map.values():
        for other in indices[1:]:
            union(indices[0], other)

    groups: dict[int, list[np.ndarray]] = {}
    for index, segment in enumerate(segments):
        groups.setdefault(find(index), []).append(segment)
    return list(groups.values())


def _fit_axis(points: np.ndarray) -> np.ndarray | None:
    """Principal direction of a traced arm (oriented from first to last point)."""
    centered = points - points.mean(axis=0)
    try:
        _, singular_values, vh = np.linalg.svd(centered, full_matrices=False)
    except np.linalg.LinAlgError:
        return None

    if singular_values[1] > 0.0:
        ratio = singular_values[0] / singular_values[1]
    elif singular_values[0] > 0.0:
        ratio = math.inf
    else:
        return None
    if ratio < _AXIS_MIN_EIGENVALUE_RATIO:
        return None

    direction = vh[0]
    if float(np.dot(points[-1] - points[0], direction)) < 0.0:
        direction = -direction
    return direction


def _junction_from_axes(traces: list[_TracedPath]) -> np.ndarray | None:
    """Least-squares intersection point of the traced arm axes."""
    matrix_a = np.zeros((3, 3), dtype=np.float64)
    vector_b = np.zeros(3, dtype=np.float64)

    for trace in traces:
        direction = _fit_axis(trace.points)
        if direction is None:
            return None
        point = trace.start_socket.centroid
        projector = np.eye(3) - np.outer(direction, direction)
        matrix_a += projector
        vector_b += projector @ point

    try:
        junction = np.linalg.solve(matrix_a, vector_b)
    except np.linalg.LinAlgError:
        return None
    if not bool(np.isfinite(junction).all()):
        return None
    return junction


def _path_slope(points: np.ndarray) -> float:
    """Direction-agnostic slope between the path endpoints (degrees)."""
    start, end = points[0], points[-1]
    run = float(np.hypot(end[0] - start[0], end[1] - start[1]))
    rise = abs(float(end[2] - start[2]))
    return math.degrees(math.atan2(rise, run))


def _path_masks(contaminated: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Anchor and dip-candidate masks for a traced path.

    Socket and junction endpoints anchor the sag envelope but cannot themselves
    be dip candidates; contaminated slices and their neighbours are excluded
    from both.
    """
    raw = np.asarray(contaminated, dtype=bool)
    dilated = raw.copy()
    dilated[1:] |= raw[:-1]
    dilated[:-1] |= raw[1:]

    anchors = ~dilated
    anchors[0] = True
    anchors[-1] = True
    candidates = anchors.copy()
    candidates[0] = False
    candidates[-1] = False
    return anchors, candidates


def _dip_depth(
    points: np.ndarray, anchors: np.ndarray, candidates: np.ndarray
) -> float | None:
    """Depth (m) of the deepest interior local minimum below both-side maxima.

    Returns ``None`` when the path does not contain enough trustworthy samples
    to evaluate a dip.
    """
    anchor_indices = np.flatnonzero(anchors)
    candidate_indices = np.flatnonzero(candidates)
    if len(anchor_indices) < 2 or len(candidate_indices) < 1:
        return None

    z_anchors = points[anchor_indices, 2]
    left_max = np.maximum.accumulate(z_anchors)
    right_max = np.maximum.accumulate(z_anchors[::-1])[::-1]
    envelope = np.minimum(left_max, right_max)
    depths = envelope - z_anchors

    positions = np.searchsorted(anchor_indices, candidate_indices)
    candidate_depths = depths[positions]
    return max(0.0, float(candidate_depths.max()))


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
    """Render a tilt angle, rounded to two decimals, as a string."""
    return str(round(tilt, 2))


def _format_dip(dip: float | None) -> str:
    """Render a dip depth in metres, rounded to four decimals, as a string."""
    if dip is None:
        return "unmeasurable"
    return str(round(dip, 4))


def _expected_text(settings: TiltOfComponentsSettings) -> str:
    def _format(value: float) -> str:
        return format(value, ".10g")

    if settings.comparison_method == "greater_than_lower":
        return f"less than or equal to {_format(settings.lower_limit)}"
    if settings.comparison_method == "less_than_upper":
        return f"greater than or equal to {_format(settings.upper_limit)}"
    if settings.comparison_method == "exact_value":
        return f"equal to {_format(settings.exact_value)}"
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
    if settings.comparison_method == "exact_value":
        return abs(tilt - settings.exact_value) > tol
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
