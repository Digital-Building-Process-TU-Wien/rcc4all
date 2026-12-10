from __future__ import annotations

import asyncio
import math
import time
from typing import Any, cast

import numpy as np
import pytest
import trimesh
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from conftest import main_ref as _ref
from rcc4all_runner.nodes.base import ExecutionContext
from rcc4all_runner.nodes.collision.collision import (
    CollisionInputs,
    CollisionResult,
    CollisionSettings,
    _plane_relation,  # pyright: ignore[reportPrivateUsage]
    collision,
)
from rcc4all_runner.util.geometry import cache_mesh, resolve_mesh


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
    context = _context()
    open_mesh = trimesh.Trimesh(
        vertices=[[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]],
        faces=[[0, 1, 2]],
        process=False,
    )
    cache_mesh(context, open_mesh, object_id="broken")
    _express_box(context, 2, [0, 0, 0])

    result = _run(
        CollisionSettings(),
        CollisionInputs(list_a=["gen:broken"], list_b=[_ref(2)]),
        context,
    )

    assert result.collisions == {"gen:broken": ["main:expr:2"]}
    assert result.errors == []
    assert result.intersection_meshes == {}


def test_collision_non_watertight_disjoint_no_collision() -> None:
    context = _context()
    open_mesh = trimesh.Trimesh(
        vertices=[[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]],
        faces=[[0, 1, 2]],
        process=False,
    )
    cache_mesh(context, open_mesh, object_id="broken")
    _express_box(context, 2, [10, 0, 0], extents=[1, 1, 1])

    result = _run(
        CollisionSettings(),
        CollisionInputs(list_a=["gen:broken"], list_b=[_ref(2)]),
        context,
    )

    assert result.collisions == {}
    assert result.errors == []


def test_collision_non_watertight_inside_convex_reports_collision() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0], extents=[2, 2, 2])
    floating_triangle = trimesh.Trimesh(
        vertices=[[0.0, 0.0, 0.0], [0.5, 0.0, 0.0], [0.0, 0.5, 0.0]],
        faces=[[0, 1, 2]],
        process=False,
    )
    cache_mesh(context, floating_triangle, object_id="floating")

    result = _run(
        CollisionSettings(),
        CollisionInputs(list_a=["gen:floating"], list_b=[_ref(1)]),
        context,
    )

    assert result.collisions == {"gen:floating": ["main:expr:1"]}
    assert result.errors == []
    assert result.intersection_meshes == {}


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


def test_collision_mode_boolean_stores_no_intersection_mesh() -> None:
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
    assert result.intersection_meshes == {}
    assert (
        context.geometry_cache is None
        or "inter:intersection_main:expr:1_main:expr:2" not in context.geometry_cache
    )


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
    assert result.intersection_meshes == {
        "main:expr:1__main:expr:2": "inter:intersection_main:expr:1_main:expr:2"
    }
    assert context.geometry_cache is not None
    key = "inter:intersection_main:expr:1_main:expr:2"
    assert key in context.geometry_cache
    assert resolve_mesh(context, key).volume > 0


def test_collision_mode_intersection_mesh_fcl_pair_gets_null() -> None:
    context = _context()
    open_mesh = trimesh.Trimesh(
        vertices=[[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]],
        faces=[[0, 1, 2]],
        process=False,
    )
    cache_mesh(context, open_mesh, object_id="broken")
    _express_box(context, 2, [0, 0, 0])

    result = _run(
        CollisionSettings(mode="intersection_mesh"),
        CollisionInputs(list_a=["gen:broken"], list_b=[_ref(2)]),
        context,
    )

    assert result.collisions == {"gen:broken": ["main:expr:2"]}
    assert result.errors == []
    assert result.intersection_meshes == {"gen:broken__main:expr:2": None}
    assert (
        context.geometry_cache is None
        or "inter:intersection_gen:broken_main:expr:2" not in context.geometry_cache
    )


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


# --- Planar collision domain -------------------------------------------------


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


_PLANAR = CollisionSettings(mode="intersection_mesh", collision_domain="planar")


def test_collision_planar_overlapping_footprints_store_positive_area_mesh() -> None:
    context = _context()
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    key_b = _square(context, "b", 1.0, 1.0, 2.0)

    result = _run(_PLANAR, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)

    assert result.collisions == {"gen:a": ["gen:b"]}
    assert result.errors == []
    inter_key = "inter:planar_intersection_gen:a_gen:b"
    assert result.intersection_meshes == {"gen:a__gen:b": inter_key}
    stored = resolve_mesh(context, inter_key)
    # The overlap is the unit square [1,2]^2, stored flat in the z=0 plane.
    assert math.isclose(stored.area, 1.0, rel_tol=1e-9)
    assert stored.bounds[0][2] == stored.bounds[1][2] == 0.0
    assert len(stored.faces) > 0


def test_collision_planar_disjoint_footprints_not_emitted() -> None:
    context = _context()
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    key_b = _square(context, "b", 10.0, 10.0, 2.0)

    result = _run(_PLANAR, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)

    assert result.collisions == {}
    assert result.errors == []
    assert result.intersection_meshes == {}


def test_collision_planar_edge_only_contact_not_emitted() -> None:
    context = _context()
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    key_b = _square(context, "b", 2.0, 0.0, 2.0)

    result = _run(_PLANAR, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)

    assert result.collisions == {}
    assert result.errors == []


def test_collision_planar_point_only_contact_not_emitted() -> None:
    context = _context()
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    key_b = _square(context, "b", 2.0, 2.0, 2.0)

    result = _run(_PLANAR, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)

    assert result.collisions == {}
    assert result.errors == []


def test_collision_planar_hole_is_preserved_in_intersection_mesh() -> None:
    context = _context()
    key_a = _ring_mesh(context, "ring")
    key_b = _square(context, "b", 0.5, 0.5, 3.0)

    result = _run(_PLANAR, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)

    assert result.collisions == {"gen:ring": ["gen:b"]}
    assert result.errors == []
    stored = resolve_mesh(context, "inter:planar_intersection_gen:ring_gen:b")
    # [0.5,3.5]^2 overlap minus the [1,3]^2 hole: area 9 - 4 = 5, hole intact.
    assert math.isclose(stored.area, 5.0, rel_tol=1e-9)
    footprint = _unioned_footprint(stored)
    assert isinstance(footprint, Polygon)
    assert len(footprint.interiors) == 1


def test_collision_planar_disconnected_islands_are_preserved() -> None:
    context = _context()
    key_a = _two_islands_mesh(context, "islands")
    key_b = _square(context, "b", 0.0, 0.0, 4.0)

    result = _run(_PLANAR, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)

    assert result.collisions == {"gen:islands": ["gen:b"]}
    assert result.errors == []
    stored = resolve_mesh(context, "inter:planar_intersection_gen:islands_gen:b")
    assert math.isclose(stored.area, 2.0, rel_tol=1e-9)
    footprint = _unioned_footprint(stored)
    assert isinstance(footprint, MultiPolygon)
    assert len(footprint.geoms) == 2


def test_collision_planar_non_planar_input_fails_fast_naming_key() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0])  # a 3D box: genuinely non-planar
    key_flat = _square(context, "flat", 0.0, 0.0, 2.0)

    with pytest.raises(ValueError, match="is not planar") as exc_info:
        _run(
            _PLANAR,
            CollisionInputs(list_a=[_ref(1), key_flat], list_b=[key_flat]),
            context,
        )
    assert "main:expr:1" in str(exc_info.value)


def test_collision_planar_parallel_distinct_planes_no_error() -> None:
    context = _context()
    key_a = _flat_quad(context, "a", _square_corners(0.0, 0.0, 2.0, z=0.0))
    key_b = _flat_quad(context, "b", _square_corners(0.0, 0.0, 2.0, z=5.0))

    result = _run(_PLANAR, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)

    # Parallel planes never pass the 3D AABB prefilter: skipped, no error.
    assert result.collisions == {}
    assert result.errors == []


def test_collision_planar_non_parallel_planes_report_not_coplanar() -> None:
    context = _context()
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    # Quad tilted 45 degrees about the x-axis, overlapping a's AABB.
    key_b = _flat_quad(
        context,
        "b",
        _tilted_about_x(_square_corners(1.0, -1.0, 2.0), math.pi / 4),
    )

    result = _run(_PLANAR, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)

    assert result.collisions == {}
    assert len(result.errors) == 1
    assert result.errors[0].key_a == "gen:a"
    assert result.errors[0].key_b == "gen:b"
    assert result.errors[0].error == "not coplanar"
    assert result.intersection_meshes == {}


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
            _PLANAR,
            CollisionInputs(list_a=[degenerate], list_b=[key_quad]),
            context,
        )
        assert result.collisions == {}
        assert result.errors == []
        assert result.intersection_meshes == {}


def test_collision_planar_aabb_disjoint_non_parallel_pair_no_error() -> None:
    context = _context()
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    key_b = _flat_quad(
        context,
        "b",
        _tilted_about_x(_square_corners(50.0, -1.0, 2.0), math.pi / 4),
    )

    result = _run(_PLANAR, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)

    # Non-parallel planes far apart: the AABB prefilter skips them silently.
    assert result.collisions == {}
    assert result.errors == []


def test_collision_planar_boolean_mode_stores_no_mesh() -> None:
    context = _context()
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    key_b = _square(context, "b", 1.0, 1.0, 2.0)

    result = _run(
        CollisionSettings(mode="boolean", collision_domain="planar"),
        CollisionInputs(list_a=[key_a], list_b=[key_b]),
        context,
    )

    assert result.collisions == {"gen:a": ["gen:b"]}
    assert result.errors == []
    assert result.intersection_meshes == {}
    assert (
        context.geometry_cache is None
        or "inter:planar_intersection_gen:a_gen:b" not in context.geometry_cache
    )


def test_collision_planar_parallel_angle_just_inside_threshold_collides() -> None:
    context = _context()
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    # Plane angle 7.5e-7 rad < 1e-6 rad: still treated as coplanar. Both
    # planes pass through the origin, so the plane offsets match exactly.
    key_b = _flat_quad(
        context, "b", _tilted_about_x(_square_corners(0.0, 0.0, 2.0), 7.5e-7)
    )

    result = _run(_PLANAR, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)

    assert result.collisions == {"gen:a": ["gen:b"]}
    assert result.errors == []
    stored = resolve_mesh(context, "inter:planar_intersection_gen:a_gen:b")
    assert 3.9 < stored.area <= 4.0


def test_collision_planar_parallel_angle_just_outside_threshold_errors() -> None:
    context = _context()
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    # Plane angle 1.25e-6 rad > 1e-6 rad: genuinely non-parallel.
    key_b = _flat_quad(
        context, "b", _tilted_about_x(_square_corners(0.0, 0.0, 2.0), 1.25e-6)
    )

    result = _run(_PLANAR, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)

    assert result.collisions == {}
    assert [error.error for error in result.errors] == ["not coplanar"]


def test_collision_plane_relation_offset_tolerance_boundaries() -> None:
    up = np.array([0.0, 0.0, 1.0])
    down = np.array([0.0, 0.0, -1.0])
    diagonal = 2.0  # tolerance = max(1e-9, 1e-9 * 2.0) = 2e-9

    # Just inside, exactly at, and just outside the offset tolerance.
    assert _plane_relation(up, 0.0, up, 1.9e-9, diagonal) == "coplanar"
    assert _plane_relation(up, 0.0, up, 2.0e-9, diagonal) == "coplanar"
    assert _plane_relation(up, 0.0, up, 2.1e-9, diagonal) == "parallel_distinct"

    # Antiparallel normals describe the same plane with a negated offset.
    assert _plane_relation(up, 1.0, down, -1.0, diagonal) == "coplanar"

    tilted = np.array([0.0, -math.sqrt(0.5), math.sqrt(0.5)])
    assert _plane_relation(up, 0.0, tilted, 0.0, diagonal) == "not_parallel"


def test_collision_planar_synthetic_heavy_meshes_complete_quickly() -> None:
    context = _context()
    # Two coplanar ~9800-triangle footprint grids overlapping on half their area.
    key_a = _grid_mesh(context, "heavy_a", cells=70, cell=0.1, offset_x=0.0)
    key_b = _grid_mesh(context, "heavy_b", cells=70, cell=0.1, offset_x=3.5)

    started = time.monotonic()
    result = _run(_PLANAR, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)
    elapsed = time.monotonic() - started

    assert result.collisions == {"gen:heavy_a": ["gen:heavy_b"]}
    assert result.errors == []
    inter_key = result.intersection_meshes["gen:heavy_a__gen:heavy_b"]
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
    assert result.intersection_meshes == {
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
    assert result.intersection_meshes == {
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
    assert sorted(result.intersection_meshes) == [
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

    assert result.intersection_meshes == {"main:expr:1__main:expr:2": f"{base}_1"}
    assert context.geometry_cache is not None
    assert f"{base}_1" in context.geometry_cache
    assert context.geometry_cache[base] is sentinel


def test_collision_repeated_run_over_same_pair_allocates_suffix() -> None:
    context = _context()
    _express_box(context, 1, [0, 0, 0])
    _express_box(context, 2, [1, 0, 0])
    inputs = CollisionInputs(list_a=[_ref(1)], list_b=[_ref(2)])
    base = "inter:intersection_main:expr:1_main:expr:2"

    first = _run(CollisionSettings(mode="intersection_mesh"), inputs, context)
    second = _run(CollisionSettings(mode="intersection_mesh"), inputs, context)

    assert first.intersection_meshes == {"main:expr:1__main:expr:2": base}
    assert second.intersection_meshes == {"main:expr:1__main:expr:2": f"{base}_1"}
    assert context.geometry_cache is not None
    assert base in context.geometry_cache and f"{base}_1" in context.geometry_cache


def test_collision_planar_occupied_key_gets_suffix() -> None:
    context = _context()
    key_a = _square(context, "a", 0.0, 0.0, 2.0)
    key_b = _square(context, "b", 1.0, 1.0, 2.0)
    base = "inter:planar_intersection_gen:a_gen:b"
    cache_mesh(context, trimesh.creation.box(extents=[0.1, 0.1, 0.1]), key=base)

    result = _run(_PLANAR, CollisionInputs(list_a=[key_a], list_b=[key_b]), context)

    assert result.intersection_meshes == {"gen:a__gen:b": f"{base}_1"}


# --- Settings compatibility --------------------------------------------------


def test_collision_settings_without_collision_domain_default_to_solid() -> None:
    # Old saved workflows lack collision_domain; pydantic must default them.
    settings = CollisionSettings.model_validate({"mode": "intersection_mesh"})
    assert settings.collision_domain == "solid"
    assert CollisionSettings().collision_domain == "solid"
