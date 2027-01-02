# RCC4All - Python Nodes

**Core IFC checking logic for RCC4All.**

## Overview

This package contains the Python-based node workflows and IFC checking logic for RCC4All. It provides a CLI interface designed to execute node-based workflows and return detailed checking results for building models.

## Minimal Node Layout

The runner uses a minimal function-based node structure under `src/rcc4all_runner/`:

```text
src/
   rcc4all_runner/
      main.py
      schemas.py
      inspect_models.py
      util/
      workflow/
      nodes/
         __init__.py
         base.py
         an_example_node/
            tests/
              test_an_example_node.py
            an_example_node.py
            README.en.md
            README.de.md
            SPEC.md
tests/ <-- integration tests / multiple nodes / workflows
   testdata/
      demo.json
      test.ifc
      models/
      workflows/ <-- auto-discovered workflow E2E test cases (see workflows/README.md)
```

- `base.py` defines the shared Pydantic base model (`NodeModel`), the `@node()` decorator, and the dispatcher.
- `nodes/__init__.py` explicitly imports every node so its `@node()` decorator registers it.
- Each node is a plain function with optional typed `settings`, `inputs`, and `context` parameters, and one typed result model.
- Each node provides concise user-facing `README.en.md` and `README.de.md` files (with YAML frontmatter `title`, `description`, optional `categories`) for `export-schema`, referring to localized UI labels rather than Python variable names.
- Technical internals (algorithms, tolerances, cache key formats, edge cases, error taxonomy, and JSON contracts) live in an English-only `SPEC.md` alongside the node and are not exported to the web UI.
- `ifc_element_filter` filters IFC elements by entity type, predefined type, and property set values; it is the element source of the graph.
- `concat_string` joins a string list that the workflow resolves before the node is called.

## Implementation Philosophy

The runtime layer stays intentionally small:

- The function signature is the source of truth.
- Pydantic validates inputs and outputs and generates JSON schema.
- The decorator only registers the function and records its models.
- Human-facing documentation such as titles, descriptions, and translations can live outside Python code.

This keeps the execution layer stable while making node metadata easier to manage separately.

The workflow engine resolves `node_id.field_name` references centrally; nodes do not look up upstream outputs themselves.


## Features

- **IFC Processing**: Direct parsing and checking of IFC models.
- **Node Workflows**: Workflow execution built around registered Python functions.
- **CLI Tooling**: Command-line calls for executing workflows with inputs and outputs.

## Tech Stack

- **[uv](https://github.com/astral-sh/uv)**: Python package installer and resolver.
- **[Ruff](https://docs.astral.sh/ruff/)**: Python linter and formatter.
- **[Pyright](https://github.com/microsoft/pyright)**: Static type checker.
- **[IfcOpenShell](http://ifcopenshell.org/)**: Open-source IFC toolkit and geometry engine.

## Getting Started

### Prerequisites

Ensure you have `uv` installed on your system for dependency management.

### Installation

1. Navigate to the project directory:
   ```bash
   cd app/runner
   ```

2. Install the project dependencies:
   ```bash
   uv sync
   ```

### Linting and Code Formatting

```bash
uv run ruff check           # lint
uv run ruff format          # format (auto-fix)
uv run ruff format --check  # verify formatting is applied
uv run pyright              # type checking
```

Run everything (lint, format, type check, tests) with:

```bash
uv run ruff check && uv run ruff format --check && uv run pyright && uv run pytest
```

Ruff's settings (line length, target version) live in the `[tool.ruff]` section of `pyproject.toml`.

### Example Node

```python
from pydantic import Field

from rcc4all_runner.nodes import ExecutionContext, node
from rcc4all_runner.nodes.base import NodeModel
from rcc4all_runner.util.references import iter_resolved_elements


class EvaluateSettings(NodeModel):
   allow_missing: bool = Field(default=True)


class EvaluateInputs(NodeModel):
   express_ids: list[str] = Field(default=[])


class EvaluateResult(NodeModel):
   object_names: list[str | None] = Field(default=[])


@node()
async def evaluate(
   settings: EvaluateSettings,
   inputs: EvaluateInputs,
   context: ExecutionContext,
) -> EvaluateResult:
   object_names = []

   for element, model in iter_resolved_elements(
      inputs.express_ids,
      context,
      node="evaluate",
   ):
      try:
         entity = model.by_id(element.express_id)
      except RuntimeError:
         entity = None
      object_name = None if entity is None else getattr(entity, "Name", None)
      if object_name is None and not settings.allow_missing:
         raise ValueError(f"Could not resolve a name for {element.reference}.")

      object_names.append(object_name)

   return EvaluateResult(object_names=object_names)
```

The decorator derives the external contract directly from the type hints:

- `settings` (optional) must be a Pydantic model when provided.
- `inputs` (optional) must be a Pydantic model when provided.
- The return type must be a Pydantic model.
- The runner may inject an optional `ExecutionContext` as the final parameter for access to runtime services such as the IFC models and geometry cache.

### Dispatcher Example

```python
from rcc4all_runner.nodes import dispatch

result = await dispatch(
   "evaluate",
   {"allow_missing": True},
   inputs_payload={"express_ids": ["main:expr:12", "main:expr:34", "main:expr:56"]},
   context=context,
)

print(result.object_names)
```

### Demo Workflow

The minimal runnable prototype lives in `tests/testdata/demo.json` and currently wires:

- `ifc_element_filter -> concat_string`

The demo fixture expects `test.ifc` in the same directory. Run or validate it with:

```bash
uv run rcc4all-runner run tests/testdata/demo.json      # or omit `run`
uv run rcc4all-runner validate tests/testdata/demo.json # static validation only
```

To export the per-node and workflow JSON Schemas into a target directory (defaults to `../../shared/schemas`, writing `index.json`, `workflow.schema.json`, and `nodes/<name>.schema.json`):

```bash
uv run rcc4all-runner export-schema
uv run rcc4all-runner export-schema path/to/schemas-dir
```

Before opening any IFC file, the runner runs static validation across the workflow:

- validates `files` slots and slugs (requiring the reserved `main` slot)
- validates and expands nested subworkflows recursively
- verifies edge endpoints, unique node IDs, registered node types, required `input_bindings`, and port-type assignability
- detects cycles and derives topological execution order from edges and `input_bindings`
- resolves `input_bindings` references like `filter.express_ids`, executes the registered functions, and prints their outputs as JSON (`{ label, type, result }`)

Each node uses a `settings` object plus an optional `input_bindings` object. `settings` is validated against the node's settings model, and the resolved binding payload is validated against the node's inputs model.

## Current multi-model contract

Multi-model workflows use these contracts:

- Workflows list assigned IFC models in `files`; the main file uses the slug `main`.
- A File Input node selects one of those models with `settings.slug`.
- IFC node inputs use qualified references such as `main:expr:123`.
- Bind `ifc_element_filter.express_ids` before passing references to downstream IFC consumers. A bound empty list remains empty and does not trigger whole-model scanning.

## Geometry Testing

Test IFC models live in `tests/testdata/models/`, grouped by category folder (e.g. `rail/`). Each committed model is discovered automatically — no registration needed. Use `large_models/` for big or local-only models; the folder is tracked via `.gitkeep` but its contents are ignored by git.

To tessellate every model and export OBJ inspection artifacts:

```bash
uv run rcc4all-runner inspect-models
```

For each model this writes a combined `<model>_all.obj` and a `report.json` (mesh/element stats) under `tests/artifacts/<model>/`. Filter by category or name:

```bash
uv run rcc4all-runner inspect-models --category rail
uv run rcc4all-runner inspect-models --pattern simple_railway
```

To export a single element of a specific model as its own OBJ, combine the name filter with its express ID (custom directories can also be passed via `--models-root` and `--artifacts-root`):

```bash
uv run rcc4all-runner inspect-models --pattern simple_railway --express-id 252
```

The command exits non-zero if any model fails to process, doubling as a batch sanity check. Headless/assertable checks live in `tests/test_*.py` and run with `uv run pytest`.

## VS Code Setup

To use the python virtual environment in VS Code:

1. Open the Command Palette with `Ctrl+Shift+P` (Windows/Linux) or `Cmd+Shift+P` (macOS).
2. Run `Python: Select Interpreter`.
3. Choose the interpreter from the `runner` workspace.
4. Select the Python executable from `./.venv/...`.

Install recommended extensions, should be a popup.