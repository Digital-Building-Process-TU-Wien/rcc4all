"""Pipe-fitting path tracing for the tilt_of_components node.

This module is geometry-only: it finds sockets in an open fitting mesh, traces
the pipe axis between sockets (or from each socket to a junction), and measures
slope and sag for each traced path. The node converts those measurements into
checks and owns all limit/tolerance and helper-geometry behavior.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from typing import cast

import numpy as np
import trimesh

# Minimum eigenvalue ratio (lambda1/lambda2) of the area-weighted surface
# covariance for an axis to count as measurable. Shared with the node's 1D
# principal-axis measurement, which imports this constant.
MIN_AXIS_EIGENVALUE_RATIO = 5.0
# Minimum singular-value ratio (sigma1/sigma2) of traced arm points for
# least-squares junction estimation.
_ARM_AXIS_SINGULAR_VALUE_RATIO = 5.0
_MAX_JUNCTION_CONDITION_NUMBER = 1e6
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
# A boundary loop counts as a socket mouth only if it is nearly planar relative
# to its radius.
_LOOP_PLANARITY_MAX = 0.2
# Socket-cluster matching tolerances, expressed as fractions of the larger loop
# radius unless noted otherwise.
_SOCKET_NORMAL_TOLERANCE_DEGREES = 20.0
_SOCKET_PLANE_DISTANCE_FACTOR = 0.25
_SOCKET_NESTED_MARGIN_FACTOR = 0.25
_SOCKET_COINCIDENT_FACTOR = 0.1
# Maximum radius ratio between the trace head and a candidate end socket.
_SOCKET_RADIUS_RATIO_MAX = 4.0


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


@dataclass(frozen=True)
class FittingPath:
    """One traced fitting path with raw slope and sag measurements."""

    points: np.ndarray
    slope_deg: float
    dip_m: float | None


def measure_fitting_paths(mesh: trimesh.Trimesh) -> list[FittingPath] | None:
    """Trace and measure every path of a fitting, or ``None`` if unmeasurable.

    A two-socket fitting yields one socket-to-socket path. Fittings with more
    sockets yield one socket-to-junction arm per socket.
    """
    sockets = _detect_sockets(mesh)
    if sockets is None or len(sockets) < 2:
        return None

    if len(sockets) == 2:
        arms = _trace_two_socket_path(mesh, sockets)
    else:
        arms = _trace_junction_arms(mesh, sockets)
    if arms is None:
        return None

    paths: list[FittingPath] = []
    for arm in arms:
        anchors, candidates = _path_masks(arm.contaminated)
        paths.append(
            FittingPath(
                points=arm.points,
                slope_deg=_path_slope(arm.points),
                dip_m=_dip_depth(arm.points, anchors, candidates),
            )
        )
    return paths


def _trace_two_socket_path(
    mesh: trimesh.Trimesh, sockets: list[_Socket]
) -> list[_ArmPath] | None:
    """Trace the single path between the two sockets of a simple fitting."""
    paths_by_pair: dict[tuple[int, int], _TracedPath] = {}
    for socket in sockets:
        path = _trace_from_socket(mesh, socket, sockets, stop_at_contamination=False)
        end = path.end_socket if path is not None else None
        if path is None or end is None:
            # One completed socket-to-socket trace is sufficient; a failed
            # reverse trace does not invalidate a path already traced.
            continue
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
    # Weld duplicate vertex positions first: with unmerged vertices at a seam,
    # `outline()` splits one mouth into open half-paths that would be read as
    # separate sockets. Boundary detection only; tracing uses the original.
    try:
        merged = mesh.copy()
        merged.merge_vertices()
        if len(merged.faces) > 0:
            mesh = merged
    except Exception:
        pass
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
    if planarity > _LOOP_PLANARITY_MAX:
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
    if centroid_distance > _FITTING_SOCKET_CLUSTER_FACTOR * max_radius:
        return False
    if float(abs(np.dot(loop.normal, cluster_normal))) < math.cos(
        math.radians(_SOCKET_NORMAL_TOLERANCE_DEGREES)
    ):
        return False
    plane_distance = float(
        abs(np.dot(loop.centroid - cluster_centroid, cluster_normal))
    )
    if plane_distance > _SOCKET_PLANE_DISTANCE_FACTOR * max_radius:
        return False

    nested = centroid_distance + min(cluster_radius, loop.radius) <= (
        max_radius + _SOCKET_NESTED_MARGIN_FACTOR * max_radius
    )
    coincident = centroid_distance <= _SOCKET_COINCIDENT_FACTOR * max_radius
    return nested or coincident


def _cluster_normal(cluster: list[_Loop]) -> np.ndarray:
    """Area-weighted mean normal of a loop cluster, as a unit vector.

    Loop normals come from an SVD whose sign is arbitrary, so each loop's
    normal is oriented against the first loop's normal before weighting;
    otherwise inner/outer rings with opposing signs would partially cancel.
    """
    reference = cluster[0].normal
    weighted = np.asarray(
        [
            loop.normal * loop.area
            if float(np.dot(loop.normal, reference)) >= 0.0
            else -loop.normal * loop.area
            for loop in cluster
        ]
    ).sum(axis=0)
    return weighted / max(float(np.linalg.norm(weighted)), 1e-12)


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
            cluster_normal = _cluster_normal(cluster)
            if _same_socket(info, cluster_centroid, cluster_radius, cluster_normal):
                distance = float(np.linalg.norm(info.centroid - cluster_centroid))
                if distance < best_distance:
                    best_distance = distance
                    best_cluster = cluster
        if best_cluster is None:
            clusters.append([info])
        else:
            best_cluster.append(info)

    prepared: list[tuple[np.ndarray, float, np.ndarray]] = []
    for cluster in clusters:
        areas = np.asarray([loop.area for loop in cluster], dtype=np.float64)
        if float(areas.sum()) <= 0:
            return None
        centroid = np.average(
            np.asarray([loop.centroid for loop in cluster]), axis=0, weights=areas
        )
        radius = max(loop.radius for loop in cluster)
        normal = _cluster_normal(cluster)
        if (
            not bool(np.isfinite(normal).all())
            or float(np.linalg.norm(normal)) <= 1e-12
        ):
            return None
        prepared.append((centroid, radius, normal))

    prepared.sort(key=lambda item: tuple(float(v) for v in item[0]))
    return [
        _Socket(index=index, centroid=centroid, radius=radius, normal=normal)
        for index, (centroid, radius, normal) in enumerate(prepared)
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
    step = min(
        _FITTING_STEP_RADIUS_FACTOR * radius,
        _FITTING_STEP_RADIUS_FACTOR * nearest_distance,
    )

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
        step = min(
            _FITTING_STEP_RADIUS_FACTOR * socket.radius,
            _FITTING_STEP_RADIUS_FACTOR * radius,
            _FITTING_STEP_RADIUS_FACTOR * nearest_distance,
        )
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
        if (
            max(radius, socket.radius) / min(radius, socket.radius)
            > _SOCKET_RADIUS_RATIO_MAX
        ):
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
    if ratio < _ARM_AXIS_SINGULAR_VALUE_RATIO:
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

    if float(np.linalg.cond(matrix_a)) > _MAX_JUNCTION_CONDITION_NUMBER:
        return None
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
