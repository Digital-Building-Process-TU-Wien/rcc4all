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
    triangulate_and_lift,
)
from rcc4all_runner.util.references import EXPR_KIND, split_expr_key, split_reference

VOLUME_TOLERANCE = 1e-9
AGGREGATION_REL_TYPES = ("IfcRelAggregates", "IfcRelNests")

# Planar collision domain: coplanarity classification constants (documented in
# the README and pinned by boundary tests).
PLANARITY_TOLERANCE = (
    1e-9  # relative: SVD off-plane spread vs. the mesh's bbox diagonal
)
PARALLEL_DOT_TOLERANCE = 1.0 - 5e-13  # |n_a · n_b| ≥ this → plane angle ≤ 1e-6 rad
COPLANAR_OFFSET_TOLERANCE = 1e-9  # metres; also scaled by the pair bbox diagonal


class CollisionSettings(NodeModel):
    mode: Literal["boolean", "intersection_mesh"] = Field(
        default="boolean",
        title="Mode",
        description=(
            "'boolean' reports which pairs collide without storing intersection geometry. "
            "'intersection_mesh' additionally stores each collision's intersection mesh in the "
            "geometry cache under a deterministic key (documented in the README)."
        ),
    )
    collision_domain: Literal["solid", "planar"] = Field(
        default="solid",
        title="Collision Domain",
        description=(
            "'solid' (default) detects volumetric clashes: watertight repair, positive-volume "
            "boolean intersection, and an FCL fallback for non-repairable meshes. 'planar' "
            "detects coplanar 2D overlap (e.g. between geometry_projection footprints): "
            "positive-area polygon overlap counts as a collision. Footprint overlap therefore "
            "requires 'planar'; solid mode reports flat footprints only via the FCL fallback."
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
            "domain, or 'not coplanar' / 'planar intersection failed: ...' in the planar "
            "domain."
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
        description="Pairs whose collision could not be decided (e.g. non-watertight, boolean failure, or non-parallel planes in the planar domain).",
    )
    intersection_meshes: dict[str, str | None] = Field(
        default={},
        title="Intersection Meshes",
        description=(
            "Only populated in 'intersection_mesh' mode. Maps a pair key "
            "'{key_a}__{key_b}' to the geometry-cache key under which the intersection mesh "
            "was stored: 'inter:intersection_{key_a}_{key_b}' in the solid domain, "
            "'inter:planar_intersection_{key_a}_{key_b}' in the planar domain (a '_n' suffix "
            "is appended when the base key is already occupied). A null value signals a "
            "collision decided without a storable mesh (FCL-decided in the solid domain, or a "
            "failed planar triangulation). Empty in 'boolean' mode."
        ),
    )


def _is_ancestor_pair(
    key_a: str,
    key_b: str,
    exclusions_by_slug: dict[str, frozenset[tuple[int, int]]],
) -> bool:
    """True if two cache keys are IFC ancestor/descendant express IDs to skip.

    Only `<slug>:expr:<id>` keys participate; ``gen:``/``inter:`` keys have no IFC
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
    IDs covering every ancestor↔descendant pair in the aggregation forest built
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
    key allocation in 'intersection_mesh' mode and duplicate the side-B keys
    inside a collisions group). Reversed pairs remain distinct.
    """
    seen: set[str] = set()
    unique: list[str] = []
    for key in keys:
        if key in seen:
            continue
        seen.add(key)
        unique.append(key)
    return unique


def _allocate_intersection_key(context: ExecutionContext, base: str) -> str:
    """Return ``base``, or ``base_1``, ``base_2``, … when the cache holds it.

    A deterministic intersection base key produced earlier in the same workflow
    (or by an earlier collision over the same pair) is never silently reused:
    the next free suffix is assigned instead, so ``cache_mesh`` cannot raise on
    duplicate pairs. Suffixes are run-local, order- and cache-dependent handles.
    """
    cache = context.geometry_cache or {}
    key = base
    counter = 1
    while key in cache:
        key = f"{base}_{counter}"
        counter += 1
    return key


@dataclass(frozen=True)
class _PlanarMesh:
    """Planar classification of one unique input mesh for the planar domain.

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


def _plane_basis(normal: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Deterministic in-plane orthonormal basis ``(u, v)`` with u x v = normal."""
    axis = np.zeros(3)
    axis[int(np.argmin(np.abs(normal)))] = 1.0
    basis_u = np.cross(axis, normal)
    basis_u = basis_u / np.linalg.norm(basis_u)
    basis_v = np.cross(normal, basis_u)
    return basis_u, basis_v


def _planar_mesh(key: str, mesh: trimesh.Trimesh) -> _PlanarMesh | None:
    """Classify one mesh for the planar collision domain.

    Fits the best-fit plane through the vertex centroid via SVD. Returns the
    mesh's plane frame plus its unioned 2D footprint polygon, or ``None`` for
    degenerate inputs (empty, point-like, line-like, or zero-area footprint)
    which can never produce positive-area overlap and are skipped silently.
    Raises ``ValueError`` for genuinely non-planar (3D) meshes — a
    configuration problem the caller fails fast on, naming the offending key.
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
    if singular_values[2] > PLANARITY_TOLERANCE * diagonal:
        raise ValueError(
            f"geometry cache key {key!r} is not planar; the planar collision "
            "domain requires planar geometry (e.g. geometry_projection footprints)"
        )

    normal = np.asarray(vh[2], dtype=np.float64)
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
    offset_a: float,
    normal_b: np.ndarray,
    offset_b: float,
    pair_diagonal: float,
) -> Literal["coplanar", "parallel_distinct", "not_parallel"]:
    """Classify the plane relation of two planar meshes after the AABB prefilter.

    - 'not_parallel': plane angle above 1e-6 rad (|dot| < 1 - 5e-13) —
      genuinely unsupported, reported as a per-pair 'not coplanar' error.
    - 'parallel_distinct': parallel planes further apart than
      max(1e-9 m, 1e-9 x pair bbox diagonal) — non-colliding, no error.
    - 'coplanar': everything else; the footprints are intersected in 2D.
    """
    dot = float(np.dot(normal_a, normal_b))
    if abs(dot) < PARALLEL_DOT_TOLERANCE:
        return "not_parallel"
    sign = 1.0 if dot >= 0.0 else -1.0
    tolerance = max(
        COPLANAR_OFFSET_TOLERANCE, COPLANAR_OFFSET_TOLERANCE * pair_diagonal
    )
    if abs(offset_a - sign * offset_b) > tolerance:
        return "parallel_distinct"
    return "coplanar"


def _pair_frame_transform(a: _PlanarMesh, b: _PlanarMesh) -> list[float]:
    """Shapely affine matrix expressing B's frame coordinates in A's frame.

    Both frames are orthonormal coordinates on the same plane, so the map is
    the rigid in-plane transform between them (a rotation plus translation, or
    a reflection when the fitted normals have opposite orientation — Shapely
    handles both).
    """
    offset = b.origin - a.origin
    return [
        float(np.dot(b.basis_u, a.basis_u)),
        float(np.dot(b.basis_v, a.basis_u)),
        float(np.dot(b.basis_u, a.basis_v)),
        float(np.dot(b.basis_v, a.basis_v)),
        float(np.dot(offset, a.basis_u)),
        float(np.dot(offset, a.basis_v)),
    ]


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

    # Planar domain: classify every unique mesh once, before the pair loop. Each
    # mesh's plane frame and unioned 2D footprint polygon are computed exactly
    # once so the pair loop only re-expresses cached polygons and intersects
    # them. A genuinely non-planar mesh fails fast here, naming the offending
    # key; degenerate inputs are absent from the map and skipped silently.
    planar_meshes: dict[str, _PlanarMesh] | None = None
    if settings.collision_domain == "planar":
        planar_meshes = {}
        classified: set[str] = set()
        for key in (*keys_a, *keys_b):
            if key in classified:
                continue
            classified.add(key)
            info = _planar_mesh(key, resolve_mesh(context, key))
            if info is not None:
                planar_meshes[key] = info

    collisions: dict[str, list[str]] = {}
    errors: list[CollisionError] = []
    intersection_meshes: dict[str, str | None] = {}

    for key_a in keys_a:
        for key_b in keys_b:
            if key_a == key_b:
                continue
            if _is_ancestor_pair(key_a, key_b, exclusions_by_slug):
                continue

            if planar_meshes is not None and (
                key_a not in planar_meshes or key_b not in planar_meshes
            ):
                # Degenerate planar input (empty, line-like, zero-area
                # footprint): planar but never colliding, skipped silently.
                continue

            mesh_a = resolve_mesh(context, key_a)
            mesh_b = resolve_mesh(context, key_b)

            if not aabb_overlap(mesh_a, mesh_b):
                continue

            if planar_meshes is not None:
                info_a = planar_meshes[key_a]
                info_b = planar_meshes[key_b]

                pair_diagonal = float(
                    np.linalg.norm(
                        np.maximum(info_a.bounds[1], info_b.bounds[1])
                        - np.minimum(info_a.bounds[0], info_b.bounds[0])
                    )
                )
                relation = _plane_relation(
                    info_a.normal,
                    info_a.offset,
                    info_b.normal,
                    info_b.offset,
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

                collisions.setdefault(key_a, []).append(key_b)
                if settings.mode == "intersection_mesh":
                    overlap_mesh = triangulate_and_lift(
                        polygons_from_geometry(overlap),
                        origin=info_a.origin,
                        basis_u=info_a.basis_u,
                        basis_v=info_a.basis_v,
                    )
                    if overlap_mesh is None:
                        intersection_meshes[f"{key_a}__{key_b}"] = None
                    else:
                        inter_key = _allocate_intersection_key(
                            context, f"inter:planar_intersection_{key_a}_{key_b}"
                        )
                        cache_mesh(context, overlap_mesh, key=inter_key)
                        intersection_meshes[f"{key_a}__{key_b}"] = inter_key
                continue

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
                    collisions.setdefault(key_a, []).append(key_b)
                    if settings.mode == "intersection_mesh":
                        intersection_meshes[f"{key_a}__{key_b}"] = None
                elif fcl_result is None:
                    errors.append(
                        CollisionError(key_a=key_a, key_b=key_b, error=boolean_error)
                    )
                continue

            if (
                result is not None
                and len(result.faces) > 0
                and result.volume > VOLUME_TOLERANCE
            ):
                collisions.setdefault(key_a, []).append(key_b)
                if settings.mode == "intersection_mesh":
                    inter_key = _allocate_intersection_key(
                        context, f"inter:intersection_{key_a}_{key_b}"
                    )
                    cache_mesh(context, result, key=inter_key)
                    intersection_meshes[f"{key_a}__{key_b}"] = inter_key

    return CollisionResult(
        collisions=collisions,
        errors=errors,
        intersection_meshes=intersection_meshes,
    )
