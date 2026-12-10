"""End-to-end integration tests for the collision node's input binding.

Regression for the projection → collision binding bug: `geometry_projection`'s
`projected_geometries` output is a dict, and collision's `list_a`/`list_b`
used to accept only lists, so strict structural assignability rejected the
binding on both the web and the runner. The input union
(``list[str] | dict[str, str | None]``) fixed it; these tests run the
originally impossible workflow through the workflow loader/executor.
"""

from __future__ import annotations

import asyncio
import json
import shutil
from pathlib import Path
from typing import Any

from rcc4all_runner.workflow import execute_workflow_async

# Mirrors the user-reported live workflow: filter → projection → collision,
# with the projection's dict output bound to BOTH collision sides.
_PROJECTION_COLLISION_WORKFLOW = {
    "files": [{"path": "test.ifc", "slug": "main", "hash": ""}],
    "nodes": [
        {"id": "filter", "type": "ifc_element_filter"},
        {
            "id": "projection",
            "type": "geometry_projection",
            "input_bindings": {"geometries": "filter.express_ids"},
        },
        {
            "id": "collision",
            "type": "collision",
            "settings": {"mode": "intersection_mesh"},
            "input_bindings": {
                "list_a": "projection.projected_geometries",
                "list_b": "projection.projected_geometries",
            },
        },
    ],
    "edges": [
        {"source": "filter", "target": "projection"},
        {"source": "projection", "target": "collision"},
    ],
}

# Same graph in the planar domain, plus a surface_area measurement branch on
# the projected footprints.
_PROJECTION_PLANAR_WORKFLOW = {
    "files": [{"path": "test.ifc", "slug": "main", "hash": ""}],
    "nodes": [
        {"id": "filter", "type": "ifc_element_filter"},
        {
            "id": "projection",
            "type": "geometry_projection",
            "input_bindings": {"geometries": "filter.express_ids"},
        },
        {
            "id": "collision",
            "type": "collision",
            "settings": {"mode": "intersection_mesh", "collision_domain": "planar"},
            "input_bindings": {
                "list_a": "projection.projected_geometries",
                "list_b": "projection.projected_geometries",
            },
        },
        {
            "id": "measurement",
            "type": "measurement",
            "settings": {"measurement_type": "surface_area"},
            "input_bindings": {"list_a": "projection.projected_geometries"},
        },
    ],
    "edges": [
        {"source": "filter", "target": "projection"},
        {"source": "projection", "target": "collision"},
        {"source": "projection", "target": "measurement"},
    ],
}


def _run_workflow(tmp_path: Any, workflow: dict) -> dict:
    test_ifc = Path(__file__).parent / "testdata" / "test.ifc"
    shutil.copy(test_ifc, tmp_path / "test.ifc")
    workflow_path = tmp_path / "workflow.json"
    workflow_path.write_text(json.dumps(workflow), encoding="utf-8")
    node_outputs, _ = asyncio.run(execute_workflow_async(workflow_path))
    return node_outputs


def test_projection_dict_output_feeds_collision_end_to_end(tmp_path: Any) -> None:
    """The original binding bug, end to end.

    Before the input union, the loader rejected this workflow with
    "Type mismatch on node ... 'list_a' expects list[str] but receives object",
    and the web never created the binding in the first place.
    """
    node_outputs = _run_workflow(tmp_path, _PROJECTION_COLLISION_WORKFLOW)
    projection = node_outputs["projection"]
    collision = node_outputs["collision"]

    # Every element footprint was projected and stored under a gen:proj_ key.
    assert len(projection.projected_geometries) == 22
    assert projection.errors == []
    assert all(
        key.startswith("gen:proj_") for key in projection.projected_geometries.values()
    )

    # The collision node received the dict's values as both sides and tested
    # the cartesian product of the projected footprints; every reported key is
    # a projected-geometry key.
    assert collision.collisions
    assert all(key.startswith("gen:proj_main_expr_") for key in collision.collisions)
    assert all(
        key_b.startswith("gen:proj_main_expr_")
        for keys in collision.collisions.values()
        for key_b in keys
    )
    total_pairs = sum(len(keys) for keys in collision.collisions.values())
    assert total_pairs > 0

    # Flat footprints are non-watertight, so boolean intersection fails and FCL
    # decides every colliding pair: reported without stored meshes. (This is the
    # solid-mode limitation the planned planar collision domain addresses.)
    assert collision.errors == []
    assert len(collision.intersection_meshes) == total_pairs
    assert all(value is None for value in collision.intersection_meshes.values())


def test_projection_planar_collision_end_to_end(tmp_path: Any) -> None:
    """The planar domain over the same graph: real 2D intersection meshes.

    All projected footprints are coplanar (each projection plane passes through
    the world origin), so every positively-overlapping pair gets a stored
    positive-area planar intersection mesh — the capability the solid domain
    lacks for flat geometry (see the test above). The measurement branch
    consumes the projection output unchanged.
    """
    node_outputs = _run_workflow(tmp_path, _PROJECTION_PLANAR_WORKFLOW)
    collision = node_outputs["collision"]
    measurement = node_outputs["measurement"]

    assert collision.errors == []
    assert collision.collisions
    assert all(key.startswith("gen:proj_main_expr_") for key in collision.collisions)
    assert all(
        key_b.startswith("gen:proj_main_expr_")
        for keys in collision.collisions.values()
        for key_b in keys
    )

    total_pairs = sum(len(keys) for keys in collision.collisions.values())
    assert total_pairs > 0
    assert len(collision.intersection_meshes) == total_pairs
    assert all(value is not None for value in collision.intersection_meshes.values())
    assert all(
        value.startswith("inter:planar_intersection_gen:proj_")
        for value in collision.intersection_meshes.values()
    )

    # Planar overlap implies surface contact, so the solid run's FCL decisions
    # are a superset: FCL also counts edge/point-touching footprints as
    # colliding, which the planar domain correctly reports as non-colliding.
    node_outputs_solid = _run_workflow(tmp_path, _PROJECTION_COLLISION_WORKFLOW)
    solid_pairs = sum(
        len(keys) for keys in node_outputs_solid["collision"].collisions.values()
    )
    assert total_pairs <= solid_pairs

    # The measurement branch still consumes the projection output unchanged.
    assert len(measurement.measurements) == 22
    assert all(
        item.value is not None and item.value > 0 for item in measurement.measurements
    )
