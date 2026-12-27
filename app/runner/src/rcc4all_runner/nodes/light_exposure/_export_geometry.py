"""Export geometry helpers for the light_exposure node.

The node computes, per opening, a straight clear-view prism, the light-incidence
prisms at each sweep angle and the exposed (reduced) light entry area. These
functions reconstruct two of them as meshes so a downstream
``*_ifc_generator`` node can write them into an IFC model. Kept separate from
``_exposure`` so the geometry core stays under the file-length cap.
"""

from __future__ import annotations

import trimesh
from shapely.geometry.base import BaseGeometry

from rcc4all_runner.nodes.light_exposure._exposure import (
    CapPlane,
    polygons_from_geometry,
)


def exposed_mesh(
    plane: CapPlane, visible: BaseGeometry | None
) -> trimesh.Trimesh | None:
    """A flat triangulated mesh of the exposed polygon, lifted into the cap plane.

    The exposed area is a 2D Shapely geometry in the cap plane's (u, v) frame
    (the cap outline minus the obstacle shadows at one sweep angle); this raises
    it back onto the plane as a zero-thickness face set.
    """
    if visible is None or visible.is_empty:
        return None
    meshes: list[trimesh.Trimesh] = []
    for polygon in polygons_from_geometry(visible):
        if polygon.area <= 0.0:
            continue
        vertices_2d, faces = trimesh.creation.triangulate_polygon(polygon)
        meshes.append(
            trimesh.Trimesh(
                vertices=plane.to_3d(vertices_2d), faces=faces, process=False
            )
        )
    if not meshes:
        return None
    return meshes[0] if len(meshes) == 1 else trimesh.util.concatenate(meshes)


__all__ = ["exposed_mesh"]
