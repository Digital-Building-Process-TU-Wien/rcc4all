"""Shared check-result schema for the BCF output feature.

These types are the single source of truth for a checking node's slim,
structured output: ``HarmonizedCheckResult`` (one property/tilt check outcome)
and ``HarmonizedElement`` (one checked element with its list of checks).

Consuming checking nodes alias them so their result carries the exact same
shape, allowing ``bcf_output`` to turn failures from LOI-Check,
Tilt-of-Components, Pipe Port Flow Check or Comparison into BCF topics
without caring which node produced the data:

- ``loi_check``: ``PropertyCheckResult = HarmonizedCheckResult``,
  ``ComparisonElement = HarmonizedElement``.
- ``tilt_of_components``: ``TiltCheck = HarmonizedCheckResult``,
  ``TiltsElement = HarmonizedElement``.
- ``pipe_port_flow_check``: ``PortFlowCheck = HarmonizedCheckResult``,
  ``PortFlowElement = HarmonizedElement``.
- ``comparison``: ``ComparisonCheckResult = HarmonizedCheckResult``,
  ``ComparisonElement = HarmonizedElement``.

Owned by the BCF-output feature and therefore kept in this folder. It depends
only on ``base`` / ``pydantic`` (no ``bcf-client``), so the producer nodes that
import it stay free of the BCF dependency.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from rcc4all_runner.nodes.base import NodeModel


class HarmonizedCheckResult(NodeModel):
    key: str = Field(
        title="Key",
        description="Stable identifier for this check (e.g. a property key or 'surface_0').",
    )
    check_parameter: str = Field(
        title="Check parameter",
        description="The parameter being checked (e.g. the property name, or 'angle').",
    )
    expected_value: str | float | bool | int | None = Field(
        default=None,
        title="Expected value",
        description=(
            "Expected value as a string, number or boolean (empty for is_true / "
            "is_false and range checks). Values stay typed here; the bcf_output "
            "node formats them into display strings when rendering topics."
        ),
    )
    actual_value: str | float | bool | int | None = Field(
        default=None,
        title="Actual value",
        description=(
            "Measured/read value as a string, number or boolean, or empty if the "
            "value is missing. Values stay typed here; the bcf_output node "
            "formats them into display strings when rendering topics."
        ),
    )
    unit: str = Field(
        default="",
        title="Unit",
        description="Measurement unit of the compared value, or empty when unknown.",
    )
    missing: bool = Field(
        default=False,
        title="Missing",
        description="True when the value is not present / could not be measured.",
    )
    passed: bool = Field(
        title="Passed",
        description="Whether the check passed.",
    )
    value_state: Literal["present", "empty", "missing"] | None = Field(
        default=None,
        title="Value state",
        description=(
            "Whether the checked property exists with a non-empty value, exists "
            "but is empty, or is missing. None for checks that are not property reads."
        ),
    )
    expected_value_condition: str = Field(
        default="",
        title="Expected value condition",
        description="The comparison operator that was applied (empty for checks with none).",
    )
    expected_value_min: str = Field(
        default="",
        title="Expected value min",
        description="Lower barrier used for numeric range checks, or empty for single-value checks.",
    )
    expected_value_max: str = Field(
        default="",
        title="Expected value max",
        description="Upper barrier used for numeric range checks, or empty for single-value checks.",
    )


class HarmonizedElement(NodeModel):
    express_ids: list[str] = Field(
        title="Express IDs",
        description=(
            "The element reference(s) this element carries. Usually a single raw "
            "reference (`<slug>:expr:<id>`, an `inter:intersection_...` helper key, "
            "or a `_`-joined distance pair) that bcf_output expands into IFC member "
            "objects for viewpoints."
        ),
    )
    class_name: str = Field(
        title="Class name",
        description="IFC entity class (e.g. IFCWALL) or 'unknown' for missing entities.",
    )
    element_name: str = Field(
        default="",
        title="Element name",
        description="Human-readable IFC element name (Name attribute), when available.",
    )
    storey_name: str = Field(
        default="",
        title="Storey name",
        description="Containing building storey name, when available.",
    )
    failed: bool = Field(
        title="Failed",
        description="True if at least one check on this element failed.",
    )
    checks: list[HarmonizedCheckResult] = Field(
        default=[],
        title="Checks",
        description="List of check results for this element.",
    )


__all__ = ["HarmonizedCheckResult", "HarmonizedElement"]
