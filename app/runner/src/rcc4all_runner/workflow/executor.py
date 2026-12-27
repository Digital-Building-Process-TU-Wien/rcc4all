"""Run a validated workflow against IFC files.

Owns everything that touches the outside world at run time: loading IFC
models, building the geometry cache, dispatching nodes in execution order,
and serialising results.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import ifcopenshell

from rcc4all_runner.nodes import ExecutionContext, NodeModel, dispatch
from rcc4all_runner.util.geometry import build_geometry_cache
from rcc4all_runner.workflow.bindings import resolve_input_bindings
from rcc4all_runner.workflow.loader import (
    prepare_workflow,
    require_definition,
)
from rcc4all_runner.workflow.model import ModelFile, WorkflowNode, describe_node


class ModelCache:
    """In-memory cache of opened IFC models and their base geometry caches.

    Intended for test suites that execute multiple workflows against the same
    IFC files so each model is parsed and tessellated only once per session.
    Each workflow run gets a fresh copy of the geometry cache dict because
    nodes add per-run ``gen:`` / ``inter:`` entries to it.
    """

    def __init__(self) -> None:
        self._entries: dict[tuple[Path, str], tuple[Any, dict[str, Any]]] = {}

    def get_or_load(self, resolved_path: Path, slug: str) -> tuple[Any, dict[str, Any]]:
        key = (resolved_path.resolve(), slug)
        cached = self._entries.get(key)
        if cached is not None:
            return cached
        model = ifcopenshell.open(str(resolved_path))  # pyright: ignore[reportUnknownMemberType]
        geometry = build_geometry_cache(model, slug=slug)
        entry = (model, geometry)
        self._entries[key] = entry
        return entry


def _resolve_ifc_path(workflow_path: Path, ifc_path: str) -> Path:
    candidate_path = Path(ifc_path)
    if candidate_path.is_absolute():
        return candidate_path

    return workflow_path.parent / candidate_path


async def execute_workflow_async(
    workflow_path: Path,
    *,
    output_dir: Path | None = None,
    model_cache: ModelCache | None = None,
) -> tuple[dict[str, NodeModel], dict[str, WorkflowNode]]:
    prepared = prepare_workflow(workflow_path)
    workflow = prepared.workflow
    node_lookup = prepared.node_lookup
    execution_order = prepared.execution_order

    models: dict[str, Any] = {}
    geometry_cache: dict[str, Any] = {}
    for model_file in workflow.files:
        resolved_path = _resolve_ifc_path(workflow_path, model_file.path)
        if model_cache is not None:
            model, base_geometry = model_cache.get_or_load(
                resolved_path, model_file.slug
            )
            models[model_file.slug] = model
            geometry_cache.update(base_geometry)
        else:
            model = ifcopenshell.open(str(resolved_path))  # pyright: ignore[reportUnknownMemberType]
            models[model_file.slug] = model
            geometry_cache.update(build_geometry_cache(model, slug=model_file.slug))
        if model_file.hash:
            _warn_on_hash_mismatch(model_file, resolved_path)

    node_outputs: dict[str, NodeModel] = {}

    for node_id in execution_order:
        workflow_node = node_lookup[node_id]
        definition = require_definition(workflow_node)

        if workflow_node.input_bindings and not definition.takes_inputs:
            raise ValueError(
                f"Node {describe_node(workflow_node)} does not accept input bindings."
            )

        settings_payload = workflow_node.settings
        input_payload = resolve_input_bindings(workflow_node, node_outputs)
        context = ExecutionContext(
            models=models,
            main_model_id="main",
            node_outputs=node_outputs,
            workflow_dir=workflow_path.parent,
            geometry_cache=geometry_cache,
            output_dir=output_dir or workflow_path.parent,
            node_id=node_id,
        )
        node_outputs[node_id] = await dispatch(
            workflow_node.type,
            settings_payload,
            inputs_payload=input_payload,
            context=context,
        )

    return node_outputs, node_lookup


def _warn_on_hash_mismatch(model_file: ModelFile, resolved_path: Path) -> None:
    """Non-fatal warning when an IFC file's content differs from its recorded hash.

    The hash is recorded by the web when a file is assigned to a slot as a bare
    SHA-256 hex digest. A mismatch signals the file on disk changed since
    assignment; the workflow still runs against the current file contents.
    """
    try:
        digest = hashlib.sha256(resolved_path.read_bytes()).hexdigest()
    except OSError:
        return
    if digest != model_file.hash:
        print(
            f"WARNING: IFC file '{model_file.slug}' hash does not match the "
            "workflow definition (file changed since it was assigned).",
            file=sys.stderr,
        )


def execute_workflow(
    workflow_path: Path,
    *,
    output_dir: Path | None = None,
    model_cache: ModelCache | None = None,
) -> tuple[dict[str, NodeModel], dict[str, WorkflowNode]]:
    return asyncio.run(
        execute_workflow_async(
            workflow_path,
            output_dir=output_dir,
            model_cache=model_cache,
        )
    )


def dump_results(
    node_outputs: dict[str, NodeModel], node_lookup: dict[str, WorkflowNode]
) -> str:
    return json.dumps(
        {
            node_id: {
                "label": workflow_node.get_label(),
                "type": workflow_node.type,
                "result": output.model_dump(mode="json"),
            }
            for node_id, output in node_outputs.items()
            if (workflow_node := node_lookup.get(node_id))
        },
        indent=2,
    )
