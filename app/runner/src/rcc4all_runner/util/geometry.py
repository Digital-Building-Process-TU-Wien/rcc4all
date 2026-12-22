from __future__ import annotations

import math
import sys
import uuid
from collections.abc import Callable, Sequence
from typing import Any

import ifcopenshell.geom
import numpy as np
import pymeshfix
import trimesh
from numpy.typing import ArrayLike
from shapely.geometry import GeometryCollection, MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
from trimesh.creation import triangulate_polygon
from trimesh.util import append_faces

from rcc4all_runner.nodes.base import ExecutionContext
from rcc4all_runner.util.references import (
    expr_key,
    is_geometry_key,
    split_expr_key,
)

GEOMETRY_LIBRARY: ifcopenshell.geom.GEOMETRY_LIBRARY = "hybrid-cgal-simple-opencascade"
ALIGNMENT_TUBE_RADIUS = 3.0e-4  # 0.30 mm; total error ≤0.40 mm @R=300m (<0.5 mm target)
ALIGNMENT_TUBE_SECTIONS = 8  # cross-section segments for sweep_polygon


def build_geometry_cache(
    ifc_model: Any,
    *,
    slug: str = "main",
    settings_factory: Callable[..., Any] | None = None,
    shape_iterator: Callable[..., Any] | None = None,
    geometry_library: ifcopenshell.geom.GEOMETRY_LIBRARY = GEOMETRY_LIBRARY,
) -> dict[str, trimesh.Trimesh]:
    """Tessellate the whole IFC model into a geometry cache keyed by model slug.

    Dependency-injected for testability: pass fakes for ``settings_factory``
    and ``shape_iterator`` to avoid depending on ifcopenshell. Elements that
    cannot be tessellated are skipped (absent from the returned cache). Keys are
    ``<slug>:expr:<express_id>`` so caches from different models do not collide.
    """
    settings_factory = settings_factory or ifcopenshell.geom.settings
    shape_iterator = shape_iterator or ifcopenshell.geom.iterator

    settings = settings_factory()
    settings.set("use-world-coords", True)
    settings.set("weld-vertices", True)
    settings.set("context_types", ["Body"])  # pyright: ignore[reportArgumentType]

    cache: dict[str, trimesh.Trimesh] = {}
    iterator = shape_iterator(settings, ifc_model, geometry_library=geometry_library)

    try:
        iterator.initialize()
    except Exception:
        return cache

    while True:
        shape = iterator.get()
        if shape is not None:
            # ifcopenshell stubs model iterator.get() as a union that lacks the
            # runtime shape_tuple attributes; both members expose them at runtime.
            geometry = shape.geometry  # pyright: ignore[reportAttributeAccessIssue]
            if len(geometry.verts) > 0 and len(geometry.faces) > 0:
                express_id = shape.id  # pyright: ignore[reportAttributeAccessIssue]
                cache[expr_key(slug, express_id)] = reshape_flat(
                    geometry.verts, geometry.faces
                )
        if not iterator.next():
            break

    _add_alignment_geometry(ifc_model, cache, settings=settings, slug=slug)

    return _merge_decomposed_parents(ifc_model, cache, slug=slug)


def _ensure_cache(context: ExecutionContext) -> dict[str, trimesh.Trimesh]:
    return context.geometry_cache


def cache_mesh(
    context: ExecutionContext,
    mesh: trimesh.Trimesh,
    *,
    express_id: int | None = None,
    object_id: str | None = None,
    intermediate: bool = False,
    key: str | None = None,
    slug: str | None = None,
) -> str:
    """Store a mesh in the cache and return its key.

    - ``express_id`` stores an IFC body under ``<slug>:expr:<express_id>``.
    - ``object_id`` stores an external/generated geometry under ``gen:<object_id>``.
    - ``intermediate`` stores an internal helper mesh under ``inter:<uuid>``.
    - ``key`` stores the mesh under an explicit, fully-specified key (e.g. a
      deterministic intermediate key like ``inter:intersection_main:expr:1_main:expr:2``).

    Exactly one of these must be provided, and the key must not already exist.
    ``slug`` defaults to the execution context's main model.
    """
    if key is not None:
        if not key:
            raise ValueError("cache_mesh 'key' must be a non-empty string.")
    elif express_id is not None:
        key = expr_key(context.resolve_slug(slug), express_id)
    elif object_id is not None:
        key = f"gen:{object_id}"
    elif intermediate:
        key = f"inter:{uuid.uuid4()}"
    else:
        raise ValueError(
            "cache_mesh requires express_id, object_id, intermediate=True, or a key."
        )

    cache = _ensure_cache(context)
    if key in cache:
        raise ValueError(f"Geometry cache key '{key}' already exists.")
    cache[key] = mesh
    return key


def resolve_mesh(context: ExecutionContext, key: str) -> trimesh.Trimesh:
    cache = _ensure_cache(context)
    if key not in cache:
        raise ValueError(
            f"Geometry cache key '{key}' is not present in the workflow cache."
        )
    return cache[key]


def is_model_key(key: str) -> bool:
    """True for user-referencable cache keys (IFC or generated), excluding intermediates."""
    return split_expr_key(key) is not None or key.startswith("gen:")


def resolve_side(
    context: ExecutionContext,
    *,
    refs: list[str] | dict[str, str | None] | None = None,
) -> list[str]:
    """Resolve a list or dict of qualified references into ordered geometry-cache keys.

    Every entry must already be a fully-qualified geometry cache key
    (``<slug>:expr:<id>``, ``gen:<object_id>``, or ``inter:<id>``) and must
    exist in the cache. Order is preserved. A dict contributes its non-null
    values, treated like a list (e.g. collision's ``intersection_meshes``
    output); null values are skipped. An empty list, ``None``, or an all-null
    dict resolves to zero keys — there is no whole-model expansion. Raises
    ``ValueError`` for a malformed reference or one that has no cached
    geometry.

    This is the strict counterpart to :func:`resolve_keys`, which reports
    per-item errors instead of raising.
    """
    if isinstance(refs, dict):
        refs = [value for value in refs.values() if value is not None]

    cache = _ensure_cache(context)
    keys: list[str] = []
    for key in refs or []:
        if not is_geometry_key(key):
            raise ValueError(f"'{key!r}' is not a valid geometry cache reference.")
        if key not in cache:
            raise ValueError(
                f"Geometry cache key '{key}' is not present in the workflow cache."
            )
        keys.append(key)
    return keys


def safe_volume(mesh: trimesh.Trimesh) -> float:
    """Signed volume of a mesh, quieting trimesh's cosmetic divide-by-zero.

    trimesh's ``mass_properties`` computes ``center_mass = integrated[1:4] /
    volume`` without guarding a numerically-zero signed volume. A degenerate
    closed shell (a cap-fan closure whose windings cancel) is watertight and
    winding-consistent but has ~zero volume, so reading ``mesh.volume`` on it
    emits a divide-by-zero RuntimeWarning and NaN inertia. The value is still a
    valid float (0 or a sub-epsilon residue) that callers compare against a
    threshold, so suppress the noise at the numpy level. ``np.errstate`` is used
    because it is independent of the Python ``warnings`` filter list (which an
    outer ``catch_warnings``+``simplefilter("always")`` harness would otherwise
    defeat). An unreadable mesh is treated as zero-volume.
    """
    try:
        with np.errstate(divide="ignore", invalid="ignore"):
            return float(mesh.volume)
    except Exception:
        return 0.0


def safe_fix_normals(mesh: trimesh.Trimesh) -> bool:
    """Re-orient ``mesh`` normals, quieting trimesh's cosmetic divide-by-zero.

    ``fix_normals`` reads the signed volume (via ``mass_properties``) to orient a
    closed mesh, so on a degenerate sub-epsilon-volume shell it triggers the same
    divide-by-zero RuntimeWarning. A degenerate shell is rejected by the caller
    anyway, so suppress the noise and report success/failure as a bool.
    """
    try:
        with np.errstate(divide="ignore", invalid="ignore"):
            mesh.fix_normals()
        return True
    except Exception:
        return False


# A closed, winding-consistent mesh must enclose at least this much volume to be
# a real solid. trimesh itself treats ``|volume| < tol.zero`` as "no volume" in
# its mass-properties integration, so a sub-epsilon shell (a degenerate
# self-cancelling cap fan) is not a valid positive-volume body and is rejected.
# Real elements have volumes orders of magnitude above this (mj̄ build units).
MIN_VOLUME = trimesh.constants.tol.zero


def is_watertight_solid(mesh: trimesh.Trimesh) -> bool:
    # Guard against degenerate/empty meshes: trimesh would raise on a 1-D faces
    # array and is_watertight is vacuously true for an empty one.
    faces = getattr(mesh, "faces", None)
    if faces is None or getattr(faces, "ndim", 0) != 2 or faces.shape[0] == 0:
        return False
    return bool(
        mesh.is_watertight
        and mesh.is_winding_consistent
        and safe_volume(mesh) > MIN_VOLUME
    )


def resolve_keys(
    context: ExecutionContext,
    refs: list[str] | dict[str, str | None] | None = None,
) -> list[tuple[str, str | None]]:
    """Resolve a list or dict of references into ordered ``(label, cache_key)`` pairs.

    Soft resolution: never raises. For each reference:

    - a valid geometry cache key present in the cache → ``(ref, ref)``;
    - a malformed key or one with no cached geometry → ``(raw_ref, None)``;
    - a dict → its non-null values, treated like a list.

    This is the lenient counterpart to :func:`resolve_side`, which raises. It is
    used by consumers that want per-item errors (e.g. ``measurement``,
    ``geometry_projection``) rather than a hard failure on the first bad entry.
    """
    cache = _ensure_cache(context)
    refs = refs or []

    if isinstance(refs, dict):
        refs = [value for value in refs.values() if value is not None]

    results: list[tuple[str, str | None]] = []
    for ref in refs:
        if not is_geometry_key(ref):
            results.append((str(ref), None))
            continue
        if ref in cache:
            results.append((ref, ref))
        else:
            results.append((str(ref), None))
    return results


def ensure_watertight(
    mesh: trimesh.Trimesh,
) -> tuple[trimesh.Trimesh | None, str | None]:
    if is_watertight_solid(mesh):
        return mesh, None

    repaired = mesh.copy()
    try:
        repaired.process(validate=True)
        repaired.merge_vertices()
        trimesh.repair.fill_holes(repaired)
        trimesh.repair.fix_normals(repaired)
        trimesh.repair.fix_winding(repaired)
    except Exception:
        pass

    if is_watertight_solid(repaired):
        return repaired, None

    try:
        vfx = pymeshfix.MeshFix(repaired.vertices, repaired.faces)
        vfx.repair()
        pymesh = trimesh.Trimesh(vertices=vfx.mesh[0], faces=vfx.mesh[1], process=False)
        if is_watertight_solid(pymesh):
            return pymesh, None
    except Exception:
        pass

    return None, "non-watertight"


def unit_vector(value: Sequence[float]) -> np.ndarray | None:
    """Normalize a finite vector without overflow/underflow; zero returns None.

    The vector is scaled by its largest absolute component before the
    Euclidean norm, so extreme finite inputs (e.g. ``1e308`` or ``1e-300``)
    neither overflow to infinity nor underflow to zero.
    """
    vector = np.asarray(value, dtype=float)
    scale = float(np.max(np.abs(vector)))
    if scale == 0:
        return None
    scaled = vector / scale
    return scaled / np.linalg.norm(scaled)


def aabb_overlap(
    a: trimesh.Trimesh, b: trimesh.Trimesh, *, tolerance: float = 0.0
) -> bool:
    """Quick axis-aligned bounding-box overlap test between two meshes.

    ``tolerance`` loosens every axis by that amount, so boxes separated by less
    than ``tolerance`` still count as overlapping. Used by the collision node to
    align the prefilter with the (scale-aware) coplanarity tolerance that
    decides which planar pairs actually reach the plane relation check.
    """
    a_min, a_max = a.bounds
    b_min, b_max = b.bounds
    return bool(
        np.all(a_min <= b_max + tolerance) and np.all(b_min <= a_max + tolerance)
    )


def fcl_solid_collision(
    mesh_a: trimesh.Trimesh, mesh_b: trimesh.Trimesh
) -> bool | None:
    """Solid collision test via FCL (Trimesh ``CollisionManager`` semantics).

    Convex meshes are treated as solids, so a closed mesh wholly inside
    another counts as colliding. This is the clash-detection semantic the
    collision node needs — do not use it for surface-distance measurements
    (see :func:`fcl_surface_distance`).

    Returns ``True`` if the meshes collide, ``False`` if not, or ``None``
    when FCL is unavailable or the query fails (graceful degradation).
    """
    try:
        from trimesh.collision import CollisionManager
    except Exception:
        return None
    try:
        manager = CollisionManager()
        manager.add_object("a", mesh_a)
        manager.add_object("b", mesh_b)
        return bool(manager.in_collision_internal())
    except Exception:
        return None


def fcl_surface_distance(
    mesh_a: trimesh.Trimesh, mesh_b: trimesh.Trimesh
) -> float | None:
    """Exact unsigned surface-to-surface distance between two meshes.

    Both meshes are converted to triangle BVHs — never convex solids — so the
    query measures the actual surfaces: nested but non-touching meshes get
    their positive surface distance, and open meshes are handled exactly. A
    BVH surface-collision precheck normalizes touching or overlapping
    surfaces to exactly ``0.0`` instead of numerical noise.

    Returns ``None`` when the FCL backend is unavailable or the query fails
    (failures are logged to stderr); callers should report a per-item error
    rather than an approximate value.
    """
    try:
        import fcl
        from trimesh.collision import mesh_to_BVH
    except Exception:
        return None

    try:
        obj_a = fcl.CollisionObject(mesh_to_BVH(mesh_a))
        obj_b = fcl.CollisionObject(mesh_to_BVH(mesh_b))
        collision = fcl.CollisionResult()
        if int(fcl.collide(obj_a, obj_b, fcl.CollisionRequest(), collision)) > 0:
            return 0.0
        distance = float(fcl.distance(obj_a, obj_b, fcl.DistanceRequest()))
    except Exception as exc:
        print(
            f"FCL surface distance failed ({type(exc).__name__}): {exc}",
            file=sys.stderr,
        )
        return None

    if not bool(np.isfinite(distance)):
        print(
            "FCL surface distance returned a non-finite value.",
            file=sys.stderr,
        )
        return None
    # Unsigned query: clamp solver noise around touching surfaces to zero.
    return max(distance, 0.0)


def reshape_flat(verts: tuple[float, ...], faces: tuple[int, ...]) -> trimesh.Trimesh:
    vertices = np.asarray(verts, dtype=np.float64).reshape(-1, 3)
    face_array = np.asarray(faces, dtype=np.int64).reshape(-1, 3)
    return trimesh.Trimesh(vertices=vertices, faces=face_array, process=False)


# A plane this close to horizontal (skylights) cannot use the world Z axis as
# its in-plane vertical reference and falls back to the world Y axis.
_HORIZONTAL_COS = 0.999


def _in_plane_axes(normal: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Right-handed in-plane axes ``(u, v)`` of the plane with ``normal``.

    ``v`` stays as close to the world Z axis as the plane allows, so ``height``
    is the vertical extent for wall openings; near-horizontal planes
    (skylights) use the world Y axis instead. The chosen reference is never
    parallel to ``normal``, so the projection is always non-degenerate.
    """
    world_z = np.array([0.0, 0.0, 1.0])
    if abs(float(normal[2])) < _HORIZONTAL_COS:
        reference = world_z
    else:
        reference = np.array([0.0, 1.0, 0.0])
    vertical = reference - float(reference @ normal) * normal
    axis_v = vertical / float(np.linalg.norm(vertical))
    axis_u = np.cross(axis_v, normal)
    return axis_u, axis_v


def polygons_from_geometry(geometry: BaseGeometry | None) -> list[Polygon]:
    """Return non-empty, non-zero-area polygons from a Shapely geometry.

    Unwraps ``MultiPolygon``/``GeometryCollection`` containers recursively;
    points, lines, and empty geometries yield no polygons.
    """
    if geometry is None or geometry.is_empty:
        return []
    if isinstance(geometry, Polygon):
        return [geometry] if geometry.area > 0 else []
    if isinstance(geometry, (MultiPolygon, GeometryCollection)):
        return [
            polygon
            for child in geometry.geoms
            for polygon in polygons_from_geometry(child)
        ]
    return []


_FOOTPRINT_COORD_TOLERANCE = 1e-6
_FOOTPRINT_COORD_DECIMALS = round(-math.log10(_FOOTPRINT_COORD_TOLERANCE))


def xy_footprint(mesh: trimesh.Trimesh) -> BaseGeometry:
    """Plan-view footprint: the union of the mesh's triangles projected to XY.

    Mirrors the Java reference's ``getFootprintOfTriangleMesh`` (LightExposureRule):
    each triangle is projected to the 2D XY plane and the union of the projected
    triangles is the footprint. Degenerate projections (triangles that collapse
    to a line or a point, e.g. the vertical end caps of a swept prism outline)
    are dropped — they have no area and would otherwise poison the union.

    This is deliberately NOT a convex hull: the hull fills concave notches, so it
    over-estimates the overhang of a non-convex element (e.g. ``Decke-002``).
    """
    triangle_xy = mesh.vertices[mesh.faces][:, :, 0:2]
    polygons = [
        Polygon(triangle_xy[index])
        for index in range(len(triangle_xy))
        if len(
            np.unique(np.round(triangle_xy[index], _FOOTPRINT_COORD_DECIMALS), axis=0)
        )
        >= 3
    ]
    if not polygons:
        return Polygon()
    return unary_union(polygons)


def triangulate_and_lift(
    polygons: Sequence[Polygon],
    *,
    origin: ArrayLike,
    basis_u: ArrayLike,
    basis_v: ArrayLike,
) -> trimesh.Trimesh | None:
    """Triangulate 2D polygons (Manifold backend) and lift them onto a plane frame.

    Each polygon's 2D coordinates ``(x, y)`` map to world space via
    ``origin + x * basis_u + y * basis_v``, where ``basis_u``/``basis_v`` span
    the target plane. Holes and disconnected islands survive: every polygon is
    triangulated separately and the faces are appended. No scale-dependent
    buffering or rounding is applied.

    Returns ``None`` when the polygons triangulate to no faces at all or the
    triangulation fails; callers decide how to report that.
    """
    try:
        triangulated: list[tuple[np.ndarray, np.ndarray]] = []
        for polygon in polygons:
            vertices_2d, faces_2d = triangulate_polygon(polygon, engine="manifold")
            if len(faces_2d) > 0:
                triangulated.append((vertices_2d, faces_2d))
        if not triangulated:
            return None

        vertices_flat, faces = append_faces(
            [vertices for vertices, _ in triangulated],
            [polygon_faces for _, polygon_faces in triangulated],
        )
        if len(faces) == 0:
            return None

        plane_origin = np.asarray(origin, dtype=np.float64)
        u = np.asarray(basis_u, dtype=np.float64)
        v = np.asarray(basis_v, dtype=np.float64)
        vertices_2d = np.asarray(vertices_flat, dtype=np.float64)
        world_vertices = (
            plane_origin + vertices_2d[:, 0:1] * u + vertices_2d[:, 1:2] * v
        )
        return trimesh.Trimesh(
            vertices=world_vertices,
            faces=np.asarray(faces, dtype=int),
            process=False,
        )
    except Exception:
        return None


def _add_alignment_geometry(
    ifc_model: Any,
    cache: dict[str, trimesh.Trimesh],
    settings: Any,
    *,
    slug: str = "main",
    shape_creator: Callable[[Any, Any], Any] | None = None,
) -> None:
    """Add alignment centerline tubes to the geometry cache.

    IfcAlignment entities have no Body representation, so they are skipped by the
    Body-only iterator. This function adds them via a dedicated pass using
    ifcopenshell.geom.create_shape, which tessellates the alignment curve into a
    polyline. The polyline is then converted to a thin tube mesh for compatibility,
    e.g. with generic mesh-mesh distance routines.

    Accuracy: total deviation ≤ tube_radius + tessellation_deviation.
    With ALIGNMENT_TUBE_RADIUS=0.30 mm and tessellation ≤0.10 mm @R=300 m
    (min Radius main track), worst-case error ≈ 0.40 mm (<0.5 mm target).

    Note: the sliver aspect ratio (~4200:1 with 0.5 m chords) is acceptable for
    distance checks; if robustness issues arise, reduce linear-deflection for
    denser chords or adjust the tube radius.

    Args:
        ifc_model: The IFC model.
        cache: The geometry cache dict (modified in place).
        settings: The ifcopenshell geom settings (reuse from build_geometry_cache).
        shape_creator: Callable(settings, element) -> shape with .geometry.verts.
            Defaults to ifcopenshell.geom.create_shape (DI for tests).
    """
    try:
        alignments = ifc_model.by_type("IfcAlignment")
    except Exception:
        return

    shape_creator = shape_creator or ifcopenshell.geom.create_shape

    angles = np.linspace(0, 2 * np.pi, ALIGNMENT_TUBE_SECTIONS, endpoint=False)
    circle_pts = np.column_stack(
        [
            ALIGNMENT_TUBE_RADIUS * np.cos(angles),
            ALIGNMENT_TUBE_RADIUS * np.sin(angles),
        ]
    )
    polygon = Polygon(circle_pts)

    for alignment in alignments:
        try:
            key = expr_key(slug, alignment.id())
            if key in cache:
                continue

            shape = shape_creator(settings, alignment)
            verts = shape.geometry.verts  # pyright: ignore[reportAttributeAccessIssue]
            if len(verts) < 6:
                continue

            verts_np = np.asarray(verts, dtype=np.float64).reshape(-1, 3)

            tube_mesh = trimesh.creation.sweep_polygon(polygon, verts_np)
            cache[key] = tube_mesh
        except Exception:
            continue


def _merge_part_meshes(part_meshes: list[trimesh.Trimesh]) -> trimesh.Trimesh:
    """Merge part meshes into a single solid, removing internal touching surfaces.

    Uses boolean union (manifold engine) to produce a watertight shell with correct
    surface area. Falls back to concatenate if union fails (volume correct but area
    inflated due to internal faces).
    """
    if len(part_meshes) == 1:
        return part_meshes[0]
    try:
        return trimesh.boolean.union(part_meshes, engine="manifold")
    except Exception:
        return trimesh.util.concatenate(part_meshes)


def _merge_decomposed_parents(
    ifc_model: Any,
    cache: dict[str, trimesh.Trimesh],
    *,
    slug: str = "main",
) -> dict[str, trimesh.Trimesh]:
    """Synthesize geometry for aggregation/nesting parents that have no own body.

    A parent whose immediate parts all have cached geometry (and which itself has
    none) gets an `<slug>:expr:<parent_id>` entry built by merging its parts' meshes
    via boolean union (removing internal touching surfaces). Parents with their own
    geometry are left untouched to avoid double-counting.

    This implementation is recursive and order-independent: nested parents without
    geometry are resolved from their sub-parts before being used by their own parents.
    """
    try:
        rel_types = ["IfcRelAggregates", "IfcRelNests"]
        rels = [rel for rt in rel_types for rel in ifc_model.by_type(rt)]
    except Exception:
        return cache

    decompositions: dict[int, list[Any]] = {}
    for rel in rels:
        parent = getattr(rel, "RelatingObject", None)
        parts = getattr(rel, "RelatedObjects", None) or []
        if parent is None or not parts:
            continue
        parent_id = getattr(parent, "id", None)
        if parent_id is None:
            continue
        decompositions.setdefault(parent_id(), []).extend(parts)

    resolving: set[int] = set()

    def resolve(entity_id: int) -> trimesh.Trimesh | None:
        key = expr_key(slug, entity_id)
        if key in cache:
            return cache[key]
        parts = decompositions.get(entity_id)
        if not parts or entity_id in resolving:
            return None
        resolving.add(entity_id)
        try:
            part_meshes: list[trimesh.Trimesh] = []
            for part in parts:
                part_id = getattr(part, "id", None)
                if part_id is None:
                    return None
                part_mesh = resolve(part_id())
                if part_mesh is None:
                    return None
                part_meshes.append(part_mesh)
            mesh = _merge_part_meshes(part_meshes)
            cache[key] = mesh
            return mesh
        finally:
            resolving.discard(entity_id)

    for parent_id in decompositions:
        resolve(parent_id)

    return cache
