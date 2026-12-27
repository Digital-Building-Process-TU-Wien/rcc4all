"""Unit tests for the workflow E2E test harness helpers and CLI options."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from rcc4all_runner.main import build_parser
from rcc4all_runner.workflow import ModelCache, execute_workflow
from tests.test_workflows import (
    WorkflowCase,
    assert_matches,
    assert_side_effect_files_exist,
    load_case_expected,
    load_expected_results,
    uses_shared_model_cache,
)


def _write_json(path: Path, payload: Any) -> Path:
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


class TestLoadExpectedResults:
    def test_loads_web_results_envelope(self, tmp_path: Path) -> None:
        expected_path = _write_json(
            tmp_path / "expected.json",
            {
                "success": True,
                "results": {
                    "abc123": {
                        "label": "My Filter",
                        "type": "ifc_element_filter",
                        "result": {"express_ids": ["main:expr:1"]},
                    }
                },
                "parseError": None,
                "exitCode": 0,
            },
        )
        entries = load_expected_results(expected_path)
        assert list(entries) == ["abc123"]
        assert entries["abc123"].type == "ifc_element_filter"
        assert entries["abc123"].result == {"express_ids": ["main:expr:1"]}

    def test_loads_cli_dump_results_format(self, tmp_path: Path) -> None:
        expected_path = _write_json(
            tmp_path / "expected.json",
            {
                "check": {
                    "label": "comparison",
                    "type": "comparison",
                    "result": {"summary_passed_count": 3},
                }
            },
        )
        entries = load_expected_results(expected_path)
        assert list(entries) == ["check"]
        assert entries["check"].result == {"summary_passed_count": 3}

    def test_rejects_failed_web_run(self, tmp_path: Path) -> None:
        expected_path = _write_json(
            tmp_path / "expected.json",
            {
                "success": False,
                "results": {
                    "n1": {"label": "x", "type": "t", "result": {"a": 1}},
                },
                "exitCode": 1,
            },
        )
        with pytest.raises(ValueError, match="failed run"):
            load_expected_results(expected_path)

    def test_rejects_nonzero_exit_code(self, tmp_path: Path) -> None:
        expected_path = _write_json(
            tmp_path / "expected.json",
            {
                "success": True,
                "results": {
                    "n1": {"label": "x", "type": "t", "result": {"a": 1}},
                },
                "exitCode": 2,
            },
        )
        with pytest.raises(ValueError, match="exitCode=2"):
            load_expected_results(expected_path)

    def test_rejects_parse_error(self, tmp_path: Path) -> None:
        expected_path = _write_json(
            tmp_path / "expected.json",
            {
                "success": True,
                "results": {
                    "n1": {"label": "x", "type": "t", "result": {"a": 1}},
                },
                "parseError": "Unexpected token",
                "exitCode": 0,
            },
        )
        with pytest.raises(ValueError, match="parseError"):
            load_expected_results(expected_path)

    def test_rejects_empty_results(self, tmp_path: Path) -> None:
        for payload in ({}, {"success": True, "results": {}, "exitCode": 0}):
            expected_path = _write_json(tmp_path / "expected.json", payload)
            with pytest.raises(ValueError, match="no node results"):
                load_expected_results(expected_path)

    def test_rejects_unknown_envelope_keys_instead_of_silently_passing(
        self, tmp_path: Path
    ) -> None:
        expected_path = _write_json(
            tmp_path / "expected.json",
            {"nodes": {"check": {"summary_passed_count": 3}}},
        )
        with pytest.raises(ValidationError):
            load_expected_results(expected_path)

    def test_rejects_non_object_root(self, tmp_path: Path) -> None:
        expected_path = _write_json(tmp_path / "expected.json", [1, 2, 3])
        with pytest.raises(ValueError, match="JSON object"):
            load_expected_results(expected_path)


class TestAssertMatches:
    def test_partial_dict_allows_extra_actual_keys_and_catches_missing(self) -> None:
        assert_matches({"a": 1, "extra": "ok"}, {"a": 1}, "node")
        with pytest.raises(AssertionError, match="available: \\['extra'\\]"):
            assert_matches({"extra": "ok"}, {"a": 1}, "node")

    def test_bool_does_not_match_int_or_float(self) -> None:
        for actual, expected in ((True, 1), (1, True), (True, 1.0), (False, 0)):
            with pytest.raises(AssertionError):
                assert_matches(actual, expected, "flag")
        assert_matches(True, True, "flag")
        assert_matches(False, False, "flag")

    def test_int_requires_exact_match_while_floats_allow_minor_rounding(self) -> None:
        assert_matches(22, 22, "count")
        with pytest.raises(AssertionError):
            assert_matches(21, 22, "count")

        # Minor cross-platform rounding and near-zero noise pass
        assert_matches(0.0547010489, 0.0547010500, "area")
        assert_matches(1.9999999, 2, "area")
        assert_matches(2, 1.9999999, "area")
        assert_matches(1e-7, 0.0, "near_zero")

        # Actual divergence fails
        with pytest.raises(AssertionError):
            assert_matches(0.5, 1.0, "area")

    def test_stringified_floats_tolerate_minor_rounding_only(self) -> None:
        assert_matches("0.0547010489924965", "0.05470104899249651", "actual_value")
        with pytest.raises(AssertionError):
            assert_matches("0.0547", "0.9500", "actual_value")

        # Embedded floats in formatted strings (e.g. BCF topic descriptions)
        assert_matches(
            "Element #948 failed because value for component_height is 1.0383334454356401 (expected >= 1.2)",
            "Element #948 failed because value for component_height is 1.0383334454356397 (expected >= 1.2)",
            "description",
        )
        with pytest.raises(AssertionError):
            assert_matches(
                "Element #948 failed because value for component_height is 1.5000 (expected >= 1.2)",
                "Element #948 failed because value for component_height is 1.0383 (expected >= 1.2)",
                "description",
            )
        with pytest.raises(AssertionError):
            assert_matches(
                "Element #949 failed because value for component_height is 1.0383 (expected >= 1.2)",
                "Element #948 failed because value for component_height is 1.0383 (expected >= 1.2)",
                "description",
            )

        # Non-float strings, codes, and dotted identifiers still require exact match
        with pytest.raises(AssertionError):
            assert_matches("001", "1", "code")
        with pytest.raises(AssertionError):
            assert_matches("F90", "F30", "fire_rating")
        with pytest.raises(AssertionError):
            assert_matches("A.1.2", "A.1.3", "space_code")

    def test_volatile_string_keys_check_presence_and_type_not_value(self) -> None:
        assert_matches(
            {
                "output_path": "/tmp/pytest-1/out-20261221.bcf",
                "report_path": None,
                "elements": [{"element_guid": "3abcDEF_new_random_id"}],
            },
            {
                "output_path": "C:\\Users\\dev\\.dev-files\\out-20260921.bcf",
                "report_path": None,
                "elements": [{"element_guid": "0oldGUID_from_web_run"}],
            },
            "node",
        )

        # Missing volatile key still fails (shape breakage)
        with pytest.raises(AssertionError, match="missing key 'output_path'"):
            assert_matches({}, {"output_path": "a.bcf"}, "node")

        # Null vs non-null mismatch still fails
        with pytest.raises(AssertionError, match="expected str"):
            assert_matches({"report_path": None}, {"report_path": "r.html"}, "node")
        with pytest.raises(AssertionError, match="expected None"):
            assert_matches({"report_path": "r.html"}, {"report_path": None}, "node")


class TestCaseGuards:
    def test_missing_expected_json_fails_loudly(self, tmp_path: Path) -> None:
        case = WorkflowCase(
            id="demo",
            workflow_path=tmp_path / "workflow.json",
            expected_path=tmp_path / "expected.json",
        )
        with pytest.raises(AssertionError, match=r"missing expected\.json"):
            load_case_expected(case)

    def test_mutating_node_types_skip_the_shared_model_cache(self) -> None:
        assert uses_shared_model_cache(["measurement", "comparison"])
        assert uses_shared_model_cache([])
        assert not uses_shared_model_cache(
            ["opening_surface", "opening_surface_ifc_generator"]
        )

    def test_side_effect_files_must_exist_be_nonempty_and_stay_in_output_dir(
        self, tmp_path: Path
    ) -> None:
        written = tmp_path / "out.bcf"
        written.write_bytes(b"bcf")
        assert_side_effect_files_exist(
            {"output_path": str(written), "report_path": None}, tmp_path
        )
        # Nested occurrences are collected too.
        assert_side_effect_files_exist(
            {"elements": [{"output_path": str(written)}]}, tmp_path
        )

        with pytest.raises(AssertionError, match="does not exist"):
            assert_side_effect_files_exist(
                {"output_path": str(tmp_path / "missing.bcf")}, tmp_path
            )

        empty = tmp_path / "empty.bcf"
        empty.write_bytes(b"")
        with pytest.raises(AssertionError, match="empty"):
            assert_side_effect_files_exist({"output_path": str(empty)}, tmp_path)

        outside = tmp_path.parent / "outside.bcf"
        outside.write_bytes(b"bcf")
        try:
            with pytest.raises(AssertionError, match="escaped"):
                assert_side_effect_files_exist({"output_path": str(outside)}, tmp_path)
        finally:
            outside.unlink(missing_ok=True)


def test_model_cache_reuses_loaded_model_without_leaking_generated_keys(
    tmp_path: Path,
) -> None:
    workflow_path = (
        Path(__file__).parent
        / "testdata"
        / "workflows"
        / "example_surface_area"
        / "workflow.json"
    )
    ifc_path = Path(__file__).parent / "testdata" / "test.ifc"
    cache = ModelCache()

    outputs_1, _ = execute_workflow(
        workflow_path, output_dir=tmp_path / "run1", model_cache=cache
    )
    cached_model, cached_geom = cache.get_or_load(ifc_path, "main")
    initial_geom_keys = set(cached_geom)
    assert not any(k.startswith("gen:") for k in initial_geom_keys)

    outputs_2, _ = execute_workflow(
        workflow_path, output_dir=tmp_path / "run2", model_cache=cache
    )
    reloaded_model, reloaded_geom = cache.get_or_load(ifc_path, "main")
    assert reloaded_model is cached_model
    assert set(reloaded_geom) == initial_geom_keys
    assert outputs_1["check"].model_dump(mode="json") == outputs_2["check"].model_dump(
        mode="json"
    )


def test_cli_run_accepts_output_dir(tmp_path: Path) -> None:
    parser = build_parser()
    args = parser.parse_args(["run", "workflow.json", "--output-dir", str(tmp_path)])
    assert args.command == "run"
    assert args.workflow == "workflow.json"
    assert args.output_dir == tmp_path
