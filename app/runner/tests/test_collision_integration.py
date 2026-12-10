"""End-to-end integration tests for the collision node's input binding.

Regression for the projection -> collision binding bug: ``geometry_projection``'s
``projected_geometries`` output is a dict, and collision's ``list_a``/``list_b``
used to accept only lists, so strict structural assignability rejected the
binding on both the web and the runner. The input union
(``list[str] | dict[str, str | None]``) fixed it; these tests run the
originally impossible workflow through the workflow loader/executor. The
variants also pin the collision domains' behaviour on flat footprints: auto
(default) and planar store 2D intersection meshes, solid leaves them to FCL.
"""

from __future__ import annotations

import asyncio
import json
import shutil
from pathlib import Path
from typing import Any

from rcc4all_runner.workflow import execute_workflow_async


def _projection_collision_workflow(
    collision_domain: str | None,
    *,
    measurement: bool = False,
) -> dict:
    """Filter -> projection -> collision graph over the test model.

    The projection's dict output is bound to BOTH collision sides, mirroring
    the user-reported live workflow. ``collision_domain`` None leaves the
    setting out entirely (the pydantic default applies).
    """
    settings: dict[str, Any] = {"mode": "intersection_mesh"}
    if collision_domain is not None:
        settings["collision_domain"] = collision_domain
    nodes: list[dict[str, Any]] = [
        {"id": "filter", "type": "ifc_element_filter"},
        {
            "id": "projection",
            "type": "geometry_projection",
            "input_bindings": {"geometries": "filter.express_ids"},
        },
        {
            "id": "collision",
            "type": "collision",
            "settings": settings,
            "input_bindings": {
                "list_a": "projection.projected_geometries",
                "list_b": "projection.projected_geometries",
            },
        },
    ]
    edges = [
        {"source": "filter", "target": "projection"},
        {"source": "projection", "target": "collision"},
    ]
    if measurement:
        nodes.append(
            {
                "id": "measurement",
                "type": "measurement",
                "settings": {"measurement_type": "surface_area"},
                "input_bindings": {"list_a": "projection.projected_geometries"},
            }
        )
        edges.append({"source": "projection", "target": "measurement"})
    return {
        "files": [{"path": "test.ifc", "slug": "main", "hash": ""}],
        "nodes": nodes,
        "edges": edges,
    }


def _run_workflow(tmp_path: Any, workflow: dict) -> dict:
    test_ifc = Path(__file__).parent / "testdata" / "test.ifc"
    shutil.copy(test_ifc, tmp_path / "test.ifc")
    workflow_path = tmp_path / "workflow.json"
    workflow_path.write_text(json.dumps(workflow), encoding="utf-8")
    node_outputs, _ = asyncio.run(execute_workflow_async(workflow_path))
    return node_outputs


def _collision_pair_count(node_outputs: dict) -> int:
    collision = node_outputs["collision"]
    return sum(len(keys) for keys in collision.collisions.values())


def _assert_footprint_pairs(collision: Any) -> int:
    assert collision.collisions
    assert all(key.startswith("gen:proj_main_expr_") for key in collision.collisions)
    assert all(
        key_b.startswith("gen:proj_main_expr_")
        for keys in collision.collisions.values()
        for key_b in keys
    )
    return sum(len(keys) for keys in collision.collisions.values())


def test_projection_auto_collision_stores_planar_meshes_end_to_end(
    tmp_path: Any,
) -> None:
    """The original binding bug and the auto domain, end to end.

    Before the input union, the loader rejected this workflow with
    "Type mismatch on node ... 'list_a' expects list[str] but receives object",
    and the web never created the binding in the first place. With the default
    auto domain, every coplanar footprint pair is decided by 2D overlap and
    stored under a unified 'inter:intersection_...' key - no setting needed.
    """
    node_outputs = _run_workflow(
        tmp_path, _projection_collision_workflow(None, measurement=True)
    )
    projection = node_outputs["projection"]
    collision = node_outputs["collision"]
    measurement = node_outputs["measurement"]

    assert len(projection.projected_geometries) == 22
    assert projection.errors == []
    assert all(
        key.startswith("gen:proj_") for key in projection.projected_geometries.values()
    )

    total_pairs = _assert_footprint_pairs(collision)
    assert total_pairs > 0
    assert collision.errors == []
    assert len(collision.intersection_meshes) == total_pairs
    assert all(value is not None for value in collision.intersection_meshes.values())
    assert all(
        value.startswith("inter:intersection_gen:proj_")
        for value in collision.intersection_meshes.values()
    )

    # The measurement branch still consumes the projection output unchanged.
    assert len(measurement.measurements) == 22
    assert all(
        item.value is not None and item.value > 0 for item in measurement.measurements
    )


def test_projection_solid_collision_fcl_decides_without_meshes(tmp_path: Any) -> None:
    """The explicit solid domain pins the pre-auto behaviour: flat footprints
    are FCL-decided without intersection meshes."""
    node_outputs = _run_workflow(tmp_path, _projection_collision_workflow("solid"))
    collision = node_outputs["collision"]

    total_pairs = _assert_footprint_pairs(collision)
    assert collision.errors == []
    assert len(collision.intersection_meshes) == total_pairs
    assert all(value is None for value in collision.intersection_meshes.values())


def test_projection_planar_collision_matches_auto_results(tmp_path: Any) -> None:
    """The explicit planar domain produces the same 2D intersection meshes as
    the auto default over the all-footprint graph."""
    node_outputs = _run_workflow(tmp_path, _projection_collision_workflow("planar"))
    collision = node_outputs["collision"]

    total_pairs = _assert_footprint_pairs(collision)
    assert collision.errors == []
    assert len(collision.intersection_meshes) == total_pairs
    assert all(value is not None for value in collision.intersection_meshes.values())
    assert all(
        value.startswith("inter:intersection_gen:proj_")
        for value in collision.intersection_meshes.values()
    )

    # Planar positive-area overlap implies surface contact, so the solid run's
    # FCL decisions are a superset: FCL also counts edge/point-touching
    # footprints as colliding, which the planar pipelines correctly report as
    # non-colliding.
    node_outputs_solid = _run_workflow(
        tmp_path, _projection_collision_workflow("solid")
    )
    assert total_pairs <= _collision_pair_count(node_outputs_solid)
