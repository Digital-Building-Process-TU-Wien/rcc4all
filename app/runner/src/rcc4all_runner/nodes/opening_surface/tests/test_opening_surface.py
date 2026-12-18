from __future__ import annotations

import asyncio
import importlib
import math
from typing import Any, cast

import ifcopenshell
import ifcopenshell.geom
import numpy as np
import pytest
import trimesh
from shapely.geometry import MultiPoint

from conftest import main_ref as _ref
from rcc4all_runner.inspect_models import MODELS_ROOT
from rcc4all_runner.nodes.base import ExecutionContext
from rcc4all_runner.nodes.opening_surface._bore_closure import (
    _build_closed,  # pyright: ignore[reportPrivateUsage]
    _edge_traversal,  # pyright: ignore[reportPrivateUsage]
)
from rcc4all_runner.nodes.opening_surface._classify import (
    _merge_ring_parts,  # pyright: ignore[reportPrivateUsage]
    _split_closing_caps,  # pyright: ignore[reportPrivateUsage]
)
from rcc4all_runner.nodes.opening_surface._host_surface import (
    _curved_host_reaches,  # pyright: ignore[reportPrivateUsage]
    _region_is_curved,  # pyright: ignore[reportPrivateUsage]
)
from rcc4all_runner.nodes.opening_surface._loft import (
    _loft_caps_watertight,  # pyright: ignore[reportPrivateUsage]
    _loft_open_ring,  # pyright: ignore[reportPrivateUsage]
    _loft_polygons,  # pyright: ignore[reportPrivateUsage]
    _rings_twisted,  # pyright: ignore[reportPrivateUsage]
)
from rcc4all_runner.nodes.opening_surface._mesh_topology import (
    _COINCIDENT_VERTS_EPS,  # pyright: ignore[reportPrivateUsage]
    _boundary_loops,  # pyright: ignore[reportPrivateUsage]
    _collapse_rim_slivers,  # pyright: ignore[reportPrivateUsage]
    _weld_positions,  # pyright: ignore[reportPrivateUsage]
)
from rcc4all_runner.nodes.opening_surface._numeric import (
    _face_normals,  # pyright: ignore[reportPrivateUsage]
)
from rcc4all_runner.nodes.opening_surface._planes import (
    _CONTAINMENT_EPS,  # pyright: ignore[reportPrivateUsage]
    _footprint_contained,  # pyright: ignore[reportPrivateUsage]
)
from rcc4all_runner.nodes.opening_surface._rings import (
    _clean_degenerate_ring,  # pyright: ignore[reportPrivateUsage]
)
from rcc4all_runner.nodes.opening_surface._tube import (
    _build_ring_closed,  # pyright: ignore[reportPrivateUsage]
    _jogged_ring_groups,  # pyright: ignore[reportPrivateUsage]
    _ring_has_axial_edge,  # pyright: ignore[reportPrivateUsage]
)
from rcc4all_runner.nodes.opening_surface._wedge import (
    _extrude_ring,  # pyright: ignore[reportPrivateUsage]
)
from rcc4all_runner.nodes.opening_surface.opening_surface import (
    OpeningSurfaceInputs,
    OpeningSurfaceResult,
    OpeningSurfaceSettings,
    opening_surface,
)
from rcc4all_runner.util.geometry import (
    GEOMETRY_LIBRARY,
    build_geometry_cache,
    cache_mesh,
    is_watertight_solid,
    reshape_flat,
    resolve_mesh,
)
from rcc4all_runner.util.references import expr_key

_REAL_MODEL = MODELS_ROOT / "specific" / "Testmodell-LightExposureSmall.ifc"

# --- fakes ----------------------------------------------------------------------


class _FakeOpening:
    def __init__(self, express_id: int, guid: str = "") -> None:
        self._id = express_id
        self.GlobalId = guid

    def id(self) -> int:
        return self._id


class _FakeVoidsRelationship:
    def __init__(self, opening: _FakeOpening) -> None:
        self.RelatedOpeningElement = opening


class _FakeHost:
    def __init__(self, express_id: int, openings: list[_FakeOpening]) -> None:
        self._id = express_id
        self.HasOpenings = [_FakeVoidsRelationship(opening) for opening in openings]

    def id(self) -> int:
        return self._id


class _FakeModel:
    def __init__(self) -> None:
        self._entities: dict[int, Any] = {}
        self._by_type: dict[str, list[Any]] = {}

    def by_id(self, express_id: int) -> Any:
        entity = self._entities.get(express_id)
        if entity is None:
            raise RuntimeError(f"No entity for {express_id}")
        return entity

    def by_type(self, entity_type: str) -> list[Any]:
        return self._by_type.get(entity_type, [])


def _context() -> ExecutionContext:
    return ExecutionContext(ifc_model=cast(Any, _FakeModel()), node_outputs={})


def _add_entity(context: ExecutionContext, entity: Any) -> None:
    cast(Any, context.ifc_model)._entities[entity.id()] = entity


def _add_opening(
    context: ExecutionContext, opening: _FakeOpening, mesh: trimesh.Trimesh
) -> None:
    cache_mesh(context, mesh, express_id=opening.id())
    _add_entity(context, opening)


def _add_host_mesh(
    context: ExecutionContext, host: _FakeHost, mesh: trimesh.Trimesh
) -> None:
    cache_mesh(context, mesh, express_id=host.id())
    _add_entity(context, host)


def _box(extents: list[float]) -> trimesh.Trimesh:
    return trimesh.creation.box(extents=extents)


def _host_with_bore(extents: list[float], bore: list[float]) -> trimesh.Trimesh:
    return trimesh.boolean.difference([_box(extents), _box(bore)])


def _run(
    inputs: OpeningSurfaceInputs,
    context: ExecutionContext,
    settings: OpeningSurfaceSettings | None = None,
) -> OpeningSurfaceResult:
    return asyncio.run(
        opening_surface(settings or OpeningSurfaceSettings(), inputs, context)
    )


# --- pure loft helpers -----------------------------------------------------------


def test_loft_polygons_makes_a_watertight_solid() -> None:
    """Two offset rectangles loft into a closed, positive-volume prism."""
    a = np.array(
        [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.0], [0.0, 1.0, 0.0]],
        dtype=np.float64,
    )
    b = a + 0.3

    mesh = _loft_polygons(a, b)

    assert mesh is not None
    assert mesh.is_watertight
    assert mesh.is_winding_consistent
    assert mesh.volume == pytest.approx(1.0 * 0.3, rel=1e-6)


def test_loft_polygons_resamples_different_vertex_counts() -> None:
    """Varying ring sizes (4 vs 5 points) still produce a watertight volume."""
    a = np.array(
        [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.0], [0.0, 1.0, 0.0]],
        dtype=np.float64,
    )
    b = np.array(
        [
            [0.0, 0.0, 0.3],
            [1.1, 0.0, 0.3],
            [1.1, 0.9, 0.3],
            [0.4, 1.0, 0.3],
            [0.0, 1.0, 0.3],
        ],
        dtype=np.float64,
    )

    mesh = _loft_polygons(a, b)

    assert mesh is not None
    assert mesh.is_watertight
    assert mesh.is_winding_consistent
    assert mesh.volume > 0


def test_loft_open_ring_from_single_cap_synthesizes_opposite_face() -> None:
    """A lone cap + a wall depth yields a watertight volume in the loft path."""
    vertices = np.array(
        [
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [1.0, 1.0, 0.0],
            [0.0, 1.0, 0.0],
        ],
        dtype=np.float64,
    )
    faces = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64)
    caps: list[list[int]] = [[0, 1]]
    cap_normal = np.array([0.0, 0.0, 1.0], dtype=np.float64)

    mesh = _loft_open_ring(vertices, faces, caps, cap_normal, depth=0.3, tube=None)

    assert mesh is not None
    assert mesh.is_watertight
    assert mesh.is_winding_consistent
    assert mesh.volume == pytest.approx(1.0 * 0.3, rel=1e-6)


def test_loft_polygons_reports_caps_and_ring_that_tile_the_envelope() -> None:
    """The loft's caps and ring reports split the envelope exactly.

    Regression for the real-world doors ``3GC7bRf2psnrst9ie8qFDX`` /
    ``3ndo_UUzohbPDx681yNH6S`` (``Tür-021`` / ``Tür-017``): ``_loft_polygons``
    measured ``side_start`` on an empty face list, so the recorded ring carried
    the two re-fanned cap fans as well and the ring output duplicated the caps.
    The side band must be recorded alone, the cap pair separately — together
    they carry exactly the faces of the built envelope.
    """
    a = np.array(
        [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.0], [0.0, 1.0, 0.0]],
        dtype=np.float64,
    )
    b = a + 0.3
    report: dict[str, trimesh.Trimesh] = {}

    mesh = _loft_polygons(a, b, report=report)

    assert mesh is not None
    count = len(a)
    ring = report["ring"]
    caps = report["caps"]
    # The connector band pairs ring vertices only: no fan apex (the centroid
    # vertices 2*count and 2*count+1) may leak into it.
    assert len(ring.faces) == 2 * count
    assert max(int(v) for v in np.asarray(ring.faces, int).ravel()) < 2 * count
    # The caps are the two re-fanned fans (both polygons), nothing else.
    assert len(caps.faces) == 2 * count
    used = {int(v) for v in np.asarray(caps.faces, int).ravel()}
    assert used <= set(range(2 * count)) | {2 * count, 2 * count + 1}
    # Together the two reports carry exactly the envelope's faces.
    assert len(caps.faces) + len(ring.faces) == len(mesh.faces)
    envelope = _tri_set(np.asarray(mesh.vertices, float), np.asarray(mesh.faces, int))
    union = _tri_set(
        np.asarray(caps.vertices, float), np.asarray(caps.faces, int)
    ) | _tri_set(np.asarray(ring.vertices, float), np.asarray(ring.faces, int))
    assert union == envelope


def test_single_cap_loft_caps_pair_tiles_the_envelope() -> None:
    """A single-side loft reports the re-fanned cap pair it built the envelope from.

    Regression for the curved-model single-cap openings (e.g.
    ``3I1L5gPDWg0VT5GU``): only one cap face is identified and the second is
    synthesized across the host thickness, but the caps output carried only the
    identified half. ``report["caps"]`` must be the builder's re-fanned pair —
    the same caps the envelope was built from — so caps + ring carry exactly
    the envelope's faces.
    """
    vertices = np.array(
        [
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [1.0, 1.0, 0.0],
            [0.0, 1.0, 0.0],
        ],
        dtype=np.float64,
    )
    faces = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64)
    caps: list[list[int]] = [[0, 1]]
    cap_normal = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    report: dict[str, trimesh.Trimesh] = {}

    mesh = _loft_open_ring(
        vertices, faces, caps, cap_normal, depth=0.3, tube=None, report=report
    )

    assert mesh is not None
    assert mesh.is_watertight
    combined = report["caps"]
    ring = report["ring"]
    assert combined is not None
    assert ring is not None
    v = np.asarray(combined.vertices, float)
    f = np.asarray(combined.faces, int)
    # The pair is the builder's re-fanning: one flat fan per cap plane, not
    # the identified cutter faces.
    assert len(f) == 2 * len(vertices)
    near = f[np.all(v[f][:, :, 2] > -0.15, axis=1)]
    far = f[np.all(v[f][:, :, 2] < -0.15, axis=1)]
    assert len(near) == len(far) == len(vertices)
    assert trimesh.Trimesh(vertices=v, faces=near, process=False).area == pytest.approx(
        1.0, rel=1e-6
    )
    assert trimesh.Trimesh(vertices=v, faces=far, process=False).area == pytest.approx(
        1.0, rel=1e-6
    )
    # caps + ring carry exactly the envelope's faces.
    assert len(f) + len(ring.faces) == len(mesh.faces)
    envelope = _tri_set(np.asarray(mesh.vertices, float), np.asarray(mesh.faces, int))
    union = _tri_set(v, f) | _tri_set(
        np.asarray(ring.vertices, float), np.asarray(ring.faces, int)
    )
    assert union == envelope


def test_extrude_ring_reports_its_cap_pair() -> None:
    """``_extrude_ring`` records the cap pair so caps + ring tile the prism."""
    ring = np.array(
        [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.0], [0.0, 1.0, 0.0]],
        dtype=np.float64,
    )
    report: dict[str, trimesh.Trimesh] = {}

    mesh = _extrude_ring(ring, np.array([0.0, 0.0, -0.3]), report=report)

    assert mesh is not None
    assert mesh.is_watertight
    caps = report["caps"]
    side = report["ring"]
    v = np.asarray(caps.vertices, float)
    f = np.asarray(caps.faces, int)
    # The pair: one flat fan per cap plane (near z=0, far z=-0.3).
    assert len(f) == 2 * (len(ring) - 2)
    near = f[np.all(v[f][:, :, 2] > -0.15, axis=1)]
    far = f[np.all(v[f][:, :, 2] < -0.15, axis=1)]
    assert len(near) == len(far) == len(ring) - 2
    assert np.allclose(v[near][:, :, 2], 0.0)
    assert np.allclose(v[far][:, :, 2], -0.3)
    # caps + ring carry exactly the prism's faces.
    assert len(f) + len(side.faces) == len(mesh.faces)
    union = _tri_set(v, f) | _tri_set(
        np.asarray(side.vertices, float), np.asarray(side.faces, int)
    )
    assert union == _tri_set(
        np.asarray(mesh.vertices, float), np.asarray(mesh.faces, int)
    )


def test_loft_caps_report_tiles_the_envelope() -> None:
    """The direct-bridge loft records its caps and ring so both tile the envelope.

    The caps output must carry exactly the faces the envelope was built from:
    for the direct bridge these are the detected cap triangles verbatim, and
    the ring is the side band. Together the two reports cover the envelope
    face for face.
    """
    front_corners = np.array(
        [
            [-7.669, 18.446, 2.36],
            [-7.669, 18.446, -0.22],
            [-6.386, 16.911, -0.22],
            [-6.386, 16.911, 2.36],
        ],
        dtype=np.float64,
    )
    back_corners = np.array(
        [
            [-7.957, 18.14, -0.22],
            [-7.957, 18.14, 2.31],
            [-6.738, 16.682, 2.31],
            [-6.738, 16.682, -0.22],
        ],
        dtype=np.float64,
    )
    vertices = np.concatenate([front_corners, back_corners], axis=0)
    cap_faces = np.array([[0, 1, 2], [0, 2, 3], [4, 5, 6], [4, 6, 7]], dtype=np.int64)
    report: dict[str, trimesh.Trimesh] = {}

    mesh = _loft_caps_watertight(
        vertices,
        cap_faces,
        [0, 1],
        [2, 3],
        [0, 1, 2, 3],
        [4, 5, 6, 7],
        report=report,
    )

    assert mesh is not None
    assert mesh.is_watertight
    caps = report["caps"]
    ring = report["ring"]
    # The caps are the detected triangles verbatim...
    assert _tri_set(vertices, cap_faces) == _tri_set(
        np.asarray(caps.vertices, float), np.asarray(caps.faces, int)
    )
    # ... and caps + ring cover the envelope face for face.
    assert len(caps.faces) + len(ring.faces) == len(mesh.faces)
    union = _tri_set(
        np.asarray(caps.vertices, float), np.asarray(caps.faces, int)
    ) | _tri_set(np.asarray(ring.vertices, float), np.asarray(ring.faces, int))
    assert union == _tri_set(
        np.asarray(mesh.vertices, float), np.asarray(mesh.faces, int)
    )


def _tri_set(
    vertices: np.ndarray, faces: np.ndarray
) -> set[tuple[tuple[float, float, float], ...]]:
    """The output mesh faces keyed by their (rounded) vertex coordinates."""
    result: set[tuple[tuple[float, float, float], ...]] = set()
    for tri in np.asarray(faces, int):
        rows = [[float(c) for c in row] for row in np.asarray(vertices[tri], float)]
        result.add(tuple(sorted((row[0], row[1], row[2]) for row in rows)))
    return result


def _oriented_tri_set(
    vertices: np.ndarray, faces: np.ndarray
) -> set[tuple[tuple[float, float, float], ...]]:
    """The faces keyed by winding-preserving (cyclically rotated) coordinates.

    Unlike ``_tri_set`` this keeps the winding: a triangle's vertices are
    rotated so the smallest comes first (a cyclic rotation does not change the
    winding), so two triangles compare equal only when they wind the same way.
    """
    result: set[tuple[tuple[float, float, float], ...]] = set()
    for tri in np.asarray(faces, int):
        rows = [
            (float(row[0]), float(row[1]), float(row[2]))
            for row in np.asarray(vertices[tri], float)
        ]
        start = rows.index(min(rows))
        result.add(tuple(rows[(start + k) % 3] for k in range(3)))
    return result


def test_loft_two_caps_preserves_both_cap_faces() -> None:
    """Lofting two detected caps keeps their triangles; only side faces are new.

    Regression for the ``2_boiG``-style vertical opening: the previous loft
    rebuilt each cap by resampling its outer ring to a uniform arc length and
    re-triangulating it as a fan from the ring centroid, which moved the corner
    vertices and collapsed the cap outline. The two-cap branch must emit the
    detected cap triangles verbatim so the caps stay exactly as analysed.
    """
    # Two non-axis-aligned quad caps parallel to a plane with normal (0.767, 0.641, 0)
    # (the caps recovered from opening id 80997, host wall 80228 on the real model).
    front_corners = np.array(
        [
            [-7.669, 18.446, 2.36],
            [-7.669, 18.446, -0.22],
            [-6.386, 16.911, -0.22],
            [-6.386, 16.911, 2.36],
        ],
        dtype=np.float64,
    )
    back_corners = np.array(
        [
            [-7.957, 18.14, -0.22],
            [-7.957, 18.14, 2.31],
            [-6.738, 16.682, 2.31],
            [-6.738, 16.682, -0.22],
        ],
        dtype=np.float64,
    )
    vertices = np.concatenate([front_corners, back_corners], axis=0)
    # Each cap is a quad triangulated into two faces (vertices 0..3, 4..7).
    cap_faces = np.array([[0, 1, 2], [0, 2, 3], [4, 5, 6], [4, 6, 7]], dtype=np.int64)
    front = [0, 1]
    back = [2, 3]
    front_ring = [0, 1, 2, 3]
    back_ring = [4, 5, 6, 7]

    mesh = _loft_caps_watertight(
        vertices, cap_faces, front, back, front_ring, back_ring
    )

    assert mesh is not None
    assert mesh.is_watertight
    assert mesh.is_winding_consistent
    assert mesh.volume > 0

    # The detected cap triangles must be present verbatim in the closed volume.
    expected_caps = _tri_set(vertices, cap_faces)
    actual = _tri_set(np.asarray(mesh.vertices, float), np.asarray(mesh.faces, int))
    assert expected_caps.issubset(actual)
    # And the caps are the only pre-existing faces: the volume adds side faces only,
    # so the cap triangles are preserved exactly (nothing resampled or re-fanned).
    assert len(mesh.faces) == len(cap_faces) + 2 * len(front_ring)

    # The solid is the prism between the two caps, so its volume must be the mean
    # cap area times the cap-plane separation. The two rings wind opposite ways
    # (the real ``2_boiG`` case); a cyclic shift alone cannot fix that and the side
    # band self-intersects, collapsing the signed volume — the orientation fix is
    # what restores this. Regression for the near-zero volumes on the real model.
    cap_normal = np.cross(
        front_corners[1] - front_corners[0], front_corners[2] - front_corners[0]
    )
    cap_normal = cap_normal / float(np.linalg.norm(cap_normal))

    def _tri_area(c0: np.ndarray, c1: np.ndarray, c2: np.ndarray) -> float:
        return float(0.5 * np.linalg.norm(np.cross(c1 - c0, c2 - c0)))

    def _quad_area(corners: np.ndarray) -> float:
        return _tri_area(corners[0], corners[1], corners[2]) + _tri_area(
            corners[0], corners[2], corners[3]
        )

    mean_cap_area = 0.5 * (_quad_area(front_corners) + _quad_area(back_corners))
    separation = float(
        (back_corners.mean(axis=0) - front_corners.mean(axis=0)) @ cap_normal
    )
    assert mesh.volume == pytest.approx(mean_cap_area * separation, rel=0.05)


def test_loft_unequal_rims_orients_before_resample() -> None:
    """Unequal-rim caps must still close into a solid with a real volume.

    Regression for the ``364362`` opening on the real model: the two caps are the
    same outline but tessellated to different boundary lengths (the front ring has
    4 corner vertices, the back ring has 6 with a mid-edge split). That makes
    ``_loft_caps_watertight`` fall into the resampling branch (``_loft_polygons``),
    which never re-oriented the rims. When the two boundary loops also wind
    opposite ways, the side band self-intersects and the signed volume cancels to
    ~0. The caps are re-triangulated here (they are not preserved verbatim), but
    the loft must still be a sound solid with a volume of mean-cap-area x depth.
    """
    front_corners = np.array(
        [[0.0, 0.0, 0.0], [2.0, 0.0, 0.0], [2.0, 1.0, 0.0], [0.0, 1.0, 0.0]],
        dtype=np.float64,
    )
    # Same outline, one midpoint per horizontal edge -> 6-point ring, opposite winding.
    back_corners = np.array(
        [
            [0.0, 0.0, 0.5],
            [1.0, 0.0, 0.5],
            [2.0, 0.0, 0.5],
            [2.0, 1.0, 0.5],
            [1.0, 1.0, 0.5],
            [0.0, 1.0, 0.5],
        ],
        dtype=np.float64,
    )
    vertices = np.concatenate([front_corners, back_corners], axis=0)
    cap_faces = np.array(
        [
            [0, 1, 2],
            [0, 2, 3],
            [4, 5, 6],
            [4, 6, 7],
            [4, 7, 8],
            [4, 9, 8],
        ],
        dtype=np.int64,
    )
    front = [0, 1]
    back = [2, 3, 4, 5]
    front_ring = [0, 1, 2, 3]  # CCW
    back_ring = [4, 9, 8, 7, 6, 5]  # opposite winding

    mesh = _loft_caps_watertight(
        vertices, cap_faces, front, back, front_ring, back_ring
    )

    assert mesh is not None
    assert mesh.is_watertight
    assert mesh.is_winding_consistent
    # The two caps outline the same 2x1 rectangle, separated by 0.5 along the cap
    # normal, so the solid's volume is 2.0 * 0.5. The uncorrected loft returned ~0.
    assert mesh.volume == pytest.approx(1.0, rel=0.05)


def test_loft_equal_rims_mirror_slivers_loft_clean_prism() -> None:
    """Equal-length rims with mirrored bevel slivers loft into a clean prism.

    Regression for the real-world door ``3ndo_UUzohbPDx681yNH6S`` (``Tür-017``
    on wall ``Wand-003``): a rectangle authored as a 6-ring can carry its
    collinear bevel slivers on *different corners* in the two rims — mirror
    images no cyclic shift can pair. The direct bridge still closed watertight,
    but every side triangle was a long diagonal (a twisted band) and the volume
    was computed off that twisted solid. The in-plane mismatch is detected, the
    slivers collapsed, and the caps re-lofted as the true 4-corner rectangle.
    """
    # A 2x1 rectangle at z=0 whose two bevel slivers (0.03 stubs on the bottom
    # and top edge) sit by the bottom-right and top-left corners.
    front_corners = np.array(
        [
            [0.0, 0.0, 0.0],
            [1.97, 0.0, 0.0],  # sliver, 0.03 before the right corner
            [2.0, 0.0, 0.0],
            [2.0, 1.0, 0.0],
            [0.03, 1.0, 0.0],  # sliver, 0.03 after the left corner
            [0.0, 1.0, 0.0],
        ],
        dtype=np.float64,
    )
    # The same rectangle at z=0.5 with the slivers mirrored onto the other two
    # corners (bottom-left and top-right), as the real door's back rim has them.
    back_corners = np.array(
        [
            [0.0, 0.0, 0.5],
            [0.03, 0.0, 0.5],  # sliver, 0.03 after the left corner
            [2.0, 0.0, 0.5],
            [2.0, 1.0, 0.5],
            [1.97, 1.0, 0.5],  # sliver, 0.03 before the right corner
            [0.0, 1.0, 0.5],
        ],
        dtype=np.float64,
    )
    vertices = np.concatenate([front_corners, back_corners], axis=0)
    # Fans of the two 6-gon caps (the sliver fans carry one zero-area triangle,
    # as the authored degenerate caps do); the front faces give the cap normal.
    cap_faces = np.array(
        [
            [0, 1, 2],
            [0, 2, 3],
            [0, 3, 4],
            [0, 4, 5],
            [6, 7, 8],
            [6, 8, 9],
            [6, 9, 10],
            [6, 10, 11],
        ],
        dtype=np.int64,
    )
    front = [0, 1, 2, 3]
    back = [4, 5, 6, 7]
    front_ring = list(range(6))
    back_ring = list(range(6, 12))
    cap_normal = np.array([0.0, 0.0, 1.0])

    # The detector itself: mirrored slivers cannot be paired, congruent rims can.
    assert _rings_twisted(front_corners, back_corners, cap_normal)
    clean_front = front_corners[[0, 2, 3, 5]]
    clean_back = back_corners[[0, 2, 3, 5]]
    assert not _rings_twisted(clean_front, clean_back, cap_normal)

    mesh = _loft_caps_watertight(
        vertices, cap_faces, front, back, front_ring, back_ring
    )

    assert mesh is not None
    assert mesh.is_watertight
    assert mesh.is_winding_consistent
    # The true void is the 4-corner rectangle prism: 2 x 1 area, 0.5 deep. The
    # twisted direct bridge (the previous behaviour) computes a different volume
    # off its diagonal side band.
    assert mesh.volume == pytest.approx(1.0, rel=0.05)
    # The clean path re-fans both caps from the collapsed 4-corner rings:
    # 2x4 cap triangles plus 2x4 side triangles. A direct bridge of the two
    # 6-rings would carry 20 faces.
    assert len(mesh.faces) == 16


def test_loft_equal_rims_benign_sliver_offset_keeps_direct_bridge() -> None:
    """Equal rims with a benign mispairing keep the direct bridge and cap faces.

    Regression for the real-world ``Tür-001`` doors (e.g.
    ``3texd0KTo1WTX$r2SeRJ02``): the two cap rims are the *same* rectangle,
    offset purely along the cap normal, but the collinear bevel slivers sit at
    different heights on the same edge. No cyclic shift pairs the vertices by
    height, so the twist detector fires — yet every mispaired vertex lies on the
    two parallel edge lines, so the direct bridge's side triangles stay in that
    plane and the solid is exact. Cleanup cannot recover congruent rings (one
    rim keeps an isolated collinear vertex with no short stub), so the rims must
    stay on the direct bridge with the detected cap faces verbatim; a resampling
    loft would push corners off the true rectangle and distort the volume
    (0.2240 -> 0.1709 on the real door).
    """
    # A 2x1 rectangle at z=0 with bevel slivers low on the left edge: the stub
    # pair (y=0.02/0.035) plus a single stub-below-the-corner vertex (y=0.97).
    front_ring_pts = np.array(
        [
            [0.0, 0.0, 0.0],
            [2.0, 0.0, 0.0],
            [2.0, 1.0, 0.0],
            [0.0, 1.0, 0.0],
            [0.0, 0.97, 0.0],  # 0.03 stub below the corner
            [0.0, 0.035, 0.0],  # upper end of the stub pair
            [0.0, 0.02, 0.0],  # lower end of the stub pair
        ],
        dtype=np.float64,
    )
    # The same rectangle at z=0.5 with its slivers high on the left edge; the
    # isolated vertex at y=0.19 has no short stub (edges 0.71 and 0.19), so
    # cleanup keeps it and the ring stays a pentagon.
    back_ring_pts = np.array(
        [
            [0.0, 0.0, 0.5],
            [2.0, 0.0, 0.5],
            [2.0, 1.0, 0.5],
            [0.0, 1.0, 0.5],
            [0.0, 0.915, 0.5],  # upper end of the stub pair
            [0.0, 0.9, 0.5],  # 0.015 stub below the corner
            [0.0, 0.19, 0.5],  # isolated collinear vertex, no stub
        ],
        dtype=np.float64,
    )
    vertices = np.concatenate([front_ring_pts, back_ring_pts], axis=0)
    # Fans of the two 7-gon caps (the sliver fans carry zero-area triangles, as
    # the authored degenerate caps do); the front faces give the cap normal.
    cap_faces = np.array(
        [
            [0, 1, 2],
            [0, 2, 3],
            [0, 3, 4],
            [0, 4, 5],
            [0, 5, 6],
            [7, 8, 9],
            [7, 9, 10],
            [7, 10, 11],
            [7, 11, 12],
            [7, 12, 13],
        ],
        dtype=np.int64,
    )
    front = [0, 1, 2, 3, 4]
    back = [5, 6, 7, 8, 9]
    front_ring = list(range(7))
    back_ring = list(range(7, 14))
    cap_normal = np.array([0.0, 0.0, 1.0])

    # The detector fires: the slivers sit at different heights, so the best
    # cyclic shift still mispairs vertices by up to ~0.87 in-plane.
    assert _rings_twisted(front_ring_pts, back_ring_pts, cap_normal)

    mesh = _loft_caps_watertight(
        vertices, cap_faces, front, back, front_ring, back_ring
    )

    assert mesh is not None
    assert mesh.is_watertight
    assert mesh.is_winding_consistent
    # The mispaired vertices all lie on the left-edge line, so the twisted-looking
    # side triangles stay inside the left face plane: the direct bridge is exact
    # and the volume is the true prism 2 x 1 x 0.5.
    assert mesh.volume == pytest.approx(1.0, rel=0.05)
    # The detected caps survive verbatim: 2x5 fan triangles plus 2x7 side
    # triangles. A clean+reloft of the 4/5 rings would carry a different count.
    assert len(mesh.faces) == 24


def _two_surface_host_mesh() -> trimesh.Trimesh:
    """A wall segment whose opening exposes only two opposite cut surfaces.

    Recovered from the real-world host ``main:expr:340868`` (``Wand-003``): the
    opening bore's reveal band is cut from just the two coplanar wall planks, so
    the cut-surface tube reads as two opposite surfaces only and ``_close_bore``
    caps it into a zero-thickness pillow.
    """
    vertices = np.array(
        [
            [0.364616, 25.972299, 8.660000],
            [0.211086, 25.844126, 8.660000],
            [0.335050, 26.007714, 8.660000],
            [0.181577, 25.879473, 8.660000],
            [0.211086, 25.844126, 11.150000],
            [0.364616, 25.972299, 11.150000],
            [0.335050, 26.007714, 11.150000],
            [0.181577, 25.879473, 11.150000],
            [1.488828, 24.625686, 8.660000],
            [1.335297, 24.497512, 8.660000],
            [1.108036, 25.081809, 8.660000],
            [0.954506, 24.953635, 8.660000],
            [1.488828, 24.625686, 11.150000],
            [1.335297, 24.497512, 11.150000],
            [1.108036, 25.081809, 11.150000],
            [0.954506, 24.953635, 11.150000],
        ],
        dtype=np.float64,
    )
    faces = np.array(
        [
            [0, 1, 2],
            [2, 1, 3],
            [4, 1, 5],
            [5, 1, 0],
            [5, 0, 2],
            [6, 5, 2],
            [2, 3, 7],
            [6, 2, 7],
            [1, 4, 3],
            [3, 4, 7],
            [4, 5, 6],
            [7, 4, 6],
            [8, 9, 10],
            [10, 9, 11],
            [8, 12, 9],
            [9, 12, 13],
            [12, 8, 10],
            [14, 12, 10],
            [11, 15, 14],
            [10, 11, 14],
            [9, 13, 11],
            [11, 13, 15],
            [13, 12, 14],
            [15, 13, 14],
        ],
        dtype=np.int64,
    )
    return trimesh.Trimesh(vertices=vertices, faces=faces, process=False)


def _two_surface_opening_mesh() -> trimesh.Trimesh:
    """The opening cutter for the wall segment (a through-door prism)."""
    vertices = np.array(
        [
            [0.117098, 24.254543, 11.230000],
            [-0.626310, 25.145018, 11.230000],
            [-0.626310, 25.145018, 8.660000],
            [1.202024, 26.671391, 11.230000],
            [1.202024, 26.671391, 8.660000],
            [1.945432, 25.780916, 8.660000],
            [0.117098, 24.254543, 8.660000],
            [1.945432, 25.780916, 11.230000],
        ],
        dtype=np.float64,
    )
    faces = np.array(
        [
            [0, 1, 2],
            [1, 3, 4],
            [2, 4, 5],
            [6, 5, 7],
            [1, 0, 7],
            [7, 5, 4],
            [2, 6, 0],
            [4, 2, 1],
            [5, 6, 2],
            [7, 0, 6],
            [7, 3, 1],
            [4, 3, 7],
        ],
        dtype=np.int64,
    )
    return trimesh.Trimesh(vertices=vertices, faces=faces, process=False)


def test_two_opposite_cut_surfaces_loft_caps_not_zero_volume_tube() -> None:
    """A two-opposite-cut-surface tube must loft its caps, not emit a sliver.

    Regression for the real-world opening ``2hS$0Nz...`` (``main:expr:340917``
    voiding ``main:expr:340868``): its cut-surface tube is built solely from the
    host's two opposite cut surfaces, so ``_close_bore`` caps it into a shell
    trimesh deems watertight and winding-consistent but with ~1e-16 m^3 enclosed
    volume. The old ``volume > 0`` watertight test accepted that shell, emitting
    a zero-volume ``closed_cut_surface`` solid instead of lofting the two caps.
    """
    context = _context()
    opening = _FakeOpening(340917, guid="2hS$0Nzmdwc3olqPHoF593")
    host = _FakeHost(340868, [opening])
    _add_host_mesh(context, host, _two_surface_host_mesh())
    _add_opening(context, opening, _two_surface_opening_mesh())

    result = _run(OpeningSurfaceInputs(express_ids=[_ref(340868)]), context)

    assert result.opening_count == 1
    assert result.surface_count == 1
    entry = result.openings[0]
    assert entry.error is None
    assert entry.guid == "2hS$0Nzmdwc3olqPHoF593"
    assert entry.method == "lofted_caps"
    assert entry.watertight is True
    volume = resolve_mesh(context, entry.geometry_key or "")
    assert volume.is_watertight
    assert volume.is_winding_consistent
    assert volume.volume == pytest.approx(0.596238, rel=1e-3)


def test_open_ring_caps_output_returns_identified_caps() -> None:
    """``output_type='caps'`` on an open ring (path b) emits the identified caps.

    The two-surface fixture is an open ring whose cut-surface tube never closes
    and whose two cap faces are lofted. Its caps output must be the identified
    cap faces (``caps_only``), not a closed solid.
    """
    context = _context()
    opening = _FakeOpening(340917, guid="2hS$0Nzmdwc3olqPHoF593")
    host = _FakeHost(340868, [opening])
    _add_host_mesh(context, host, _two_surface_host_mesh())
    _add_opening(context, opening, _two_surface_opening_mesh())

    result = _run(
        OpeningSurfaceInputs(express_ids=[_ref(340868)]),
        context,
        OpeningSurfaceSettings(output_type="caps"),
    )

    assert result.opening_count == 1
    entry = result.openings[0]
    assert entry.error is None
    assert entry.result_type == "caps"
    assert entry.method == "caps_only"
    assert entry.watertight is False

    caps = resolve_mesh(context, entry.geometry_key or "")
    assert len(caps.faces) > 0
    assert caps.is_watertight is False


def test_open_ring_ring_output_returns_lofted_connector_faces() -> None:
    """``output_type='ring'`` on an open ring (path b) emits the new connector faces.

    The two-surface fixture is an open ring, so its ring output is the newly
    generated connector faces between the caps (``ring_lofted``), an open face
    set - not the ``_select_cut_faces`` tube of a closed through-bore.
    """
    context = _context()
    opening = _FakeOpening(340917, guid="2hS$0Nzmdwc3olqPHoF593")
    host = _FakeHost(340868, [opening])
    _add_host_mesh(context, host, _two_surface_host_mesh())
    _add_opening(context, opening, _two_surface_opening_mesh())

    result = _run(
        OpeningSurfaceInputs(express_ids=[_ref(340868)]),
        context,
        OpeningSurfaceSettings(output_type="ring"),
    )

    assert result.opening_count == 1
    entry = result.openings[0]
    assert entry.error is None
    assert entry.result_type == "ring"
    assert entry.method == "ring_lofted"
    assert entry.watertight is False

    ring = resolve_mesh(context, entry.geometry_key or "")
    assert len(ring.faces) > 0
    assert ring.is_watertight is False


def _flat_cutter() -> trimesh.Trimesh:
    """A zero-thickness quad: a degenerate opening with only one cap plane."""
    return trimesh.Trimesh(
        vertices=np.array(
            [
                [-0.25, -0.25, 0.0],
                [0.25, -0.25, 0.0],
                [0.25, 0.25, 0.0],
                [-0.25, 0.25, 0.0],
                [0.0, 0.0, 0.0],
            ],
            dtype=np.float64,
        ),
        faces=np.array([[0, 1, 4], [1, 2, 4], [2, 3, 4], [3, 0, 4]], dtype=np.int64),
        process=False,
    )


def _degenerate_opening_context() -> ExecutionContext:
    """A context with one degenerate opening (path c) registered."""
    context = _context()
    opening = _FakeOpening(2, guid="0LhBByOR0VH8aBzIyEdt5G")
    host = _FakeHost(1, [opening])
    _add_host_mesh(context, host, _host_with_bore([2.0, 1.4, 0.3], [0.5, 0.5, 1.0]))
    _add_opening(context, opening, _flat_cutter())
    return context


def test_degenerate_opening_caps_only_and_errors() -> None:
    """A degenerate opening (path c) emits caps and errors for ring/envelope.

    The zero-thickness cutter exposes a single cap plane with no depth, so the
    cut-surface tube cannot close and the loft cannot build a volume: this is the
    degenerate path. ``caps`` succeeds (``caps_only``); ``ring`` and ``envelope``
    report an error.
    """
    caps_result = _run(
        OpeningSurfaceInputs(express_ids=[_ref(1)]),
        _degenerate_opening_context(),
        OpeningSurfaceSettings(output_type="caps"),
    )
    assert caps_result.opening_count == 1
    caps_entry = caps_result.openings[0]
    assert caps_entry.error is None
    assert caps_entry.result_type == "caps"
    assert caps_entry.method == "caps_only"
    assert caps_entry.watertight is False

    ring_result = _run(
        OpeningSurfaceInputs(express_ids=[_ref(1)]),
        _degenerate_opening_context(),
        OpeningSurfaceSettings(output_type="ring"),
    )
    ring_entry = ring_result.openings[0]
    assert ring_entry.result_type == "ring"
    assert ring_entry.error is not None

    envelope_result = _run(
        OpeningSurfaceInputs(express_ids=[_ref(1)]),
        _degenerate_opening_context(),
        OpeningSurfaceSettings(output_type="envelope"),
    )
    envelope_entry = envelope_result.openings[0]
    assert envelope_entry.result_type == "envelope"
    assert envelope_entry.error is not None


# --- extraction edge cases ---------------------------------------------------------


def test_through_bore_closes_watertight() -> None:
    context = _context()
    opening = _FakeOpening(2, guid="0LhBByOR0VH8aBzIyEdt5G")
    host = _FakeHost(1, [opening])
    _add_host_mesh(context, host, _host_with_bore([2.0, 1.4, 0.3], [0.5, 0.5, 1.0]))
    _add_opening(context, opening, _box([0.5, 0.5, 1.0]))

    result = _run(OpeningSurfaceInputs(express_ids=[_ref(1)]), context)

    assert result.opening_count == 1
    assert result.surface_count == 1
    assert result.geometry_keys == ["gen:opening_surface_main_2"]
    entry = result.openings[0]
    assert entry.express_id == "main:expr:2"
    assert entry.guid == "0LhBByOR0VH8aBzIyEdt5G"
    assert entry.host_express_id == "main:expr:1"
    assert entry.error is None
    assert entry.method == "closed_cut_surface"
    assert entry.watertight is True
    assert entry.area == pytest.approx(0.25)
    assert entry.depth == pytest.approx(0.3)

    volume = resolve_mesh(context, entry.geometry_key or "")
    assert volume.is_watertight
    assert volume.volume > 0


def test_caps_output_type_returns_open_cap_faces() -> None:
    """``output_type='caps'`` emits the opening's cap faces, not a closed solid.

    The through-bore fixture is path a (a closed cut-surface tube), so the caps
    are the newly generated closing caps (``caps_closed``), an open face set.
    """
    context = _context()
    opening = _FakeOpening(2, guid="0LhBByOR0VH8aBzIyEdt5G")
    host = _FakeHost(1, [opening])
    _add_host_mesh(context, host, _host_with_bore([2.0, 1.4, 0.3], [0.5, 0.5, 1.0]))
    _add_opening(context, opening, _box([0.5, 0.5, 1.0]))

    result = _run(
        OpeningSurfaceInputs(express_ids=[_ref(1)]),
        context,
        OpeningSurfaceSettings(output_type="caps"),
    )

    assert result.opening_count == 1
    assert result.surface_count == 1
    assert result.geometry_keys == ["gen:opening_surface_main_2"]
    entry = result.openings[0]
    assert entry.error is None
    assert entry.result_type == "caps"
    assert entry.method == "caps_closed"
    assert entry.watertight is False
    assert entry.area == pytest.approx(0.25)

    caps = resolve_mesh(context, entry.geometry_key or "")
    assert len(caps.faces) > 0
    assert caps.is_watertight is False


def test_ring_output_type_returns_open_reveal_faces() -> None:
    """``output_type='ring'`` emits the cut-surface tube / reveal faces, not a solid."""
    context = _context()
    opening = _FakeOpening(2, guid="0LhBByOR0VH8aBzIyEdt5G")
    host = _FakeHost(1, [opening])
    _add_host_mesh(context, host, _host_with_bore([2.0, 1.4, 0.3], [0.5, 0.5, 1.0]))
    _add_opening(context, opening, _box([0.5, 0.5, 1.0]))

    result = _run(
        OpeningSurfaceInputs(express_ids=[_ref(1)]),
        context,
        OpeningSurfaceSettings(output_type="ring"),
    )

    assert result.opening_count == 1
    assert result.surface_count == 1
    assert result.geometry_keys == ["gen:opening_surface_main_2"]
    entry = result.openings[0]
    assert entry.error is None
    assert entry.result_type == "ring"
    assert entry.method == "ring_surfaces"
    assert entry.watertight is False

    ring = resolve_mesh(context, entry.geometry_key or "")
    assert len(ring.faces) > 0
    assert ring.is_watertight is False


def _tri_set_of(mesh: trimesh.Trimesh) -> set[tuple[tuple[float, float, float], ...]]:
    """The mesh's faces keyed by their (rounded) vertex coordinates."""
    return _tri_set(np.asarray(mesh.vertices, float), np.asarray(mesh.faces, int))


def _oriented_tri_set_of(
    mesh: trimesh.Trimesh,
) -> set[tuple[tuple[float, float, float], ...]]:
    """The mesh's faces keyed by winding-preserving vertex coordinates."""
    return _oriented_tri_set(
        np.asarray(mesh.vertices, float), np.asarray(mesh.faces, int)
    )


def _through_bore_outputs() -> dict[str, trimesh.Trimesh]:
    """The three output meshes of the through-bore fixture (path a).

    A fresh context per output type: the generated geometry key is identical
    across output types, and ``cache_mesh`` rejects a repeated key.
    """
    outputs: dict[str, trimesh.Trimesh] = {}
    for output_type in ("envelope", "caps", "ring"):
        context = _context()
        opening = _FakeOpening(21, guid="0TilingSurface00000000000A")
        host = _FakeHost(22, [opening])
        _add_host_mesh(context, host, _host_with_bore([2.0, 1.4, 0.3], [0.5, 0.5, 1.0]))
        _add_opening(context, opening, _box([0.5, 0.5, 1.0]))
        result = _run(
            OpeningSurfaceInputs(express_ids=[_ref(22)]),
            context,
            OpeningSurfaceSettings(output_type=output_type),
        )
        entry = result.openings[0]
        assert entry.error is None
        outputs[output_type] = resolve_mesh(context, entry.geometry_key or "")
    return outputs


def test_caps_and_ring_outputs_tile_the_envelope_path_a() -> None:
    """``caps`` + ``ring`` carry exactly the ``envelope``'s faces (path a).

    The ring is the envelope's own tube portion (not the raw, unwelded tube
    selection), and the caps are its closing caps, so the two open face sets
    reassemble the closed solid face for face.
    """
    outputs = _through_bore_outputs()

    envelope = outputs["envelope"]
    caps = outputs["caps"]
    ring = outputs["ring"]
    assert envelope.is_watertight
    assert caps.is_watertight is False
    assert ring.is_watertight is False
    assert len(caps.faces) + len(ring.faces) == len(envelope.faces)
    assert _tri_set_of(caps) | _tri_set_of(ring) == _tri_set_of(envelope)


def test_caps_and_ring_outputs_tile_the_envelope_path_b() -> None:
    """``caps`` + ``ring`` carry exactly the ``envelope``'s faces (path b).

    The loft records the cap pair it built the envelope from (the identified
    faces kept verbatim, or the re-fanned pair) together with its connector
    side band, so the two open face sets reassemble the closed solid face for
    face.
    """
    outputs: dict[str, trimesh.Trimesh] = {}
    for output_type in ("envelope", "caps", "ring"):
        context = _context()
        opening = _FakeOpening(340917, guid="2hS$0Nzmdwc3olqPHoF593")
        host = _FakeHost(340868, [opening])
        _add_host_mesh(context, host, _two_surface_host_mesh())
        _add_opening(context, opening, _two_surface_opening_mesh())
        result = _run(
            OpeningSurfaceInputs(express_ids=[_ref(340868)]),
            context,
            OpeningSurfaceSettings(output_type=output_type),
        )
        entry = result.openings[0]
        assert entry.error is None
        outputs[output_type] = resolve_mesh(context, entry.geometry_key or "")

    envelope = outputs["envelope"]
    caps = outputs["caps"]
    ring = outputs["ring"]
    assert envelope.is_watertight
    assert len(caps.faces) + len(ring.faces) == len(envelope.faces)
    assert _tri_set_of(caps) | _tri_set_of(ring) == _tri_set_of(envelope)


def test_envelope_output_type_is_default_and_watertight() -> None:
    """The default ``envelope`` behaviour is unchanged: a closed, watertight solid."""
    context = _context()
    opening = _FakeOpening(2, guid="0LhBByOR0VH8aBzIyEdt5G")
    host = _FakeHost(1, [opening])
    _add_host_mesh(context, host, _host_with_bore([2.0, 1.4, 0.3], [0.5, 0.5, 1.0]))
    _add_opening(context, opening, _box([0.5, 0.5, 1.0]))

    result = _run(OpeningSurfaceInputs(express_ids=[_ref(1)]), context)
    entry = result.openings[0]
    assert entry.error is None
    assert entry.result_type == "envelope"
    assert entry.method == "closed_cut_surface"
    assert entry.watertight is True
    volume = resolve_mesh(context, entry.geometry_key or "")
    assert volume.is_watertight
    assert volume.volume > 0

    # Explicit 'envelope' matches the default.
    explicit_context = _context()
    opening_explicit = _FakeOpening(3, guid="0LhBByOR0VH8aBzIyEdt5G")
    host_explicit = _FakeHost(4, [opening_explicit])
    _add_host_mesh(
        explicit_context,
        host_explicit,
        _host_with_bore([2.0, 1.4, 0.3], [0.5, 0.5, 1.0]),
    )
    _add_opening(explicit_context, opening_explicit, _box([0.5, 0.5, 1.0]))
    result_explicit = _run(
        OpeningSurfaceInputs(express_ids=[_ref(4)]),
        explicit_context,
        OpeningSurfaceSettings(output_type="envelope"),
    )
    assert result_explicit.openings[0].result_type == "envelope"
    assert result_explicit.openings[0].watertight is True


def test_host_without_openings_contributes_nothing() -> None:
    context = _context()
    _add_entity(context, _FakeHost(10, []))

    result = _run(OpeningSurfaceInputs(express_ids=[_ref(10)]), context)

    assert result.opening_count == 0
    assert result.openings == []


def test_opening_without_cached_mesh_reports_error() -> None:
    context = _context()
    opening = _FakeOpening(11)
    _add_entity(context, _FakeHost(12, [opening]))
    _add_entity(context, opening)

    result = _run(OpeningSurfaceInputs(express_ids=[_ref(12)]), context)

    assert result.opening_count == 1
    assert result.surface_count == 0
    entry = result.openings[0]
    assert entry.error == "no cached geometry"
    assert entry.geometry_key is None
    assert entry.method is None


def test_repeated_host_emits_opening_once() -> None:
    context = _context()
    opening = _FakeOpening(13)
    host = _FakeHost(14, [opening])
    _add_host_mesh(context, host, _host_with_bore([2.0, 1.4, 0.3], [0.5, 0.5, 1.0]))
    _add_opening(context, opening, _box([0.5, 0.5, 1.0]))

    result = _run(OpeningSurfaceInputs(express_ids=[_ref(14), _ref(14)]), context)

    assert result.opening_count == 1
    assert result.geometry_keys == ["gen:opening_surface_main_13"]


def test_missing_host_entity_is_skipped() -> None:
    context = _context()

    result = _run(OpeningSurfaceInputs(express_ids=[_ref(999)]), context)

    assert result.opening_count == 0


def test_bound_but_empty_runs_vacuously() -> None:
    context = _context()

    result = _run(OpeningSurfaceInputs(express_ids=[]), context)

    assert result.opening_count == 0
    assert result.surface_count == 0
    assert result.openings == []


def test_is_watertight_returns_false_for_degenerate_meshes() -> None:
    """A malformed (1-D faces) or empty mesh reports False instead of raising.

    Regression for the real-world model: the caps_only fallback once built a
    trimesh from a flat list of face ids, leaving a 1-D ``faces`` array, and
    ``is_watertight_solid`` crashed in trimesh's ``faces_to_edges``. It must be
    tolerant of degenerate geometry (diagnostics only, never watertight).
    """
    malformed = trimesh.Trimesh(
        vertices=np.zeros((3, 3), dtype=np.float64),
        faces=np.array([0, 1, 2], dtype=np.int64),
        process=False,
    )
    assert getattr(malformed.faces, "ndim", 0) == 1
    assert is_watertight_solid(malformed) is False

    empty = trimesh.Trimesh(
        vertices=np.zeros((3, 3), dtype=np.float64),
        faces=np.empty((0, 3), dtype=np.int64),
        process=False,
    )
    assert is_watertight_solid(empty) is False


def _jogged_ring_mesh() -> tuple[np.ndarray, np.ndarray, list[list[int]]]:
    """An open tube whose two rims are jogged rings.

    The bore steps from a cap-plane run, down a perpendicular reveal step into an
    internal layer plane, along it, and back up — the rim of a decomposed
    multi-layer wall's bore. Both rims are the same jogged profile translated
    along the cap normal (``z``), so the side faces are the planar vertical quads
    between matching rim vertices.
    """
    near = np.array(
        [
            [0.0, 0.0, 0.0],
            [2.0, 0.0, 0.0],
            [2.0, 1.0, 0.0],
            [2.0, 1.0, -0.2],
            [0.0, 1.0, -0.2],
            [0.0, 0.0, -0.2],
        ],
        dtype=np.float64,
    )
    far = near + np.array([0.0, 0.0, 1.0], dtype=np.float64)
    vertices = np.concatenate([near, far], axis=0)
    faces: list[list[int]] = []
    for i in range(6):
        a, b = i, (i + 1) % 6
        fa, fb = a + 6, b + 6
        faces.append([a, b, fb])
        faces.append([a, fb, fa])
    return (
        vertices,
        np.asarray(faces, dtype=np.int64),
        [[0, 1, 2, 3, 4, 5], [6, 7, 8, 9, 10, 11]],
    )


_CAP_NORMAL_Z = np.array([0.0, 0.0, 1.0], dtype=np.float64)


def test_jogged_ring_has_axial_edge() -> None:
    """A mid-wall jog edge runs parallel to the cap normal and is detected."""
    vertices, _, _ = _jogged_ring_mesh()
    assert _ring_has_axial_edge(vertices, [0, 1, 2, 3, 4, 5], _CAP_NORMAL_Z) is True


def test_planar_ring_has_no_axial_edge() -> None:
    """A flat cross-section rim (planar) has no axial step edge."""
    vertices = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], dtype=np.float64)
    assert _ring_has_axial_edge(vertices, [0, 1, 2, 3], _CAP_NORMAL_Z) is False


def test_jogged_ring_groups_decompose_into_level_and_band_caps() -> None:
    """The jogged rim becomes one level cap per in-plane run plus one band cap.

    The near rim has two in-plane runs (the cap plane ``z=0`` and the internal
    layer plane ``z=-0.2``) and two axial reveal steps, so it must decompose into
    exactly three disjoint cap polygons (two level faces and one band face), each
    with no repeated corner.
    """
    vertices, _, _ = _jogged_ring_mesh()
    groups = _jogged_ring_groups(vertices, [0, 1, 2, 3, 4, 5], _CAP_NORMAL_Z)
    assert len(groups) == 3
    for group in groups:
        assert len(group) >= 3
        assert len({int(v) for v in group}) == len(group)


def _planar_box_tube() -> tuple[np.ndarray, np.ndarray, list[list[int]]]:
    """An open box tube: four vertical quads with planar square rims."""
    vertices = np.array(
        [
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [1.0, 1.0, 0.0],
            [0.0, 1.0, 0.0],
            [0.0, 0.0, 1.0],
            [1.0, 0.0, 1.0],
            [1.0, 1.0, 1.0],
            [0.0, 1.0, 1.0],
        ],
        dtype=np.float64,
    )
    faces = np.asarray(
        [
            [0, 1, 5],
            [0, 5, 4],
            [1, 2, 6],
            [1, 6, 5],
            [2, 3, 7],
            [2, 7, 6],
            [3, 0, 4],
            [3, 4, 7],
        ],
        dtype=np.int64,
    )
    return vertices, faces, [[0, 1, 2, 3], [4, 5, 6, 7]]


def test_build_ring_closed_planar_tube_is_a_prism() -> None:
    """A planar rim tube closes into a unit cube with an analytic volume."""
    vertices, faces, rings = _planar_box_tube()
    closed = _build_ring_closed(
        vertices, faces, rings, _CAP_NORMAL_Z, context=None, host_ref=None
    )
    assert closed is not None
    assert closed.is_watertight
    assert closed.is_winding_consistent
    assert closed.volume == pytest.approx(1.0, rel=1e-6)


def test_build_ring_closed_jogged_tube_is_watertight() -> None:
    """A jogged rim tube re-caps into a watertight, positive-volume solid."""
    vertices, faces, rings = _jogged_ring_mesh()
    closed = _build_ring_closed(
        vertices, faces, rings, _CAP_NORMAL_Z, context=None, host_ref=None
    )
    assert closed is not None
    assert closed.is_watertight
    assert closed.is_winding_consistent
    assert closed.volume > 0


def test_build_ring_closed_fails_open_when_a_loop_cannot_be_capped() -> None:
    """A rim that yields no valid cap polygon returns None so the caller falls back."""
    vertices, faces, _ = _planar_box_tube()
    # A two-vertex degenerate loop cannot form a cap: must fail (fallback).
    assert (
        _build_ring_closed(
            vertices, faces, [[0, 2]], _CAP_NORMAL_Z, context=None, host_ref=None
        )
        is None
    )


def _assert_reports_tile_envelope(
    closed: trimesh.Trimesh, report: dict[str, trimesh.Trimesh]
) -> None:
    """The tube and caps reports together carry the emitted envelope's own faces.

    Winding included: the builders repair the assembled mesh in place (the
    negative-volume re-orientation and the per-face ``fix_winding`` both flip
    faces of the mesh object), so the reports must slice the repaired faces
    instead of rebuilding from the raw pre-repair face lists.
    """
    tube = report["tube"]
    caps = report["caps"]
    assert tube is not None
    assert caps is not None
    assert _oriented_tri_set_of(tube) | _oriented_tri_set_of(
        caps
    ) == _oriented_tri_set_of(closed)


def _assert_caps_face_away_along_z(caps: trimesh.Trimesh) -> None:
    """Every cap triangle of the unit-cube tube faces away from its midpoint.

    The bore spans z in [0, 1]: a bottom cap (z < 0.5) must wind downward and a
    top cap (z > 0.5) upward, so a space on either side is matched by its cap
    normals pointing toward it.
    """
    cap_vertices = np.asarray(caps.vertices, float)
    cap_faces = np.asarray(caps.faces, int)
    normals = _face_normals(cap_vertices, cap_faces)
    for i, tri in enumerate(cap_faces):
        z_side = float(cap_vertices[tri].mean(axis=0)[2]) - 0.5
        assert float(normals[i] @ _CAP_NORMAL_Z) * z_side > 0


def test_build_ring_closed_reports_repaired_winding_after_volume_flip() -> None:
    """An inward-wound tube reports the repaired caps, not the raw fan winding.

    Regression for the real-world walls of the light-exposure model (the
    ``Wand-012`` … ``Wand-017`` openings): their cut-surface tubes are wound
    inward, so the assembled closed mesh is negative-volume and the repair
    re-orients it in place. The reports used to be rebuilt from the raw
    pre-repair face list, so every cap kept the inward winding and the
    space-based selection picked facing and opposite exactly swapped. The
    reports must carry the emitted envelope's own faces: tube + caps tile it
    including the winding, and every cap faces away from the bore's midpoint.
    """
    vertices, faces, rings = _planar_box_tube()
    report: dict[str, trimesh.Trimesh] = {}
    closed = _build_ring_closed(
        vertices,
        faces[:, ::-1],
        rings,
        _CAP_NORMAL_Z,
        context=None,
        host_ref=None,
        report=report,
    )
    assert closed is not None
    assert closed.is_watertight
    assert closed.is_winding_consistent
    assert closed.volume == pytest.approx(1.0, rel=1e-6)
    _assert_reports_tile_envelope(closed, report)
    _assert_caps_face_away_along_z(report["caps"])


def test_build_ring_closed_reports_caps_after_per_face_winding_repair() -> None:
    """A winding-inconsistent tube reports the per-face repaired caps winding.

    Regression for the sloped-roof skylights of the light-exposure model (the
    ``Dach-005`` openings, e.g. ``DFenst-002`` / ``DFenst-004``): their folded
    rims assemble into a mixed-winding mesh, and the repair re-orients single
    faces in place. The reports used to keep the raw pre-repair winding, so
    individual triangles of a cap faced inward and the space-based selection
    misclassified them. The reports must carry the emitted envelope's own
    faces, including the per-face winding.
    """
    vertices, faces, rings = _planar_box_tube()
    faces = faces.copy()
    faces[0] = faces[0][::-1]
    report: dict[str, trimesh.Trimesh] = {}
    closed = _build_ring_closed(
        vertices,
        faces,
        rings,
        _CAP_NORMAL_Z,
        context=None,
        host_ref=None,
        report=report,
    )
    assert closed is not None
    assert closed.is_watertight
    assert closed.is_winding_consistent
    assert closed.volume == pytest.approx(1.0, rel=1e-6)
    _assert_reports_tile_envelope(closed, report)
    _assert_caps_face_away_along_z(report["caps"])


@pytest.mark.parametrize(
    ("winding", "decompose"),
    [("inward", True), ("inward", False), ("mixed", True), ("mixed", False)],
)
def test_build_closed_reports_repaired_winding(winding: str, decompose: bool) -> None:
    """The bore closure reports the repaired caps winding on both repair paths.

    Regression for the same inverted-report bug on the bore-closure path (the
    curved-wall bores): an inward-wound tube is re-oriented as a whole
    (negative volume) and a single mis-wound face is repaired per face, both
    in place on the assembled mesh. The reports must carry the emitted
    envelope's own faces on either repair path and either capping strategy.
    """
    vertices, faces, rings = _planar_box_tube()
    if winding == "inward":
        faces = faces[:, ::-1]
    else:
        faces = faces.copy()
        faces[0] = faces[0][::-1]
    report: dict[str, trimesh.Trimesh] = {}
    closed = _build_closed(
        vertices,
        faces,
        _edge_traversal(faces),
        rings,
        context=None,
        host_ref=None,
        decompose=decompose,
        report=report,
    )
    assert closed is not None
    assert closed.is_watertight
    assert closed.is_winding_consistent
    assert closed.volume == pytest.approx(1.0, rel=1e-6)
    _assert_reports_tile_envelope(closed, report)
    _assert_caps_face_away_along_z(report["caps"])


def test_split_closing_caps_moves_jogged_bands_to_ring() -> None:
    """Jogged-rim closing faces perpendicular to the bore are ring, not caps.

    Regression for the real-world doors with stepped lintels (e.g.
    ``0Kd9i0Nv$xkeE1bhuorXjp``, ``Tür-001`` on ``Wand-002``): closing a jogged
    rim generates the level caps that seal the bore at the host surfaces plus
    band faces that step into an internal plane. Those bands are normal to the
    host and reach into it — reveal geometry for the ring output, never the
    caps.
    """
    vertices, faces, rings = _jogged_ring_mesh()
    report: dict[str, trimesh.Trimesh] = {}
    closed = _build_ring_closed(
        vertices,
        faces,
        rings,
        _CAP_NORMAL_Z,
        context=None,
        host_ref=None,
        report=report,
    )
    assert closed is not None
    closing_caps = report["caps"]
    assert closing_caps is not None
    # The builder reports its tube portion: tube + caps are exactly the closed
    # envelope's faces.
    tube = report["tube"]
    assert tube is not None
    assert len(tube.faces) + len(closing_caps.faces) == len(closed.faces)
    assert _tri_set(
        np.asarray(tube.vertices, float), np.asarray(tube.faces, int)
    ) | _tri_set(
        np.asarray(closing_caps.vertices, float), np.asarray(closing_caps.faces, int)
    ) == _tri_set(np.asarray(closed.vertices, float), np.asarray(closed.faces, int))

    cap_info: tuple[
        np.ndarray, np.ndarray, list[list[int]], np.ndarray, float | None
    ] = (vertices, faces, rings, _CAP_NORMAL_Z, 1.0)
    caps, reveal = _split_closing_caps(closing_caps, cap_info)

    assert caps is not None
    assert reveal is not None
    assert len(caps.faces) + len(reveal.faces) == len(closing_caps.faces)
    # Every remaining cap face is parallel to the pierce direction...
    cap_normals = _face_normals(
        np.asarray(caps.vertices, float), np.asarray(caps.faces, int)
    )
    assert bool(
        (np.abs(cap_normals @ _CAP_NORMAL_Z) >= math.cos(math.radians(30.0))).all()
    )
    # ... and every reveal face is perpendicular to it.
    reveal_normals = _face_normals(
        np.asarray(reveal.vertices, float), np.asarray(reveal.faces, int)
    )
    assert bool(
        (np.abs(reveal_normals @ _CAP_NORMAL_Z) < math.cos(math.radians(30.0))).all()
    )
    # The reveal bands merge into the ring without disturbing its own faces.
    tube = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    merged = _merge_ring_parts(tube, reveal)
    assert len(merged.faces) == len(faces) + len(reveal.faces)


def test_split_closing_caps_all_parallel_keeps_caps() -> None:
    """A plain through-bore's closing caps are all pierce-parallel and stay caps."""
    vertices, faces, rings = _planar_box_tube()
    report: dict[str, trimesh.Trimesh] = {}
    closed = _build_ring_closed(
        vertices,
        faces,
        rings,
        _CAP_NORMAL_Z,
        context=None,
        host_ref=None,
        report=report,
    )
    assert closed is not None
    closing_caps = report["caps"]
    assert closing_caps is not None

    cap_info: tuple[
        np.ndarray, np.ndarray, list[list[int]], np.ndarray, float | None
    ] = (vertices, faces, rings, _CAP_NORMAL_Z, 1.0)
    caps, reveal = _split_closing_caps(closing_caps, cap_info)

    assert caps is not None
    assert len(caps.faces) == len(closing_caps.faces)
    assert reveal is None


def test_split_closing_caps_without_cap_info_is_noop() -> None:
    """Without a cap normal there is no pierce direction to split by."""
    vertices, faces, _ = _planar_box_tube()
    caps_mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)

    caps, reveal = _split_closing_caps(caps_mesh, None)

    assert caps is caps_mesh
    assert reveal is None


# --- host mesh choice: cached mesh first, cgal reveal on curved failures ----------


def _sector_wall_mesh(
    r_min: float = 1.0, r_max: float = 1.2, height: float = 1.0
) -> trimesh.Trimesh:
    """A faceted 90° arc wall centred on the +x axis (2° facet step).

    Each side (inner/outer) is one smooth region whose facet normals span ~90°,
    so ``_region_is_curved`` sees it as curved — a round wall's tessellation.
    The top/bottom rings and the two end faces stay flat regions.
    """
    wall = trimesh.creation.annulus(
        r_min=r_min, r_max=r_max, height=height, sections=180
    )
    cuts = []
    for angle in (-45.0, 45.0):
        # cut away the wedge beyond ±45°: {x < y} and {x < -y}
        cut = trimesh.creation.box(extents=[30.0, 30.0, 30.0])
        cut.apply_transform(
            trimesh.transformations.rotation_matrix(
                math.radians(angle), [0.0, 0.0, 1.0]
            )
        )
        direction = np.array(
            [math.cos(math.radians(angle)), math.sin(math.radians(angle)), 0.0]
        )
        cut.apply_translation(-15.0 * direction)
        cuts.append(cut)
    return trimesh.boolean.difference([wall, *cuts])


def _arc_wall_cutter() -> trimesh.Trimesh:
    """A radial through-window cutter at the centre of the arc wall band."""
    cutter = _box([0.3, 0.5, 0.8])
    cutter.apply_translation([1.1, 0.0, 0.0])
    return cutter


def _opening_surface_module() -> Any:
    """The opening_surface node module.

    Imported via importlib because the ``rcc4all_runner.nodes.opening_surface``
    package attribute is shadowed by the node function of the same name.
    """
    return importlib.import_module(
        "rcc4all_runner.nodes.opening_surface.opening_surface"
    )


def _host_surface_module() -> Any:
    """The ``_host_surface`` module (for spying on its private helpers)."""
    return importlib.import_module("rcc4all_runner.nodes.opening_surface._host_surface")


def test_curved_host_reaches_only_curved_regions_at_the_cutter() -> None:
    flat = _box([2.0, 1.4, 0.3])
    curved = _sector_wall_mesh()
    at_cutter = _arc_wall_cutter()
    away = _arc_wall_cutter()
    away.apply_translation([5.0, 5.0, 5.0])
    above = _arc_wall_cutter()
    above.apply_translation([0.0, 0.0, 2.0])

    assert _curved_host_reaches(flat, at_cutter) is False
    assert _curved_host_reaches(curved, at_cutter) is True
    assert _curved_host_reaches(curved, away) is False
    # above the wall only its flat top ring is under the cutter
    assert _curved_host_reaches(curved, above) is False
    assert _curved_host_reaches(None, at_cutter) is False


def test_curved_host_cache_failure_retries_on_the_revealed_mesh(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A curved host whose cached mesh cannot close the bore is re-tessellated.

    The cached mesh lost the bore (no host face lies in a cutter plane, so the
    cut-surface tube cannot close and the opening lofts its caps instead).
    The host is then re-tessellated (``_reveal_host_mesh``) and the opening
    re-classified on the revealed mesh — the same wall with a clean through
    bore — which closes as a cut surface.
    """
    context = _context()
    opening = _FakeOpening(2, guid="0LhBByOR0VH8aBzIyEdt5G")
    host = _FakeHost(1, [opening])
    cutter = _arc_wall_cutter()
    _add_host_mesh(context, host, _sector_wall_mesh())
    _add_opening(context, opening, cutter)

    revealed = trimesh.boolean.difference([_sector_wall_mesh(), cutter])
    revealed_refs: list[str] = []

    def _reveal(context: ExecutionContext, host_ref: str) -> trimesh.Trimesh:
        revealed_refs.append(host_ref)
        return revealed

    monkeypatch.setattr(_opening_surface_module(), "_reveal_host_mesh", _reveal)

    result = _run(OpeningSurfaceInputs(express_ids=[_ref(1)]), context)

    assert revealed_refs == ["main:expr:1"]
    entry = result.openings[0]
    assert entry.error is None
    assert entry.method == "closed_cut_surface"
    assert entry.watertight is True


def test_curved_host_reveal_fallback_keeps_the_cached_classification(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A re-tessellation that falls back to the cached mesh re-classifies nothing.

    ``_reveal_host_mesh`` falls back to the cached host mesh when the host
    cannot be re-tessellated; re-classifying the same mesh would only repeat
    the failed classification, so the fallback keeps the cached result.
    """
    context = _context()
    opening = _FakeOpening(2, guid="0LhBByOR0VH8aBzIyEdt5G")
    host = _FakeHost(1, [opening])
    _add_host_mesh(context, host, _sector_wall_mesh())
    _add_opening(context, opening, _arc_wall_cutter())

    module = _opening_surface_module()
    resolved_meshes: list[trimesh.Trimesh | None] = []
    original = module._resolve_opening

    def _spy(
        context: ExecutionContext,
        host_ref: str,
        host_mesh: trimesh.Trimesh | None,
        cutter: trimesh.Trimesh,
        cap_info: Any,
    ) -> Any:
        resolved_meshes.append(host_mesh)
        return original(context, host_ref, host_mesh, cutter, cap_info)

    def _reveal(context: ExecutionContext, host_ref: str) -> trimesh.Trimesh:
        return context.geometry_cache[_ref(1)]

    monkeypatch.setattr(module, "_reveal_host_mesh", _reveal)
    monkeypatch.setattr(module, "_resolve_opening", _spy)

    result = _run(OpeningSurfaceInputs(express_ids=[_ref(1)]), context)

    assert len(resolved_meshes) == 1
    entry = result.openings[0]
    assert entry.error is None
    assert entry.method == "lofted_caps"


def test_flat_open_ring_keeps_the_cached_classification(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A flat host's open ring needs no re-tessellation: the cached mesh is exact."""
    context = _context()
    opening = _FakeOpening(340917, guid="2hS$0Nzmdwc3olqPHoF593")
    host = _FakeHost(340868, [opening])
    _add_host_mesh(context, host, _two_surface_host_mesh())
    _add_opening(context, opening, _two_surface_opening_mesh())

    def _reveal(context: ExecutionContext, host_ref: str) -> trimesh.Trimesh:
        raise AssertionError("a flat host must not be re-tessellated")

    monkeypatch.setattr(_opening_surface_module(), "_reveal_host_mesh", _reveal)

    result = _run(OpeningSurfaceInputs(express_ids=[_ref(340868)]), context)

    entry = result.openings[0]
    assert entry.error is None
    assert entry.method == "lofted_caps"
    assert entry.watertight is True


def test_curved_host_closed_on_cache_skips_the_reveal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A curved host whose cached mesh already closes the bore needs no reveal.

    A radial through-bore cut into the arc wall by an exact boolean leaves
    clean reveal faces in the cached mesh, so the tube closes without the cgal
    re-tessellation.
    """
    context = _context()
    opening = _FakeOpening(2, guid="0LhBByOR0VH8aBzIyEdt5G")
    host = _FakeHost(1, [opening])
    cutter = _arc_wall_cutter()
    _add_host_mesh(
        context, host, trimesh.boolean.difference([_sector_wall_mesh(), cutter])
    )
    _add_opening(context, opening, cutter)

    def _reveal(context: ExecutionContext, host_ref: str) -> trimesh.Trimesh:
        raise AssertionError("a closed cached tube must not be re-tessellated")

    monkeypatch.setattr(_opening_surface_module(), "_reveal_host_mesh", _reveal)

    result = _run(OpeningSurfaceInputs(express_ids=[_ref(1)]), context)

    entry = result.openings[0]
    assert entry.error is None
    assert entry.method == "closed_cut_surface"
    assert entry.watertight is True


# --- per-mesh host analysis: plane pairs, curved regions, buffered footprints ------
#
# The tests below deliberately couple to internal `_` symbols and mirror the exact
# production buffer() call. That coupling is intentional: they are fast unit tests
# that pin the memoization identity and the pre-buffered-footprint containment
# behaviour, so refactoring internals must keep those observable invariants.


def test_host_surface_planes_are_memoized_per_host_mesh(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Openings on one host derive its surface planes once.

    ``_host_surface_planes`` depends only on the cached host mesh, so repeated
    calls — the next opening on the same host, or another context sharing the
    cached mesh — reuse the memoized pairs instead of re-grouping the whole
    host; a different mesh is analysed fresh.
    """
    module = _host_surface_module()
    curved = _sector_wall_mesh()
    flat = _box([2.0, 1.4, 0.3])
    context = _context()
    _add_host_mesh(context, _FakeHost(1, []), curved)
    _add_host_mesh(context, _FakeHost(2, []), flat)
    analysed: list[trimesh.Trimesh] = []
    original = module._compute_host_surface_planes

    def _spy(mesh: trimesh.Trimesh) -> list[Any]:
        analysed.append(mesh)
        return original(mesh)

    monkeypatch.setattr(module, "_compute_host_surface_planes", _spy)

    first = module._host_surface_planes(context, _ref(1))
    second = module._host_surface_planes(context, _ref(1))
    shared_cache = ExecutionContext(
        ifc_model=cast(Any, _FakeModel()),
        node_outputs={},
        geometry_cache=context.geometry_cache,
    )

    assert first is second
    assert module._host_surface_planes(shared_cache, _ref(1)) is first
    assert analysed == [curved]

    assert module._host_surface_planes(context, _ref(2)) is not first
    assert analysed == [curved, flat]


def test_curved_host_regions_are_analysed_once_per_host_mesh(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Both curved-host consumers share one region decomposition per mesh.

    ``_curved_host_reaches`` (the reveal gate) and ``_curved_host_caps`` (the
    cap heuristic) analyse the same cached host mesh, so its smooth regions
    are decomposed once instead of once per opening and consumer.
    """
    module = _host_surface_module()
    curved = _sector_wall_mesh()
    cutter = _arc_wall_cutter()
    decompositions: list[np.ndarray] = []
    original = module._surface_regions

    def _spy(
        vertices: np.ndarray, faces: np.ndarray, normals: np.ndarray
    ) -> list[list[int]]:
        decompositions.append(vertices)
        return original(vertices, faces, normals)

    monkeypatch.setattr(module, "_surface_regions", _spy)

    assert module._curved_host_reaches(curved, cutter) is True
    assert module._curved_host_reaches(curved, cutter) is True

    context = _context()
    _add_host_mesh(context, _FakeHost(1, []), curved)
    cutter_vertices = np.asarray(cutter.vertices, dtype=np.float64)
    cutter_faces = np.asarray(cutter.faces, dtype=np.int64)
    cutter_normals = _face_normals(cutter_vertices, cutter_faces)

    module._curved_host_caps(
        context, _ref(1), cutter_vertices, cutter_faces, cutter_normals
    )

    assert len(decompositions) == 1


def test_host_regions_are_analysed_per_mesh() -> None:
    """Each host mesh carries its own curved-region analysis (no cross-mesh reuse)."""
    module = _host_surface_module()
    thin = _sector_wall_mesh(r_min=1.0, r_max=1.05)
    thick = _sector_wall_mesh(r_min=1.0, r_max=1.4)

    thin_analysis = module._host_regions(thin)
    thick_analysis = module._host_regions(thick)

    assert module._host_regions(thin) is thin_analysis
    assert thin_analysis is not thick_analysis
    assert thin_analysis.total_area != thick_analysis.total_area


def test_footprint_contained_uses_the_prebuffered_footprint() -> None:
    """The containment test runs against the caller's pre-buffered footprint.

    A face strictly inside the cutter surface footprint is contained; a face
    just outside it but within the ``_CONTAINMENT_EPS`` buffer still is
    (tessellation jitter on shared edges); a face further out is not, and a
    degenerate (collinear) face never is.
    """
    axes = (np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0]))
    footprint = MultiPoint(
        np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]])
    ).convex_hull
    buffered = footprint.buffer(_CONTAINMENT_EPS)
    indices = np.array([0, 1, 2])

    inside = np.array([[0.25, 0.25, 0.0], [0.75, 0.25, 0.0], [0.75, 0.75, 0.0]])
    jittered = np.array([[0.25, 0.25, 0.0], [1.01, 0.25, 0.0], [0.75, 0.75, 0.0]])
    outside = np.array([[1.05, 0.25, 0.0], [1.5, 0.25, 0.0], [1.5, 0.75, 0.0]])
    degenerate = np.array([[0.2, 0.2, 0.0], [0.8, 0.8, 0.0], [0.5, 0.5, 0.0]])

    assert _footprint_contained(inside, indices, axes, buffered) is True
    assert _footprint_contained(jittered, indices, axes, buffered) is True
    assert _footprint_contained(outside, indices, axes, buffered) is False
    assert _footprint_contained(degenerate, indices, axes, buffered) is False


# --- real model -------------------------------------------------------------------


@pytest.fixture(scope="module")
def real_context() -> ExecutionContext:
    model = ifcopenshell.open(str(_REAL_MODEL))
    return ExecutionContext(
        ifc_model=cast(Any, model),
        node_outputs={},
        geometry_cache=build_geometry_cache(model),
    )


def _host_refs(model: Any) -> list[str]:
    return [
        f"main:expr:{entity.id()}"
        for entity_type in ("IfcWall", "IfcSlab", "IfcRoof")
        for entity in model.by_type(entity_type)
    ]


def test_real_model_closed_cut_surface_is_watertight() -> None:
    """Every closed_cut_surface volume re-caps its bore's rims to a watertight solid.

    Regression for decomposed multi-layer hosts (Zementputz / Stahlbeton / EPS
    walls): the cut-surface tube's rim is jogged across a layer-interface plane,
    so the surface node must re-cap the bore from its own rim rings (a level cap
    per in-plane run plus a perpendicular band cap) rather than trust the
    centroid-fan ``_close_bore`` applies. Every ``closed_cut_surface`` volume must
    come out watertight and winding-consistent with a positive volume.

    A fresh context is used so the test is order-independent (the shared module
    fixture already caches the generated geometry keys).
    """
    model = ifcopenshell.open(str(_REAL_MODEL))
    context = ExecutionContext(
        ifc_model=cast(Any, model),
        node_outputs={},
        geometry_cache=build_geometry_cache(model),
    )
    result = _run(OpeningSurfaceInputs(express_ids=_host_refs(model)), context)

    assert result.opening_count > 0
    closed = 0
    for entry in result.openings:
        if (entry.method or "") != "closed_cut_surface":
            continue
        closed += 1
        assert entry.watertight is True
        volume = resolve_mesh(context, entry.geometry_key or "")
        assert volume.is_watertight, f"{entry.express_id} not watertight"
        assert volume.is_winding_consistent
        assert volume.volume > 0

    assert closed > 0, "expected at least one through-bore to stay closed"


def test_real_model_volumes_are_always_created_for_every_opening() -> None:
    """Every opening on the small model closes to a watertight positive-volume solid.

    Regression guard: the surface node must always produce a closed, positive-volume
    solid for every opening on the model, with its method recorded. The upstream
    surface-extraction node is deprecated, so the surface node itself is the truth:
    no hard-coded volume numbers, only the structural invariants of the solid.

    A fresh context is used so the test is order-independent: the shared
    ``real_context`` module fixture already caches ``gen:opening_surface_main_*``
    keys, and ``cache_mesh`` rejects a repeated key.
    """
    model = ifcopenshell.open(str(_REAL_MODEL))
    context = ExecutionContext(
        ifc_model=cast(Any, model),
        node_outputs={},
        geometry_cache=build_geometry_cache(model),
    )
    refs = _host_refs(model)

    volumes = _run(OpeningSurfaceInputs(express_ids=refs), context)

    # The closed-surface geometry is ALWAYS created for every opening.
    assert volumes.opening_count > 0
    assert volumes.surface_count == volumes.opening_count
    assert len(volumes.geometry_keys) == volumes.opening_count

    for volume in volumes.openings:
        assert volume.error is None
        assert volume.geometry_key is not None
        assert volume.method in {"closed_cut_surface", "lofted_caps"}

        mesh = resolve_mesh(context, volume.geometry_key or "")
        assert len(mesh.faces) > 0
        # The produced geometry stays a correct solid on this model.
        assert volume.watertight is True
        assert mesh.is_watertight
        assert mesh.is_winding_consistent
        assert mesh.volume > 0


def test_light_exposure_skylights_closed_with_correct_volumes() -> None:
    """The folded-roof skylights are closed cut surfaces, not lofted caps.

    Openings 679 and 703 are the roof skylights whose rims span two pitches.
    Because the cut-surface tube now closes watertight, the surface node must use
    ``closed_cut_surface`` and report the correct volumes, never the buggy
    ``lofted_caps`` path (which once reported 0.405 and 0.071).
    """
    model = ifcopenshell.open(str(_REAL_MODEL))
    context = ExecutionContext(
        ifc_model=cast(Any, model),
        node_outputs={},
        geometry_cache=build_geometry_cache(model),
    )
    result = _run(OpeningSurfaceInputs(express_ids=_host_refs(model)), context)

    expected_volumes = {"679": 2.359805, "703": 0.539082}
    found = 0
    for entry in result.openings:
        opening_id = entry.express_id.rsplit(":", 1)[-1]
        if opening_id not in expected_volumes:
            continue
        found += 1
        assert entry.error is None
        assert entry.method == "closed_cut_surface"
        assert entry.watertight is True
        volume = resolve_mesh(context, entry.geometry_key or "")
        assert volume.is_watertight
        assert volume.is_winding_consistent
        assert abs(volume.volume - expected_volumes[opening_id]) < 1e-3
    assert found == 2


# --- rim sliver collapse ----------------------------------------------------------


def _jagged_far_rim_tube() -> trimesh.Trimesh:
    """An open box tube whose far rim carries doubled tessellation corners.

    Shaped after the real-world window ``0rgWKEfYcaDHB7a0Peq74M`` (``Fenster-001``,
    opening 64044 voiding wall 94301 ``Wand-002``): the host tessellation doubles
    two corners of the bore's far rim with extra vertices chained by short
    boundary edges (~1-2.5 cm), the duplicates sitting slightly off the host's
    cap plane (``z = 1``) just inside the bore. The near rim is clean.
    """
    vertices = np.array(
        [
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [1.0, 1.0, 0.0],
            [0.0, 1.0, 0.0],
            [0.015, 0.01, 0.995],  # duplicate of the far corner (0, 0, 1)
            [0.988, 0.006, 0.995],  # duplicate of the far corner (1, 0, 1)
            [1.0, 1.0, 1.0],
            [0.0, 1.0, 1.0],
            [0.0, 0.0, 1.0],  # the true far corner
            [1.0, 0.0, 1.0],  # the true far corner
            [0.985, 0.01, 0.985],  # second duplicate of (1, 0, 1)
        ],
        dtype=np.float64,
    )
    faces = np.array(
        [
            [0, 4, 8],
            [0, 1, 4],
            [1, 5, 4],
            [1, 10, 5],
            [1, 9, 10],
            [3, 0, 8],
            [3, 8, 7],
            [2, 3, 7],
            [2, 7, 6],
            [1, 2, 6],
            [1, 6, 9],
        ],
        dtype=np.int64,
    )
    return trimesh.Trimesh(vertices=vertices, faces=faces, process=False)


def test_collapse_rim_slivers_merges_doubled_corners_onto_the_host_plane() -> None:
    """Doubled rim corners merge into the corner that lies on the cap plane.

    The merge groups are chained by the short boundary edges (8-4 and
    9-5-10); their on-plane members (8 and 9) are the bore's true corners, the
    duplicates sit just inside the bore. The collapsed tube must keep the true
    corners, so the cap fan closes a clean quad rim instead of a jagged one.
    """
    tube = _jagged_far_rim_tube()
    planes = [(_CAP_NORMAL_Z, 0.0, 1.0, 1.0)]

    collapsed = _collapse_rim_slivers(tube, planes)

    assert collapsed is not None
    # The three sliver faces spanning the duplicate gaps collapse and drop.
    assert len(collapsed.faces) == 8
    loops = _boundary_loops(collapsed)
    assert sorted(len(loop) for loop in loops) == [4, 4]
    far = max(loops, key=lambda loop: float(np.mean(tube.vertices[loop][:, 2])))
    assert {8, 9}.issubset(set(far))
    assert not {4, 5, 10} & set(far)
    assert np.allclose(collapsed.vertices[8], (0.0, 0.0, 1.0))
    assert np.allclose(collapsed.vertices[9], (1.0, 0.0, 1.0))


def test_collapse_rim_slivers_without_planes_still_merges_the_duplicates() -> None:
    """Without host planes the merge still happens; the corner choice degrades."""
    collapsed = _collapse_rim_slivers(_jagged_far_rim_tube(), None)

    assert collapsed is not None
    assert sorted(len(loop) for loop in _boundary_loops(collapsed)) == [4, 4]


def test_collapse_rim_slivers_keeps_a_clean_rim_unchanged() -> None:
    """A rim without sliver-short boundary edges passes through untouched."""
    vertices, faces, _rings = _planar_box_tube()
    tube = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)

    assert _collapse_rim_slivers(tube, None) is tube


# --- real-world window 0rgWKEfY (doubled far rim corners) -------------------------

_WAND002_VERTICES = (
    (-8.535236, 18.856352, 5.700000),
    (-8.674989, 19.000206, 5.700000),
    (-8.684607, 19.011717, 5.700000),
    (-8.663478, 19.009825, 5.700000),
    (-8.381763, 18.984592, 5.700000),
    (-8.366150, 19.277819, 5.700000),
    (-8.366150, 19.277819, 5.850000),
    (-8.253521, 18.831120, 5.700000),
    (-8.096842, 18.955524, 5.700000),
    (-8.100048, 18.959362, 5.700000),
    (-8.099543, 18.959784, 5.700000),
    (-8.100048, 18.959362, 5.704523),
    (-8.100048, 18.959362, 5.704082),
    (-8.100048, 18.959362, 5.710576),
    (-8.100048, 18.959362, 5.712534),
    (-8.356537, 19.266304, 5.700000),
    (-8.356532, 19.266308, 5.700000),
    (-8.356532, 19.266308, 5.723718),
    (-8.356532, 19.266308, 5.850000),
    (-5.825974, 21.400385, 5.850000),
    (-5.816357, 21.388874, 5.850000),
    (-5.825974, 21.400385, 5.920000),
    (-5.816357, 21.388874, 5.920000),
    (-5.688115, 21.235401, 5.920000),
    (-5.688115, 21.235401, 5.920000),
    (-5.559873, 21.081928, 5.920000),
    (-5.556667, 21.078091, 5.920000),
    (-5.057879, 21.494877, 5.920000),
    (-5.061085, 21.498714, 5.920000),
    (-5.317569, 21.805660, 5.850000),
    (-5.327187, 21.817171, 5.850000),
    (-5.317569, 21.805660, 5.905306),
    (-5.317569, 21.805660, 5.920000),
    (-5.327187, 21.817171, 5.920000),
    (-5.189327, 21.652187, 5.920000),
    (-4.619659, 22.388832, 5.700000),
    (-4.629277, 22.400343, 5.700000),
    (-4.619659, 22.388832, 5.850000),
    (-4.629277, 22.400343, 5.850000),
    (-3.986809, 22.396378, 5.700000),
    (-3.983603, 22.392540, 5.700000),
    (-3.986809, 22.396378, 5.813495),
    (-3.986809, 22.396376, 5.825745),
    (-3.833336, 22.524618, 5.700000),
    (-3.830130, 22.520782, 5.700000),
    (-3.833336, 22.524618, 5.826144),
    (-3.833336, 22.524618, 5.830268),
    (-3.833336, 22.524618, 5.856264),
    (-3.986809, 22.396378, 5.920000),
    (-8.381763, 18.984592, 8.460000),
    (-8.253521, 18.831120, 8.460000),
    (-8.100048, 18.959362, 8.444047),
    (-8.096842, 18.955524, 8.460000),
    (-8.100048, 18.959362, 8.460000),
    (-8.663478, 19.009825, 8.558429),
    (-8.535236, 18.856352, 8.660000),
    (-8.674989, 19.000206, 8.660000),
    (-8.684607, 19.011717, 8.660000),
    (-8.663478, 19.009825, 8.658067),
    (-8.663478, 19.009825, 8.660000),
    (-6.209857, 21.060066, 8.308006),
    (-5.825974, 21.400385, 8.180000),
    (-5.816357, 21.388874, 8.180000),
    (-5.816357, 21.388874, 8.180000),
    (-5.688115, 21.235401, 8.180000),
    (-5.688115, 21.235401, 8.180000),
    (-5.559873, 21.081928, 8.180000),
    (-5.556667, 21.078091, 8.180000),
    (-5.057879, 21.494877, 8.180000),
    (-5.061085, 21.498714, 8.180000),
    (-5.317569, 21.805660, 8.180000),
    (-5.317569, 21.805660, 8.180000),
    (-5.327187, 21.817171, 8.180000),
    (-5.189327, 21.652187, 8.180000),
    (-5.171640, 21.927599, 8.660000),
    (-4.516482, 22.475048, 8.263421),
    (-3.986809, 22.396378, 8.180000),
    (-3.986809, 22.396378, 8.224133),
    (-3.986809, 22.396378, 8.240217),
    (-3.986809, 22.396378, 8.460000),
    (-3.983603, 22.392540, 8.460000),
    (-3.833336, 22.524618, 8.435184),
    (-3.833336, 22.524618, 8.460000),
    (-3.830130, 22.520782, 8.460000),
    (-3.625240, 22.698503, 8.440863),
    (-2.330637, 24.040903, 5.862036),
    (-1.278147, 24.659731, 5.700000),
    (-1.045090, 25.375736, 5.920000),
    (-1.054708, 25.387247, 5.920000),
    (-0.916848, 25.222263, 5.920000),
    (-0.916848, 25.222263, 5.920000),
    (-0.785400, 25.064953, 5.920000),
    (-0.788606, 25.068789, 5.920000),
    (-0.788606, 25.068789, 5.920000),
    (-0.788606, 25.068789, 5.920000),
    (-0.780926, 25.596472, 5.700000),
    (-0.391164, 25.922155, 5.764485),
    (-0.350515, 25.956121, 5.758980),
    (-0.248974, 26.060516, 5.920000),
    (-0.239356, 26.049006, 5.920000),
    (-0.239356, 26.049006, 5.920000),
    (0.065813, 25.782742, 5.726301),
    (0.185033, 25.875845, 5.700000),
    (0.181828, 25.879683, 5.700000),
    (0.181828, 25.879683, 5.805692),
    (-0.111114, 25.895533, 5.920000),
    (-0.111114, 25.895533, 5.920000),
    (0.020334, 25.738222, 5.920000),
    (0.017128, 25.742060, 5.920000),
    (0.017128, 25.742060, 5.920000),
    (0.017128, 25.742060, 5.920000),
    (0.338507, 26.004087, 5.700000),
    (0.335301, 26.007925, 5.700000),
    (0.335301, 26.007925, 5.700309),
    (0.335443, 26.008043, 5.700000),
    (0.335301, 26.007925, 5.879713),
    (0.467824, 26.379293, 5.800219),
    (0.790174, 26.388016, 5.822116),
    (0.566074, 26.722023, 5.788558),
    (1.029618, 26.588095, 5.700000),
    (1.604330, 27.061808, 5.700000),
    (1.601124, 27.065643, 5.700000),
    (1.754597, 27.193886, 5.700000),
    (1.626355, 27.347359, 5.700000),
    (1.779828, 27.475601, 5.700000),
    (1.651586, 27.629074, 5.700000),
    (1.653479, 27.650202, 5.700000),
    (1.663097, 27.638693, 5.700000),
    (0.335301, 26.007925, 6.474613),
    (-2.705036, 23.988688, 8.379672),
    (-2.161733, 24.442671, 8.396999),
    (-1.045090, 25.375736, 8.180000),
    (-1.045090, 25.375736, 8.180000),
    (-1.054708, 25.387247, 8.180000),
    (-0.916848, 25.222263, 8.180000),
    (-0.785400, 25.064953, 8.180000),
    (-0.788606, 25.068789, 8.180000),
    (-0.788606, 25.068789, 8.180000),
    (-0.805895, 25.054342, 8.361984),
    (-0.752179, 25.099228, 8.357018),
    (-0.248974, 26.060516, 8.180000),
    (-0.239356, 26.049006, 8.180000),
    (-0.239356, 26.049006, 8.180000),
    (-0.111114, 25.895533, 8.180000),
    (-0.111114, 25.895533, 8.180000),
    (0.020334, 25.738222, 8.180000),
    (0.017128, 25.742060, 8.180000),
    (0.017128, 25.742060, 8.180000),
    (0.181828, 25.879683, 8.211181),
    (0.181828, 25.879683, 8.286842),
    (0.181828, 25.879683, 8.395388),
    (0.181828, 25.879683, 8.399794),
    (0.185033, 25.875845, 8.460000),
    (0.181828, 25.879683, 8.460000),
    (0.338507, 26.004087, 8.460000),
    (0.335303, 26.007925, 8.460000),
    (0.807356, 26.402372, 8.355712),
    (1.601124, 27.065643, 8.059400),
    (1.030971, 26.589224, 8.460000),
    (1.235606, 26.760218, 8.440133),
    (1.236472, 26.760941, 8.438715),
    (1.480729, 26.965042, 8.415865),
    (1.601124, 27.065643, 8.435267),
    (1.601124, 27.065643, 8.443103),
    (1.604330, 27.061808, 8.460000),
    (1.601124, 27.065643, 8.454125),
    (1.601124, 27.065643, 8.453695),
    (1.601124, 27.065643, 8.460000),
    (1.754596, 27.193884, 8.460000),
    (1.626354, 27.347357, 8.460000),
    (1.779828, 27.475601, 8.660000),
    (1.651586, 27.629074, 8.660000),
    (1.653479, 27.650202, 8.660000),
    (1.663097, 27.638693, 8.660000),
)
_WAND002_FACES = (
    (1, 2, 3),
    (2, 15, 3),
    (2, 5, 15),
    (2, 6, 5),
    (5, 16, 15),
    (5, 6, 16),
    (6, 17, 16),
    (6, 18, 17),
    (6, 20, 18),
    (6, 19, 20),
    (6, 21, 19),
    (1, 3, 54),
    (1, 57, 2),
    (2, 57, 6),
    (6, 61, 21),
    (19, 21, 20),
    (21, 22, 20),
    (30, 29, 31),
    (30, 38, 29),
    (30, 33, 38),
    (30, 31, 33),
    (33, 31, 32),
    (38, 37, 29),
    (36, 35, 37),
    (36, 37, 38),
    (21, 61, 22),
    (33, 32, 72),
    (33, 72, 38),
    (1, 54, 56),
    (1, 56, 57),
    (6, 57, 61),
    (56, 54, 58),
    (56, 58, 59),
    (57, 72, 61),
    (61, 62, 22),
    (72, 32, 71),
    (38, 72, 133),
    (61, 71, 62),
    (61, 72, 71),
    (63, 75, 60),
    (63, 70, 75),
    (57, 133, 72),
    (56, 172, 57),
    (56, 59, 172),
    (172, 59, 74),
    (36, 95, 35),
    (36, 38, 88),
    (36, 88, 126),
    (36, 127, 95),
    (38, 133, 88),
    (88, 131, 87),
    (36, 126, 127),
    (88, 87, 98),
    (98, 87, 99),
    (95, 118, 97),
    (97, 118, 96),
    (88, 98, 126),
    (127, 118, 95),
    (127, 100, 118),
    (98, 99, 140),
    (98, 140, 126),
    (127, 141, 100),
    (127, 126, 172),
    (88, 133, 131),
    (57, 172, 133),
    (173, 74, 129),
    (173, 129, 130),
    (140, 99, 142),
    (126, 140, 172),
    (127, 173, 141),
    (127, 172, 173),
    (133, 142, 131),
    (133, 140, 142),
    (132, 173, 130),
    (74, 173, 172),
    (133, 172, 140),
    (173, 132, 141),
    (0, 3, 15),
    (0, 15, 16),
    (16, 17, 20),
    (18, 20, 17),
    (16, 35, 0),
    (0, 34, 24),
    (16, 20, 35),
    (0, 54, 3),
    (0, 24, 64),
    (24, 32, 22),
    (20, 22, 31),
    (20, 31, 29),
    (32, 31, 22),
    (24, 34, 32),
    (20, 29, 35),
    (0, 89, 34),
    (29, 37, 35),
    (0, 35, 95),
    (0, 85, 89),
    (0, 116, 85),
    (24, 22, 64),
    (34, 73, 32),
    (0, 64, 55),
    (0, 55, 54),
    (55, 58, 54),
    (55, 59, 58),
    (55, 74, 59),
    (55, 64, 73),
    (64, 22, 62),
    (73, 71, 32),
    (63, 60, 70),
    (64, 62, 71),
    (64, 71, 73),
    (75, 70, 60),
    (55, 73, 170),
    (55, 171, 74),
    (0, 95, 125),
    (0, 124, 116),
    (0, 125, 124),
    (90, 87, 134),
    (90, 106, 87),
    (106, 99, 87),
    (125, 95, 97),
    (125, 97, 96),
    (125, 96, 118),
    (105, 116, 124),
    (100, 125, 118),
    (99, 106, 142),
    (125, 100, 141),
    (105, 124, 144),
    (124, 125, 171),
    (134, 87, 131),
    (171, 129, 74),
    (55, 170, 171),
    (73, 144, 170),
    (171, 130, 129),
    (106, 143, 142),
    (125, 141, 171),
    (124, 170, 144),
    (124, 171, 170),
    (134, 131, 143),
    (143, 131, 142),
    (171, 132, 130),
    (171, 141, 132),
    (7, 12, 11),
    (7, 9, 12),
    (7, 11, 13),
    (7, 13, 14),
    (4, 23, 34),
    (4, 7, 50),
    (7, 14, 50),
    (4, 65, 23),
    (23, 25, 34),
    (34, 25, 28),
    (4, 123, 7),
    (7, 123, 9),
    (123, 10, 9),
    (4, 34, 123),
    (45, 42, 41),
    (45, 46, 42),
    (47, 42, 46),
    (47, 48, 42),
    (123, 39, 10),
    (23, 66, 25),
    (34, 28, 73),
    (4, 50, 49),
    (50, 14, 51),
    (4, 49, 65),
    (49, 50, 53),
    (50, 51, 53),
    (49, 53, 79),
    (23, 65, 66),
    (73, 28, 69),
    (65, 73, 66),
    (73, 69, 66),
    (49, 79, 82),
    (49, 169, 65),
    (79, 78, 81),
    (49, 82, 153),
    (79, 81, 82),
    (39, 86, 41),
    (94, 45, 41),
    (47, 93, 48),
    (34, 89, 85),
    (108, 41, 86),
    (34, 85, 123),
    (108, 94, 41),
    (39, 123, 86),
    (48, 93, 76),
    (90, 134, 92),
    (108, 86, 101),
    (90, 92, 109),
    (90, 109, 106),
    (85, 116, 123),
    (123, 103, 86),
    (103, 113, 104),
    (103, 112, 113),
    (104, 113, 115),
    (104, 115, 110),
    (110, 115, 128),
    (123, 112, 103),
    (123, 114, 112),
    (105, 123, 116),
    (122, 128, 117),
    (119, 114, 123),
    (122, 117, 119),
    (122, 119, 123),
    (106, 109, 143),
    (105, 144, 123),
    (110, 128, 146),
    (122, 146, 128),
    (122, 123, 169),
    (93, 136, 76),
    (136, 77, 76),
    (65, 169, 73),
    (78, 77, 138),
    (81, 78, 138),
    (81, 138, 84),
    (49, 153, 158),
    (136, 139, 77),
    (138, 77, 139),
    (49, 158, 167),
    (73, 169, 144),
    (49, 167, 168),
    (49, 168, 169),
    (134, 137, 92),
    (134, 147, 137),
    (143, 109, 147),
    (122, 157, 146),
    (123, 144, 169),
    (122, 168, 157),
    (122, 169, 168),
    (134, 143, 147),
    (148, 156, 149),
    (150, 149, 156),
    (153, 151, 158),
    (148, 146, 161),
    (151, 150, 159),
    (150, 156, 160),
    (148, 161, 156),
    (158, 151, 159),
    (159, 150, 160),
    (157, 161, 146),
    (168, 162, 157),
    (168, 163, 162),
    (168, 166, 163),
    (168, 165, 166),
    (168, 167, 165),
    (8, 9, 10),
    (8, 10, 40),
    (8, 27, 26),
    (8, 52, 9),
    (52, 12, 9),
    (52, 11, 12),
    (52, 13, 11),
    (52, 14, 13),
    (8, 26, 67),
    (8, 40, 27),
    (40, 10, 39),
    (26, 28, 25),
    (26, 27, 28),
    (40, 39, 41),
    (40, 41, 42),
    (40, 42, 48),
    (26, 25, 67),
    (27, 69, 28),
    (27, 40, 68),
    (40, 48, 76),
    (44, 83, 43),
    (43, 83, 45),
    (83, 46, 45),
    (83, 47, 46),
    (52, 51, 14),
    (8, 67, 52),
    (52, 53, 51),
    (52, 80, 53),
    (52, 67, 80),
    (67, 25, 66),
    (27, 68, 69),
    (40, 80, 68),
    (40, 76, 77),
    (40, 77, 78),
    (40, 78, 79),
    (40, 79, 80),
    (83, 81, 47),
    (47, 81, 84),
    (67, 66, 68),
    (68, 66, 69),
    (67, 68, 80),
    (80, 79, 53),
    (83, 82, 81),
    (43, 45, 94),
    (44, 43, 102),
    (43, 94, 86),
    (43, 86, 102),
    (44, 102, 91),
    (44, 91, 135),
    (93, 47, 136),
    (101, 86, 94),
    (91, 107, 92),
    (91, 92, 137),
    (102, 86, 103),
    (101, 94, 108),
    (91, 102, 107),
    (107, 109, 92),
    (102, 103, 104),
    (111, 112, 114),
    (111, 113, 112),
    (111, 114, 120),
    (119, 117, 128),
    (120, 114, 119),
    (121, 120, 119),
    (102, 145, 107),
    (104, 148, 102),
    (104, 110, 146),
    (107, 147, 109),
    (111, 154, 113),
    (154, 115, 113),
    (154, 128, 115),
    (155, 119, 128),
    (121, 119, 155),
    (111, 120, 164),
    (121, 157, 120),
    (44, 135, 83),
    (136, 47, 84),
    (83, 152, 82),
    (136, 84, 138),
    (83, 135, 152),
    (152, 153, 82),
    (91, 137, 135),
    (137, 145, 135),
    (136, 138, 139),
    (104, 146, 148),
    (107, 145, 147),
    (102, 152, 145),
    (102, 148, 149),
    (102, 149, 150),
    (102, 150, 151),
    (102, 151, 153),
    (102, 153, 152),
    (154, 155, 128),
    (111, 164, 154),
    (121, 155, 156),
    (121, 156, 157),
    (157, 162, 120),
    (120, 162, 163),
    (120, 163, 166),
    (120, 165, 167),
    (120, 166, 165),
    (120, 167, 164),
    (145, 137, 147),
    (135, 145, 152),
    (155, 158, 156),
    (154, 164, 155),
    (157, 156, 161),
    (158, 160, 156),
    (155, 164, 158),
    (158, 159, 160),
    (164, 167, 158),
)

_FENSTER001_VERTICES = (
    (-9.944605, 26.329345, 5.920000),
    (-5.688115, 21.235401, 5.920000),
    (-5.688115, 21.235401, 8.180000),
    (-1.438036, 16.149130, 8.180000),
    (-9.944605, 26.329345, 8.180000),
    (-9.445817, 26.746131, 8.180000),
    (-9.445817, 26.746131, 5.920000),
    (-0.939248, 16.565917, 8.180000),
    (-1.438036, 16.149130, 5.920000),
    (-5.189327, 21.652187, 8.180000),
    (-5.189327, 21.652187, 5.920000),
    (-0.939248, 16.565917, 5.920000),
)
_FENSTER001_FACES = (
    (0, 1, 2),
    (3, 2, 1),
    (4, 5, 6),
    (7, 3, 8),
    (5, 9, 10),
    (11, 10, 9),
    (2, 4, 0),
    (1, 8, 3),
    (4, 2, 5),
    (2, 3, 9),
    (5, 2, 9),
    (3, 7, 9),
    (6, 0, 4),
    (6, 1, 0),
    (10, 11, 8),
    (6, 10, 1),
    (10, 8, 1),
    (8, 11, 7),
    (10, 6, 5),
    (9, 7, 11),
)


def _wand002_host_mesh() -> trimesh.Trimesh:
    """``Wand-002`` (wall 94301) as the surface node re-tessellates it.

    Recovered from the real-world test model
    (``buildings/RealWorldTestModel-EscapeRouteAnalysis-ZDB-v5.ifc``): the
    reveal-preserving host mesh whose bore for the window
    ``0rgWKEfYcaDHB7a0Peq74M`` doubles two corners of the far rim with
    vertices ~1.5-2 cm apart, the duplicates ~4 mm off the wall's face plane.
    """
    return trimesh.Trimesh(
        vertices=np.asarray(_WAND002_VERTICES, dtype=np.float64),
        faces=np.asarray(_WAND002_FACES, dtype=np.int64),
        process=False,
    )


def _fenster001_cutter_mesh() -> trimesh.Trimesh:
    """The opening Body of ``Fenster-001``: a long oblique prism through the wall."""
    return trimesh.Trimesh(
        vertices=np.asarray(_FENSTER001_VERTICES, dtype=np.float64),
        faces=np.asarray(_FENSTER001_FACES, dtype=np.int64),
        process=False,
    )


def _real_world_window_context() -> ExecutionContext:
    """A context with the Wand-002 host and its Fenster-001 opening registered."""
    context = _context()
    opening = _FakeOpening(64044, guid="0rgWKEfYcaDHB7a0Peq74M")
    host = _FakeHost(94301, [opening])
    _add_host_mesh(context, host, _wand002_host_mesh())
    _add_opening(context, opening, _fenster001_cutter_mesh())
    return context


def test_real_world_0rgWKE_window_closes_a_clean_prism() -> None:
    """The doubled-corner window closes to the true bore, not a sliver-capped one.

    Regression for the real-world window ``0rgWKEfYcaDHB7a0Peq74M``
    (``Fenster-001``, opening 64044 voiding wall 94301 ``Wand-002``): the
    host tessellation doubles two corners of the bore's far rim (vertices ~1.5-2
    cm apart, the duplicates ~4 mm off the wall's face plane). The duplicates
    survived the coincident weld, so the far rim stayed a jagged 7-corner loop,
    the centroid-fan cap became near-degenerate sliver triangles scattered
    across the wall face, and the volume under-read the true bore (0.6117
    instead of 0.617 m^3). The rim sliver collapse merges the duplicates onto
    the wall's face planes so the envelope is the true through-prism.
    """
    context = _real_world_window_context()

    result = _run(OpeningSurfaceInputs(express_ids=[_ref(94301)]), context)

    assert result.opening_count == 1
    entry = result.openings[0]
    assert entry.error is None
    assert entry.method == "closed_cut_surface"
    assert entry.watertight is True

    volume = resolve_mesh(context, entry.geometry_key or "")
    assert volume.is_watertight
    assert volume.is_winding_consistent
    # The true bore: the 0.65 x 2.26 m cross-section through the 0.42 m wall.
    assert volume.volume == pytest.approx(0.617, rel=5e-3)


def test_real_world_0rgWKE_caps_are_two_flat_fans_without_slivers() -> None:
    """The caps of the doubled-corner window are two clean, flat quad fans.

    Before the rim sliver collapse the caps output was 11 triangles in two
    disconnected fans, 3 of them near-degenerate slivers (0.002-0.006 m^2)
    whose apex sat off the wall's face plane -- the "scattered into individual
    not connected triangles" cap surface. After the collapse each wall face
    carries one flat quad fan whose every triangle is healthy.
    """
    context = _real_world_window_context()

    result = _run(
        OpeningSurfaceInputs(express_ids=[_ref(94301)]),
        context,
        OpeningSurfaceSettings(output_type="caps"),
    )

    entry = result.openings[0]
    assert entry.error is None
    assert entry.method == "caps_closed"
    caps = resolve_mesh(context, entry.geometry_key or "")
    assert len(caps.faces) == 8
    # Two flat quad fans of uniform triangles: no sliver survives.
    assert float(np.min(caps.area_faces)) == pytest.approx(0.367, rel=1e-2)
    assert float(np.max(caps.area_faces)) == pytest.approx(0.367, rel=1e-2)


# --- adjacent-space cap selection -------------------------------------------------

# Wand-002's parallel space boundaries (world normals measured on the real
# model): all point toward its spaces along (0.641, -0.767, 0). Space 67424
# ('ND') is one of them.
_WAND002_SPACE_TOWARD = (0.641, -0.767, 0.0)


class _FakeDirection:
    def __init__(self, ratios: list[float]) -> None:
        self.DirectionRatios = ratios


class _FakePlacement3D:
    """An IfcAxis2Placement3D carrying only the plane axis."""

    def __init__(self, ratios: list[float]) -> None:
        self.Axis = _FakeDirection(ratios)


class _FakePlane:
    def __init__(self, ratios: list[float]) -> None:
        self.Position = _FakePlacement3D(ratios)

    def is_a(self, name: str) -> bool:
        return name == "IfcPlane"


class _FakeBoundedPlane:
    """An IfcCurveBoundedPlane whose BasisSurface is the plane."""

    def __init__(self, ratios: list[float]) -> None:
        self.BasisSurface = _FakePlane(ratios)

    def is_a(self, name: str) -> bool:
        return name == "IfcCurveBoundedPlane"


class _FakeConnectionGeometry:
    def __init__(self, surface: _FakeBoundedPlane) -> None:
        self.SurfaceOnRelatingElement = surface
        self.SurfaceOnRelatedElement = None


class _FakeSpace:
    def __init__(self, express_id: int) -> None:
        self._id = express_id
        self.ObjectPlacement = None

    def id(self) -> int:
        return self._id


class _FakeBoundaryElement:
    def __init__(self, express_id: int) -> None:
        self._id = express_id

    def id(self) -> int:
        return self._id


class _FakeSpaceBoundary:
    def __init__(
        self,
        element: _FakeBoundaryElement,
        space: _FakeSpace,
        geometry: _FakeConnectionGeometry,
    ) -> None:
        self.RelatedBuildingElement = element
        self.RelatingSpace = space
        self.ConnectionGeometry = geometry


def _add_space_boundary(
    context: ExecutionContext,
    host_id: int,
    space_id: int,
    world_normal: tuple[float, float, float],
) -> None:
    """Register a fake IfcRelSpaceBoundary on the context's model.

    The fake space carries no ObjectPlacement, so its boundary plane's axis is
    taken as the world normal directly.
    """
    boundary = _FakeSpaceBoundary(
        _FakeBoundaryElement(host_id),
        _FakeSpace(space_id),
        _FakeConnectionGeometry(_FakeBoundedPlane(list(world_normal))),
    )
    cast(Any, context.ifc_model)._by_type.setdefault("IfcRelSpaceBoundary", []).append(
        boundary
    )


class _FakeFillsRelationship:
    def __init__(self, product: _FakeBoundaryElement) -> None:
        self.RelatedBuildingElement = product


class _FakeFilledOpening(_FakeOpening):
    """An opening void closed by a window/door product (``IfcRelFillsElement``)."""

    def __init__(
        self,
        express_id: int,
        product: _FakeBoundaryElement,
        guid: str = "",
    ) -> None:
        super().__init__(express_id, guid)
        self.HasFillings = [_FakeFillsRelationship(product)]


def _wand002_space_context() -> ExecutionContext:
    """A Wand-002 context whose Fenster-001 opening void carries space 67424 on
    the space side (the opening-void / filled-product source, not the host)."""
    context = _real_world_window_context()
    _add_space_boundary(context, 64044, 67424, _WAND002_SPACE_TOWARD)
    return context


def test_space_selection_returns_the_cap_facing_the_matched_space() -> None:
    """With a bound space the caps output carries only the space-facing cap."""
    context = _wand002_space_context()

    result = _run(
        OpeningSurfaceInputs(
            express_ids=[_ref(94301)], space_express_ids=[_ref(67424)]
        ),
        context,
        OpeningSurfaceSettings(output_type="caps"),
    )

    assert result.opening_count == 1
    entry = result.openings[0]
    assert entry.error is None
    assert entry.selected_surface == "front"
    assert entry.adjacent_space_ref == _ref(67424)

    selected = resolve_mesh(context, entry.geometry_key or "")
    # One flat fan whose every face points toward the matched space, and which
    # lies in the single wall face plane on the space side.
    toward = np.asarray(_WAND002_SPACE_TOWARD, dtype=np.float64)
    vertices = np.asarray(selected.vertices, dtype=np.float64)
    faces = np.asarray(selected.faces, dtype=np.int64)
    assert bool((_face_normals(vertices, faces) @ toward > 0.9).all())
    offsets = vertices[np.unique(faces)] @ toward
    assert float(np.ptp(offsets)) < 0.01
    # Half of the both-caps fan count (four triangles per quad fan).
    assert len(faces) == 4


def _window_product_boundary_context() -> ExecutionContext:
    """Wand-002 (94301) whose Fenster-001 opening is closed by a window product.

    The window product carries the opening's ``IfcRelSpaceBoundary`` (space
    67424); the host wall carries a different one (space 67430). The node must
    resolve the adjacent space from the filled window, not the host.
    """
    context = _context()
    product = _FakeBoundaryElement(94001)
    opening = _FakeFilledOpening(64044, product, guid="0rgWKEfYcaDHB7a0Peq74M")
    host = _FakeHost(94301, [opening])
    _add_host_mesh(context, host, _wand002_host_mesh())
    _add_opening(context, opening, _fenster001_cutter_mesh())
    _add_space_boundary(context, product.id(), 67424, _WAND002_SPACE_TOWARD)
    _add_space_boundary(context, host.id(), 67430, _WAND002_SPACE_TOWARD)
    return context


def test_space_selection_prefers_the_filled_products_boundary() -> None:
    """An opening's adjacent space comes from the filled window/door, not the host.

    Regression: the node keyed the ``IfcRelSpaceBoundary`` lookup by the host
    wall, so a long wall spanning several rooms over-assigned the opening to
    rooms the window/door itself does not bound. Here the host (Wand-002) is
    bound to space 67430 while the filled window is bound to space 67424; the
    opening must resolve to the window's space.
    """
    context = _window_product_boundary_context()

    result = _run(
        OpeningSurfaceInputs(
            express_ids=[_ref(94301)], space_express_ids=[_ref(67424)]
        ),
        context,
        OpeningSurfaceSettings(output_type="caps"),
    )

    assert result.opening_count == 1
    entry = result.openings[0]
    assert entry.error is None
    assert entry.adjacent_space_ref == _ref(67424)

    # The host wall's own space must not over-assign the opening.
    host_only = _run(
        OpeningSurfaceInputs(
            express_ids=[_ref(94301)], space_express_ids=[_ref(67430)]
        ),
        context,
        OpeningSurfaceSettings(output_type="caps"),
    )
    assert host_only.openings == []
    assert host_only.opening_count == 0


def test_space_selection_opposite_returns_the_other_cap() -> None:
    """``opposite`` returns the cap on the far side of the matched space."""
    context = _wand002_space_context()

    result = _run(
        OpeningSurfaceInputs(
            express_ids=[_ref(94301)], space_express_ids=[_ref(67424)]
        ),
        context,
        OpeningSurfaceSettings(output_type="caps", space_surface="opposite"),
    )

    assert result.opening_count == 1
    entry = result.openings[0]
    assert entry.error is None
    assert entry.selected_surface == "back"
    assert entry.adjacent_space_ref == _ref(67424)

    selected = resolve_mesh(context, entry.geometry_key or "")
    toward = np.asarray(_WAND002_SPACE_TOWARD, dtype=np.float64)
    vertices = np.asarray(selected.vertices, dtype=np.float64)
    faces = np.asarray(selected.faces, dtype=np.int64)
    assert bool((_face_normals(vertices, faces) @ toward < -0.9).all())
    offsets = vertices[np.unique(faces)] @ toward
    assert float(np.ptp(offsets)) < 0.01


def test_space_selection_skips_openings_without_adjacent_space() -> None:
    """An opening whose host no bound space bounds is skipped entirely."""
    context = _wand002_space_context()

    result = _run(
        OpeningSurfaceInputs(
            express_ids=[_ref(94301)], space_express_ids=[_ref(67000)]
        ),
        context,
        OpeningSurfaceSettings(output_type="caps"),
    )

    assert result.openings == []
    assert result.opening_count == 0
    assert result.geometry_keys == []


def test_space_selection_without_opening_boundary_reports_error() -> None:
    """An opening whose filled product and opening void carry no space boundary
    is reported as an error instead of falling back to the host wall (and
    instead of the pre-wall-fallback silent skip)."""
    context = _real_world_window_context()

    result = _run(
        OpeningSurfaceInputs(
            express_ids=[_ref(94301)], space_express_ids=[_ref(67424)]
        ),
        context,
        OpeningSurfaceSettings(output_type="caps"),
    )

    assert result.opening_count == 1
    entry = result.openings[0]
    assert entry.error == "no adjacent space bounds this opening"
    assert entry.geometry_key is None
    assert result.geometry_keys == []


def test_space_selection_emits_one_entry_per_side_with_spaces_on_both_sides() -> None:
    """Bound spaces on both sides of the host yield one entry per side.

    Each entry carries the cap facing its own matched space, its own space
    reference and its own geometry key, both marked 'front' — together the two
    entries carry the caps of the unselected output (two flat cap fans).
    """
    context = _wand002_space_context()
    _add_space_boundary(
        context,
        64044,
        67000,
        (-_WAND002_SPACE_TOWARD[0], -_WAND002_SPACE_TOWARD[1], 0.0),
    )

    result = _run(
        OpeningSurfaceInputs(
            express_ids=[_ref(94301)],
            space_express_ids=[_ref(67424), _ref(67000)],
        ),
        context,
        OpeningSurfaceSettings(output_type="caps"),
    )

    assert result.opening_count == 2
    assert len(result.geometry_keys) == 2
    assert len(set(result.geometry_keys)) == 2
    by_space = {entry.adjacent_space_ref: entry for entry in result.openings}
    assert set(by_space) == {_ref(67424), _ref(67000)}

    toward = np.asarray(_WAND002_SPACE_TOWARD, dtype=np.float64)
    total_faces = 0
    for space_ref, entry in by_space.items():
        assert entry.error is None
        assert entry.selected_surface == "front"
        cap = resolve_mesh(context, entry.geometry_key or "")
        vertices = np.asarray(cap.vertices, dtype=np.float64)
        faces = np.asarray(cap.faces, dtype=np.int64)
        # One flat cap fan, facing its own matched space (the sign flips for
        # the space on the opposite side of the wall).
        sign = 1.0 if space_ref == _ref(67424) else -1.0
        assert bool((_face_normals(vertices, faces) @ toward * sign > 0.9).all())
        offsets = vertices[np.unique(faces)] @ toward
        assert float(np.ptp(offsets)) < 0.01
        total_faces += len(faces)
    # Together the two entries carry exactly the both-caps output (two quad
    # fans of four triangles each).
    assert total_faces == 8


def test_space_selection_both_sides_opposite_marks_both_entries_back() -> None:
    """With 'opposite' and spaces on both sides each entry describes the far cap.

    Both entries are marked 'back' and each carries the cap on the far side of
    its matched space — the one facing the other entry's space.
    """
    context = _wand002_space_context()
    _add_space_boundary(
        context,
        64044,
        67000,
        (-_WAND002_SPACE_TOWARD[0], -_WAND002_SPACE_TOWARD[1], 0.0),
    )

    result = _run(
        OpeningSurfaceInputs(
            express_ids=[_ref(94301)],
            space_express_ids=[_ref(67424), _ref(67000)],
        ),
        context,
        OpeningSurfaceSettings(output_type="caps", space_surface="opposite"),
    )

    assert result.opening_count == 2
    by_space = {entry.adjacent_space_ref: entry for entry in result.openings}
    assert set(by_space) == {_ref(67424), _ref(67000)}

    toward = np.asarray(_WAND002_SPACE_TOWARD, dtype=np.float64)
    for space_ref, entry in by_space.items():
        assert entry.error is None
        assert entry.selected_surface == "back"
        cap = resolve_mesh(context, entry.geometry_key or "")
        vertices = np.asarray(cap.vertices, dtype=np.float64)
        faces = np.asarray(cap.faces, dtype=np.int64)
        assert len(faces) == 4
        # The far cap: facing away from the entry's matched space, toward the
        # other entry's space.
        sign = -1.0 if space_ref == _ref(67424) else 1.0
        assert bool((_face_normals(vertices, faces) @ toward * sign > 0.9).all())


def test_space_selection_requires_caps_output_type() -> None:
    """Binding spaces with another output type is a configuration error."""
    context = _wand002_space_context()

    result = _run(
        OpeningSurfaceInputs(
            express_ids=[_ref(94301)], space_express_ids=[_ref(67424)]
        ),
        context,
        OpeningSurfaceSettings(output_type="envelope"),
    )

    assert result.opening_count == 1
    entry = result.openings[0]
    assert entry.error == "space selection requires output type 'caps'"
    assert entry.geometry_key is None
    assert result.geometry_keys == []


def test_space_selection_bound_empty_list_skips_every_opening() -> None:
    """A bound but empty space list keeps the selection active: no space can
    match, so every opening is skipped and the result is empty."""
    context = _wand002_space_context()

    result = _run(
        OpeningSurfaceInputs(express_ids=[_ref(94301)], space_express_ids=[]),
        context,
        OpeningSurfaceSettings(output_type="caps"),
    )

    assert result.openings == []
    assert result.opening_count == 0
    assert result.geometry_keys == []


def test_space_selection_keeps_both_caps_without_bound_spaces() -> None:
    """An unbound space input keeps the caps output unchanged: both caps, no
    selection."""
    context = _real_world_window_context()
    result = _run(
        OpeningSurfaceInputs(express_ids=[_ref(94301)]),
        context,
        OpeningSurfaceSettings(output_type="caps"),
    )

    assert result.opening_count == 1
    entry = result.openings[0]
    assert entry.error is None
    assert entry.selected_surface is None
    assert entry.adjacent_space_ref is None
    caps = resolve_mesh(context, entry.geometry_key or "")
    assert len(caps.faces) == 8


# --- geometric side resolution (flipped boundary normals) ------------------------

# Model facts (CustomTestModel v3): opening 37339 (door 37284's void) sits in
# wall 37282, whose two faces lie at y = -4.129 (south) and y = -3.979 (north).
# Office 46370 touches the south face, storage room 46419 the north face. The
# model stores the boundary normals pointing AWAY from the rooms (export
# anomaly), so the normal vote selects the far cap; with the spaces' meshes
# cached, the geometric resolver decides from the spaces' plan footprints and
# selects the cap on the room's side.

_CUSTOM_MODEL_PATH = (
    MODELS_ROOT / "buildings" / "CustomTestModel-EscapeRouteAnalysis-ZDB-v3.ifc"
)

# The caps' plane offsets in the tessellated model (measured): the south wall
# face at y = -4.1288 (office 46370's side), the north face at y = -3.9788
# (storage room 46419's side).
_SOUTH_CAP_Y = -4.1288
_NORTH_CAP_Y = -3.9788


def _tessellate_body(model: Any, express_id: int) -> trimesh.Trimesh:
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    settings.set("weld-vertices", True)
    settings.set("context_types", ["Body"])  # pyright: ignore[reportArgumentType]
    # create_shape's stubbed return is a union without .geometry; binding to Any
    # mirrors the production tessellation (util/geometry.py).
    shape: Any = ifcopenshell.geom.create_shape(
        settings, model.by_id(express_id), geometry_library=GEOMETRY_LIBRARY
    )
    geometry = shape.geometry
    return reshape_flat(geometry.verts, geometry.faces)


@pytest.fixture(scope="module")
def side_fix_model() -> Any:
    return ifcopenshell.open(str(_CUSTOM_MODEL_PATH))


@pytest.fixture(scope="module")
def side_fix_meshes(side_fix_model: Any) -> dict[str, trimesh.Trimesh]:
    """The wall, opening and both spaces' meshes, tessellated once per module."""
    return {
        expr_key("main", express_id): _tessellate_body(side_fix_model, express_id)
        for express_id in (37282, 37339, 46370, 46419)
    }


@pytest.fixture
def side_fix_context(
    side_fix_model: Any, side_fix_meshes: dict[str, trimesh.Trimesh]
) -> ExecutionContext:
    """A fresh context per test: the node caches generated geometry keys
    (``gen:opening_surface_*``) and ``cache_mesh`` rejects a repeated key."""
    return ExecutionContext(
        ifc_model=side_fix_model,
        node_outputs={},
        geometry_cache=dict(side_fix_meshes),
    )


def _run_caps_side_fix(
    context: ExecutionContext, space_ref: str
) -> OpeningSurfaceResult:
    return _run(
        OpeningSurfaceInputs(express_ids=[_ref(37282)], space_express_ids=[space_ref]),
        context,
        OpeningSurfaceSettings(output_type="caps"),
    )


def _selected_cap_plane_y(context: ExecutionContext, entry: Any) -> float:
    """The y-offset of the selected cap's referenced vertices.

    ``_select_cap`` subsets faces but keeps the full vertex array, so the
    mesh's bounding box would span both caps; only the referenced vertices
    lie on the selected cap's plane.
    """
    selected = resolve_mesh(context, entry.geometry_key or "")
    vertices = np.asarray(selected.vertices)[np.unique(np.asarray(selected.faces))]
    assert np.ptp(vertices[:, 1]) < 1e-6, "selected cap is not planar in y"
    return float(vertices[:, 1].mean())


def test_caps_geometry_selection_faces_the_matched_space(
    side_fix_context: ExecutionContext,
) -> None:
    """Opening 37339 bound to office 46370: the cap on the room's side (south,
    y ≈ -4.129) is returned. The boundary normal points away from the room, so
    the normal vote would return the north cap."""
    result = _run_caps_side_fix(side_fix_context, _ref(46370))

    entry = next(o for o in result.openings if o.express_id == _ref(37339))
    assert entry.error is None
    assert entry.selected_surface == "front"
    assert entry.adjacent_space_ref == _ref(46370)
    assert _selected_cap_plane_y(side_fix_context, entry) == pytest.approx(
        _SOUTH_CAP_Y, abs=1e-3
    )


def test_caps_geometry_selection_mirrors_for_the_other_space(
    side_fix_context: ExecutionContext,
) -> None:
    """The mirror case: storage room 46419 (north side) gets the north cap
    (y ≈ -3.979); its boundary normal points away too (south)."""
    result = _run_caps_side_fix(side_fix_context, _ref(46419))

    entry = next(o for o in result.openings if o.express_id == _ref(37339))
    assert entry.error is None
    assert entry.selected_surface == "front"
    assert entry.adjacent_space_ref == _ref(46419)
    assert _selected_cap_plane_y(side_fix_context, entry) == pytest.approx(
        _NORTH_CAP_Y, abs=1e-3
    )


# --- review-issue regression guards ----------------------------------------------


def test_weld_positions_welds_all_cell_reps_into_one() -> None:
    """A vertex coincident with an earlier same-cell rep still welds to it.

    The ``grid`` held a single ``int`` per cell, so a second vertex (within the
    same cell but beyond ``tol``) overwrote the first; a third vertex coincident
    with the first then missed the weld, leaving a duplicate vertex and a seam.
    Every stored representative in a cell must survive and be considered.
    """
    tol = _COINCIDENT_VERTS_EPS
    # Three points in the SAME cell: v2 is 0.8*tol on each axis from v1, so its
    # 3D distance (~1.39*tol) is outside ``tol`` but it shares v1's cell. v3 is
    # 0.8*tol from v1 on one axis (inside ``tol``) yet ~1.13*tol from v2.
    vertices = np.array(
        [
            [0.0, 0.0, 0.0],
            [0.8 * tol, 0.8 * tol, 0.8 * tol],
            [0.8 * tol, 0.0, 0.0],
        ],
        dtype=np.float64,
    )
    referenced = np.array([0, 1, 2], dtype=np.int64)
    representative, _remap, _welded = _weld_positions(vertices, referenced)
    # v1 and v3 are coincident and must map to the same representative even
    # though v2 sits between them in the cell and is a separate representative.
    assert representative[0] == representative[2]
    assert representative[0] != representative[1]


def test_clean_degenerate_ring_keeps_a_doubled_corner() -> None:
    """A doubled coincident corner collapses to one vertex, not zero.

    The old pass dropped a vertex when either incident edge was
    ``<= _COINCIDENT_VERTS_EPS``; a doubled pair ``(k, k+1)`` each saw the
    shared near-zero edge, so BOTH were dropped and the corner was erased. The
    merge keeps one endpoint so the true corner survives as a clean ring.
    """
    vertices = np.array(
        [
            [0.0, 0.0, 0.0],  # 0: A
            [2.0, 0.0, 0.0],  # 1: B  (the corner that is doubled)
            [2.0, 2.0, 0.0],  # 2: C
            [0.0, 2.0, 0.0],  # 3: D
            [2.0005, 0.0005, 0.0],  # 4: B' ("coincident" duplicate of B)
        ],
        dtype=np.float64,
    )
    # Ring that traces A → B → B' → C → D → A, doubling corner B.
    ring = np.array([0, 1, 4, 2, 3], dtype=np.int64)
    cleaned = _clean_degenerate_ring(vertices, ring)
    assert cleaned is not None
    # The duplicate B' collapses into B; the four clean corners survive.
    assert len(cleaned) == 4
    assert set(cleaned.tolist()) == {0, 1, 2, 3}


def test_region_is_curved_full_ring_is_curved() -> None:
    """A closed 360° region's cancelling normals are still detected as curved.

    ``region_normals.mean(axis=0)`` is ~0 for a full cylinder, so the old code
    returned False (classified flat) and skipped the curved-host path.
    """
    angles = np.linspace(0.0, 2.0 * np.pi, 16, endpoint=False)
    normals = np.column_stack([np.cos(angles), np.sin(angles), np.zeros_like(angles)])
    region = list(range(len(angles)))
    assert _region_is_curved(normals, region) is True


def test_region_is_curved_flat_stays_flat() -> None:
    """A genuinely flat region is still classified flat after the fallback."""
    normals = np.tile(np.array([0.0, 0.0, 1.0]), (8, 1))
    region = list(range(8))
    assert _region_is_curved(normals, region) is False
