# Workflow E2E Test Cases

Every folder under this directory containing a `workflow.json` is automatically discovered and executed by `tests/test_workflows.py`—no Python code needed.

## Adding a new workflow test

1. Build and run your workflow in the web editor (`app/web`). Each run saves `workflow-<timestamp>.json` and `results-<timestamp>.json` in `app/web/.dev-files/`.
2. Create a folder here (flat like `my_check/` or grouped like `buildings/my_check/`).
3. Copy the workflow and its results directly from `app/web/.dev-files/`:
   - `workflow-<timestamp>.json` → `workflow.json`
   - `results-<timestamp>.json` → `expected.json`
4. Update `files[].path` in `workflow.json` to a relative path pointing to an existing IFC model in `tests/testdata/models/`:
   - Flat folder (`my_check/workflow.json`): `"../../models/buildings/..."`
   - Grouped folder (`buildings/my_check/workflow.json`): `"../../../models/buildings/..."`
   - Place small workflow-specific files (`.ifc`, `.ids`) next to `workflow.json` only when needed.

You can also generate `expected.json` directly from the CLI:

```bash
uv run rcc4all-runner run tests/testdata/workflows/my_check/workflow.json --output-dir /tmp/rcc4all-out > tests/testdata/workflows/my_check/expected.json
```

## How assertions work

- `expected.json` accepts either the web editor's `results-*.json` format (`{"success": true, "results": {...}}`) or raw `rcc4all-runner run` output (`{"<node_id>": {"type", "label", "result"}}`). Failed runs (`success: false` / non-zero `exitCode`) and empty/malformed files fail loudly.
- Every node in `expected.json` has its `type` (when present) and `result` checked; cosmetic `label` values are ignored. You can also trim `expected.json` down to a subset of nodes or fields (dicts use partial matching so backwards-compatible field additions don't break snapshots).
- Floats—and stringified floats such as `actual_value`—use a generous tolerance (`rel=1e-3`, `abs=1e-4`) so minor cross-platform rounding differences do not flake tests while real functional divergence fails. Integer counts remain exact.
- Run-specific fields (`output_path`, `report_path`, `element_guid`) are checked for key presence and null/non-empty string shape rather than exact paths or generated GUIDs.
- Generated output files (BCF, IFC, IDS reports) are redirected to a temporary directory during tests. Any `output_path`/`report_path` in a node result must exist, be non-empty, and stay inside that temporary output directory.
- `expected.json` is required for every case—a missing one fails loudly instead of degrading to a smoke test.
- Workflows containing model-mutating node types (`opening_surface_ifc_generator`) run without the shared session model cache so changes cannot leak into other cases.

## Running workflow tests

```bash
uv run pytest -m workflow              # run only workflow E2E tests
uv run pytest -k example_surface_area  # run a single workflow case
uv run pytest -m workflow -k validates # fast static validation of all workflows + expected.json
```
