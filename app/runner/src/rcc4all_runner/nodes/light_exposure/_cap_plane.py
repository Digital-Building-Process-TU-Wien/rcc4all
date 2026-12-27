"""The cap plane frame: dominant normal, in-plane basis and 2D outline.

The per-opening exposure computation works in the cap plane's own 2D
coordinate system: ``u`` and ``v`` span the plane (right-handed with the
outward normal) and the cap outline is the union of the face triangles
projected to (u, v). Split out of ``_exposure.py`` (500-line cap);
``_exposure`` re-exports the names, so import sites are unaffected.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np
import trimesh
from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

if TYPE_CHECKING:
    import numpy.typing as npt

# |normal.z| above which a cap counts as horizontal: light straight down, no sweep.
HORIZONTAL_NORMAL_Z = 0.999
# |normal.z| up to which a cap counts as vertical (inside-edge room depth method).
VERTICAL_NORMAL_Z = 0.5
# Triangle cross products below this area (m²) project to degenerate lines.
CROSS_TOLERANCE = 1e-12
_PLANE_EPSILON = 1e-6
_UNIT_X = np.array([1.0, 0.0, 0.0], dtype=np.float64)
_UNIT_Y = np.array([0.0, 1.0, 0.0], dtype=np.float64)


class ExposureError(Exception):
    """Raised when an opening's exposure computation cannot proceed."""


@dataclass(frozen=True)
class CapPlane:
    """The opening's cap plane and its 2D working frame."""

    normal: npt.NDArray[np.float64]  # unit outward normal (points away from the space)
    origin: npt.NDArray[np.float64]  # area-weighted centroid on the plane
    u: npt.NDArray[np.float64]  # in-plane axis, u x v = normal
    v: npt.NDArray[np.float64]
    outline: BaseGeometry  # cap outline in (u, v) coordinates
    area: float
    vertical: bool  # |normal.z| <= VERTICAL_NORMAL_Z

    def to_2d(self, points: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
        """Map plane points (N, 3) to (u, v) coordinates (N, 2)."""
        return np.column_stack((points @ self.u, points @ self.v))

    @property
    def offset(self) -> float:
        """The plane's signed distance from the world origin along the normal."""
        return float(self.origin @ self.normal)

    def to_3d(self, points: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
        """Map (u, v) coordinates (N, 2) back onto the cap plane (N, 3).

        The inverse of ``to_2d``: outline coordinates are absolute projections,
        so lifting them needs the plane's offset from the world origin.
        """
        points = np.asarray(points, dtype=np.float64)
        return points @ np.stack((self.u, self.v)) + self.normal * self.offset


def dominant_normal(mesh: trimesh.Trimesh) -> npt.NDArray[np.float64]:
    """Area-weighted dominant face normal, bucketed by rounded direction.

    A cap may carry a few mixed-winding or sliver faces; the direction with
    the largest accumulated face area wins.
    """
    if len(mesh.faces) == 0:
        raise ExposureError("cap mesh has no faces")
    buckets: dict[tuple[float, float, float], list[float]] = {}
    for normal, area in zip(mesh.face_normals, mesh.area_faces, strict=True):
        if area <= 0.0:
            continue
        key = (
            round(float(normal[0]), 3),
            round(float(normal[1]), 3),
            round(float(normal[2]), 3),
        )
        bucket = buckets.setdefault(key, [0.0, 0.0, 0.0, 0.0])
        bucket[0] += float(area)
        bucket[1] += float(normal[0]) * float(area)
        bucket[2] += float(normal[1]) * float(area)
        bucket[3] += float(normal[2]) * float(area)
    if not buckets:
        raise ExposureError("cap mesh has no faces with positive area")
    best = max(buckets.values(), key=lambda bucket: bucket[0])
    direction = np.array(best[1:], dtype=np.float64)
    length = float(np.linalg.norm(direction))
    if length < 1e-12:
        raise ExposureError("cap mesh has no dominant face direction")
    return direction / length


def _area_centroid(mesh: trimesh.Trimesh) -> npt.NDArray[np.float64]:
    """Area-weighted centroid of the mesh's faces."""
    areas = mesh.area_faces
    total = float(areas.sum())
    if total <= 0.0:
        raise ExposureError("cap mesh has no positive-area faces")
    return (mesh.triangles_center * areas[:, None]).sum(axis=0) / total


def _basis(
    normal: npt.NDArray[np.float64],
) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.float64]]:
    """An in-plane basis (u, v) with u x v = normal."""
    reference = _UNIT_X if abs(float(normal[0])) < 0.9 else _UNIT_Y
    u = np.cross(reference, normal)
    u = u / np.linalg.norm(u)
    v = np.cross(normal, u)
    return u, v


def _mesh_outline(
    mesh: trimesh.Trimesh,
    u: npt.NDArray[np.float64],
    v: npt.NDArray[np.float64],
) -> BaseGeometry:
    """Union of all face triangles projected onto the (u, v) plane.

    Winding-agnostic: every face contributes, holes and disconnected regions
    are preserved.
    """
    if len(mesh.faces) == 0:
        return Polygon()
    xy = np.column_stack((mesh.vertices @ u, mesh.vertices @ v))
    p0 = xy[mesh.faces[:, 0]]
    p1 = xy[mesh.faces[:, 1]]
    p2 = xy[mesh.faces[:, 2]]
    cross = (p1[:, 0] - p0[:, 0]) * (p2[:, 1] - p0[:, 1]) - (p1[:, 1] - p0[:, 1]) * (
        p2[:, 0] - p0[:, 0]
    )
    triangles = [
        Polygon(np.stack((p0[index], p1[index], p2[index])))
        for index in np.nonzero(np.abs(cross) > CROSS_TOLERANCE)[0]
    ]
    if not triangles:
        return Polygon()
    return unary_union(triangles)


def cap_plane(
    cap: trimesh.Trimesh,
    space_centroid: npt.NDArray[np.float64] | None,
    selected_surface: str | None,
) -> CapPlane:
    """Build the cap plane with the outward normal pointing away from the space.

    The dominant face normal's sign is decided winding-independently: the
    prisms must extrude away from the adjacent space, so the normal is
    oriented onto the side the space centroid is not on. Only when the
    centroid lies on the cap plane (degenerate) does the cap winding decide
    ('front' caps extrude against the dominant winding, 'back' caps along it).
    """
    base = dominant_normal(cap)
    origin = _area_centroid(cap)
    outward = base
    if space_centroid is not None:
        offset = float(np.dot(space_centroid - origin, base))
        if abs(offset) > _PLANE_EPSILON:
            outward = base if offset < 0.0 else -base
        else:
            outward = -base if selected_surface == "front" else base
    else:
        outward = -base if selected_surface == "front" else base
    u, v = _basis(outward)
    outline = _mesh_outline(cap, u, v)
    if outline.is_empty or outline.area <= 0.0:
        raise ExposureError("cap outline is degenerate")
    return CapPlane(
        normal=outward,
        origin=origin,
        u=u,
        v=v,
        outline=outline,
        area=float(outline.area),
        vertical=abs(float(outward[2])) <= VERTICAL_NORMAL_Z,
    )


def cap_xy_outline(cap: trimesh.Trimesh) -> BaseGeometry:
    """The cap's XY-projected outline in world coordinates (room-depth casting).

    The basis is the world X/Y axes (not a rotated in-plane basis) so the
    outline shares the frame with the room footprints it is cast against.
    """
    return _mesh_outline(cap, _UNIT_X, _UNIT_Y)
