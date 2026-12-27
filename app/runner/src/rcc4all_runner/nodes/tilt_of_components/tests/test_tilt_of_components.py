from __future__ import annotations

import asyncio
import math
from collections.abc import Sequence
from typing import Any, cast

import numpy as np
import pytest
import trimesh
from shapely.geometry import Polygon

from conftest import main_ref as _ref
from rcc4all_runner.nodes.base import ExecutionContext
from rcc4all_runner.nodes.tilt_of_components import _fittings
from rcc4all_runner.nodes.tilt_of_components._fittings import (
    _dip_depth as dip_depth,  # pyright: ignore[reportPrivateUsage]
)
from rcc4all_runner.nodes.tilt_of_components._fittings import (
    _Socket,  # pyright: ignore[reportPrivateUsage]
    _trace_two_socket_path,  # pyright: ignore[reportPrivateUsage]
    _TracedPath,  # pyright: ignore[reportPrivateUsage]
)
from rcc4all_runner.nodes.tilt_of_components.tilt_of_components import (
    TiltOfComponentsInputs,
    TiltOfComponentsResult,
    TiltOfComponentsSettings,
    _limit_to_degrees,  # pyright: ignore[reportPrivateUsage]
    _resolve_limits,  # pyright: ignore[reportPrivateUsage]
    tilt_of_components,
)
from rcc4all_runner.util.geometry import cache_mesh, resolve_mesh


class _FakeEntity:
    def __init__(self, express_id: int, is_a: str) -> None:
        self._id = express_id
        self._is_a = is_a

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


class _FakeHeader:
    def __init__(self, name: str) -> None:
        self.file_name = _FakeFileName(name)


class _FakeFileName:
    def __init__(self, name: str) -> None:
        self.name = name


def _as_float(value: str | float | bool | int | None) -> float:
    assert value is not None
    return float(value)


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


def _open_tube_rings(
    radius: float, height: float, n_along: int, sections: int = 24
) -> trimesh.Trimesh:
    """Open tube along Z with ``n_along`` rings spread over its length."""
    angles = np.linspace(0.0, 2.0 * math.pi, sections, endpoint=False)
    ring = np.column_stack([radius * np.cos(angles), radius * np.sin(angles)])
    vertices = np.vstack(
        [
            np.column_stack(
                [
                    ring,
                    np.full(sections, -height / 2 + height * i / (n_along - 1)),
                ]
            )
            for i in range(n_along)
        ]
    )
    faces = []
    for ring_index in range(n_along - 1):
        for i in range(sections):
            j = (i + 1) % sections
            base = ring_index * sections
            faces.append([base + i, base + j, base + sections + i])
            faces.append([base + j, base + sections + j, base + sections + i])
    return trimesh.Trimesh(vertices=vertices, faces=np.asarray(faces), process=False)


def _open_tube_pair(
    radius_outer: float, radius_inner: float, height: float
) -> trimesh.Trimesh:
    """Two concentric open tubes with no connecting faces.

    Each mouth then has an inner and an outer boundary ring, as a fitting
    modelled with wall thickness would.
    """
    outer = _open_tube(radius_outer, height)
    inner = _open_tube(radius_inner, height)
    vertices = np.vstack([outer.vertices, inner.vertices])
    faces = np.vstack([outer.faces, inner.faces + len(outer.vertices)])
    return trimesh.Trimesh(vertices=vertices, faces=faces, process=False)


def _straight_rising_pipe(
    angle_deg: float, length: float = 0.9, radius: float = 0.05
) -> trimesh.Trimesh:
    """Open tube rising by ``angle_deg`` over a horizontal run of ``length``."""
    rise = length * math.tan(math.radians(angle_deg))
    return _open_swept_tube(radius, [[0, 0, 0], [length, 0, rise]])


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
    assert check.missing is True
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


@pytest.mark.parametrize("n_along", [2, 5, 10])
def test_1d_tilt_is_independent_of_tessellation_density(n_along: int) -> None:
    context = _context()
    # length (0.4) = 4x the diameter (0.1): clearly measurable for any ring count
    _add_element(
        context, 17, _rotate_about_y(_open_tube_rings(0.05, 0.4, n_along), 90.0)
    )

    result = _run(
        TiltOfComponentsSettings(
            element_category="1d",
            comparison_method="greater_than_lower",
            lower_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(17)]),
        context,
    )

    check = result.elements[0].checks[0]
    assert check.actual_value == "0.0"
    assert check.passed is True


def test_1d_tilted_tube_measures_with_many_rings() -> None:
    context = _context()
    # 5-degree rise with 8 rings along the length
    _add_element(context, 18, _rotate_about_y(_open_tube_rings(0.05, 0.4, 8), 85.0))

    result = _run(
        TiltOfComponentsSettings(
            element_category="1d",
            comparison_method="greater_than_lower",
            lower_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(18)]),
        context,
    )

    check = result.elements[0].checks[0]
    assert check.actual_value == "5.0"
    assert check.passed is False


# --- limit units: degrees vs percent slope -----------------------------------


def test_percent_slope_limit_is_converted_to_degrees_before_comparison() -> None:
    context = _context()
    # 0.5-degree rise: passes a 1 % minimum (≈ 0.5729°, less the 0.1° tolerance)
    # but would fail if 1 % were mistaken for 1°.
    _add_element(context, 21, _rotate_about_y(_open_tube_rings(0.05, 0.4, 8), 89.5))

    result = _run(
        TiltOfComponentsSettings(
            element_category="1d",
            comparison_method="less_than_upper",
            limit_unit="slope_percent",
            upper_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(21)]),
        context,
    )

    check = result.elements[0].checks[0]
    assert check.actual_value == "0.5"
    assert check.unit == "deg"
    assert check.expected_value == "greater than or equal to 0.5729386977"
    assert check.passed is True


def test_percent_slope_below_resolved_limit_is_flagged() -> None:
    context = _context()
    _add_element(context, 22, _rotate_about_y(_open_tube_rings(0.05, 0.4, 8), 89.5))

    result = _run(
        TiltOfComponentsSettings(
            element_category="1d",
            comparison_method="less_than_upper",
            limit_unit="slope_percent",
            upper_limit=2.0,  # ≈ 1.1458°, so 0.5° is below 1.1458° - 0.1° tolerance
            tolerance=0.1,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(22)]),
        context,
    )

    check = result.elements[0].checks[0]
    assert check.actual_value == "0.5"
    assert check.passed is False


@pytest.mark.parametrize(
    ("value", "unit", "expected"),
    [
        (0.0, "slope_percent", 0.0),
        (1.0, "slope_percent", math.degrees(math.atan(0.01))),
        (100.0, "slope_percent", 45.0),
        (45.0, "deg", 45.0),
    ],
)
def test_limit_to_degrees(value: float, unit: str, expected: float) -> None:
    assert _limit_to_degrees(value, unit) == pytest.approx(expected)  # type: ignore[arg-type]


def test_resolve_limits_keeps_tolerance_in_degrees() -> None:
    resolved = _resolve_limits(
        TiltOfComponentsSettings(
            comparison_method="inside_interval",
            limit_unit="slope_percent",
            interval_lower=1.0,
            interval_upper=100.0,
            tolerance=0.25,
        )
    )
    assert resolved.interval_lower == pytest.approx(math.degrees(math.atan(0.01)))
    assert resolved.interval_upper == pytest.approx(45.0)
    assert resolved.tolerance == 0.25


def test_resolve_limits_rejects_reversed_interval_in_percent() -> None:
    with pytest.raises(ValueError, match="interval_lower"):
        _resolve_limits(
            TiltOfComponentsSettings(
                comparison_method="inside_interval",
                limit_unit="slope_percent",
                interval_lower=10.0,
                interval_upper=1.0,
            )
        )


@pytest.mark.parametrize("n_along", [2, 10])
def test_1d_stubby_tube_is_unmeasurable_for_any_ring_count(n_along: int) -> None:
    context = _context()
    # length (0.15) = 1.5x the diameter (0.1): no dominant elongation direction
    _add_element(
        context, 19, _rotate_about_y(_open_tube_rings(0.05, 0.15, n_along), 90.0)
    )

    result = _run(
        TiltOfComponentsSettings(
            element_category="1d",
            comparison_method="greater_than_lower",
            lower_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(19)]),
        context,
    )

    element = result.elements[0]
    assert element.failed is True
    check = element.checks[0]
    assert check.actual_value == "unmeasurable"
    assert check.missing is True
    assert check.passed is False


def test_1d_unreferenced_vertices_do_not_bias_axis() -> None:
    context = _context()
    mesh = _rotate_about_y(_open_tube(0.05, 0.4), 90.0)
    stray = np.asarray([[5.0, 5.0, 5.0], [-5.0, 0.0, 0.0], [0.0, -5.0, 0.0]] * 4)
    mesh = trimesh.Trimesh(
        vertices=np.vstack([mesh.vertices, stray]), faces=mesh.faces, process=False
    )
    _add_element(context, 20, mesh)

    result = _run(
        TiltOfComponentsSettings(
            element_category="1d",
            comparison_method="greater_than_lower",
            lower_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(20)]),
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
    assert _as_float(slope.actual_value) == pytest.approx(5.0, abs=0.1)
    assert slope.expected_value == "greater than or equal to 1"
    assert slope.passed is True
    assert sag.key == "path_0_sag"
    assert sag.check_parameter == "dip depth"
    assert _as_float(sag.actual_value) == pytest.approx(0.0, abs=1e-9)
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
    assert _as_float(slope.actual_value) == pytest.approx(63.43, abs=1.0)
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
    assert _as_float(slope.actual_value) == pytest.approx(5.0, abs=0.1)
    assert slope.passed is True  # overall slope is fine …
    assert _as_float(sag.actual_value) == pytest.approx(0.05, abs=0.01)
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
    assert _as_float(sag.actual_value) == pytest.approx(0.0004, abs=0.0003)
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


def _cylinder_between(
    p0: Sequence[float], p1: Sequence[float], radius: float, sections: int = 24
) -> trimesh.Trimesh:
    """A closed cylinder between two points."""
    start = np.asarray(p0, dtype=np.float64)
    end = np.asarray(p1, dtype=np.float64)
    direction = end - start
    length = float(np.linalg.norm(direction))

    cylinder = trimesh.creation.cylinder(
        radius=radius, height=length, sections=sections
    )
    z_axis = np.array([0.0, 0.0, 1.0])
    axis = np.cross(z_axis, direction)
    axis_norm = float(np.linalg.norm(axis))
    if axis_norm > 1e-12:
        axis = axis / axis_norm
        angle = math.acos(float(np.clip(np.dot(z_axis, direction / length), -1.0, 1.0)))
        cylinder.apply_transform(trimesh.transformations.rotation_matrix(angle, axis))
    elif float(np.dot(z_axis, direction)) < 0:
        cylinder.apply_translation([0.0, 0.0, length])
    cylinder.apply_translation((start + end) / 2.0)
    return cylinder


def _open_boolean_fitting(
    cylinders: list[trimesh.Trimesh],
    mouths: Sequence[tuple[Sequence[float], Sequence[float]]],
) -> trimesh.Trimesh:
    """Union closed cylinders and remove the caps at the given mouths."""
    union = trimesh.boolean.union(cylinders, engine="manifold")

    keep = np.ones(len(union.faces), dtype=bool)
    centroids = union.triangles.mean(axis=1)
    normals = union.face_normals
    for point, direction in mouths:
        mouth_point = np.asarray(point, dtype=np.float64)
        mouth_normal = np.asarray(direction, dtype=np.float64)
        mouth_normal /= np.linalg.norm(mouth_normal)
        distance = np.abs((centroids - mouth_point) @ mouth_normal)
        alignment = np.abs(normals @ mouth_normal)
        keep &= ~((distance < 0.01) & (alignment > 0.8))

    mesh = union.copy()
    mesh.update_faces(keep)
    mesh.merge_vertices()
    return mesh


def _tee_mesh(radius: float = 0.05) -> trimesh.Trimesh:
    """A clean tee with exactly three external sockets, each arm rising ~5°."""
    main = _cylinder_between((-0.25, 0, 0), (0.25, 0, 0.0438), radius)
    branch = _cylinder_between((0, -0.05, 0.0176), (0, 0.25, 0.0438), radius)
    return _open_boolean_fitting(
        [main, branch],
        [
            ((-0.25, 0, 0), (-1, 0, 0)),
            ((0.25, 0, 0.0438), (1, 0, 0)),
            ((0, 0.25, 0.0438), (0, 1, 0)),
        ],
    )


def _horizontal_tee_mesh(radius: float = 0.05) -> trimesh.Trimesh:
    """A tee with a horizontal main run and a rising branch."""
    main = _cylinder_between((-0.25, 0, 0), (0.25, 0, 0), radius)
    branch = _cylinder_between((0, -0.05, -0.0042), (0, 0.25, 0.025), radius)
    return _open_boolean_fitting(
        [main, branch],
        [
            ((-0.25, 0, 0), (-1, 0, 0)),
            ((0.25, 0, 0), (1, 0, 0)),
            ((0, 0.25, 0.025), (0, 1, 0)),
        ],
    )


def _cross_mesh(radius: float = 0.05) -> trimesh.Trimesh:
    """A clean cross with four external sockets, each arm rising ~5°."""
    main = _cylinder_between((-0.25, 0, 0), (0.25, 0, 0.0438), radius)
    branch = _cylinder_between((0, -0.25, 0), (0, 0.25, 0.0438), radius)
    return _open_boolean_fitting(
        [main, branch],
        [
            ((-0.25, 0, 0), (-1, 0, 0)),
            ((0.25, 0, 0.0438), (1, 0, 0)),
            ((0, -0.25, 0), (0, -1, 0)),
            ((0, 0.25, 0.0438), (0, 1, 0)),
        ],
    )


def _one_cap_removed_tube(radius: float = 0.05, height: float = 0.6) -> trimesh.Trimesh:
    """A closed cylinder with only the top cap removed — a single-socket stub."""
    mesh = trimesh.creation.cylinder(radius=radius, height=height, sections=24)
    centroids = mesh.triangles.mean(axis=1)
    keep = ~((centroids[:, 2] > height / 2 - 1e-3) & (mesh.face_normals[:, 2] > 0.8))
    mesh.update_faces(keep)
    return mesh


def test_fittings_tee_traces_one_path_per_arm() -> None:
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
    assert len(element.checks) == 6  # three arms: slope + sag each
    keys = [check.key for check in element.checks]
    assert keys == [
        "path_0_slope",
        "path_0_sag",
        "path_1_slope",
        "path_1_sag",
        "path_2_slope",
        "path_2_sag",
    ]
    for check in element.checks:
        assert check.passed is True
    slopes = [
        _as_float(c.actual_value) for c in element.checks if c.key.endswith("_slope")
    ]
    assert all(slope > 1.0 for slope in slopes)
    assert result.summary_check_count == 6


def test_fittings_horizontal_tee_fails_only_horizontal_arms() -> None:
    context = _context()
    _add_element(context, 53, _horizontal_tee_mesh())

    result = _run(
        TiltOfComponentsSettings(
            element_category="pipe_fittings",
            comparison_method="less_than_upper",
            upper_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(53)]),
        context,
    )

    element = result.elements[0]
    assert element.failed is True
    assert len(element.checks) == 6
    slope_checks = {
        check.key: check for check in element.checks if check.key.endswith("_slope")
    }
    assert slope_checks["path_0_slope"].passed is False
    assert slope_checks["path_1_slope"].passed is True
    assert slope_checks["path_2_slope"].passed is False
    for check in element.checks:
        if check.key.endswith("_sag"):
            assert check.passed is True
    assert context.geometry_cache is not None
    assert "inter:tilt_path_main:expr:53_0" in context.geometry_cache
    assert "inter:tilt_path_main:expr:53_1" not in context.geometry_cache
    assert "inter:tilt_path_main:expr:53_2" in context.geometry_cache


def test_fittings_cross_traces_four_rising_arms() -> None:
    context = _context()
    _add_element(context, 54, _cross_mesh())

    result = _run(
        TiltOfComponentsSettings(
            element_category="pipe_fittings",
            comparison_method="less_than_upper",
            upper_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(54)]),
        context,
    )

    element = result.elements[0]
    assert element.failed is False
    assert len(element.checks) == 8  # four arms: slope + sag each
    for check in element.checks:
        assert check.passed is True
    slopes = [
        _as_float(c.actual_value) for c in element.checks if c.key.endswith("_slope")
    ]
    assert all(slope > 1.0 for slope in slopes)


def test_fittings_single_socket_stub_is_unmeasurable_and_failed() -> None:
    context = _context()
    _add_element(context, 55, _one_cap_removed_tube())

    result = _run(
        TiltOfComponentsSettings(
            element_category="pipe_fittings",
            comparison_method="less_than_upper",
            upper_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(55)]),
        context,
    )

    element = result.elements[0]
    assert element.failed is True
    assert len(element.checks) == 1
    check = element.checks[0]
    assert check.key == "path"
    assert check.actual_value == "unmeasurable"
    assert check.missing is True
    assert check.passed is False
    assert result.failed_express_ids == [_ref(55)]


def test_fittings_missing_geometry_is_unmeasurable_and_failed() -> None:
    context = _context()

    result = _run(
        TiltOfComponentsSettings(
            element_category="pipe_fittings",
            comparison_method="less_than_upper",
            upper_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(999)]),
        context,
    )

    element = result.elements[0]
    assert element.failed is True
    assert len(element.checks) == 1
    check = element.checks[0]
    assert check.key == "path"
    assert check.actual_value == "unmeasurable"
    assert check.missing is True
    assert check.passed is False
    assert result.failed_express_ids == [_ref(999)]


def test_fittings_short_two_socket_fitting_keeps_sockets_apart() -> None:
    context = _context()
    _add_element(
        context,
        56,
        _open_swept_tube(0.05, [[0, 0, 0], [0.07, 0, 0.0061]]),
    )

    result = _run(
        TiltOfComponentsSettings(
            element_category="pipe_fittings",
            comparison_method="less_than_upper",
            upper_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(56)]),
        context,
    )

    element = result.elements[0]
    assert element.failed is False
    assert len(element.checks) == 2
    slope, sag = element.checks
    assert _as_float(slope.actual_value) == pytest.approx(5.0, abs=1.0)
    assert slope.passed is True
    assert sag.passed is True


def test_fittings_dip_next_to_socket_is_detected() -> None:
    context = _context()
    _add_element(
        context,
        57,
        _open_swept_tube(0.05, [[0, 0, 0], [0.1, 0, -0.05], [0.5, 0, 0.05]]),
    )

    result = _run(
        TiltOfComponentsSettings(
            element_category="pipe_fittings",
            comparison_method="less_than_upper",
            upper_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(57)]),
        context,
    )

    element = result.elements[0]
    assert element.failed is True
    slope, sag = element.checks
    assert slope.passed is True
    assert _as_float(sag.actual_value) == pytest.approx(0.05, abs=0.01)
    assert sag.passed is False


def test_fittings_dip_depth_is_unmeasurable_without_candidates() -> None:
    points = np.asarray([[0.0, 0.0, 0.0], [0.5, 0.0, 0.05]], dtype=np.float64)
    anchors = np.asarray([True, True], dtype=bool)
    candidates = np.asarray([False, False], dtype=bool)
    assert dip_depth(points, anchors, candidates) is None


def test_fittings_inner_and_outer_socket_rings_merge_into_one_socket() -> None:
    context = _context()
    # wall-thickness pipe rising 5 degrees: inner and outer ring per mouth
    _add_element(context, 61, _rotate_about_y(_open_tube_pair(0.06, 0.04, 0.6), 85.0))

    result = _run(
        TiltOfComponentsSettings(
            element_category="pipe_fittings",
            comparison_method="less_than_upper",
            upper_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(61)]),
        context,
    )

    element = result.elements[0]
    assert element.failed is False
    assert len(element.checks) == 2
    slope, sag = element.checks
    assert _as_float(slope.actual_value) == pytest.approx(5.0, abs=0.5)
    assert slope.passed is True
    assert sag.passed is True


def test_fittings_slope_is_rounded_before_comparison() -> None:
    context = _context()
    # 0.996 degrees rounds to 1.0 and passes a strict 1-degree minimum;
    # 0.994 degrees rounds to 0.99 and fails it.
    _add_element(context, 62, _straight_rising_pipe(0.996))
    _add_element(context, 63, _straight_rising_pipe(0.994))

    result = _run(
        TiltOfComponentsSettings(
            element_category="pipe_fittings",
            comparison_method="less_than_upper",
            upper_limit=1.0,
            tolerance=0.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(62), _ref(63)]),
        context,
    )

    rounded_up = result.elements[0].checks[0]
    assert rounded_up.actual_value == "1.0"
    assert rounded_up.passed is True
    rounded_down = result.elements[1].checks[0]
    assert rounded_down.actual_value == "0.99"
    assert rounded_down.passed is False


def test_two_socket_path_uses_single_completed_trace(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    socket_a = _Socket(
        index=0,
        centroid=np.zeros(3),
        radius=0.05,
        normal=np.array([1.0, 0.0, 0.0]),
    )
    socket_b = _Socket(
        index=1,
        centroid=np.array([0.6, 0.0, 0.05]),
        radius=0.05,
        normal=np.array([-1.0, 0.0, 0.0]),
    )
    points = np.asarray([[0.0, 0.0, 0.0], [0.3, 0.0, 0.025], [0.6, 0.0, 0.05]])
    traced = _TracedPath(
        points=points,
        contaminated=np.array([False, False, False]),
        start_socket=socket_a,
        end_socket=socket_b,
    )

    def fake_trace(mesh: Any, socket: _Socket, sockets: list[_Socket], **_: Any) -> Any:
        return traced if socket.index == 0 else None

    monkeypatch.setattr(_fittings, "_trace_from_socket", fake_trace)

    arms = _trace_two_socket_path(cast(Any, object()), [socket_a, socket_b])
    assert arms is not None
    assert len(arms) == 1
    assert np.allclose(arms[0].points, points)


def test_fittings_tee_result_is_independent_of_mesh_face_order() -> None:
    context = _context()
    tee = _tee_mesh()
    reversed_faces = trimesh.Trimesh(
        vertices=tee.vertices, faces=tee.faces[::-1], process=False
    )
    _add_element(context, 59, tee)
    _add_element(context, 60, reversed_faces)

    result = _run(
        TiltOfComponentsSettings(
            element_category="pipe_fittings",
            comparison_method="less_than_upper",
            upper_limit=1.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(59), _ref(60)]),
        context,
    )

    slopes_by_element = [
        [check.actual_value for check in element.checks if check.key.endswith("_slope")]
        for element in result.elements
    ]
    assert slopes_by_element[0] == slopes_by_element[1]
    assert all(len(slopes) == 3 for slopes in slopes_by_element)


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
    assert check.missing is True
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
    assert _as_float(slope.actual_value) == pytest.approx(5.0, abs=0.5)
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
    assert _as_float(slope.actual_value) == pytest.approx(10.0, abs=0.5)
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


def test_exact_value_passes_within_tolerance() -> None:
    context = _context()
    _add_element(context, 23, _box([4.0, 0.2, 3.0]))  # tilt 90 (wall)

    result = _run(
        TiltOfComponentsSettings(
            element_category="2d",
            comparison_method="exact_value",
            exact_value=90.0,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(23)]),
        context,
    )

    check = result.elements[0].checks[0]
    assert result.elements[0].failed is False
    assert check.expected_value == "equal to 90"
    assert check.passed is True


def test_exact_value_flags_tilt_outside_tolerance() -> None:
    context = _context()
    _add_element(context, 24, _box([4.0, 0.2, 3.0]))  # tilt 90 (wall)

    result = _run(
        TiltOfComponentsSettings(
            element_category="2d",
            comparison_method="exact_value",
            exact_value=89.0,
            tolerance=0.5,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(24)]),
        context,
    )

    check = result.elements[0].checks[0]
    assert result.elements[0].failed is True
    assert check.expected_value == "equal to 89"
    assert check.passed is False  # |90 - 89| > 0.5 tolerance


def test_exact_value_accepts_tilt_within_tolerance() -> None:
    context = _context()
    _add_element(context, 25, _box([4.0, 0.2, 3.0]))  # tilt 90 (wall)

    result = _run(
        TiltOfComponentsSettings(
            element_category="2d",
            comparison_method="exact_value",
            exact_value=89.0,
            tolerance=1.5,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(25)]),
        context,
    )

    assert result.elements[0].checks[0].passed is True


def test_fittings_slope_uses_exact_value() -> None:
    context = _context()
    _add_element(
        context,
        26,
        _open_swept_tube(
            0.05, [[0, 0, 0.3], [0.12, 0, 0.3], [0.15, 0, 0.27], [0.15, 0, 0.0]]
        ),
    )

    result = _run(
        TiltOfComponentsSettings(
            element_category="pipe_fittings",
            comparison_method="exact_value",
            exact_value=63.4,
        ),
        TiltOfComponentsInputs(express_ids=[_ref(26)]),
        context,
    )

    element = result.elements[0]
    slope, sag = element.checks
    assert slope.expected_value == "equal to 63.4"
    assert _as_float(slope.actual_value) == pytest.approx(63.4, abs=0.1)
    assert slope.passed is True
    assert sag.passed is True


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
