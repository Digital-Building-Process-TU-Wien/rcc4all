from __future__ import annotations

import asyncio
import math
import time
from typing import Any, cast

import numpy as np
import pytest
import trimesh
from pydantic import ValidationError
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from conftest import main_ref as _ref
from rcc4all_runner.nodes.base import ExecutionContext
from rcc4all_runner.nodes.collision import collision as collision_module
from rcc4all_runner.nodes.collision.collision import (
    VOLUMETRIC,
    CollisionInputs,
    CollisionResult,
    CollisionSettings,
    _classify_mesh,  # pyright: ignore[reportPrivateUsage]
    _plane_relation,  # pyright: ignore[reportPrivateUsage]
    collision,
)
from rcc4all_runner.util.geometry import cache_mesh, resolve_mesh
from rcc4all_runner.util.references import ElementRef, expand_reference


def _context() -> ExecutionContext:
    return ExecutionContext(ifc_model=cast(Any, object()), node_outputs={})


def _express_box(
    context: ExecutionContext,
    express_id: int,
    translation: list[float],
    extents: list[float] | None = None,
) -> None:
    mesh = trimesh.creation.box(extents=extents or [2, 2, 2])
    mesh.apply_translation(translation)
    cache_mesh(context, mesh, express_id=express_id)


def _run(
    settings: CollisionSettings, inputs: CollisionInputs, context: ExecutionContext
) -> CollisionResult:
    return asyncio.run(collision(settings, inputs, context))


def test_collision_disjoint_pair_is_not_emitted() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0], extents=[1, 1, 1])
    _express_box(context, 2, [10, 0, 0], extents=[1, 1, 1])

    result = _run(
        CollisionSettings(),
        CollisionInputs(list_a=[_ref(1)], list_b=[_ref(2)]),
        context,
    )

    assert result.collisions == {}
    assert result.errors == []


def test_collision_overlapping_pair_is_emitted_grouped() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0])
    _express_box(context, 2, [1, 0, 0])

    result = _run(
        CollisionSettings(),
        CollisionInputs(list_a=[_ref(1)], list_b=[_ref(2)]),
        context,
    )

    assert result.collisions == {"main:expr:1": ["main:expr:2"]}
    assert result.errors == []


def test_collision_face_touching_pair_is_not_emitted() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0])
    _express_box(context, 2, [2, 0, 0])

    result = _run(
        CollisionSettings(),
        CollisionInputs(list_a=[_ref(1)], list_b=[_ref(2)]),
        context,
    )

    assert result.collisions == {}
    assert result.errors == []


def test_collision_non_watertight_overlapping_reports_collision() -> None:
    """A non-watertight *volumetric* solid falls back to FCL and still collides.

    Both sides are genuinely volumetric, so the solid pipeline's non-watertight
    FCL fallback is exercised (a single planar triangle would instead reroute to
    the slice pipeline and never take the boolean/non-watertight path).
    """
    context = _context()
    _open_triangle_soup(context, "broken")
    _express_box(context, 2, [0, 0, 0])

    result = _run(
        CollisionSettings(),
        CollisionInputs(list_a=["gen:broken"], list_b=[_ref(2)]),
        context,
    )

    assert _classify_mesh(resolve_mesh(context, "gen:broken")) == VOLUMETRIC
    assert _classify_mesh(resolve_mesh(context, _ref(2))) == VOLUMETRIC
    assert result.collisions == {"gen:broken": ["main:expr:2"]}
    assert result.errors == []
    assert result.operation_meshes == {}


def test_collision_non_watertight_disjoint_no_collision() -> None:
    context = _context()
    _open_triangle_soup(context, "broken")
    _express_box(context, 2, [10, 0, 0], extents=[1, 1, 1])

    result = _run(
        CollisionSettings(),
        CollisionInputs(list_a=["gen:broken"], list_b=[_ref(2)]),
        context,
    )

    assert _classify_mesh(resolve_mesh(context, "gen:broken")) == VOLUMETRIC
    assert _classify_mesh(resolve_mesh(context, _ref(2))) == VOLUMETRIC
    assert result.collisions == {}
    assert result.errors == []


def test_collision_non_watertight_inside_convex_reports_collision() -> None:
    """FCL convex-solid semantics: a closed solid wholly containing a mesh counts.

    The enclosing box is a closed convex solid, so FCL reports the contained open
    soup as colliding. This relies on FCL being installed (as in this env); keep
    it FCL-dependent rather than guarding it.
    """
    context = _context()
    _express_box(context, 1, [0, 0, 0], extents=[2, 2, 2])
    open_soup = trimesh.Trimesh(
        vertices=[
            [-0.2, -0.2, -0.2],
            [0.2, -0.2, -0.2],
            [0.0, 0.2, -0.2],
            [0.0, 0.0, 0.2],
            [0.2, 0.2, 0.2],
            [-0.2, 0.2, 0.2],
        ],
        faces=[[0, 1, 2], [3, 4, 5]],
        process=False,
    )
    cache_mesh(context, open_soup, object_id="floating")

    result = _run(
        CollisionSettings(),
        CollisionInputs(list_a=["gen:floating"], list_b=[_ref(1)]),
        context,
    )

    assert _classify_mesh(resolve_mesh(context, "gen:floating")) == VOLUMETRIC
    assert _classify_mesh(resolve_mesh(context, _ref(1))) == VOLUMETRIC
    assert result.collisions == {"gen:floating": ["main:expr:1"]}
    assert result.errors == []
    assert result.operation_meshes == {}


def test_collision_cartesian_product_groups_colliding_keys() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0], extents=[1, 1, 1])
    _express_box(context, 2, [10, 0, 0], extents=[1, 1, 1])
    _express_box(context, 3, [0, 0, 0], extents=[2, 2, 2])
    _express_box(context, 4, [100, 0, 0], extents=[1, 1, 1])

    result = _run(
        CollisionSettings(),
        CollisionInputs(list_a=[_ref(1), _ref(2)], list_b=[_ref(3), _ref(4)]),
        context,
    )

    assert result.collisions == {"main:expr:1": ["main:expr:3"]}
    assert result.errors == []


def test_collision_lists_mix_express_and_object_ids() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0])
    mesh = trimesh.creation.box()
    mesh.apply_translation([1, 0, 0])
    cache_mesh(context, mesh, object_id="cube")

    result = _run(
        CollisionSettings(),
        CollisionInputs(list_a=[_ref(1)], list_b=["gen:cube"]),
        context,
    )

    assert result.collisions == {"main:expr:1": ["gen:cube"]}
    assert result.errors == []


def test_collision_groups_multiple_collisions_per_key() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0])
    _express_box(context, 2, [1, 0, 0])
    _express_box(context, 3, [0.5, 0, 0])

    result = _run(
        CollisionSettings(),
        CollisionInputs(list_a=[_ref(1)], list_b=[_ref(2), _ref(3)]),
        context,
    )

    assert result.collisions == {"main:expr:1": ["main:expr:2", "main:expr:3"]}


def test_collision_bound_but_empty_lists_yield_no_pairs() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0])
    _express_box(context, 2, [1, 0, 0])

    result_a = _run(
        CollisionSettings(),
        CollisionInputs(list_a=[_ref(1)], list_b=[]),
        context,
    )
    assert result_a.collisions == {}
    assert result_a.errors == []

    result_ab = _run(
        CollisionSettings(),
        CollisionInputs(list_a=[], list_b=[]),
        context,
    )
    assert result_ab.collisions == {}
    assert result_ab.errors == []


def test_collision_dict_input_uses_non_null_values_in_order() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0])
    _express_box(context, 2, [1, 0, 0])
    _express_box(context, 3, [0.5, 0, 0])

    result = _run(
        CollisionSettings(),
        CollisionInputs(
            list_a={"a": _ref(1), "skipped": None},
            list_b={"first": _ref(2), "none": None, "second": _ref(3)},
        ),
        context,
    )

    assert result.collisions == {"main:expr:1": ["main:expr:2", "main:expr:3"]}
    assert result.errors == []


def test_collision_all_null_dict_behaves_like_empty_list() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0])
    _express_box(context, 2, [1, 0, 0])

    result = _run(
        CollisionSettings(),
        CollisionInputs(list_a={"none": None}, list_b={"also_none": None}),
        context,
    )

    assert result.collisions == {}
    assert result.errors == []


def test_collision_dict_input_missing_key_raises() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0])

    with pytest.raises(
        ValueError, match="'main:expr:999' is not present in the workflow cache"
    ):
        _run(
            CollisionSettings(),
            CollisionInputs(list_a={"a": _ref(999)}, list_b=[_ref(1)]),
            context,
        )


def test_collision_dict_input_malformed_value_raises() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0])

    with pytest.raises(ValueError, match="not a valid geometry cache reference"):
        _run(
            CollisionSettings(),
            CollisionInputs(list_a=[_ref(1)], list_b={"bad": "ghost"}),
            context,
        )


def test_collision_mode_boolean_stores_no_operation_mesh() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0])
    _express_box(context, 2, [1, 0, 0])

    result = _run(
        CollisionSettings(mode="boolean"),
        CollisionInputs(list_a=[_ref(1)], list_b=[_ref(2)]),
        context,
    )

    assert result.collisions == {"main:expr:1": ["main:expr:2"]}
    assert result.errors == []
    assert result.operation_meshes == {}
    assert (
        context.geometry_cache is None
        or "inter:intersection_main:expr:1_main:expr:2" not in context.geometry_cache
    )


def test_collision_default_mode_is_boolean_and_stores_no_mesh() -> None:
    assert CollisionSettings().mode == "boolean"
    context = _context()
    _express_box(context, 1, [0, 0, 0])
    _express_box(context, 2, [1, 0, 0])

    result = _run(
        CollisionSettings(),
        CollisionInputs(list_a=[_ref(1)], list_b=[_ref(2)]),
        context,
    )

    assert result.collisions == {"main:expr:1": ["main:expr:2"]}
    assert result.errors == []
    assert result.operation_meshes == {}


def test_collision_mode_intersection_mesh_stores_deterministic_key() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0])
    _express_box(context, 2, [1, 0, 0])

    result = _run(
        CollisionSettings(mode="intersection_mesh"),
        CollisionInputs(list_a=[_ref(1)], list_b=[_ref(2)]),
        context,
    )

    assert result.collisions == {"main:expr:1": ["main:expr:2"]}
    assert result.errors == []
    assert result.operation_meshes == {
        "main:expr:1__main:expr:2": "inter:intersection_main:expr:1_main:expr:2"
    }
    assert context.geometry_cache is not None
    key = "inter:intersection_main:expr:1_main:expr:2"
    assert key in context.geometry_cache
    assert resolve_mesh(context, key).volume > 0


def test_collision_mixed_model_refs_resolve_against_own_model() -> None:
    """Regression for the original bug: a filter on `main` feeding a collision with
    refs from both models must resolve each ref against its own model."""
    context = ExecutionContext(
        models={"main": cast(Any, object()), "second_model": cast(Any, object())},
        node_outputs={},
    )
    # Same express ID in both models, different geometry.
    mesh_main = trimesh.creation.box(extents=[1, 1, 1])
    mesh_main.apply_translation([0, 0, 0])
    cache_mesh(context, mesh_main, express_id=63, slug="main")
    mesh_second = trimesh.creation.box(extents=[1, 1, 1])
    mesh_second.apply_translation([0.9, 0, 0])
    cache_mesh(context, mesh_second, express_id=63, slug="second_model")

    result = _run(
        CollisionSettings(),
        CollisionInputs(
            list_a=["main:expr:63"],
            list_b=["second_model:expr:63"],
        ),
        context,
    )

    assert result.collisions == {"main:expr:63": ["second_model:expr:63"]}
    assert result.errors == []


def test_collision_missing_express_id_raises() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0])

    with pytest.raises(
        ValueError, match="'main:expr:999' is not present in the workflow cache"
    ):
        _run(
            CollisionSettings(),
            CollisionInputs(list_a=[_ref(1)], list_b=[_ref(999)]),
            context,
        )


def test_collision_malformed_reference_raises() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0])

    with pytest.raises(ValueError, match="not a valid geometry cache reference"):
        _run(
            CollisionSettings(),
            CollisionInputs(list_a=["ghost"], list_b=[_ref(1)]),
            context,
        )


class _FakePart:
    def __init__(self, pid: int) -> None:
        self._pid = pid

    def id(self) -> int:
        return self._pid


class _FakeAggregateRel:
    RelatingObject: Any = None
    RelatedObjects: list[Any] = None  # type: ignore[assignment]

    def __init__(self, parent: int, children: list[int]) -> None:
        self.RelatingObject = _FakePart(parent)
        self.RelatedObjects = [_FakePart(c) for c in children]


class _FakeAggregateModel:
    def __init__(self, rels: list[_FakeAggregateRel]) -> None:
        self._rels = rels

    def by_type(self, name: str) -> list[_FakeAggregateRel]:
        if name in ("IfcRelAggregates", "IfcRelNests"):
            return self._rels
        return []


def _run_with_model(
    rels: list[_FakeAggregateRel],
    inputs: CollisionInputs,
    boxes: dict[int, tuple[list[float], list[float]]],
) -> CollisionResult:
    context = ExecutionContext(
        ifc_model=cast(Any, _FakeAggregateModel(rels)), node_outputs={}
    )
    for express_id, (translation, extents) in boxes.items():
        _express_box(context, express_id, translation, extents)
    return _run(CollisionSettings(), inputs, context)


def test_collision_skips_parent_child_decomposition() -> None:
    # Wall parent 10 overlaps its own aggregated part 20 -> self-comparison, skipped.
    result = _run_with_model(
        [_FakeAggregateRel(10, [20])],
        CollisionInputs(list_a=[_ref(10)], list_b=[_ref(20)]),
        {10: ([0, 0, 0], [2, 2, 2]), 20: ([1, 0, 0], [2, 2, 2])},
    )
    assert result.collisions == {}
    assert result.errors == []


def test_collision_keeps_cross_tree_decomposition_collisions() -> None:
    # tree1: 10 -> 20 ; tree2: 30 -> 40.
    # 20 (tree1) overlaps 40 (tree2): distinct elements, must still be reported.
    result = _run_with_model(
        [_FakeAggregateRel(10, [20]), _FakeAggregateRel(30, [40])],
        CollisionInputs(list_a=[_ref(20)], list_b=[_ref(40)]),
        {
            10: ([0, 0, 0], [2, 2, 2]),
            20: ([0, 0, 0], [2, 2, 2]),
            30: ([10, 0, 0], [2, 2, 2]),
            40: ([0.5, 0, 0], [2, 2, 2]),
        },
    )
    assert result.collisions == {"main:expr:20": ["main:expr:40"]}
    assert result.errors == []


def test_collision_skips_parent_child_decomposition_pairs() -> None:
    # Wall parent 10 overlaps its own aggregated part 20 -> self-comparison, skipped.
    result = _run_with_model(
        [_FakeAggregateRel(10, [20])],
        CollisionInputs(list_a=[_ref(10)], list_b=[_ref(20), _ref(30)]),
        {
            10: ([0, 0, 0], [2, 2, 2]),
            20: ([1, 0, 0], [2, 2, 2]),
            30: ([10, 0, 0], [2, 2, 2]),
        },
    )
    assert result.collisions == {}
    assert result.errors == []


def test_collision_transitive_ancestor_descendant_is_skipped() -> None:
    # Grandparent 10 -> 20 -> 30. 10 vs 30 (grandchild) is a self-comparison too.
    result = _run_with_model(
        [_FakeAggregateRel(10, [20]), _FakeAggregateRel(20, [30])],
        CollisionInputs(list_a=[_ref(10)], list_b=[_ref(30)]),
        {
            10: ([0, 0, 0], [2, 2, 2]),
            20: ([0, 0, 0], [2, 2, 2]),
            30: ([1, 0, 0], [2, 2, 2]),
        },
    )
    assert result.collisions == {}
    assert result.errors == []


# --- Planar pipeline ----------------------------------------------------------


def _flat_quad(
    context: ExecutionContext, object_id: str, corners: list[list[float]]
) -> str:
    """Cache a flat two-triangle quad with the given 3D corners."""
    mesh = trimesh.Trimesh(
        vertices=corners, faces=[[0, 1, 2], [0, 2, 3]], process=False
    )
    cache_mesh(context, mesh, object_id=object_id)
    return f"gen:{object_id}"


def _square_corners(
    x0: float, y0: float, size: float, z: float = 0.0
) -> list[list[float]]:
    return [
        [x0, y0, z],
        [x0 + size, y0, z],
        [x0 + size, y0 + size, z],
        [x0, y0 + size, z],
    ]


def _square(
    context: ExecutionContext, object_id: str, x0: float, y0: float, size: float
) -> str:
    return _flat_quad(context, object_id, _square_corners(x0, y0, size))


def _tilted_about_x(corners: list[list[float]], angle: float) -> list[list[float]]:
    """Rotate corners around the x-axis (the line y=0, z=0)."""
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    return [[x, y * cos_a - z * sin_a, y * sin_a + z * cos_a] for x, y, z in corners]


def _tilted_about_centroid_x(
    corners: list[list[float]], angle: float
) -> list[list[float]]:
    """Rotate corners around an x-axis through their centroid (y, z) point.

    Unlike :func:`_tilted_about_x` (pivot at the origin) this keeps the corner
    centroid fixed, so the plane-relation separation stays degenerate on the
    pivot axis; it isolates the angular-parallelness decision from the plane
    separation the translation-invariant relation now measures.
    """
    cy = sum(c[1] for c in corners) / len(corners)
    cz = sum(c[2] for c in corners) / len(corners)
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    return [
        [
            x,
            cy + (y - cy) * cos_a - (z - cz) * sin_a,
            cz + (y - cy) * sin_a + (z - cz) * cos_a,
        ]
        for x, y, z in corners
    ]


def _ring_mesh(context: ExecutionContext, object_id: str) -> str:
    """Flat [0,4]^2 square with a [1,3]^2 hole, tiled by 8 triangles."""
    rects = [
        (0.0, 4.0, 0.0, 1.0),  # bottom strip
        (0.0, 4.0, 3.0, 4.0),  # top strip
        (0.0, 1.0, 1.0, 3.0),  # left strip
        (3.0, 4.0, 1.0, 3.0),  # right strip
    ]
    vertices: list[list[float]] = []
    faces: list[list[int]] = []
    for x0, x1, y0, y1 in rects:
        base = len(vertices)
        vertices += [
            [x0, y0, 0.0],
            [x1, y0, 0.0],
            [x1, y1, 0.0],
            [x0, y1, 0.0],
        ]
        faces += [[base, base + 1, base + 2], [base, base + 2, base + 3]]
    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    cache_mesh(context, mesh, object_id=object_id)
    return f"gen:{object_id}"


def _two_islands_mesh(context: ExecutionContext, object_id: str) -> str:
    """Flat mesh of two disjoint [0,1]^2 / [3,4]^2 squares."""
    vertices: list[list[float]] = []
    faces: list[list[int]] = []
    for x0, y0 in [(0.0, 0.0), (3.0, 0.0)]:
        base = len(vertices)
        vertices += [
            [x0, y0, 0.0],
            [x0 + 1, y0, 0.0],
            [x0 + 1, y0 + 1, 0.0],
            [x0, y0 + 1, 0.0],
        ]
        faces += [[base, base + 1, base + 2], [base, base + 2, base + 3]]
    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    cache_mesh(context, mesh, object_id=object_id)
    return f"gen:{object_id}"


def _grid_mesh(
    context: ExecutionContext, object_id: str, cells: int, cell: float, offset_x: float
) -> str:
    """Flat mesh of a cells x cells grid of quads (2 triangles per cell)."""
    vertices: list[list[float]] = []
    faces: list[list[int]] = []
    for i in range(cells):
        for j in range(cells):
            x0, y0 = offset_x + i * cell, j * cell
            base = len(vertices)
            vertices += [
                [x0, y0, 0.0],
                [x0 + cell, y0, 0.0],
                [x0 + cell, y0 + cell, 0.0],
                [x0, y0 + cell, 0.0],
            ]
            faces += [[base, base + 1, base + 2], [base, base + 2, base + 3]]
    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    cache_mesh(context, mesh, object_id=object_id)
    return f"gen:{object_id}"


def _unioned_footprint(mesh: trimesh.Trimesh) -> BaseGeometry:
    """Re-union a flat z=0 mesh's triangles into a Shapely footprint polygon."""
    return unary_union([Polygon(mesh.vertices[face][:, :2]) for face in mesh.faces])


_AUTO = CollisionSettings(mode="intersection_mesh")


def test_collision_planar_overlapping_footprints_store_positive_area_mesh() -> None:
    context = _context()
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    key_b = _square(context, "b", 1.0, 1.0, 2.0)

    result = _run(_AUTO, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)

    assert result.collisions == {"gen:a": ["gen:b"]}
    assert result.errors == []
    inter_key = "inter:intersection_gen:a_gen:b"
    assert result.operation_meshes == {"gen:a__gen:b": inter_key}
    stored = resolve_mesh(context, inter_key)
    # The overlap is the unit square [1,2]^2, stored flat in the z=0 plane.
    assert math.isclose(stored.area, 1.0, rel_tol=1e-9)
    assert stored.bounds[0][2] == stored.bounds[1][2] == 0.0
    assert len(stored.faces) > 0


def test_collision_planar_disjoint_footprints_not_emitted() -> None:
    context = _context()
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    key_b = _square(context, "b", 10.0, 10.0, 2.0)

    result = _run(_AUTO, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)

    assert result.collisions == {}
    assert result.errors == []
    assert result.operation_meshes == {}


def test_collision_planar_edge_only_contact_not_emitted() -> None:
    context = _context()
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    key_b = _square(context, "b", 2.0, 0.0, 2.0)

    result = _run(_AUTO, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)

    assert result.collisions == {}
    assert result.errors == []


def test_collision_planar_point_only_contact_not_emitted() -> None:
    context = _context()
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    key_b = _square(context, "b", 2.0, 2.0, 2.0)

    result = _run(_AUTO, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)

    assert result.collisions == {}
    assert result.errors == []


def test_collision_planar_hole_is_preserved_in_intersection_mesh() -> None:
    context = _context()
    key_a = _ring_mesh(context, "ring")
    key_b = _square(context, "b", 0.5, 0.5, 3.0)

    result = _run(_AUTO, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)

    assert result.collisions == {"gen:ring": ["gen:b"]}
    assert result.errors == []
    stored = resolve_mesh(context, "inter:intersection_gen:ring_gen:b")
    # [0.5,3.5]^2 overlap minus the [1,3]^2 hole: area 9 - 4 = 5, hole intact.
    assert math.isclose(stored.area, 5.0, rel_tol=1e-9)
    footprint = _unioned_footprint(stored)
    assert isinstance(footprint, Polygon)
    assert len(footprint.interiors) == 1


def test_collision_planar_disconnected_islands_are_preserved() -> None:
    context = _context()
    key_a = _two_islands_mesh(context, "islands")
    key_b = _square(context, "b", 0.0, 0.0, 4.0)

    result = _run(_AUTO, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)

    assert result.collisions == {"gen:islands": ["gen:b"]}
    assert result.errors == []
    stored = resolve_mesh(context, "inter:intersection_gen:islands_gen:b")
    assert math.isclose(stored.area, 2.0, rel_tol=1e-9)
    footprint = _unioned_footprint(stored)
    assert isinstance(footprint, MultiPolygon)
    assert len(footprint.geoms) == 2


def test_collision_planar_pipeline_slices_volumetric_partner() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0])  # a 3D box: volumetric
    key_flat = _square(context, "flat", 0.0, 0.0, 2.0)

    # Automatic resolution slices the volumetric partner on the planar side's
    # plane: the box (spans z -1..1) is cut at z=0 and its [-1,1]^2
    # cross-section overlaps the [0,2]^2 footprint on [0,1]^2.
    result = _run(
        _AUTO,
        CollisionInputs(list_a=[_ref(1), key_flat], list_b=[key_flat]),
        context,
    )

    assert result.collisions == {_ref(1): [key_flat]}
    assert result.errors == []
    inter_key = f"inter:intersection_{_ref(1)}_{key_flat}"
    assert result.operation_meshes == {f"{_ref(1)}__{key_flat}": inter_key}
    stored = resolve_mesh(context, inter_key)
    assert math.isclose(stored.area, 1.0, rel_tol=1e-9)
    assert stored.bounds[0][2] == stored.bounds[1][2] == 0.0


def test_collision_planar_parallel_distinct_planes_no_error() -> None:
    context = _context()
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    # Tilt just inside the 1e-6 rad parallel threshold, pivoted about the origin,
    # so the footprints still overlap in XY (the AABB prefilter lets the pair
    # through) but the translation-invariant plane-relation separation reads the
    # tilted plane point as further than the tolerance: 'parallel_distinct'.
    key_b = _flat_quad(
        context, "b", _tilted_about_x(_square_corners(0.0, 0.0, 2.0), 7.5e-7)
    )

    result = _run(_AUTO, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)

    # The pair genuinely reaches the plane-relation check (not the AABB prefilter)
    # and is classified 'parallel_distinct': non-colliding, no error — unlike a
    # truly non-parallel pair, which reports 'not coplanar'.
    assert result.collisions == {}
    assert result.errors == []
    assert result.operation_meshes == {}


def test_collision_planar_non_parallel_planes_report_not_coplanar() -> None:
    context = _context()
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    # Quad tilted 45 degrees about the x-axis, overlapping a's AABB.
    key_b = _flat_quad(
        context,
        "b",
        _tilted_about_x(_square_corners(1.0, -1.0, 2.0), math.pi / 4),
    )

    result = _run(_AUTO, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)

    assert result.collisions == {}
    assert len(result.errors) == 1
    assert result.errors[0].key_a == "gen:a"
    assert result.errors[0].key_b == "gen:b"
    assert result.errors[0].error == "not coplanar"
    assert result.operation_meshes == {}


def test_collision_planar_degenerate_inputs_skipped_silently() -> None:
    context = _context()
    key_quad = _square(context, "quad", 0.0, 0.0, 2.0)

    empty = trimesh.Trimesh(vertices=[], faces=[], process=False)
    cache_mesh(context, empty, object_id="empty")

    line_like = trimesh.Trimesh(
        vertices=[[0, 0, 0], [1, 0, 0], [2, 0, 0]],
        faces=[[0, 1, 2]],
        process=False,
    )
    cache_mesh(context, line_like, object_id="line")

    zero_area = trimesh.Trimesh(
        vertices=[[0, 0, 0], [1, 0, 0], [0, 1, 0], [2, 0, 0]],
        faces=[[0, 1, 3]],  # collinear triangle over a 2D vertex cloud
        process=False,
    )
    cache_mesh(context, zero_area, object_id="sliver")

    for degenerate in ("gen:empty", "gen:line", "gen:sliver"):
        result = _run(
            _AUTO,
            CollisionInputs(list_a=[degenerate], list_b=[key_quad]),
            context,
        )
        assert result.collisions == {}
        assert result.errors == []
        assert result.operation_meshes == {}


def test_collision_planar_aabb_disjoint_non_parallel_pair_no_error() -> None:
    context = _context()
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    key_b = _flat_quad(
        context,
        "b",
        _tilted_about_x(_square_corners(50.0, -1.0, 2.0), math.pi / 4),
    )

    result = _run(_AUTO, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)

    # Non-parallel planes far apart: the AABB prefilter skips them silently.
    assert result.collisions == {}
    assert result.errors == []


def test_collision_planar_boolean_mode_stores_no_mesh() -> None:
    context = _context()
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    key_b = _square(context, "b", 1.0, 1.0, 2.0)

    result = _run(
        CollisionSettings(mode="boolean"),
        CollisionInputs(list_a=[key_a], list_b=[key_b]),
        context,
    )

    assert result.collisions == {"gen:a": ["gen:b"]}
    assert result.errors == []
    assert result.operation_meshes == {}
    assert (
        context.geometry_cache is None
        or "inter:intersection_gen:a_gen:b" not in context.geometry_cache
    )


def test_collision_planar_parallel_angle_just_inside_threshold_collides() -> None:
    context = _context()
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    # Plane angle 7.5e-7 rad < 1e-6 rad: still treated as coplanar. The tilt is
    # pivoted about the centroid so the plane points coincide; otherwise the
    # residual rotation-dependence of the separation measure would read the two
    # plane centroids as further apart than the tolerance (see the pinned
    # boundary test below).
    key_b = _flat_quad(
        context,
        "b",
        _tilted_about_centroid_x(_square_corners(0.0, 0.0, 2.0), 7.5e-7),
    )

    result = _run(_AUTO, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)

    assert result.collisions == {"gen:a": ["gen:b"]}
    assert result.errors == []
    stored = resolve_mesh(context, "inter:intersection_gen:a_gen:b")
    assert 3.9 < stored.area <= 4.0


def test_collision_planar_parallel_angle_just_outside_threshold_errors() -> None:
    context = _context()
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    # Plane angle 1.25e-6 rad > 1e-6 rad: genuinely non-parallel.
    key_b = _flat_quad(
        context, "b", _tilted_about_x(_square_corners(0.0, 0.0, 2.0), 1.25e-6)
    )

    result = _run(_AUTO, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)

    assert result.collisions == {}
    assert [error.error for error in result.errors] == ["not coplanar"]


def test_collision_plane_relation_offset_tolerance_boundaries() -> None:
    up = np.array([0.0, 0.0, 1.0])
    down = np.array([0.0, 0.0, -1.0])
    diagonal = 2.0  # tolerance = max(1e-9, 1e-9 * 2.0) = 2e-9
    origin_a = np.array([0.0, 0.0, 0.0])

    def _sep(z: float) -> tuple[Any, ...]:
        return (up, origin_a, up, np.array([0.0, 0.0, z]), diagonal)

    # Just inside, exactly at, and just outside the plane-separation tolerance.
    assert _plane_relation(*_sep(1.9e-9)) == "coplanar"
    assert _plane_relation(*_sep(2.0e-9)) == "coplanar"
    assert _plane_relation(*_sep(2.1e-9)) == "parallel_distinct"

    # Antiparallel normals describe the same plane (same plane point).
    assert _plane_relation(up, origin_a, down, origin_a, diagonal) == "coplanar"

    # Translation-invariance: a coplanar pair far from the world origin stays
    # coplanar (the old offset-based test measured absolute plane offsets, so a
    # large coordinate drifted past the tolerance).
    far_a = np.array([1000.0, -500.0, 1e6])
    far_b = np.array([1000.0, -500.0, 1e6])
    assert _plane_relation(up, far_a, up, far_b, diagonal) == "coplanar"

    tilted = np.array([0.0, -math.sqrt(0.5), math.sqrt(0.5)])
    assert _plane_relation(up, origin_a, tilted, origin_a, diagonal) == "not_parallel"


def test_collision_plane_relation_rotation_residual_pinned() -> None:
    """Pin the documented rotation-invariance residual of the separation measure.

    ``|dot(normal_a, origin_b - origin_a)|`` is translation- but not
    rotation-invariant: two planes within the parallel threshold whose plane
    points are displaced along the normal by the tilt read as ``parallel_distinct``
    even though the footprints would overlap. Pinned so a future change does not
    silently flip it either way.
    """
    up = np.array([0.0, 0.0, 1.0])
    diagonal = 2.0
    # A 1e-6 rad tilt about the origin displaces a centroid at in-plane radius 1
    # by ~1e-6 along the normal; at radius 50 m it is ~5e-5, far past tolerance.
    near = np.array([0.0, 0.0, 1e-6])
    assert _plane_relation(up, np.zeros(3), up, near, diagonal) == "parallel_distinct"
    assert (
        _plane_relation(up, np.zeros(3), up, np.array([0.0, 0.0, 1.9e-9]), diagonal)
        == "coplanar"
    )


def test_collision_footprint_offset_within_prefilter_tolerance_collides() -> None:
    """F2: the AABB prefilter must let a tiny coplanar normal offset through.

    Two flat footprints share the [0,2]^2 XY footprint but are separated in z by
    a couple of nanometres — just inside the scale-aware coplanarity tolerance.
    The AABB prefilter's tolerance is what makes this reach the plane-relation
    check and collide; without it the pair is silently dropped before either
    footprint is even inspected.
    """
    context = _context()
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    key_b = _flat_quad(context, "b", _square_corners(0.0, 0.0, 2.0, z=2.0e-9))

    result = _run(_AUTO, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)

    assert result.collisions == {"gen:a": ["gen:b"]}
    assert result.errors == []
    stored = resolve_mesh(context, "inter:intersection_gen:a_gen:b")
    assert math.isclose(stored.area, 4.0, rel_tol=1e-6)


def test_collision_footprint_offset_beyond_prefilter_tolerance_no_collision() -> None:
    """Beyond the prefilter tolerance the pair is a genuine air gap (no error)."""
    context = _context()
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    key_b = _flat_quad(context, "b", _square_corners(0.0, 0.0, 2.0, z=4.0e-9))

    result = _run(_AUTO, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)

    assert result.collisions == {}
    assert result.errors == []
    assert result.operation_meshes == {}


def test_collision_tiny_aabb_gap_solid_pipeline_stays_silent() -> None:
    """The tolerant prefilter must not surface a false error in the solid path.

    Two solid boxes separated by a sub-tolerance AABB gap pass the prefilter but
    the boolean intersection is empty, so the pair is neither a collision nor an
    error. Guards the F2 tolerance for every pair, not just the planar ones.
    """
    context = _context()
    _express_box(context, 1, [0.0, 0.0, 0.0], extents=[1, 1, 1])
    _express_box(context, 2, [1.0 + 2.0e-9, 0.0, 0.0], extents=[1, 1, 1])

    result = _run(
        CollisionSettings(mode="intersection_mesh"),
        CollisionInputs(list_a=[_ref(1)], list_b=[_ref(2)]),
        context,
    )

    assert result.collisions == {}
    assert result.errors == []
    assert result.operation_meshes == {}


def test_collision_planar_synthetic_heavy_meshes_complete_quickly() -> None:
    context = _context()
    # Two coplanar ~9800-triangle footprint grids overlapping on half their area.
    key_a = _grid_mesh(context, "heavy_a", cells=70, cell=0.1, offset_x=0.0)
    key_b = _grid_mesh(context, "heavy_b", cells=70, cell=0.1, offset_x=3.5)

    started = time.monotonic()
    result = _run(_AUTO, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)
    elapsed = time.monotonic() - started

    assert result.collisions == {"gen:heavy_a": ["gen:heavy_b"]}
    assert result.errors == []
    inter_key = result.operation_meshes["gen:heavy_a__gen:heavy_b"]
    assert inter_key is not None
    stored = resolve_mesh(context, inter_key)
    # [3.5,7] x [0,7] overlap: area 24.5.
    assert math.isclose(stored.area, 24.5, rel_tol=1e-6)
    assert elapsed < 30.0


# --- Per-side deduplication and safe key allocation --------------------------


def test_collision_duplicate_side_entries_deduplicated() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0])
    _express_box(context, 2, [1, 0, 0])

    result = _run(
        CollisionSettings(mode="intersection_mesh"),
        CollisionInputs(list_a=[_ref(1), _ref(1)], list_b=[_ref(2)]),
        context,
    )

    # Before per-side dedup this crashed: the second identical ordered pair
    # tried to store under the already-occupied deterministic key.
    assert result.collisions == {"main:expr:1": ["main:expr:2"]}
    assert result.errors == []
    assert result.operation_meshes == {
        "main:expr:1__main:expr:2": "inter:intersection_main:expr:1_main:expr:2"
    }


def test_collision_duplicate_dict_values_deduplicated() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0])
    _express_box(context, 2, [1, 0, 0])

    result = _run(
        CollisionSettings(mode="intersection_mesh"),
        CollisionInputs(
            list_a={"first": _ref(1), "second": _ref(1)},
            list_b={"b": _ref(2)},
        ),
        context,
    )

    assert result.collisions == {"main:expr:1": ["main:expr:2"]}
    assert result.operation_meshes == {
        "main:expr:1__main:expr:2": "inter:intersection_main:expr:1_main:expr:2"
    }


def test_collision_reversed_pairs_are_emitted_separately() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0])
    _express_box(context, 2, [1, 0, 0])

    result = _run(
        CollisionSettings(mode="intersection_mesh"),
        CollisionInputs(list_a=[_ref(1), _ref(2)], list_b=[_ref(1), _ref(2)]),
        context,
    )

    assert result.collisions == {
        "main:expr:1": ["main:expr:2"],
        "main:expr:2": ["main:expr:1"],
    }
    assert sorted(result.operation_meshes) == [
        "main:expr:1__main:expr:2",
        "main:expr:2__main:expr:1",
    ]


def test_collision_occupied_solid_key_gets_suffix() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0])
    _express_box(context, 2, [1, 0, 0])
    base = "inter:intersection_main:expr:1_main:expr:2"
    sentinel = trimesh.creation.box(extents=[0.1, 0.1, 0.1])
    cache_mesh(context, sentinel, key=base)

    result = _run(
        CollisionSettings(mode="intersection_mesh"),
        CollisionInputs(list_a=[_ref(1)], list_b=[_ref(2)]),
        context,
    )

    assert result.operation_meshes == {"main:expr:1__main:expr:2": f"{base}__1"}
    assert context.geometry_cache is not None
    assert f"{base}__1" in context.geometry_cache
    assert context.geometry_cache[base] is sentinel


def test_collision_repeated_run_over_same_pair_allocates_suffix() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0])
    _express_box(context, 2, [1, 0, 0])
    inputs = CollisionInputs(list_a=[_ref(1)], list_b=[_ref(2)])
    base = "inter:intersection_main:expr:1_main:expr:2"

    first = _run(CollisionSettings(mode="intersection_mesh"), inputs, context)
    second = _run(CollisionSettings(mode="intersection_mesh"), inputs, context)

    assert first.operation_meshes == {"main:expr:1__main:expr:2": base}
    assert second.operation_meshes == {"main:expr:1__main:expr:2": f"{base}__1"}
    assert context.geometry_cache is not None
    assert base in context.geometry_cache and f"{base}__1" in context.geometry_cache


def test_collision_allocated_suffix_expands_to_members() -> None:
    """The allocated ``inter:...__1`` key expands back to both original elements.

    This is the real F1 regression: strict split alone would drop a suffixed
    key entirely (it would no longer parse), whereas the scoped ``__N`` strip
    recovers both member express IDs.
    """
    context = _context()
    _express_box(context, 1, [0, 0, 0])
    _express_box(context, 2, [1, 0, 0])
    inputs = CollisionInputs(list_a=[_ref(1)], list_b=[_ref(2)])
    base = "inter:intersection_main:expr:1_main:expr:2"

    # First run occupies the base key; the second must allocate the ``__1`` suffix.
    _run(CollisionSettings(mode="intersection_mesh"), inputs, context)
    second = _run(CollisionSettings(mode="intersection_mesh"), inputs, context)

    allocated = second.operation_meshes["main:expr:1__main:expr:2"]
    assert allocated is not None
    assert allocated == f"{base}__1"
    assert expand_reference(allocated) == [
        ElementRef("main:expr:1", "main", 1),
        ElementRef("main:expr:2", "main", 2),
    ]


def test_collision_planar_occupied_key_gets_suffix() -> None:
    context = _context()
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    key_b = _square(context, "b", 1.0, 1.0, 2.0)
    base = "inter:intersection_gen:a_gen:b"
    cache_mesh(context, trimesh.creation.box(extents=[0.1, 0.1, 0.1]), key=base)

    result = _run(_AUTO, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)

    assert result.operation_meshes == {"gen:a__gen:b": f"{base}__1"}


# --- Settings validation -----------------------------------------------------


def test_collision_settings_reject_removed_collision_domain() -> None:
    # collision_domain is no longer a setting: workflows containing it fail
    # validation instead of being migrated or silently accepted.
    with pytest.raises(ValidationError, match="collision_domain"):
        CollisionSettings.model_validate(
            {"mode": "intersection_mesh", "collision_domain": "auto"}
        )


@pytest.mark.parametrize(
    "mode",
    [
        "boolean",
        "intersection_mesh",
        "difference_a_mesh",
        "difference_b_mesh",
        "non_overlapping_mesh",
        "union_mesh",
    ],
)
def test_collision_settings_accepts_all_modes(mode: str) -> None:
    settings = CollisionSettings.model_validate({"mode": mode})
    assert settings.mode == mode


def test_collision_settings_rejects_unknown_mode() -> None:
    with pytest.raises(ValidationError, match="mode"):
        CollisionSettings.model_validate({"mode": "intersection"})


# --- Automatic per-pair pipeline resolution ----------------------------------


def _open_triangle_soup(context: ExecutionContext, object_id: str) -> str:
    """Volumetric, unrepairable mesh: one triangle in the z=0 plane plus one
    raised triangle, so the soup is genuinely 3D but cannot be repaired
    watertight (fill_holes cannot close it, pymeshfix needs pyvista)."""
    mesh = trimesh.Trimesh(
        vertices=[
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [0.0, 1.0, 0.0],
            [0.5, 0.5, 1.0],
            [1.5, 0.5, 1.0],
            [1.0, 1.5, 1.2],
        ],
        faces=[[0, 1, 2], [3, 4, 5]],
        process=False,
    )
    cache_mesh(context, mesh, object_id=object_id)
    return f"gen:{object_id}"


def test_collision_auto_volumetric_above_plane_no_collision() -> None:
    context = _context()
    # A footprint tilted 45 degrees about the x-axis lies in the y = z plane;
    # a box placed strictly on its y > z side still overlaps the footprint's
    # AABB, so the slice pipeline runs but finds no cross-section.
    key_foot = _flat_quad(
        context,
        "foot",
        _tilted_about_x(_square_corners(0.0, -1.0, 2.0), math.pi / 4),
    )
    box = trimesh.creation.box(extents=[2, 2, 2])
    box.apply_translation([1.0, 1.5, -1.0])
    cache_mesh(context, box, object_id="box")

    result = _run(
        _AUTO, CollisionInputs(list_a=["gen:box"], list_b=[key_foot]), context
    )

    # The AABBs overlap, but the box never crosses the tilted footprint's
    # plane: no cross-section, no collision.
    assert result.collisions == {}
    assert result.errors == []
    assert result.operation_meshes == {}


def test_collision_auto_volumetric_below_plane_no_collision() -> None:
    context = _context()
    # Mirror of the above-plane test: the same tilted footprint (lying in the
    # y = z plane), but with the box strictly on its y < z side, still
    # overlapping the footprint's AABB.
    key_foot = _flat_quad(
        context,
        "foot",
        _tilted_about_x(_square_corners(0.0, -1.0, 2.0), math.pi / 4),
    )
    box = trimesh.creation.box(extents=[2, 2, 2])
    box.apply_translation([1.0, -1.5, 1.0])
    cache_mesh(context, box, object_id="box")

    result = _run(
        _AUTO, CollisionInputs(list_a=["gen:box"], list_b=[key_foot]), context
    )

    # The AABBs overlap, but the box never crosses the tilted footprint's
    # plane from either side: no cross-section, no collision.
    assert result.collisions == {}
    assert result.errors == []
    assert result.operation_meshes == {}


def test_collision_auto_tangency_on_plane_counts_as_collision() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 1])  # spans z 0..2: rests exactly on z=0
    key_foot = _square(context, "foot", -1.0, -1.0, 2.0)  # the bottom face

    result = _run(_AUTO, CollisionInputs(list_a=[_ref(1)], list_b=[key_foot]), context)

    # Tangent contact slices to the full bottom face: a collision with the full
    # face area (matches FCL's touching behaviour; a strict boolean
    # intersection would be zero-volume).
    assert result.collisions == {"main:expr:1": [key_foot]}
    assert result.errors == []
    inter_key = f"inter:intersection_{_ref(1)}_{key_foot}"
    assert result.operation_meshes == {f"{_ref(1)}__{key_foot}": inter_key}
    stored = resolve_mesh(context, inter_key)
    assert math.isclose(stored.area, 4.0, rel_tol=1e-9)


def test_collision_auto_tangency_from_below_counts_as_collision() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, -1])  # spans z -2..0: top face exactly at z=0
    key_foot = _square(context, "foot", -1.0, -1.0, 2.0)  # the top face

    result = _run(_AUTO, CollisionInputs(list_a=[_ref(1)], list_b=[key_foot]), context)

    # Tangent contact from below slices to the full top face: trimesh only
    # emits a tangent face for material on the +normal side, so the slice is
    # retried with the flipped normal (e.g. a slab under the projection plane).
    assert result.collisions == {"main:expr:1": [key_foot]}
    assert result.errors == []
    inter_key = f"inter:intersection_{_ref(1)}_{key_foot}"
    assert result.operation_meshes == {f"{_ref(1)}__{key_foot}": inter_key}
    stored = resolve_mesh(context, inter_key)
    assert math.isclose(stored.area, 4.0, rel_tol=1e-9)


def test_collision_auto_slab_shaped_tangency_from_below_counts_as_collision() -> None:
    context = _context()
    # The live model's geometry: a thin slab whose top face sits exactly in the
    # footprint's plane (z=0), with the material strictly below.
    _express_box(context, 1, [0, 0, -0.125], extents=[2, 2, 0.25])  # z -0.25..0
    key_foot = _square(context, "foot", 0.0, 0.0, 2.0)

    result = _run(_AUTO, CollisionInputs(list_a=[_ref(1)], list_b=[key_foot]), context)

    # Cross-section [-1,1]^2 intersects the footprint [0,2]^2 on [0,1]^2.
    assert result.collisions == {"main:expr:1": [key_foot]}
    assert result.errors == []
    inter_key = f"inter:intersection_{_ref(1)}_{key_foot}"
    assert result.operation_meshes == {f"{_ref(1)}__{key_foot}": inter_key}
    stored = resolve_mesh(context, inter_key)
    assert math.isclose(stored.area, 1.0, rel_tol=1e-9)


def test_collision_auto_composite_cross_and_tangent_legs_count() -> None:
    """F4: a single slice misses a leg tangent from the opposite side.

    The composite volumetric mesh crosses the plane in one region (its
    cross-section is emitted on the +normal slice) *and* has a separate leg whose
    top face sits exactly in the plane from below. trimesh emits a tangent face
    only when the material lies on the slice's +normal side, so the tangent leg
    is missing from a one-directional slice. Slicing both directions and
    combining the cross-sections is what makes the collision with a footprint
    over the tangent leg detectable.
    """
    context = _context()
    crossing = trimesh.creation.box(extents=[1.0, 1.0, 2.0])
    crossing.apply_translation([-2.0, 0.0, 0.0])  # z -1..1, crosses z=0
    tangent = trimesh.creation.box(extents=[1.0, 1.0, 2.0])
    tangent.apply_translation([2.0, 0.0, -1.0])  # z -2..0, tangent from below
    composite = trimesh.util.concatenate([crossing, tangent])
    assert composite.is_watertight
    cache_mesh(context, composite, object_id="composite")

    key_foot = _square(context, "foot", 1.5, -0.5, 1.0)  # overlaps the tangent leg

    result = _run(
        _AUTO, CollisionInputs(list_a=["gen:composite"], list_b=[key_foot]), context
    )

    assert result.collisions == {"gen:composite": [key_foot]}
    assert result.errors == []
    inter_key = f"inter:intersection_gen:composite_{key_foot}"
    assert result.operation_meshes == {"gen:composite__" + key_foot: inter_key}
    stored = resolve_mesh(context, inter_key)
    assert math.isclose(stored.area, 1.0, rel_tol=1e-9)


def test_collision_auto_containment_of_footprint_counts_as_collision() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0])  # cross-section [-1,1]^2 at z=0
    key_foot = _square(context, "foot", 0.25, 0.25, 0.5)

    result = _run(_AUTO, CollisionInputs(list_a=[_ref(1)], list_b=[key_foot]), context)

    # The footprint lies entirely inside the cross-section: plane-region
    # occupancy counts as a collision (differs from FCL's surface-contact-only
    # semantics, where a footprint strictly inside the volume would not touch).
    assert result.collisions == {"main:expr:1": [key_foot]}
    assert result.errors == []
    stored = resolve_mesh(context, f"inter:intersection_{_ref(1)}_{key_foot}")
    assert math.isclose(stored.area, 0.25, rel_tol=1e-9)


def test_collision_auto_slice_edge_contact_no_collision() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0])  # cross-section [-1,1]^2 at z=0
    key_foot = _square(context, "foot", 1.0, 0.0, 2.0)  # touches only at x=1

    result = _run(_AUTO, CollisionInputs(list_a=[_ref(1)], list_b=[key_foot]), context)

    assert result.collisions == {}
    assert result.errors == []
    assert result.operation_meshes == {}


def test_collision_auto_mixed_list_resolves_each_pair_by_geometry() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0])  # volumetric, spans z -1..1
    _express_box(context, 2, [0.5, 0, 0])  # volumetric partner of 1
    key_a = _square(context, "a", 50.0, 50.0, 2.0)
    key_b = _square(context, "b", 50.5, 50.5, 2.0)
    key_c = _square(context, "c", 0.0, 0.0, 2.0)

    result = _run(
        _AUTO,
        CollisionInputs(list_a=[_ref(1), key_a], list_b=[_ref(2), key_b, key_c]),
        context,
    )

    # vol x vol runs the solid pipeline (stored volumetric intersection mesh),
    # vol x planar is sliced (cross-section [-1,1]^2 overlaps key_c on
    # [0,1]^2), planar x planar overlaps in 2D ([50.5,52]^2); the far-apart
    # AABB-disjoint combinations are skipped silently.
    assert result.collisions == {_ref(1): [_ref(2), key_c], key_a: [key_b]}
    assert result.errors == []
    vol_vol_key = f"inter:intersection_{_ref(1)}_{_ref(2)}"
    assert result.operation_meshes[f"{_ref(1)}__{_ref(2)}"] == vol_vol_key
    assert resolve_mesh(context, vol_vol_key).volume > 0
    slice_key = f"inter:intersection_{_ref(1)}_{key_c}"
    assert result.operation_meshes[f"{_ref(1)}__{key_c}"] == slice_key
    assert math.isclose(resolve_mesh(context, slice_key).area, 1.0, rel_tol=1e-9)
    planar_key = f"inter:intersection_{key_a}_{key_b}"
    assert result.operation_meshes[f"{key_a}__{key_b}"] == planar_key
    assert math.isclose(resolve_mesh(context, planar_key).area, 2.25, rel_tol=1e-9)


def test_collision_auto_unrepairable_volumetric_falls_back_to_fcl() -> None:
    context = _context()
    soup = _open_triangle_soup(context, "soup")
    key_foot = _square(context, "foot", 0.0, 0.0, 2.0)

    result = _run(_AUTO, CollisionInputs(list_a=[soup], list_b=[key_foot]), context)

    # The soup cannot be repaired watertight, so the slice fails and FCL
    # decides the pair on the raw meshes: collision reported, null mesh.
    assert result.collisions == {"gen:soup": [key_foot]}
    assert result.errors == []
    assert result.operation_meshes == {"gen:soup__gen:foot": None}


def test_collision_auto_unrepairable_volumetric_without_contact_no_collision() -> None:
    context = _context()
    # Footprint tilted into the y = z plane; an unrepairable two-triangle soup
    # strictly on its y > z side still overlaps the footprint's AABB.
    key_foot = _flat_quad(
        context,
        "foot",
        _tilted_about_x(_square_corners(0.0, -1.0, 2.0), math.pi / 4),
    )
    soup = trimesh.Trimesh(
        vertices=[
            [1.0, 0.3, -1.0],
            [2.0, 0.3, -1.0],
            [1.0, 0.7, -1.0],
            [1.5, 0.4, -0.6],
            [2.3, 0.4, -0.6],
            [1.9, 0.9, -0.5],
        ],
        faces=[[0, 1, 2], [3, 4, 5]],
        process=False,
    )
    cache_mesh(context, soup, object_id="soup")

    result = _run(
        _AUTO, CollisionInputs(list_a=["gen:soup"], list_b=[key_foot]), context
    )

    # The slice fails (unrepairable) and FCL finds no contact: the pair is
    # silently non-colliding, without an error.
    assert result.collisions == {}
    assert result.errors == []
    assert result.operation_meshes == {}


def _no_solid_collision(mesh_a: trimesh.Trimesh, mesh_b: trimesh.Trimesh) -> None:
    """Stub for ``fcl_solid_collision`` reporting the backend unavailable."""


def _no_triangulation(*args: Any, **kwargs: Any) -> None:
    """Stub for ``triangulate_and_lift`` that cannot triangulate the overlap."""


def test_collision_slice_failure_with_fcl_unavailable_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F10: a slice failure with FCL unavailable surfaces a per-pair error.

    Without the monkeypatch the fallback would use a real FCL query; forcing
    ``fcl_solid_collision`` to ``None`` exercises the "slice failed: ...
    and FCL could not decide" path deterministically.
    """
    context = _context()
    soup = _open_triangle_soup(context, "soup")
    key_foot = _square(context, "foot", 0.0, 0.0, 2.0)
    monkeypatch.setattr(collision_module, "fcl_solid_collision", _no_solid_collision)

    result = _run(_AUTO, CollisionInputs(list_a=[soup], list_b=[key_foot]), context)

    assert result.collisions == {}
    assert [error.error for error in result.errors] == ["slice failed: non-watertight"]
    assert result.operation_meshes == {}


def test_collision_triangulation_failure_stores_null_mesh(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F10: a failed triangulation keeps the collision but stores a null mesh.

    ``triangulate_and_lift`` returning ``None`` (e.g. a degenerate overlap that
    cannot be triangulated) must not suppress the reported collision in
    'intersection_mesh' mode; the pair key maps to ``None``.
    """
    context = _context()
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    key_b = _square(context, "b", 1.0, 1.0, 2.0)
    monkeypatch.setattr(collision_module, "triangulate_and_lift", _no_triangulation)

    result = _run(_AUTO, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)

    assert result.collisions == {"gen:a": ["gen:b"]}
    assert result.errors == []
    assert result.operation_meshes == {"gen:a__gen:b": None}


def test_collision_off_origin_coplanar_pair_collides() -> None:
    """F3: a coplanar overlapping pair away from the world origin still collides.

    The translation-invariant plane-relation measure must classify these two
    footprints (whose planes are far from the origin) as coplanar rather than
    ``parallel_distinct`` (which is what the old offset-based measure could drift
    into on georeferenced coordinates).
    """
    context = _context()
    key_a = _flat_quad(context, "a", _square_corners(1.0, 11.0, 2.0))
    # Same plane, reversed winding (antiparallel normal), same location.
    key_b = _flat_quad(context, "b", _square_corners(1.0, 11.0, 2.0)[::-1])

    result = _run(_AUTO, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)

    assert result.collisions == {"gen:a": ["gen:b"]}
    assert result.errors == []
    stored = resolve_mesh(context, "inter:intersection_gen:a_gen:b")
    assert math.isclose(stored.area, 4.0, rel_tol=1e-9)


def test_collision_auto_sliced_pair_reversed_order_also_resolves() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0])
    key_foot = _square(context, "foot", 0.0, 0.0, 2.0)

    # Planar side on A, volumetric side on B: the slice still works and the
    # pair is grouped under side A. Cross-section [-1,1]^2 overlaps the
    # footprint [0,2]^2 on [0,1]^2.
    result = _run(_AUTO, CollisionInputs(list_a=[key_foot], list_b=[_ref(1)]), context)

    assert result.collisions == {key_foot: [_ref(1)]}
    assert result.errors == []
    inter_key = f"inter:intersection_{key_foot}_{_ref(1)}"
    assert result.operation_meshes == {f"{key_foot}__{_ref(1)}": inter_key}
    stored = resolve_mesh(context, inter_key)
    assert math.isclose(stored.area, 1.0, rel_tol=1e-9)
    assert stored.bounds[0][2] == stored.bounds[1][2] == 0.0


def test_collision_auto_footprints_same_plane_both_slice_volumetric_mesh(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two footprints on the same plane share the volumetric mesh's one cached
    cross-section (two section calls: both normal directions, cached once), and
    each footprint gets its correct overlap mesh."""
    context = _context()
    _express_box(context, 1, [0, 0, 0])  # spans z -1..1, cross-section [-1,1]^2
    key_a = _square(context, "a", 0.0, 0.0, 0.5)
    key_b = _square(context, "b", 0.5, 0.5, 0.5)

    original_section = trimesh.Trimesh.section
    calls = {"count": 0}

    def counting_section(mesh: Any, *args: Any, **kwargs: Any) -> Any:
        calls["count"] += 1
        return original_section(mesh, *args, **kwargs)

    monkeypatch.setattr(trimesh.Trimesh, "section", counting_section)

    result = _run(
        _AUTO, CollisionInputs(list_a=[_ref(1)], list_b=[key_a, key_b]), context
    )

    # After the F4 dual-normal fix the cross-section is sliced once in each
    # normal direction and cached, not once per footprint.
    assert calls["count"] == 2
    assert result.collisions == {"main:expr:1": [key_a, key_b]}
    assert result.errors == []
    stored_a = resolve_mesh(context, f"inter:intersection_{_ref(1)}_{key_a}")
    stored_b = resolve_mesh(context, f"inter:intersection_{_ref(1)}_{key_b}")
    assert math.isclose(stored_a.area, 0.25, rel_tol=1e-9)
    assert math.isclose(stored_b.area, 0.25, rel_tol=1e-9)


def test_collision_auto_repeated_run_over_same_pair_allocates_suffix() -> None:
    context = _context()
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    key_b = _square(context, "b", 1.0, 1.0, 2.0)
    inputs = CollisionInputs(list_a=[key_a], list_b=[key_b])
    base = "inter:intersection_gen:a_gen:b"

    first = _run(_AUTO, inputs, context)
    second = _run(_AUTO, inputs, context)

    assert first.operation_meshes == {"gen:a__gen:b": base}
    assert second.operation_meshes == {"gen:a__gen:b": f"{base}__1"}
    assert context.geometry_cache is not None
    assert base in context.geometry_cache and f"{base}__1" in context.geometry_cache


# --- Boolean operation modes -------------------------------------------------
#
# Collision detection is unchanged (intersection-based) in every mode; the
# chosen operation is computed only after a pair is confirmed colliding. A/B
# are always the list_a / list_b sides respectively.


@pytest.mark.parametrize(
    ("mode", "op", "expected_volume"),
    [
        ("intersection_mesh", "intersection", 4.0),
        ("difference_a_mesh", "difference_a", 4.0),
        ("difference_b_mesh", "difference_b", 4.0),
        ("non_overlapping_mesh", "non_overlapping", 8.0),
        ("union_mesh", "union", 12.0),
    ],
)
def test_collision_solid_operation_modes(
    mode: str, op: str, expected_volume: float
) -> None:
    context = _context()
    # A spans x -1..1, B spans x 0..2; overlap is x 0..1 (volume 4).
    _express_box(context, 1, [0, 0, 0], extents=[2, 2, 2])
    _express_box(context, 2, [1, 0, 0], extents=[2, 2, 2])

    result = _run(
        CollisionSettings.model_validate({"mode": mode}),
        CollisionInputs(list_a=[_ref(1)], list_b=[_ref(2)]),
        context,
    )

    assert result.collisions == {"main:expr:1": ["main:expr:2"]}
    assert result.errors == []
    key = f"inter:{op}_main:expr:1_main:expr:2"
    assert result.operation_meshes == {"main:expr:1__main:expr:2": key}
    stored = resolve_mesh(context, key)
    assert math.isclose(stored.volume, expected_volume, rel_tol=1e-6)


def test_collision_solid_contained_pair_difference_a_is_null() -> None:
    context = _context()
    # A (1 m cube) is fully contained in B (3 m cube).
    _express_box(context, 1, [0, 0, 0], extents=[1, 1, 1])
    _express_box(context, 2, [0, 0, 0], extents=[3, 3, 3])

    result = _run(
        CollisionSettings(mode="difference_a_mesh"),
        CollisionInputs(list_a=[_ref(1)], list_b=[_ref(2)]),
        context,
    )

    # The pair still collides (detection is intersection-based); only the
    # empty operation result is stored as null, with no new error.
    assert result.collisions == {"main:expr:1": ["main:expr:2"]}
    assert result.errors == []
    assert result.operation_meshes == {"main:expr:1__main:expr:2": None}


def test_collision_solid_contained_pair_non_overlapping_is_non_empty() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0], extents=[1, 1, 1])
    _express_box(context, 2, [0, 0, 0], extents=[3, 3, 3])

    result = _run(
        CollisionSettings(mode="non_overlapping_mesh"),
        CollisionInputs(list_a=[_ref(1)], list_b=[_ref(2)]),
        context,
    )

    assert result.collisions == {"main:expr:1": ["main:expr:2"]}
    assert result.errors == []
    key = "inter:non_overlapping_main:expr:1_main:expr:2"
    assert result.operation_meshes == {"main:expr:1__main:expr:2": key}
    stored = resolve_mesh(context, key)
    # B minus A is a 27 - 1 = 26 m3 shell with a cavity.
    assert math.isclose(stored.volume, 26.0, rel_tol=1e-6)


def test_collision_solid_identical_pair_non_overlapping_stores_null() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0], extents=[2, 2, 2])
    _express_box(context, 2, [0, 0, 0], extents=[2, 2, 2])

    result = _run(
        CollisionSettings(mode="non_overlapping_mesh"),
        CollisionInputs(list_a=[_ref(1)], list_b=[_ref(2)]),
        context,
    )

    assert result.collisions == {"main:expr:1": ["main:expr:2"]}
    assert result.errors == []
    assert result.operation_meshes == {"main:expr:1__main:expr:2": None}


@pytest.mark.parametrize(
    ("mode", "op", "expected_area"),
    [
        ("intersection_mesh", "intersection", 1.0),
        ("difference_a_mesh", "difference_a", 3.0),
        ("difference_b_mesh", "difference_b", 3.0),
        ("non_overlapping_mesh", "non_overlapping", 6.0),
        ("union_mesh", "union", 7.0),
    ],
)
def test_collision_planar_operation_modes(
    mode: str, op: str, expected_area: float
) -> None:
    context = _context()
    # A = [0,2]^2, B = [1,3]^2; overlap = [1,2]^2 (area 1).
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    key_b = _square(context, "b", 1.0, 1.0, 2.0)

    result = _run(
        CollisionSettings.model_validate({"mode": mode}),
        CollisionInputs(list_a=[key_a], list_b=[key_b]),
        context,
    )

    assert result.collisions == {"gen:a": ["gen:b"]}
    assert result.errors == []
    key = f"inter:{op}_gen:a_gen:b"
    assert result.operation_meshes == {"gen:a__gen:b": key}
    stored = resolve_mesh(context, key)
    assert math.isclose(stored.area, expected_area, rel_tol=1e-9)
    assert stored.bounds[0][2] == stored.bounds[1][2] == 0.0


def test_collision_planar_contained_pair_difference_a_is_null() -> None:
    context = _context()
    # A = [0,2]^2 is fully contained in B = [-1,3]^2.
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    key_b = _square(context, "b", -1.0, -1.0, 4.0)

    result = _run(
        CollisionSettings(mode="difference_a_mesh"),
        CollisionInputs(list_a=[key_a], list_b=[key_b]),
        context,
    )

    assert result.collisions == {"gen:a": ["gen:b"]}
    assert result.errors == []
    assert result.operation_meshes == {"gen:a__gen:b": None}


def test_collision_planar_contained_pair_non_overlapping_is_non_empty() -> None:
    context = _context()
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    key_b = _square(context, "b", -1.0, -1.0, 4.0)

    result = _run(
        CollisionSettings(mode="non_overlapping_mesh"),
        CollisionInputs(list_a=[key_a], list_b=[key_b]),
        context,
    )

    assert result.collisions == {"gen:a": ["gen:b"]}
    assert result.errors == []
    key = "inter:non_overlapping_gen:a_gen:b"
    assert result.operation_meshes == {"gen:a__gen:b": key}
    # B minus A is a 4x4 square with a 2x2 hole: area 16 - 4 = 12.
    assert math.isclose(resolve_mesh(context, key).area, 12.0, rel_tol=1e-9)


def test_collision_union_mode_does_not_emit_disjoint_pairs() -> None:
    context = _context()
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    key_b = _square(context, "b", 10.0, 10.0, 2.0)

    result = _run(
        CollisionSettings(mode="union_mesh"),
        CollisionInputs(list_a=[key_a], list_b=[key_b]),
        context,
    )

    # Only overlapping pairs produce stored results; a disjoint pair never
    # collides and its union is not stored.
    assert result.collisions == {}
    assert result.errors == []
    assert result.operation_meshes == {}


@pytest.mark.parametrize(
    ("mode", "op", "expected_area"),
    [
        ("intersection_mesh", "intersection", 1.0),
        ("difference_a_mesh", "difference_a", 3.0),
        ("difference_b_mesh", "difference_b", None),
        ("non_overlapping_mesh", "non_overlapping", 3.0),
        ("union_mesh", "union", 4.0),
    ],
)
def test_collision_slice_operation_modes(
    mode: str, op: str, expected_area: float | None
) -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0], extents=[2, 2, 2])  # cross [-1,1]^2
    key_foot = _square(context, "foot", 0.0, 0.0, 1.0)  # [0,1]^2 inside cross

    result = _run(
        CollisionSettings.model_validate({"mode": mode}),
        CollisionInputs(list_a=[_ref(1)], list_b=[key_foot]),
        context,
    )

    assert result.collisions == {"main:expr:1": [key_foot]}
    assert result.errors == []
    pair_key = f"{_ref(1)}__{key_foot}"
    if expected_area is None:
        assert result.operation_meshes == {pair_key: None}
        return
    key = f"inter:{op}_{_ref(1)}_{key_foot}"
    assert result.operation_meshes == {pair_key: key}
    assert math.isclose(resolve_mesh(context, key).area, expected_area, rel_tol=1e-9)


def test_collision_slice_differences_follow_pair_order() -> None:
    """Slice differences are 2D operations in pair order (A = list_a side)."""
    context = _context()
    _express_box(context, 1, [0, 0, 0], extents=[2, 2, 2])  # cross [-1,1]^2
    key_foot = _square(context, "foot", 0.0, 0.0, 1.0)  # [0,1]^2 inside cross

    # A = volumetric box, B = planar footprint:
    # difference_a = cross \ footprint (area 3); difference_b = footprint \ cross (empty).
    result_a = _run(
        CollisionSettings(mode="difference_a_mesh"),
        CollisionInputs(list_a=[_ref(1)], list_b=[key_foot]),
        context,
    )
    key = f"inter:difference_a_{_ref(1)}_{key_foot}"
    assert result_a.operation_meshes == {f"{_ref(1)}__{key_foot}": key}
    assert math.isclose(resolve_mesh(context, key).area, 3.0, rel_tol=1e-9)

    # Reversed pair: A = planar footprint, B = volumetric box.
    # difference_a = footprint \ cross (empty), difference_b = cross \ footprint (area 3).
    result_reversed_a = _run(
        CollisionSettings(mode="difference_a_mesh"),
        CollisionInputs(list_a=[key_foot], list_b=[_ref(1)]),
        context,
    )
    assert result_reversed_a.collisions == {key_foot: [_ref(1)]}
    assert result_reversed_a.operation_meshes == {f"{key_foot}__{_ref(1)}": None}

    result_reversed_b = _run(
        CollisionSettings(mode="difference_b_mesh"),
        CollisionInputs(list_a=[key_foot], list_b=[_ref(1)]),
        context,
    )
    key_b = f"inter:difference_b_{key_foot}_{_ref(1)}"
    assert result_reversed_b.operation_meshes == {f"{key_foot}__{_ref(1)}": key_b}
    assert math.isclose(resolve_mesh(context, key_b).area, 3.0, rel_tol=1e-9)


def test_collision_solid_operation_fcl_fallback_stores_null() -> None:
    context = _context()
    soup = _open_triangle_soup(context, "broken")
    _express_box(context, 2, [0, 0, 0])

    result = _run(
        CollisionSettings(mode="difference_a_mesh"),
        CollisionInputs(list_a=[soup], list_b=[_ref(2)]),
        context,
    )

    # The solid boolean cannot run on the unrepairable soup; FCL decides the
    # collision, so the pair is reported with a null operation mesh.
    assert result.collisions == {"gen:broken": ["main:expr:2"]}
    assert result.errors == []
    assert result.operation_meshes == {"gen:broken__main:expr:2": None}


def test_collision_difference_mode_allocates_suffix_and_expands() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0])
    _express_box(context, 2, [1, 0, 0])
    base = "inter:difference_a_main:expr:1_main:expr:2"
    cache_mesh(context, trimesh.creation.box(extents=[0.1, 0.1, 0.1]), key=base)

    result = _run(
        CollisionSettings(mode="difference_a_mesh"),
        CollisionInputs(list_a=[_ref(1)], list_b=[_ref(2)]),
        context,
    )

    allocated = f"{base}__1"
    assert result.operation_meshes == {"main:expr:1__main:expr:2": allocated}
    assert expand_reference(allocated) == [
        ElementRef("main:expr:1", "main", 1),
        ElementRef("main:expr:2", "main", 2),
    ]
