from __future__ import annotations

import asyncio
import math
from typing import Any, cast

import numpy as np
import pytest
import trimesh
from shapely.geometry import Polygon

from conftest import main_ref as _ref
from rcc4all_runner.nodes.base import ExecutionContext
from rcc4all_runner.nodes.tilt_of_components.tilt_of_components import (
    TiltOfComponentsInputs,
    TiltOfComponentsResult,
    TiltOfComponentsSettings,
    tilt_of_components,
)
from rcc4all_runner.util.geometry import cache_mesh, resolve_mesh


class _FakeRelAggregates:
    def __init__(self, related_objects: list[_FakeEntity]) -> None:
        self._is_a = "IfcRelAggregates"
        self.RelatedObjects = related_objects

    def is_a(self) -> str:
        return self._is_a


class _FakeEntity:
    def __init__(
        self,
        express_id: int,
        is_a: str,
        decomposed: list[_FakeRelAggregates] | None = None,
    ) -> None:
        self._id = express_id
        self._is_a = is_a
        self.IsDecomposedBy = decomposed or []

    def id(self) -> int:
        return self._id

    def is_a(self) -> str:
        return self._is_a


class _FakeModel:
    def __init__(self, entities: list[_FakeEntity]) -> None:
        self._entities = {entity.id(): entity for entity in entities}
        self.header = _FakeHeader(name="Testmodell_TiltOfComponentsRule.ifc")

    def by_id(self, express_id: int) -> _FakeEntity:
        entity = self._entities.get(express_id)
        if entity is None:
            raise RuntimeError(f"No entity for {express_id}")
        return entity

    def by_type(self, entity_type: str) -> list[_FakeEntity]:
        if entity_type == "IfcElement":
            return list(self._entities.values())
        if entity_type == "IfcProject":
            return []
        return [e for e in self._entities.values() if e.is_a() == entity_type]


class _FakeHeader:
    def __init__(self, name: str) -> None:
        self.file_name = _FakeFileName(name)


class _FakeFileName:
    def __init__(self, name: str) -> None:
        self.name = name


def _context() -> ExecutionContext:
    return ExecutionContext(ifc_model=cast(Any, _FakeModel([])), node_outputs={})


def _add_element(
    context: ExecutionContext, express_id: int, mesh: trimesh.Trimesh
) -> None:
    cache_mesh(context, mesh, express_id=express_id)
    model = cast(Any, context.ifc_model)
    model._entities[express_id] = _FakeEntity(express_id, "IFCWALL")


def _box(extents: list[float]) -> trimesh.Trimesh:
    return trimesh.creation.box(extents=extents)


def _open_tube(radius: float, height: float) -> trimesh.Trimesh:
    """Cylinder with the end caps removed — an Archicad-style open pipe shell."""
    mesh = trimesh.creation.cylinder(radius=radius, height=height, sections=24)
    side = np.abs(mesh.face_normals[:, 2]) < 0.9
    mesh.update_faces(side)
    return mesh


def _rotate_about_y(mesh: trimesh.Trimesh, angle_deg: float) -> trimesh.Trimesh:
    mesh.apply_transform(
        trimesh.transformations.rotation_matrix(math.radians(angle_deg), [0, 1, 0])
    )
    return mesh


def _open_swept_tube(
    radius: float, path: list[list[float]], sections: int = 12
) -> trimesh.Trimesh:
    """Tube swept along a polyline with the two end caps removed.

    The boundary loops then sit exactly at the path ends — an open,
    Archicad-style fitting mesh with one socket mouth per path end.
    """
    points = np.asarray(path, dtype=np.float64)
    angles = np.linspace(0.0, 2.0 * math.pi, sections, endpoint=False)
    polygon = Polygon(radius * np.column_stack([np.cos(angles), np.sin(angles)]))
    tube = trimesh.creation.sweep_polygon(polygon, points)
    keep = np.ones(len(tube.faces), dtype=bool)
    for start, end in ((points[0], points[1]), (points[-2], points[-1])):
        tangent = end - start
        tangent = tangent / np.linalg.norm(tangent)
        keep &= np.abs(tube.face_normals @ tangent) <= 0.99
    tube.update_faces(keep)
    return tube


def _open_frustum(
    radius_a: float, radius_b: float, length: float, tilt_deg: float, sections: int = 16
) -> trimesh.Trimesh:
    """Open frustum (reducer) along X, rising by ``tilt_deg``."""
    angles = np.linspace(0.0, 2.0 * math.pi, sections, endpoint=False)
    ring_a = np.column_stack(
        [np.zeros(sections), radius_a * np.cos(angles), radius_a * np.sin(angles)]
    )
    ring_b = np.column_stack(
        [
            np.full(sections, length),
            radius_b * np.cos(angles),
            radius_b * np.sin(angles),
        ]
    )
    vertices = np.vstack([ring_a, ring_b])
    faces = []
    for i in range(sections):
        j = (i + 1) % sections
        faces.append([i, j, sections + i])
        faces.append([j, sections + j, sections + i])
    mesh = trimesh.Trimesh(vertices=vertices, faces=np.asarray(faces), process=False)
    mesh.apply_transform(
        trimesh.transformations.rotation_matrix(math.radians(-tilt_deg), [0, 1, 0])
    )
    return mesh


def _run(
    settings: TiltOfComponentsSettings,
    inputs: TiltOfComponentsInputs,
    context: ExecutionContext,
) -> TiltOfComponentsResult:
    return asyncio.run(tilt_of_components(settings, inputs, context))


# --- 2D: walls & slabs -------------------------------------------------------


def test_2d_vertical_wall_tilt_is_90_and_flagged_by_lower_limit() -> None:
    context = _context()
    # thin in Y, wide in X/Z ⇒ front/back faces (normal ±Y) are the two largest
    _add_element(context, 1, _box([4.0, 0.2, 3.0]))

    result = _run(
        TiltOfComponentsSettings(
            element_category="2d",
            comparison_method="greater_than_lower",
            lower_limit=89.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(1)]),
        context,
    )

    assert result.summary_element_count == 1
    element = result.elements[0]
    assert element.class_name == "IFCWALL"
    assert element.failed is True
    assert len(element.checks) == 2
    for check in element.checks:
        assert check.actual_value == "90.0"
        assert check.passed is False
        assert check.expected_value == "less than or equal to 89"
        assert check.key in ("surface_0", "surface_1")
    assert result.summary_failed_count == 1
    assert result.summary_check_count == 2


def test_2d_horizontal_slab_tilt_is_0_and_passes_lower_limit() -> None:
    context = _context()
    # thin in Z, wide in X/Y ⇒ top/bottom faces (normal ±Z) are the two largest
    _add_element(context, 2, _box([4.0, 3.0, 0.2]))

    result = _run(
        TiltOfComponentsSettings(
            element_category="2d",
            comparison_method="greater_than_lower",
            lower_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(2)]),
        context,
    )

    element = result.elements[0]
    assert len(element.checks) == 2
    for check in element.checks:
        assert check.actual_value == "0.0"
        assert check.passed is True
        assert check.expected_value == "less than or equal to 1"
    assert result.summary_failed_count == 0


def test_2d_flagged_surface_caches_helper_geometry() -> None:
    context = _context()
    _add_element(context, 3, _box([4.0, 0.2, 3.0]))

    _run(
        TiltOfComponentsSettings(
            element_category="2d",
            comparison_method="greater_than_lower",
            lower_limit=89.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(3)]),
        context,
    )

    keys = {"inter:tilt_surface_main:expr:3_0", "inter:tilt_surface_main:expr:3_1"}
    for key in keys:
        assert context.geometry_cache is not None
        assert key in context.geometry_cache
        assert len(resolve_mesh(context, key).faces) == 2


# --- 1D: elongated elements ---------------------------------------------------


def test_1d_vertical_column_tilt_is_90_and_flagged_by_lower_limit() -> None:
    context = _context()
    # tall in Z, thin in X/Y ⇒ farthest surface centroids are top/bottom ⇒ vertical axis
    _add_element(context, 10, _box([0.3, 0.3, 4.0]))

    result = _run(
        TiltOfComponentsSettings(
            element_category="1d",
            comparison_method="greater_than_lower",
            lower_limit=89.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(10)]),
        context,
    )

    element = result.elements[0]
    assert len(element.checks) == 1
    check = element.checks[0]
    assert check.actual_value == "90.0"
    assert check.passed is False
    assert check.expected_value == "less than or equal to 89"
    assert check.key == "axis"
    assert context.geometry_cache is not None
    assert "inter:tilt_axis_main:expr:10" in context.geometry_cache


def test_1d_horizontal_beam_tilt_is_0_and_passes_lower_limit() -> None:
    context = _context()
    # long in X ⇒ farthest surface centroids are left/right ⇒ horizontal axis
    _add_element(context, 11, _box([4.0, 0.3, 0.3]))

    result = _run(
        TiltOfComponentsSettings(
            element_category="1d",
            comparison_method="greater_than_lower",
            lower_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(11)]),
        context,
    )

    element = result.elements[0]
    check = element.checks[0]
    assert check.actual_value == "0.0"
    assert check.passed is True
    assert context.geometry_cache is not None
    assert "inter:tilt_axis_main:expr:11" not in context.geometry_cache


def test_1d_horizontal_open_pipe_tilt_is_0_and_passes_lower_limit() -> None:
    context = _context()
    # open tube (no end caps, Archicad-style) lying along X => PCA axis is horizontal
    _add_element(context, 12, _rotate_about_y(_open_tube(0.08, 3.0), 90.0))

    result = _run(
        TiltOfComponentsSettings(
            element_category="1d",
            comparison_method="greater_than_lower",
            lower_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(12)]),
        context,
    )

    check = result.elements[0].checks[0]
    assert check.key == "axis"
    assert check.actual_value == "0.0"
    assert check.passed is True


def test_1d_tilted_open_pipe_tilt_is_5_and_flagged_with_axis_helper() -> None:
    context = _context()
    # cylinder axis rotated 85° about Y => 5° above the horizontal plane
    _add_element(context, 13, _rotate_about_y(_open_tube(0.08, 3.0), 85.0))

    result = _run(
        TiltOfComponentsSettings(
            element_category="1d",
            comparison_method="greater_than_lower",
            lower_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(13)]),
        context,
    )

    element = result.elements[0]
    check = element.checks[0]
    assert check.actual_value == "5.0"
    assert check.passed is False
    assert element.failed is True
    assert result.failed_express_ids == [_ref(13)]
    assert result.summary_failed_count == 1
    assert context.geometry_cache is not None
    assert "inter:tilt_axis_main:expr:13" in context.geometry_cache


def test_1d_vertical_open_pipe_tilt_is_90_and_flagged_by_lower_limit() -> None:
    context = _context()
    # cylinder axis along Z => vertical
    _add_element(context, 14, _open_tube(0.08, 3.0))

    result = _run(
        TiltOfComponentsSettings(
            element_category="1d",
            comparison_method="greater_than_lower",
            lower_limit=89.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(14)]),
        context,
    )

    check = result.elements[0].checks[0]
    assert check.actual_value == "90.0"
    assert check.passed is False


def test_1d_stubby_pipe_is_unmeasurable_and_failed() -> None:
    context = _context()
    # length (0.06) < diameter (0.16): no dominant elongation direction
    _add_element(context, 15, _open_tube(0.08, 0.06))

    result = _run(
        TiltOfComponentsSettings(
            element_category="1d",
            comparison_method="greater_than_lower",
            lower_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(15)]),
        context,
    )

    element = result.elements[0]
    assert element.failed is True
    assert len(element.checks) == 1
    check = element.checks[0]
    assert check.key == "axis"
    assert check.actual_value == "unmeasurable"
    assert check.passed is False
    assert check.expected_value == "less than or equal to 1"
    assert check.unit == "deg"
    assert result.summary_failed_count == 1
    assert result.failed_express_ids == [_ref(15)]
    assert context.geometry_cache is not None
    assert "inter:tilt_axis_main:expr:15" not in context.geometry_cache


def test_1d_short_pipe_measures_cleanly_when_above_eigenvalue_threshold() -> None:
    context = _context()
    # length (0.64) = 4x the diameter: still clearly measurable
    _add_element(context, 16, _rotate_about_y(_open_tube(0.08, 0.64), 90.0))

    result = _run(
        TiltOfComponentsSettings(
            element_category="1d",
            comparison_method="greater_than_lower",
            lower_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(16)]),
        context,
    )

    check = result.elements[0].checks[0]
    assert check.actual_value == "0.0"
    assert check.passed is True


# --- pipe fittings: traced paths ----------------------------------------------


def _s_bend_with_dip() -> trimesh.Trimesh:
    """Rising S-bend (5 deg overall) with a 50 mm interior dip."""
    rise = 0.9 * math.tan(math.radians(5.0))
    return _open_swept_tube(
        0.05,
        [[0, 0, 0], [0.2, 0, 0.05], [0.45, 0, 0.0], [0.65, 0, 0.0], [0.9, 0, rise]],
    )


def test_fittings_straight_pipe_measures_slope_and_passes_minimum_tilt() -> None:
    context = _context()
    rise = 0.9 * math.tan(math.radians(5.0))
    _add_element(context, 40, _open_swept_tube(0.05, [[0, 0, 0], [0.9, 0, rise]]))

    result = _run(
        TiltOfComponentsSettings(
            element_category="pipe_fittings",
            comparison_method="less_than_upper",
            upper_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(40)]),
        context,
    )

    element = result.elements[0]
    assert element.failed is False
    assert len(element.checks) == 2
    slope, sag = element.checks
    assert slope.key == "path_0_slope"
    assert slope.check_parameter == "angle"
    assert float(slope.actual_value) == pytest.approx(5.0, abs=0.1)
    assert slope.expected_value == "greater than or equal to 1"
    assert slope.passed is True
    assert sag.key == "path_0_sag"
    assert sag.check_parameter == "dip depth"
    assert float(sag.actual_value) == pytest.approx(0.0, abs=1e-9)
    assert sag.expected_value == "less than or equal to 0.001 m"
    assert sag.unit == "m"
    assert sag.passed is True
    assert result.passed_express_ids == [_ref(40)]


def test_fittings_flat_pipe_fails_minimum_tilt() -> None:
    context = _context()
    _add_element(context, 41, _open_swept_tube(0.05, [[0, 0, 0], [0.9, 0, 0.0]]))

    result = _run(
        TiltOfComponentsSettings(
            element_category="pipe_fittings",
            comparison_method="less_than_upper",
            upper_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(41)]),
        context,
    )

    element = result.elements[0]
    assert element.failed is True
    slope, sag = element.checks
    assert slope.actual_value == "0.0"
    assert slope.passed is False
    assert sag.passed is True  # level, but no dip
    assert result.failed_express_ids == [_ref(41)]


def test_fittings_bend_traces_single_path_with_chord_slope() -> None:
    context = _context()
    # horizontal exit tangent turning 90 deg down: chord slope between the
    # sockets is ~63.4 deg; the trace must follow the corner as one path
    _add_element(
        context,
        42,
        _open_swept_tube(
            0.05, [[0, 0, 0.3], [0.12, 0, 0.3], [0.15, 0, 0.27], [0.15, 0, 0.0]]
        ),
    )

    result = _run(
        TiltOfComponentsSettings(
            element_category="pipe_fittings",
            comparison_method="less_than_upper",
            upper_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(42)]),
        context,
    )

    element = result.elements[0]
    assert element.failed is False
    assert len(element.checks) == 2  # one path: not split into two legs
    slope, sag = element.checks
    assert float(slope.actual_value) == pytest.approx(63.43, abs=1.0)
    assert slope.passed is True  # the horizontal exit tangent does not fail it
    assert sag.passed is True


def test_fittings_s_bend_dip_fails_sag_but_passes_slope() -> None:
    context = _context()
    _add_element(context, 43, _s_bend_with_dip())

    result = _run(
        TiltOfComponentsSettings(
            element_category="pipe_fittings",
            comparison_method="less_than_upper",
            upper_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(43)]),
        context,
    )

    element = result.elements[0]
    assert element.failed is True
    slope, sag = element.checks
    assert float(slope.actual_value) == pytest.approx(5.0, abs=0.1)
    assert slope.passed is True  # overall slope is fine …
    assert float(sag.actual_value) == pytest.approx(0.05, abs=0.01)
    assert sag.passed is False  # … but the interior dip is flagged
    assert result.failed_express_ids == [_ref(43)]
    assert result.summary_failed_count == 1


def test_fittings_s_bend_small_dip_within_tolerance_passes() -> None:
    context = _context()
    rise = 0.9 * math.tan(math.radians(5.0))
    _add_element(
        context,
        44,
        _open_swept_tube(
            0.05, [[0, 0, 0], [0.3, 0, 0.02], [0.6, 0, 0.0195], [0.9, 0, rise]]
        ),
    )

    result = _run(
        TiltOfComponentsSettings(
            element_category="pipe_fittings",
            comparison_method="less_than_upper",
            upper_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(44)]),
        context,
    )

    element = result.elements[0]
    assert element.failed is False
    _, sag = element.checks
    assert float(sag.actual_value) == pytest.approx(0.0004, abs=0.0003)
    assert sag.passed is True


def test_fittings_sag_tolerance_setting_relaxes_dip_check() -> None:
    context = _context()
    _add_element(context, 45, _s_bend_with_dip())

    result = _run(
        TiltOfComponentsSettings(
            element_category="pipe_fittings",
            comparison_method="less_than_upper",
            upper_limit=1.0,
            sag_tolerance=0.06,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(45)]),
        context,
    )

    element = result.elements[0]
    assert element.failed is False
    _, sag = element.checks
    assert sag.expected_value == "less than or equal to 0.06 m"
    assert sag.passed is True


def _tee_mesh(radius: float = 0.05) -> trimesh.Trimesh:
    """Tee from interpenetrating open tubes (main run + branch), rising ~3 deg."""
    main = _open_swept_tube(radius, [[0, 0, 0], [0.5, 0, 0.025]])
    branch = _open_swept_tube(radius, [[0.25, 0, 0.0125], [0.25, -0.25, 0.05]])
    return trimesh.util.concatenate([main, branch])


def test_fittings_tee_traces_main_run_and_branch_paths() -> None:
    context = _context()
    _add_element(context, 46, _tee_mesh())

    result = _run(
        TiltOfComponentsSettings(
            element_category="pipe_fittings",
            comparison_method="less_than_upper",
            upper_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(46)]),
        context,
    )

    element = result.elements[0]
    assert element.failed is False
    # main run (cut at the junction) + branch: >= 2 paths, slope + sag each
    assert len(element.checks) >= 4
    assert len(element.checks) % 2 == 0
    keys = {check.key for check in element.checks}
    path_count = len(element.checks) // 2
    assert keys == {
        f"path_{i}_{kind}" for i in range(path_count) for kind in ("slope", "sag")
    }
    for check in element.checks:
        assert check.passed is True
    slopes = [float(c.actual_value) for c in element.checks if c.key.endswith("_slope")]
    assert all(slope > 1.0 for slope in slopes)
    assert result.summary_check_count == len(element.checks)


def test_fittings_watertight_mesh_is_unmeasurable_and_failed() -> None:
    context = _context()
    # capped cylinder: no boundary loops, so no socket to trace from
    _add_element(
        context, 47, trimesh.creation.cylinder(radius=0.05, height=0.6, sections=16)
    )

    result = _run(
        TiltOfComponentsSettings(
            element_category="pipe_fittings",
            comparison_method="less_than_upper",
            upper_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(47)]),
        context,
    )

    element = result.elements[0]
    assert element.failed is True
    assert len(element.checks) == 1
    check = element.checks[0]
    assert check.key == "path"
    assert check.actual_value == "unmeasurable"
    assert check.passed is False
    assert check.expected_value == "greater than or equal to 1"
    assert result.failed_express_ids == [_ref(47)]
    assert context.geometry_cache is not None
    assert all(not key.startswith("inter:tilt_path_") for key in context.geometry_cache)


def test_fittings_helper_tube_cached_only_for_failed_paths() -> None:
    context = _context()
    rise = 0.9 * math.tan(math.radians(5.0))
    _add_element(context, 48, _open_swept_tube(0.05, [[0, 0, 0], [0.9, 0, rise]]))
    _add_element(context, 49, _s_bend_with_dip())

    _run(
        TiltOfComponentsSettings(
            element_category="pipe_fittings",
            comparison_method="less_than_upper",
            upper_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(48), _ref(49)]),
        context,
    )

    assert context.geometry_cache is not None
    assert "inter:tilt_path_main:expr:48_0" not in context.geometry_cache
    assert "inter:tilt_path_main:expr:49_0" in context.geometry_cache
    helper = resolve_mesh(context, "inter:tilt_path_main:expr:49_0")
    assert len(helper.faces) > 0


def test_fittings_tessellation_jitter_stays_below_sag_tolerance() -> None:
    context = _context()
    rise = 0.9 * math.tan(math.radians(5.0))
    tube = _open_swept_tube(0.05, [[0, 0, 0], [0.9, 0, rise]])
    vertices = tube.vertices.copy()
    rng = np.random.default_rng(7)
    vertices[:, 2] += rng.uniform(-0.0002, 0.0002, len(vertices))
    _add_element(
        context,
        50,
        trimesh.Trimesh(vertices=vertices, faces=tube.faces, process=False),
    )

    result = _run(
        TiltOfComponentsSettings(
            element_category="pipe_fittings",
            comparison_method="less_than_upper",
            upper_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(50)]),
        context,
    )

    element = result.elements[0]
    assert element.failed is False
    slope, sag = element.checks
    assert float(slope.actual_value) == pytest.approx(5.0, abs=0.5)
    assert sag.passed is True


def test_fittings_reducer_measures_slope_across_radius_change() -> None:
    context = _context()
    _add_element(context, 51, _open_frustum(0.083, 0.05, 0.2, 10.0))

    result = _run(
        TiltOfComponentsSettings(
            element_category="pipe_fittings",
            comparison_method="less_than_upper",
            upper_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(51)]),
        context,
    )

    element = result.elements[0]
    assert element.failed is False
    assert len(element.checks) == 2
    slope, sag = element.checks
    assert float(slope.actual_value) == pytest.approx(10.0, abs=0.5)
    assert slope.passed is True
    assert sag.passed is True


def test_fittings_slope_uses_comparison_method_and_tolerance() -> None:
    context = _context()
    _add_element(
        context,
        52,
        _open_swept_tube(
            0.05, [[0, 0, 0.3], [0.12, 0, 0.3], [0.15, 0, 0.27], [0.15, 0, 0.0]]
        ),
    )

    result = _run(
        TiltOfComponentsSettings(
            element_category="pipe_fittings",
            comparison_method="greater_than_lower",
            lower_limit=10.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(52)]),
        context,
    )

    element = result.elements[0]
    assert element.failed is True
    slope, sag = element.checks
    assert slope.expected_value == "less than or equal to 10"
    assert slope.passed is False  # ~63.4 deg > 10 deg + 0.1 tolerance
    assert sag.passed is True


# --- comparison methods ------------------------------------------------------


def test_inside_interval_flags_tilt_within_interval() -> None:
    context = _context()
    _add_element(context, 20, _box([4.0, 0.2, 3.0]))  # tilt 90 (wall)

    result = _run(
        TiltOfComponentsSettings(
            element_category="2d",
            comparison_method="inside_interval",
            interval_lower=89.0,
            interval_upper=91.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(20)]),
        context,
    )

    assert result.elements[0].checks[0].passed is False
    assert result.elements[0].checks[0].expected_value == "outside 89 and 91"


def test_outside_interval_passes_tilt_within_interval() -> None:
    context = _context()
    _add_element(context, 21, _box([4.0, 0.2, 3.0]))  # tilt 90 (wall)

    result = _run(
        TiltOfComponentsSettings(
            element_category="2d",
            comparison_method="outside_interval",
            interval_lower=89.0,
            interval_upper=91.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(21)]),
        context,
    )

    assert result.elements[0].checks[0].passed is True
    assert result.elements[0].checks[0].expected_value == "inside 89 and 91"


def test_less_than_upper_flags_shallow_surface() -> None:
    context = _context()
    _add_element(context, 22, _box([4.0, 3.0, 0.2]))  # tilt 0 (slab)

    result = _run(
        TiltOfComponentsSettings(
            element_category="2d",
            comparison_method="less_than_upper",
            upper_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(22)]),
        context,
    )

    assert result.elements[0].checks[0].passed is False


# --- edge cases --------------------------------------------------------------


def test_missing_express_id_produces_unknown_element_without_checks() -> None:
    context = _context()

    result = _run(
        TiltOfComponentsSettings(),
        TiltOfComponentsInputs(express_ids=[_ref(999)]),
        context,
    )

    element = result.elements[0]
    assert element.class_name == "unknown"
    assert element.checks == []
    assert element.failed is False


def test_bound_but_empty_runs_vacuously() -> None:
    context = _context()
    _add_element(context, 30, _box([4.0, 0.2, 3.0]))
    _add_element(context, 31, _box([0.3, 0.3, 4.0]))

    result = _run(
        TiltOfComponentsSettings(element_category="2d"),
        TiltOfComponentsInputs(express_ids=[]),
        context,
    )

    assert result.summary_element_count == 0
    assert result.summary_check_count == 0
    assert result.elements == []


def test_unbound_express_ids_fails_validation() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match="express_ids"):
        TiltOfComponentsInputs.model_validate({})


def _add_decomposed(
    context: ExecutionContext,
    parent_id: int,
    parent_is_a: str,
    children: list[_FakeEntity],
) -> None:
    model = cast(Any, context.ifc_model)
    parent = _FakeEntity(parent_id, parent_is_a, [_FakeRelAggregates(children)])
    model._entities[parent_id] = parent
    for child in children:
        model._entities[child.id()] = child


# --- decomposed / composite elements ------------------------------------------


def test_decomposed_parent_without_body_measured_from_part_meshes() -> None:
    context = _context()
    child_a = _FakeEntity(2, "IFCBUILDINGELEMENTPART")
    child_b = _FakeEntity(3, "IFCBUILDINGELEMENTPART")
    _add_decomposed(context, 1, "IFCWALL", [child_a, child_b])
    cache_mesh(context, _box([4.0, 0.2, 3.0]), express_id=2)
    cache_mesh(context, _box([4.0, 0.2, 3.0]), express_id=3)

    result = _run(
        TiltOfComponentsSettings(element_category="2d"),
        TiltOfComponentsInputs(express_ids=[_ref(1)]),
        context,
    )

    element = result.elements[0]
    assert element.class_name == "IFCWALL"
    assert len(element.checks) == 2
    for check in element.checks:
        assert check.actual_value == "90.0"
    assert result.summary_check_count == 2


def test_recursive_nested_decomposition_collects_descendant_meshes() -> None:
    context = _context()
    grandchild = _FakeEntity(3, "IFCBUILDINGELEMENTPART")
    child = _FakeEntity(2, "IFCBUILDINGELEMENTPART", [_FakeRelAggregates([grandchild])])
    _add_decomposed(context, 1, "IFCWALL", [child])
    cache_mesh(context, _box([4.0, 0.2, 3.0]), express_id=3)

    result = _run(
        TiltOfComponentsSettings(element_category="2d"),
        TiltOfComponentsInputs(express_ids=[_ref(1)]),
        context,
    )

    assert len(result.elements[0].checks) == 2
    for check in result.elements[0].checks:
        assert check.actual_value == "90.0"


def test_decomposed_parent_and_parts_all_measured() -> None:
    context = _context()
    child_a = _FakeEntity(2, "IFCBUILDINGELEMENTPART")
    child_b = _FakeEntity(3, "IFCBUILDINGELEMENTPART")
    _add_decomposed(context, 1, "IFCWALL", [child_a, child_b])
    cache_mesh(context, _box([4.0, 0.2, 3.0]), express_id=2)
    cache_mesh(context, _box([4.0, 0.2, 3.0]), express_id=3)

    result = _run(
        TiltOfComponentsSettings(element_category="2d"),
        TiltOfComponentsInputs(express_ids=[_ref(1), _ref(2), _ref(3)]),
        context,
    )

    assert result.summary_element_count == 3
    assert result.summary_check_count == 6
    classes = {element.class_name for element in result.elements}
    assert classes == {"IFCWALL", "IFCBUILDINGELEMENTPART"}


def test_parent_with_own_body_ignores_decomposition() -> None:
    context = _context()
    child = _FakeEntity(2, "IFCBUILDINGELEMENTPART")
    _add_decomposed(context, 1, "IFCWALL", [child])
    # own body = horizontal slab (tilt 0); child = vertical (tilt 90)
    cache_mesh(context, _box([4.0, 3.0, 0.2]), express_id=1)
    cache_mesh(context, _box([4.0, 0.2, 3.0]), express_id=2)

    result = _run(
        TiltOfComponentsSettings(element_category="2d"),
        TiltOfComponentsInputs(express_ids=[_ref(1)]),
        context,
    )

    for check in result.elements[0].checks:
        assert check.actual_value == "0.0"


def test_decomposition_cycle_does_not_loop() -> None:
    context = _context()
    child = _FakeEntity(2, "IFCBUILDINGELEMENTPART", [])
    parent = _FakeEntity(1, "IFCWALL", [_FakeRelAggregates([child])])
    child.IsDecomposedBy = [_FakeRelAggregates([parent])]
    cast(Any, context.ifc_model)._entities[1] = parent
    cast(Any, context.ifc_model)._entities[2] = child

    result = _run(
        TiltOfComponentsSettings(element_category="2d"),
        TiltOfComponentsInputs(express_ids=[_ref(1)]),
        context,
    )

    assert result.summary_element_count == 1
    assert result.elements[0].checks == []
