from __future__ import annotations

import warnings
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
import trimesh
import trimesh.boolean
from pydantic import Field
from shapely.affinity import affine_transform
from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from rcc4all_runner.nodes.base import ExecutionContext, NodeModel, node
from rcc4all_runner.util.geometry import (
    aabb_overlap,
    cache_mesh,
    ensure_watertight,
    fcl_solid_collision,
    polygons_from_geometry,
    resolve_mesh,
    resolve_side,
    safe_volume,
    triangulate_and_lift,
)
from rcc4all_runner.util.references import (
    EXPR_KIND,
    INTER_OP_PREFIXES,
    split_expr_key,
    split_reference,
)

VOLUME_TOLERANCE = 1e-9
AGGREGATION_REL_TYPES = ("IfcRelAggregates", "IfcRelNests")

# Planar pipeline: coplanarity classification constants (documented in the
# README and pinned by boundary tests).
PLANARITY_TOLERANCE = (
    1e-9  # relative: max per-vertex plane distance vs. the mesh's bbox diagonal
)
PARALLEL_DOT_TOLERANCE = 1.0 - 5e-13  # |n_a . n_b| >= this -> plane angle <= 1e-6 rad
COPLANAR_OFFSET_TOLERANCE = 1e-9  # metres; also scaled by the pair bbox diagonal

# Classification sentinel for genuinely 3D (non-planar) meshes.
VOLUMETRIC: Literal["volumetric"] = "volumetric"

# Sign-canonicalized plane identity: (normal, offset) with the normal's
# largest-magnitude component made positive, so two SVD fits of the same plane
# with opposite normal orientation map to the same signature.
PlaneSignature = tuple[tuple[float, float, float], float]


CollisionMode = Literal[
    "boolean",
    "intersection_mesh",
    "difference_a_mesh",
    "difference_b_mesh",
    "non_overlapping_mesh",
    "union_mesh",
]


class CollisionSettings(NodeModel):
    mode: CollisionMode = Field(
        default="boolean",
        title="Mode",
        description=(
            "'boolean' reports which pairs collide without storing geometry. Every '*_mesh' "
            "mode additionally stores the chosen boolean operation's result for each colliding "
            "pair in the geometry cache under a deterministic key (documented in the README): "
            "'intersection_mesh' (overlap of A and B), 'difference_a_mesh' (A minus B), "
            "'difference_b_mesh' (B minus A), 'non_overlapping_mesh' (both elements outside the "
            "overlap), or 'union_mesh' (A combined with B). A is always the geometry from list A "
            "and B the geometry from list B."
        ),
    )


class CollisionInputs(NodeModel):
    list_a: list[str] | dict[str, str | None] = Field(
        title="List A",
        description=(
            "First list of geometry cache references (`<slug>:expr:<id>`, `gen:<object_id>` "
            "or `inter:<id>`), in the order to test. Bind ifc_element_filter output here. "
            "Also accepts a dict (e.g., geometry_projection's `projected_geometries` output); "
            "in this case, the dict's non-null values (cache keys) are used in insertion order."
        ),
    )
    list_b: list[str] | dict[str, str | None] = Field(
        title="List B",
        description=(
            "Second list of geometry cache references (`<slug>:expr:<id>`, `gen:<object_id>` "
            "or `inter:<id>`) to test the first list against. Mixed-model lists are allowed; "
            "each reference resolves against its own model. Also accepts a dict (e.g., "
            "geometry_projection's `projected_geometries` output); non-null values are used "
            "as cache keys. A dict whose values are all null is treated like an empty List B."
        ),
    )


class CollisionError(NodeModel):
    key_a: str = Field(
        title="Key A", description="Cache key of the first geometry in the failed pair."
    )
    key_b: str = Field(
        title="Key B",
        description="Cache key of the second geometry in the failed pair.",
    )
    error: str = Field(
        title="Error",
        description=(
            "Error reason, e.g. 'non-watertight' or 'boolean failed: ...' in the solid "
            "pipeline, 'not coplanar' or 'planar intersection failed: ...' between planar "
            "meshes, or 'slice failed: ...' when a volumetric mesh could not be sliced on a "
            "planar partner's plane and FCL could not decide either."
        ),
    )


class CollisionResult(NodeModel):
    collisions: dict[str, list[str]] = Field(
        default={},
        title="Collisions",
        description="Grouped by side-A cache key; each value lists the side-B cache keys it collides with. Only colliding pairs are included.",
    )
    errors: list[CollisionError] = Field(
        default=[],
        title="Errors",
        description="Pairs whose collision could not be decided (e.g. non-watertight, boolean failure, non-parallel planes, or a failed slice with FCL unavailable).",
    )
    operation_meshes: dict[str, str | None] = Field(
        default={},
        title="Operation Meshes",
        description=(
            "Only populated in a mesh mode. Maps a pair key '{key_a}__{key_b}' to the "
            "geometry-cache key under which the chosen operation's result was stored: "
            "'inter:<op>_{key_a}_{key_b}', where <op> is 'intersection', 'difference_a', "
            "'difference_b', 'non_overlapping', or 'union' for every pipeline (a '__n' suffix "
            "is appended when the base key is already occupied). A null value signals a "
            "colliding pair without a storable result (FCL-decided, an empty operation result, "
            "or a failed triangulation/boolean). Empty in 'boolean' mode."
        ),
    )


def _is_ancestor_pair(
    key_a: str,
    key_b: str,
    exclusions_by_slug: dict[str, frozenset[tuple[int, int]]],
) -> bool:
    """True if two cache keys are IFC ancestor/descendant express IDs to skip.

    Only ``<slug>:expr:<id>`` keys participate; ``gen:``/``inter:`` keys have no IFC
    aggregation identity and are never excluded. Ancestor exclusion is intra-model:
    keys from different model slugs are never excluded.
    """
    parsed_a = split_expr_key(key_a)
    parsed_b = split_expr_key(key_b)
    if parsed_a is None or parsed_b is None:
        return False
    slug_a, id_a = parsed_a
    slug_b, id_b = parsed_b
    if slug_a != slug_b:
        return False
    exclusions = exclusions_by_slug.get(slug_a)
    if not exclusions:
        return False
    return (min(id_a, id_b), max(id_a, id_b)) in exclusions


def _aggregation_exclusions(ifc_model: Any) -> frozenset[tuple[int, int]]:
    """Ancestor/descendant express-ID pairs (normalized lo, hi) from the IFC model.

    A parent element and its decomposition parts share identity: the parent's
    geometry is the union of (or is synthesized from) its parts, so comparing a
    parent against its own descendants in a collision check is a self-comparison
    and always a false positive. Returns a normalized set of ``(lo, hi)`` express
    IDs covering every ancestor/descendant pair in the aggregation forest built
    from ``IfcRelAggregates`` / ``IfcRelNests``. Returns empty when the model is
    unavailable or not a real IFC model.
    """
    try:
        rels = [
            rel
            for rel_type in AGGREGATION_REL_TYPES
            for rel in ifc_model.by_type(rel_type)
        ]
    except Exception:
        return frozenset()

    parent_children: dict[int, list[int]] = {}
    for rel in rels:
        parent = getattr(rel, "RelatingObject", None)
        parts = getattr(rel, "RelatedObjects", None) or []
        pid = getattr(parent, "id", None) if parent is not None else None
        if pid is None:
            continue
        children = [
            cid() for part in parts if (cid := getattr(part, "id", None)) is not None
        ]
        if children:
            parent_children.setdefault(pid(), []).extend(children)

    exclusions: set[tuple[int, int]] = set()
    for root in parent_children:
        stack = list(parent_children[root])
        seen: set[int] = set()
        while stack:
            node = stack.pop()
            if node in seen:
                continue
            seen.add(node)
            exclusions.add((min(root, node), max(root, node)))
            stack.extend(parent_children.get(node, []))
    return frozenset(exclusions)


def _dedup(keys: list[str]) -> list[str]:
    """Drop duplicate keys, keeping the first occurrence and its order.

    Per-side deduplication before the pair loop makes the tested pairs the
    cartesian product of the deduplicated sides: duplicate list entries or dict
    values can no longer produce duplicate ordered pairs (which used to crash
    key allocation in a mesh mode and duplicate the side-B keys inside a
    collisions group). Reversed pairs remain distinct.
    """
    seen: set[str] = set()
    unique: list[str] = []
    for key in keys:
        if key in seen:
            continue
        seen.add(key)
        unique.append(key)
    return unique


def _allocate_operation_key(context: ExecutionContext, base: str) -> str:
    """Return ``base``, or ``base__1``, ``base__2``, ... when the cache holds it.

    A deterministic operation base key produced earlier in the same workflow
    (or by an earlier collision over the same pair) is never silently reused:
    the next free suffix is assigned instead, so ``cache_mesh`` cannot raise on
    duplicate pairs. Suffixes are run-local, order- and cache-dependent handles.

    The suffix is joined with ``__`` (not ``_``) so it can never be mistaken
    for a digit separator inside an express-id: ``base_1`` would parse as a
    corrupted express id (``int("2_1") == 21``) downstream, whereas ``base__1``
    is stripped by ``expand_reference`` before the pair split.
    """
    cache = context.geometry_cache or {}
    key = base
    counter = 1
    while key in cache:
        key = f"{base}__{counter}"
        counter += 1
    return key


def _operation_for_mode(mode: CollisionMode) -> str | None:
    """Operation name for a settings mode, or ``None`` in ``boolean`` mode."""
    if mode == "boolean":
        return None
    return mode.removesuffix("_mesh")


def _store_operation(
    context: ExecutionContext,
    operation: str | None,
    key_a: str,
    key_b: str,
    operation_mesh: trimesh.Trimesh | None,
    collisions: dict[str, list[str]],
    operation_meshes: dict[str, str | None],
) -> None:
    """Record one colliding pair and, in a mesh mode, its operation result.

    All pipelines share this path, so every stored operation mesh lives under
    the same unified ``inter:<op>_...`` key namespace. ``operation`` is ``None``
    in ``boolean`` mode (collision reported, nothing stored). A null value
    records a collision without a storable result.
    """
    collisions.setdefault(key_a, []).append(key_b)
    if operation is None:
        return
    if operation_mesh is None:
        operation_meshes[f"{key_a}__{key_b}"] = None
        return
    base = f"{INTER_OP_PREFIXES[operation]}{key_a}_{key_b}"
    operation_key = _allocate_operation_key(context, base)
    cache_mesh(context, operation_mesh, key=operation_key)
    operation_meshes[f"{key_a}__{key_b}"] = operation_key


def _lift_to_frame(
    geometry: BaseGeometry | None,
    origin: np.ndarray,
    basis_u: np.ndarray,
    basis_v: np.ndarray,
) -> trimesh.Trimesh | None:
    """Triangulate a 2D geometry and lift it onto a plane frame."""
    if geometry is None:
        return None
    return triangulate_and_lift(
        polygons_from_geometry(geometry),
        origin=origin,
        basis_u=basis_u,
        basis_v=basis_v,
    )


def _planar_operation(
    operation: str, poly_a: BaseGeometry, poly_b: BaseGeometry
) -> BaseGeometry | None:
    """Apply a 2D boolean operation in ``(poly_a, poly_b)`` order.

    Returns ``None`` when the operation fails or its result is empty/zero-area.
    """
    try:
        if operation == "intersection":
            result = poly_a.intersection(poly_b)
        elif operation == "difference_a":
            result = poly_a.difference(poly_b)
        elif operation == "difference_b":
            result = poly_b.difference(poly_a)
        elif operation == "non_overlapping":
            result = poly_a.symmetric_difference(poly_b)
        elif operation == "union":
            result = poly_a.union(poly_b)
        else:
            return None
    except Exception:
        return None
    if result.is_empty or result.area <= 0.0:
        return None
    return result


def _is_positive_solid(mesh: trimesh.Trimesh | None) -> bool:
    """True when ``mesh`` has faces and positive volume (quiet empty meshes)."""
    return (
        mesh is not None
        and len(mesh.faces) > 0
        and safe_volume(mesh) > VOLUME_TOLERANCE
    )


def _run_solid_boolean(
    operation: Literal["intersection", "difference", "union"],
    operands: list[trimesh.Trimesh],
) -> trimesh.Trimesh | None:
    """Run one trimesh manifold boolean on solids; None on failure/empty."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            if operation == "intersection":
                result = trimesh.boolean.intersection(
                    operands, engine="manifold", check_volume=False
                )
            elif operation == "difference":
                result = trimesh.boolean.difference(
                    operands, engine="manifold", check_volume=False
                )
            else:
                result = trimesh.boolean.union(
                    operands, engine="manifold", check_volume=False
                )
    except Exception:
        return None
    return result if _is_positive_solid(result) else None


def _solid_operation(
    operation: str,
    repaired_a: trimesh.Trimesh,
    repaired_b: trimesh.Trimesh,
) -> trimesh.Trimesh | None:
    """Compute the chosen solid boolean operation on two repaired meshes.

    A is ``repaired_a`` and B is ``repaired_b``. ``non_overlapping`` is the
    union of the two differences; an empty difference (contained pair) is
    skipped, and both empty (geometrically identical meshes) yields None.
    """
    if operation == "intersection":
        return _run_solid_boolean("intersection", [repaired_a, repaired_b])
    if operation == "difference_a":
        return _run_solid_boolean("difference", [repaired_a, repaired_b])
    if operation == "difference_b":
        return _run_solid_boolean("difference", [repaired_b, repaired_a])
    if operation == "union":
        return _run_solid_boolean("union", [repaired_a, repaired_b])
    if operation == "non_overlapping":
        difference_a = _run_solid_boolean("difference", [repaired_a, repaired_b])
        difference_b = _run_solid_boolean("difference", [repaired_b, repaired_a])
        if difference_a is None:
            return difference_b
        if difference_b is None:
            return difference_a
        return _run_solid_boolean("union", [difference_a, difference_b])
    return None


@dataclass(frozen=True)
class _PlanarMesh:
    """Planar classification of one unique input mesh.

    The polygon is the mesh's unioned 2D footprint expressed in the mesh's own
    plane frame (``origin`` plus the orthonormal ``basis_u``/``basis_v``), so
    the N x M pair loop only re-expresses cached polygons and intersects them.
    """

    origin: np.ndarray
    normal: np.ndarray
    offset: float
    basis_u: np.ndarray
    basis_v: np.ndarray
    bounds: np.ndarray
    polygon: BaseGeometry


@dataclass(frozen=True)
class _CrossSection:
    """Filled cross-section polygons of one volumetric mesh on one plane.

    The polygons are expressed in the plane's canonical frame - origin at the
    plane point closest to the world origin, orthonormal basis from
    ``_plane_basis`` - so one cached section serves every planar partner fitted
    to the same plane, whatever its own frame is. The section is filled by
    slicing the mesh in both the +normal and -normal directions and unioning the
    positive-area polygons, so tangency from either side is captured.
    ``polygons`` is empty when the mesh lies entirely on one side of the plane
    (no cross-section).
    """

    origin: np.ndarray
    basis_u: np.ndarray
    basis_v: np.ndarray
    polygons: list[Polygon]


def _plane_basis(normal: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Deterministic in-plane orthonormal basis ``(u, v)`` with u x v = normal."""
    axis = np.zeros(3)
    axis[int(np.argmin(np.abs(normal)))] = 1.0
    basis_u = np.cross(axis, normal)
    basis_u = basis_u / np.linalg.norm(basis_u)
    basis_v = np.cross(normal, basis_u)
    return basis_u, basis_v


def _classify_mesh(mesh: trimesh.Trimesh) -> _PlanarMesh | Literal["volumetric"] | None:
    """Classify one mesh for automatic per-pair pipeline resolution.

    Fits the best-fit plane through the vertex centroid via SVD. Returns the
    mesh's plane frame plus its unioned 2D footprint polygon for planar meshes,
    ``VOLUMETRIC`` for genuinely 3D meshes, or ``None`` for degenerate inputs
    (empty, point-like, line-like, or zero-area footprint) which can never
    produce positive-area overlap and are skipped silently.
    """
    vertices = np.asarray(mesh.vertices, dtype=np.float64)
    if len(vertices) < 3 or len(mesh.faces) == 0:
        return None
    bounds = np.asarray(mesh.bounds, dtype=np.float64)
    diagonal = float(np.linalg.norm(bounds[1] - bounds[0]))
    if diagonal <= 0.0:
        return None

    origin = vertices.mean(axis=0)
    _, singular_values, vh = np.linalg.svd(vertices - origin, full_matrices=False)
    # Singular values descend: the first two measure the in-plane spread, the
    # third the off-plane spread around the best-fit plane.
    if singular_values[1] <= PLANARITY_TOLERANCE * diagonal:
        return None  # point-like or line-like vertex cloud: never colliding
    # Classify by a max per-vertex distance to the best-fit plane rather than
    # SVD's energy-like third singular value: the latter grows with vertex
    # count, so a dense near-planar mesh could read as volumetric. The max is
    # vertex-count invariant and matches the README planarity spec.
    normal = np.asarray(vh[2], dtype=np.float64)
    max_off_plane = float(np.max(np.abs((vertices - origin) @ normal)))
    if max_off_plane > PLANARITY_TOLERANCE * diagonal:
        return VOLUMETRIC  # genuinely 3D mesh
    basis_u, basis_v = _plane_basis(normal)
    plane_xy = np.column_stack(
        [(vertices - origin) @ basis_u, (vertices - origin) @ basis_v]
    )

    triangles: list[Polygon] = []
    for face in mesh.faces:
        p0, p1, p2 = plane_xy[face]
        doubled_area = (p1[0] - p0[0]) * (p2[1] - p0[1]) - (p1[1] - p0[1]) * (
            p2[0] - p0[0]
        )
        if doubled_area != 0.0:
            triangles.append(Polygon(plane_xy[face]))
    if not triangles:
        return None

    polygon = unary_union(triangles)
    if polygon.is_empty or polygon.area <= 0.0:
        return None
    return _PlanarMesh(
        origin=origin,
        normal=normal,
        offset=float(np.dot(normal, origin)),
        basis_u=basis_u,
        basis_v=basis_v,
        bounds=bounds,
        polygon=polygon,
    )


def _plane_relation(
    normal_a: np.ndarray,
    origin_a: np.ndarray,
    normal_b: np.ndarray,
    origin_b: np.ndarray,
    pair_diagonal: float,
) -> Literal["coplanar", "parallel_distinct", "not_parallel"]:
    """Classify the plane relation of two planar meshes after the AABB prefilter.

    - 'not_parallel': plane angle above 1e-6 rad (|dot| < 1 - 5e-13) -
      genuinely unsupported, reported as a per-pair 'not coplanar' error.
    - 'parallel_distinct': parallel planes further apart than
      max(1e-9 m, 1e-9 x pair bbox diagonal) - non-colliding, no error.
    - 'coplanar': everything else; the footprints are intersected in 2D.

    The separation is measured by ``|dot(normal_a, origin_b - origin_a)|`` — the
    signed distance between the two plane points along the shared normal. This
    is translation-invariant (offsets ``dot(normal, origin)`` shift with the
    world origin, so georeferenced models with large coordinates broke the
    former ``|offset_a - sign * offset_b|`` test). The residual limitation is
    that it is not rotation-invariant: two planes within the 1e-6 rad parallel
    threshold whose plane points are far apart in-plane can still read as
    further than the tolerance.
    """
    dot = float(np.dot(normal_a, normal_b))
    if abs(dot) < PARALLEL_DOT_TOLERANCE:
        return "not_parallel"
    tolerance = max(
        COPLANAR_OFFSET_TOLERANCE, COPLANAR_OFFSET_TOLERANCE * pair_diagonal
    )
    origin_a = np.asarray(origin_a, dtype=np.float64)
    origin_b = np.asarray(origin_b, dtype=np.float64)
    if abs(float(np.dot(normal_a, origin_b - origin_a))) > tolerance:
        return "parallel_distinct"
    return "coplanar"


def _pair_tolerance(bounds_a: np.ndarray, bounds_b: np.ndarray) -> float:
    """Scale-aware coplanarity tolerance from two meshes' combined bounds.

    Uses the same ``max(COPLANAR_OFFSET_TOLERANCE, COPLANAR_OFFSET_TOLERANCE *
    diagonal)`` rule as :func:`_plane_relation`, so the AABB prefilter and the
    plane-relation check agree: a georeferenced pair whose diagonal is 100 m
    gets a 1e-7 tolerance instead of a fixed 1e-9, which would otherwise still
    drop footprints the plane-relation test accepts as coplanar.
    """
    lo = np.minimum(bounds_a[0], bounds_b[0])
    hi = np.maximum(bounds_a[1], bounds_b[1])
    diagonal = float(np.linalg.norm(hi - lo))
    return max(COPLANAR_OFFSET_TOLERANCE, COPLANAR_OFFSET_TOLERANCE * diagonal)


def _frame_transform(
    origin_a: np.ndarray,
    basis_u_a: np.ndarray,
    basis_v_a: np.ndarray,
    origin_b: np.ndarray,
    basis_u_b: np.ndarray,
    basis_v_b: np.ndarray,
) -> list[float]:
    """Shapely affine matrix expressing B's frame coordinates in A's frame.

    Both frames must be orthonormal coordinates on the same plane, so the map
    is the rigid in-plane transform between them (a rotation plus translation,
    or a reflection when the frames' normals have opposite orientation -
    Shapely handles both).
    """
    offset = np.asarray(origin_b, dtype=np.float64) - np.asarray(
        origin_a, dtype=np.float64
    )
    u_a = np.asarray(basis_u_a, dtype=np.float64)
    v_a = np.asarray(basis_v_a, dtype=np.float64)
    u_b = np.asarray(basis_u_b, dtype=np.float64)
    v_b = np.asarray(basis_v_b, dtype=np.float64)
    return [
        float(np.dot(u_b, u_a)),
        float(np.dot(v_b, u_a)),
        float(np.dot(u_b, v_a)),
        float(np.dot(v_b, v_a)),
        float(np.dot(offset, u_a)),
        float(np.dot(offset, v_a)),
    ]


def _pair_frame_transform(a: _PlanarMesh, b: _PlanarMesh) -> list[float]:
    """Shapely affine matrix expressing B's frame coordinates in A's frame."""
    return _frame_transform(
        a.origin, a.basis_u, a.basis_v, b.origin, b.basis_u, b.basis_v
    )


def _canonical_plane(normal: np.ndarray, offset: float) -> PlaneSignature:
    """Sign-canonicalized plane signature: (normal, offset) with the normal's
    largest-magnitude component made positive, so two SVD fits of the same
    plane with opposite normal orientation map to the same signature."""
    canonical = np.asarray(normal, dtype=np.float64)
    if canonical[int(np.argmax(np.abs(canonical)))] < 0.0:
        canonical = -canonical
        offset = -offset
    return (
        (float(canonical[0]), float(canonical[1]), float(canonical[2])),
        float(offset),
    )


def _cross_section(
    key: str,
    mesh: trimesh.Trimesh,
    plane: _PlanarMesh,
    repair_cache: dict[str, trimesh.Trimesh | None],
    slice_cache: dict[tuple[str, PlaneSignature], _CrossSection],
) -> tuple[_CrossSection | None, str | None]:
    """Filled cross-section of a volumetric mesh on a planar partner's plane.

    Repairs the volumetric mesh to watertight once per key (open meshes yield
    empty cross-sections) and slices it once per (mesh, plane): every planar
    partner fitted to the same plane shares the cached canonical section.

    Returns the section - ``polygons`` empty when the mesh lies entirely on one
    side of the plane, which is no collision - or an error message when repair
    or slicing failed (the caller falls back to FCL for that pair).
    """
    if key not in repair_cache:
        repaired, _repair_error = ensure_watertight(mesh)
        repair_cache[key] = repaired
    volumetric = repair_cache[key]
    if volumetric is None:
        return None, "slice failed: non-watertight"

    plane_signature = _canonical_plane(plane.normal, plane.offset)
    cached = slice_cache.get((key, plane_signature))
    if cached is not None:
        return cached, None

    # Canonical frame of the plane: the plane point closest to the world origin
    # plus a deterministic orthonormal basis; identical for every partner
    # fitted to this plane, and the same geometric plane as the partner's own.
    normal = np.asarray(plane_signature[0], dtype=np.float64)
    origin = normal * plane_signature[1]
    basis_u, basis_v = _plane_basis(normal)

    to_2d = np.eye(4)
    to_2d[0, :3] = basis_u
    to_2d[1, :3] = basis_v
    to_2d[2, :3] = normal
    to_2d[0, 3] = -float(np.dot(origin, basis_u))
    to_2d[1, 3] = -float(np.dot(origin, basis_v))
    to_2d[2, 3] = -float(np.dot(origin, normal))

    try:
        # Slicing once with a single normal is not enough: trimesh emits a
        # tangent face only when the material lies on that side of the plane, so
        # a mesh that crosses the plane in one region *and* has a separate leg
        # tangent from the opposite side would have that leg silently missing.
        # Slice both the +normal and -normal directions (same origin and the
        # same canonical to_2D frame, so the results share 2D coordinates) and
        # collect every positive-area polygon. A direction returning None, or a
        # section whose polygons are all zero-area/open, contributes nothing; a
        # mesh strictly on one side of the plane yields an empty polygon list.
        polygons: list[Polygon] = []
        for direction in (normal, -normal):
            section = volumetric.section(plane_origin=origin, plane_normal=direction)
            if section is None:
                continue
            path_2d, _to_3d = section.to_2D(to_2D=to_2d, check=False)
            polygons.extend(
                polygon for polygon in path_2d.polygons_full if polygon.area > 0.0
            )
        result = _CrossSection(origin, basis_u, basis_v, polygons)
    except Exception as exc:
        return None, f"slice failed: {exc}"

    slice_cache[(key, plane_signature)] = result
    return result, None


def _resolve_sliced_pair(
    volumetric_key: str,
    volumetric_mesh: trimesh.Trimesh,
    planar: _PlanarMesh,
    planar_mesh: trimesh.Trimesh,
    operation: str | None,
    a_is_planar: bool,
    repair_cache: dict[str, trimesh.Trimesh | None],
    slice_cache: dict[tuple[str, PlaneSignature], _CrossSection],
) -> tuple[bool, str | None, trimesh.Trimesh | None]:
    """Resolve one volumetric x planar pair by slicing on the planar plane.

    Returns ``(collided, error, operation_mesh)``; at most one of
    collided/error is set. Detection is intersection-based: the pair collides
    when the volumetric mesh's cross-section and the planar footprint overlap
    with positive area. Only after that decision is the chosen 2D operation
    computed (pair-order rule: side A is the key from ``list_a``, which may be
    the planar or the volumetric side), triangulated in the planar side's frame.
    Slice differences are therefore 2D operations on the shared plane, not 3D
    differences.

    When the volumetric mesh cannot be repaired watertight or the slice fails,
    the pair mirrors the solid pipeline's layered fallback and FCL decides on
    the raw meshes (collision reported, no storable mesh).
    """
    section, slice_error = _cross_section(
        volumetric_key, volumetric_mesh, planar, repair_cache, slice_cache
    )
    if slice_error is not None:
        fcl_result = fcl_solid_collision(volumetric_mesh, planar_mesh)
        if fcl_result is True:
            return True, None, None
        if fcl_result is None:
            return False, slice_error, None
        return False, None, None

    assert section is not None  # slice_error None guarantees a section
    if not section.polygons:
        return False, None, None  # mesh entirely on one side of the plane

    # Express the canonical cross-section in the planar side's frame and
    # intersect it with the partner's footprint polygon.
    transform = _frame_transform(
        planar.origin,
        planar.basis_u,
        planar.basis_v,
        section.origin,
        section.basis_u,
        section.basis_v,
    )
    cross = unary_union(
        [affine_transform(polygon, transform) for polygon in section.polygons]
    )
    try:
        overlap = planar.polygon.intersection(cross)
    except Exception as exc:
        return False, f"planar intersection failed: {exc}", None

    if overlap.is_empty or overlap.area <= 0.0:
        return False, None, None  # edge-only or point-only contact

    if operation is None:
        return True, None, None

    # Pair-order rule: A is the key from list_a (planar or volumetric side).
    if a_is_planar:
        poly_a, poly_b = planar.polygon, cross
    else:
        poly_a, poly_b = cross, planar.polygon
    operation_geometry = (
        overlap
        if operation == "intersection"
        else _planar_operation(operation, poly_a, poly_b)
    )
    operation_mesh = _lift_to_frame(
        operation_geometry,
        planar.origin,
        planar.basis_u,
        planar.basis_v,
    )
    return True, None, operation_mesh


@node()
async def collision(
    settings: CollisionSettings,
    inputs: CollisionInputs,
    context: ExecutionContext,
) -> CollisionResult:
    keys_a = _dedup(resolve_side(context, refs=inputs.list_a))
    keys_b = _dedup(resolve_side(context, refs=inputs.list_b))

    # Ancestor exclusion is intra-model: derive the model slugs actually present
    # in the reference lists and gather aggregation exclusions for each. gen:/
    # inter: keys carry no model slug, so they contribute nothing here.
    slugs: set[str] = set()
    for key in (*keys_a, *keys_b):
        try:
            slug, kind, _value = split_reference(key)
        except ValueError:
            continue
        if kind == EXPR_KIND:
            slugs.add(slug)
    exclusions_by_slug: dict[str, frozenset[tuple[int, int]]] = {}
    for slug in slugs:
        try:
            model = context.resolve_model(slug)
        except ValueError:
            model = None
        exclusions_by_slug[slug] = (
            _aggregation_exclusions(model) if model is not None else frozenset()
        )

    # Automatic per-pair resolution: classify every unique mesh once, before
    # the pair loop - planar (with plane frame and footprint polygon),
    # volumetric, or degenerate (absent from both maps: never colliding,
    # skipped silently).
    planar_meshes: dict[str, _PlanarMesh] = {}
    volumetric_keys: set[str] = set()
    classified: set[str] = set()
    for key in (*keys_a, *keys_b):
        if key in classified:
            continue
        classified.add(key)
        info = _classify_mesh(resolve_mesh(context, key))
        if isinstance(info, _PlanarMesh):
            planar_meshes[key] = info
        elif info == VOLUMETRIC:
            volumetric_keys.add(key)

    collisions: dict[str, list[str]] = {}
    errors: list[CollisionError] = []
    operation_meshes: dict[str, str | None] = {}
    operation = _operation_for_mode(settings.mode)

    # Slice machinery caches: watertight repair once per volumetric key,
    # cross-section once per (mesh, plane).
    repair_cache: dict[str, trimesh.Trimesh | None] = {}
    slice_cache: dict[tuple[str, PlaneSignature], _CrossSection] = {}

    for key_a in keys_a:
        for key_b in keys_b:
            if key_a == key_b:
                continue
            if _is_ancestor_pair(key_a, key_b, exclusions_by_slug):
                continue

            info_a = planar_meshes.get(key_a)
            info_b = planar_meshes.get(key_b)
            if (info_a is None and key_a not in volumetric_keys) or (
                info_b is None and key_b not in volumetric_keys
            ):
                # Degenerate input (empty, line-like, zero-area footprint):
                # never colliding, skipped silently in every pipeline.
                continue

            mesh_a = resolve_mesh(context, key_a)
            mesh_b = resolve_mesh(context, key_b)

            if not aabb_overlap(
                mesh_a,
                mesh_b,
                tolerance=_pair_tolerance(mesh_a.bounds, mesh_b.bounds),
            ):
                continue

            if info_a is not None and info_b is not None:
                # Planar x planar: coplanar 2D footprint intersection.
                pair_diagonal = float(
                    np.linalg.norm(
                        np.maximum(info_a.bounds[1], info_b.bounds[1])
                        - np.minimum(info_a.bounds[0], info_b.bounds[0])
                    )
                )
                relation = _plane_relation(
                    info_a.normal,
                    info_a.origin,
                    info_b.normal,
                    info_b.origin,
                    pair_diagonal,
                )
                if relation == "not_parallel":
                    errors.append(
                        CollisionError(key_a=key_a, key_b=key_b, error="not coplanar")
                    )
                    continue
                if relation == "parallel_distinct":
                    # Parallel planes that only the prefilter tolerance let
                    # through: non-colliding, no error.
                    continue

                polygon_b = affine_transform(
                    info_b.polygon, _pair_frame_transform(info_a, info_b)
                )
                try:
                    overlap = info_a.polygon.intersection(polygon_b)
                except Exception as exc:
                    errors.append(
                        CollisionError(
                            key_a=key_a,
                            key_b=key_b,
                            error=f"planar intersection failed: {exc}",
                        )
                    )
                    continue

                if overlap.is_empty or overlap.area <= 0.0:
                    # Point-only or edge-only contact.
                    continue

                operation_mesh = None
                if operation is not None:
                    operation_geometry = (
                        overlap
                        if operation == "intersection"
                        else _planar_operation(operation, info_a.polygon, polygon_b)
                    )
                    operation_mesh = _lift_to_frame(
                        operation_geometry,
                        info_a.origin,
                        info_a.basis_u,
                        info_a.basis_v,
                    )
                _store_operation(
                    context,
                    operation,
                    key_a,
                    key_b,
                    operation_mesh,
                    collisions,
                    operation_meshes,
                )
                continue

            if info_a is not None or info_b is not None:
                # Volumetric x planar (either order): slice the volumetric
                # mesh on the planar side's plane. Exactly one side is planar
                # here (both-planar and both-volumetric pairs were handled
                # above).
                if info_a is not None:
                    planar, planar_mesh = info_a, mesh_a
                    volumetric_key, volumetric_mesh = key_b, mesh_b
                    a_is_planar = True
                else:
                    assert info_b is not None  # exactly one side is planar
                    planar, planar_mesh = info_b, mesh_b
                    volumetric_key, volumetric_mesh = key_a, mesh_a
                    a_is_planar = False
                collided, slice_error, operation_mesh = _resolve_sliced_pair(
                    volumetric_key,
                    volumetric_mesh,
                    planar,
                    planar_mesh,
                    operation,
                    a_is_planar,
                    repair_cache,
                    slice_cache,
                )
                if slice_error is not None:
                    errors.append(
                        CollisionError(key_a=key_a, key_b=key_b, error=slice_error)
                    )
                    continue
                if collided:
                    _store_operation(
                        context,
                        operation,
                        key_a,
                        key_b,
                        operation_mesh,
                        collisions,
                        operation_meshes,
                    )
                continue

            # Volumetric x volumetric: solid pipeline.
            repaired_a, _error_a = ensure_watertight(mesh_a)
            repaired_b, _error_b = ensure_watertight(mesh_b)

            boolean_error: str | None = None
            result: trimesh.Trimesh | None = None
            if repaired_a is None or repaired_b is None:
                boolean_error = "non-watertight"
            else:
                try:
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore")
                        result = trimesh.boolean.intersection(
                            [repaired_a, repaired_b],
                            engine="manifold",
                            check_volume=False,
                        )
                except Exception as exc:
                    boolean_error = f"boolean failed: {exc}"

            if boolean_error is not None:
                fcl_result = fcl_solid_collision(mesh_a, mesh_b)
                if fcl_result is True:
                    _store_operation(
                        context,
                        operation,
                        key_a,
                        key_b,
                        None,
                        collisions,
                        operation_meshes,
                    )
                elif fcl_result is None:
                    errors.append(
                        CollisionError(key_a=key_a, key_b=key_b, error=boolean_error)
                    )
                continue

            if not _is_positive_solid(result):
                continue
            assert repaired_a is not None and repaired_b is not None
            operation_mesh = None
            if operation is not None:
                operation_mesh = (
                    result
                    if operation == "intersection"
                    else _solid_operation(operation, repaired_a, repaired_b)
                )
            _store_operation(
                context,
                operation,
                key_a,
                key_b,
                operation_mesh,
                collisions,
                operation_meshes,
            )

    return CollisionResult(
        collisions=collisions,
        errors=errors,
        operation_meshes=operation_meshes,
    )
