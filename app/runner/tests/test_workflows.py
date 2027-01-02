"""Data-driven end-to-end tests for predefined workflows.

Every ``workflow.json`` under ``tests/testdata/workflows/`` is auto-discovered
and both statically validated and executed end to end. See
``tests/testdata/workflows/README.md`` for how to add a new workflow case.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from rcc4all_runner.nodes import NodeModel
from rcc4all_runner.workflow import ModelCache, execute_workflow, load_workflow

WORKFLOWS_ROOT = Path(__file__).parent / "testdata" / "workflows"

# Generous numeric tolerances so minor cross-platform tessellation / floating-
# point rounding drift never flakes CI while real functional divergence fails.
FLOAT_REL_TOL = 1e-3
FLOAT_ABS_TOL = 1e-4

# Result fields whose exact string value varies per run or host machine
# (absolute temp paths, timestamps, freshly generated IFC GlobalIds). We still
# verify key presence and null/non-empty string shape so output-schema changes
# are caught.
VOLATILE_STRING_KEYS = frozenset({"output_path", "report_path", "element_guid"})

# Result fields naming files written into the run's output directory. Beyond
# the volatile-string shape check, the harness asserts these files actually
# exist, are non-empty, and stayed inside the output directory.
SIDE_EFFECT_FILE_KEYS = frozenset({"output_path", "report_path"})

# Node types that build derived IFC models from the shared context models.
# They run without the session-scoped ModelCache so any future in-place model
# mutation cannot leak into other workflow cases sharing the cached model.
MUTATING_NODE_TYPES = frozenset({"opening_surface_ifc_generator"})

_EMBEDDED_FLOAT_RE = re.compile(
    r"(?<![A-Za-z0-9_.])[+-]?\d+\.\d+(?:[eE][+-]?\d+)?(?![A-Za-z0-9_.])"
)

pytestmark = pytest.mark.workflow


class ExpectedNodeEntry(NodeModel):
    """One node entry from ``rcc4all-runner run`` or web ``results-*.json``."""

    type: str | None = None
    label: str | None = None
    result: dict[str, Any]


class WebResultsEnvelope(NodeModel):
    """Top-level envelope written by the web editor to ``results-*.json``."""

    success: bool = True
    results: dict[str, ExpectedNodeEntry]
    stderr: str | None = None
    parseError: str | None = None
    exitCode: int | None = None


@dataclass(frozen=True)
class WorkflowCase:
    id: str
    workflow_path: Path
    expected_path: Path


def _discover_workflow_cases() -> list[WorkflowCase]:
    if not WORKFLOWS_ROOT.exists():
        return []

    cases: list[WorkflowCase] = []
    for workflow_path in sorted(WORKFLOWS_ROOT.rglob("workflow.json")):
        case_id = workflow_path.parent.relative_to(WORKFLOWS_ROOT).as_posix()
        cases.append(
            WorkflowCase(
                id=case_id,
                workflow_path=workflow_path,
                expected_path=workflow_path.parent / "expected.json",
            )
        )
    return cases


def load_case_expected(case: WorkflowCase) -> dict[str, ExpectedNodeEntry]:
    """Load a case's ``expected.json``; every workflow case must have one."""
    if not case.expected_path.exists():
        raise AssertionError(
            f"{case.id}: missing expected.json at {case.expected_path}. "
            "Every workflow case requires one so it asserts node results "
            "instead of degrading to a smoke test. Generate it with:\n"
            f"  uv run rcc4all-runner run {case.workflow_path} "
            f"--output-dir /tmp/rcc4all-out > {case.expected_path}"
        )
    return load_expected_results(case.expected_path)


def uses_shared_model_cache(node_types: Iterable[str]) -> bool:
    """Whether a workflow may reuse the session-shared cached IFC models."""
    return MUTATING_NODE_TYPES.isdisjoint(node_types)


def case_uses_shared_model_cache(case: WorkflowCase) -> bool:
    raw: Any = json.loads(case.workflow_path.read_text(encoding="utf-8-sig"))
    node_types = {
        str(node.get("type"))
        for node in raw.get("nodes", [])
        if isinstance(node, dict) and node.get("type") is not None
    }
    return uses_shared_model_cache(node_types)


def load_expected_results(expected_path: Path) -> dict[str, ExpectedNodeEntry]:
    """Parse and validate an ``expected.json`` file.

    Accepts either:
    - Web editor ``results-*.json`` copied directly from ``app/web/.dev-files/``
      (``{"success": true, "results": {"<node_id>": {"type", "label", "result"}}}``).
    - CLI ``rcc4all-runner run`` output
      (``{"<node_id>": {"type", "label", "result"}}``).
    """
    raw: Any = json.loads(expected_path.read_text(encoding="utf-8-sig"))
    if not isinstance(raw, dict):
        raise ValueError(
            f"{expected_path}: expected a JSON object, got {type(raw).__name__}"
        )

    is_web_envelope = (
        "success" in raw
        or "exitCode" in raw
        or "parseError" in raw
        or (
            "results" in raw
            and not (isinstance(raw["results"], dict) and "result" in raw["results"])
        )
    )

    if is_web_envelope:
        envelope = WebResultsEnvelope.model_validate(raw)
        if not envelope.success:
            raise ValueError(
                f"{expected_path}: recorded from a failed run (success=false)"
            )
        if envelope.parseError is not None:
            raise ValueError(
                f"{expected_path}: recorded with parseError={envelope.parseError!r}"
            )
        if envelope.exitCode not in (None, 0):
            raise ValueError(
                f"{expected_path}: recorded from a failed run "
                f"(exitCode={envelope.exitCode})"
            )
        entries = envelope.results
    else:
        entries = {
            str(node_id): ExpectedNodeEntry.model_validate(entry)
            for node_id, entry in raw.items()
        }

    if not entries:
        raise ValueError(f"{expected_path}: contains no node results to assert")

    return entries


def _assert_volatile_string(actual: Any, expected: Any, path: str) -> None:
    if expected is None:
        assert actual is None, f"{path}: expected None, got {actual!r}"
        return
    if isinstance(expected, str):
        assert isinstance(actual, str), (
            f"{path}: expected str, got {type(actual).__name__} ({actual!r})"
        )
        if expected:
            assert actual != "", f"{path}: expected non-empty string, got ''"
        else:
            assert actual == "", f"{path}: expected empty string, got {actual!r}"
        return
    assert_matches(actual, expected, path)


def _strings_match_with_float_tolerance(actual: str, expected: str) -> bool:
    """Compare strings exactly except for embedded decimal floats (e.g. BCF text)."""
    actual_parts = _EMBEDDED_FLOAT_RE.split(actual)
    expected_parts = _EMBEDDED_FLOAT_RE.split(expected)
    if actual_parts != expected_parts:
        return False

    actual_nums = _EMBEDDED_FLOAT_RE.findall(actual)
    expected_nums = _EMBEDDED_FLOAT_RE.findall(expected)
    if not actual_nums or len(actual_nums) != len(expected_nums):
        return False

    for actual_token, expected_token in zip(actual_nums, expected_nums, strict=True):
        actual_float = float(actual_token)
        expected_float = float(expected_token)
        if not (math.isfinite(actual_float) and math.isfinite(expected_float)):
            return False
        if not math.isclose(
            actual_float,
            expected_float,
            rel_tol=FLOAT_REL_TOL,
            abs_tol=FLOAT_ABS_TOL,
        ):
            return False
    return True


def assert_matches(actual: Any, expected: Any, path: str) -> None:
    """Recursively assert ``actual`` matches ``expected`` (partial match for dicts)."""
    if isinstance(expected, dict):
        assert isinstance(actual, dict), (
            f"{path}: expected dict, got {type(actual).__name__}"
        )
        for key, expected_val in expected.items():
            assert key in actual, (
                f"{path}: missing key '{key}' (available: {sorted(actual)})"
            )
            child_path = f"{path}.{key}"
            if key in VOLATILE_STRING_KEYS:
                _assert_volatile_string(actual[key], expected_val, child_path)
            else:
                assert_matches(actual[key], expected_val, child_path)
        return

    if isinstance(expected, list):
        assert isinstance(actual, list), (
            f"{path}: expected list, got {type(actual).__name__}"
        )
        assert len(actual) == len(expected), (
            f"{path}: expected list of length {len(expected)}, got {len(actual)}"
        )
        for index, (actual_item, expected_item) in enumerate(
            zip(actual, expected, strict=True)
        ):
            assert_matches(actual_item, expected_item, f"{path}[{index}]")
        return

    if isinstance(expected, bool) or isinstance(actual, bool):
        assert (
            isinstance(actual, bool)
            and isinstance(expected, bool)
            and (actual is expected)
        ), f"{path}: expected {expected!r}, got {actual!r}"
        return

    if isinstance(expected, (int, float)):
        assert isinstance(actual, (int, float)), (
            f"{path}: expected number {expected!r}, "
            f"got {type(actual).__name__} ({actual!r})"
        )
        if isinstance(expected, int) and isinstance(actual, int):
            assert actual == expected, f"{path}: {actual!r} != {expected!r}"
            return
        assert actual == pytest.approx(
            expected, rel=FLOAT_REL_TOL, abs=FLOAT_ABS_TOL
        ), (
            f"{path}: {actual!r} != {expected!r} "
            f"(rel={FLOAT_REL_TOL}, abs={FLOAT_ABS_TOL})"
        )
        return

    if isinstance(expected, str) and isinstance(actual, str):
        if actual == expected or _strings_match_with_float_tolerance(actual, expected):
            return
        assert actual == expected, f"{path}: {actual!r} != {expected!r}"
        return

    assert actual == expected, f"{path}: {actual!r} != {expected!r}"


def _collect_side_effect_paths(value: Any, collected: list[str]) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if key in SIDE_EFFECT_FILE_KEYS and isinstance(item, str) and item:
                collected.append(item)
            _collect_side_effect_paths(item, collected)
    elif isinstance(value, list):
        for item in value:
            _collect_side_effect_paths(item, collected)


def assert_side_effect_files_exist(actual: Any, output_dir: Path) -> None:
    """Assert written output/report files exist, are non-empty, and stay in ``output_dir``."""
    collected: list[str] = []
    _collect_side_effect_paths(actual, collected)
    resolved_output_dir = output_dir.resolve()
    for path_str in collected:
        path = Path(path_str)
        assert path.is_file(), f"side-effect file does not exist: {path_str}"
        assert path.stat().st_size > 0, f"side-effect file is empty: {path_str}"
        assert path.resolve().is_relative_to(resolved_output_dir), (
            f"side-effect file escaped the output directory: {path_str} "
            f"(output_dir={resolved_output_dir})"
        )


_CASE_PARAMS = [pytest.param(c, id=c.id) for c in _discover_workflow_cases()]


@pytest.fixture(scope="session")
def workflow_model_cache() -> ModelCache:
    return ModelCache()


@pytest.mark.parametrize("case", _CASE_PARAMS)
def test_workflow_validates(case: WorkflowCase) -> None:
    load_workflow(case.workflow_path)
    load_case_expected(case)


@pytest.mark.parametrize("case", _CASE_PARAMS)
def test_workflow_executes(
    case: WorkflowCase,
    tmp_path: Path,
    workflow_model_cache: ModelCache,
) -> None:
    expected_entries = load_case_expected(case)

    node_outputs, node_lookup = execute_workflow(
        case.workflow_path,
        output_dir=tmp_path,
        # Cases with model-mutating node types get freshly opened models.
        model_cache=workflow_model_cache
        if case_uses_shared_model_cache(case)
        else None,
    )

    for node_output in node_outputs.values():
        assert_side_effect_files_exist(node_output.model_dump(mode="json"), tmp_path)

    for node_id, expected_entry in expected_entries.items():
        assert node_id in node_outputs, (
            f"Expected node '{node_id}' not found in workflow outputs "
            f"(available: {sorted(node_outputs)})"
        )
        if expected_entry.type is not None:
            actual_type = node_lookup[node_id].type
            assert actual_type == expected_entry.type, (
                f"{node_id}: expected node type {expected_entry.type!r}, "
                f"got {actual_type!r}"
            )
        actual = node_outputs[node_id].model_dump(mode="json")
        assert_matches(actual, expected_entry.result, node_id)
