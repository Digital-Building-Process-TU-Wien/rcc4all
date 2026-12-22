from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal

from ifcopenshell.util.placement import get_local_placement
from ifcopenshell.util.unit import calculate_unit_scale
from pydantic import Field

from rcc4all_runner.nodes.base import ExecutionContext, NodeModel, node
from rcc4all_runner.nodes.bcf_output.harmonized import (
    HarmonizedCheckResult,
    HarmonizedElement,
)
from rcc4all_runner.util.references import iter_resolved_elements

FlowDirection = Literal["rising", "falling"]
UnmeasurableReason = Literal["unknown_entity", "missing_ports", "missing_placement"]

_ELEVATION_PRECISION_DECIMALS = 4


class PipePortFlowCheckSettings(NodeModel):
    flow_direction: FlowDirection = Field(
        default="rising",
        title="Flow direction",
        description=(
            "'rising' requires the SOURCE port (flow exits) to be strictly above "
            "the SINK port (flow enters); 'falling' requires it strictly below. "
            "Equal elevations fail both directions."
        ),
    )


class PipePortFlowCheckInputs(NodeModel):
    express_ids: list[str] = Field(
        title="Express IDs",
        description=(
            "Qualified element references (`<slug>:expr:<id>`) to check. Bind "
            "tilt_of_components.passed_express_ids to check only slope-sufficient "
            "elements; an ifc_element_filter output can check all matching elements."
        ),
    )


# The result models are the harmonized check schema shared with other checking
# nodes. Keeping these aliases lets this node expose the same shape downstream
# consumers like bcf_output expect.
PortFlowCheck = HarmonizedCheckResult
PortFlowElement = HarmonizedElement


class PipePortFlowCheckResult(NodeModel):
    summary_element_count: int = Field(
        title="Element count",
        description="Number of elements processed.",
    )
    summary_passed_count: int = Field(
        title="Passed count",
        description="Number of elements whose checks all passed.",
    )
    summary_failed_count: int = Field(
        title="Failed count",
        description="Number of elements with at least one failed check, including unmeasurable elements.",
    )
    summary_check_count: int = Field(
        title="Check count",
        description="Total number of checks across all elements, including synthetic unmeasurable checks.",
    )
    passed_express_ids: list[str] = Field(
        default=[],
        title="Passed express IDs",
        description="Qualified references of elements whose checks all passed.",
    )
    failed_express_ids: list[str] = Field(
        default=[],
        title="Failed express IDs",
        description="Qualified references of elements with at least one failed check, including unmeasurable elements.",
    )
    elements: list[PortFlowElement] = Field(
        default=[],
        title="Elements",
        description="Ordered list of elements with their port flow checks.",
    )


@dataclass(frozen=True)
class _Port:
    """A participating SOURCE or SINK port with its world-space elevation."""

    express_id: int
    flow_direction: str
    elevation: float


@node()
async def pipe_port_flow_check(
    settings: PipePortFlowCheckSettings,
    inputs: PipePortFlowCheckInputs,
    context: ExecutionContext,
) -> PipePortFlowCheckResult:
    elements: list[PortFlowElement] = []
    length_scales: dict[int, float] = {}

    for element, model in iter_resolved_elements(
        inputs.express_ids, context, node="pipe_port_flow_check"
    ):
        reference = element.reference
        try:
            entity = model.by_id(element.express_id)
        except RuntimeError:
            elements.append(
                _unmeasurable_element(
                    reference, "unknown", "unknown_entity", settings
                )
            )
            continue

        class_name = entity.is_a()
        model_key = id(model)
        if model_key not in length_scales:
            length_scales[model_key] = _length_unit_scale(model)
        length_scale = length_scales[model_key]
        ports = _collect_ports(entity, length_scale)
        if ports is None:
            elements.append(
                _unmeasurable_element(
                    reference, class_name, "missing_placement", settings
                )
            )
            continue
        sources = _ports_with_direction(ports, "SOURCE")
        sinks = _ports_with_direction(ports, "SINK")
        if not sources or not sinks:
            elements.append(
                _unmeasurable_element(
                    reference, class_name, "missing_ports", settings
                )
            )
            continue

        checks = _pair_checks(settings, sources, sinks)
        elements.append(
            PortFlowElement(
                express_ids=[reference],
                class_name=class_name,
                failed=any(not check.passed for check in checks),
                checks=checks,
            )
        )

    checked = [element for element in elements if element.checks]
    passed_express_ids = [
        ref for element in checked if not element.failed for ref in element.express_ids
    ]
    failed_express_ids = [
        ref for element in checked if element.failed for ref in element.express_ids
    ]

    return PipePortFlowCheckResult(
        summary_element_count=len(elements),
        summary_passed_count=len(passed_express_ids),
        summary_failed_count=len(failed_express_ids),
        summary_check_count=sum(len(element.checks) for element in elements),
        passed_express_ids=passed_express_ids,
        failed_express_ids=failed_express_ids,
        elements=elements,
    )


def _length_unit_scale(model: Any) -> float:
    """Factor converting the model's length unit into metres.

    Falls back to `1.0` (metres) when the model's length unit cannot be
    determined.
    """
    try:
        scale = float(calculate_unit_scale(model))
    except Exception:
        return 1.0
    if not math.isfinite(scale) or scale <= 0:
        return 1.0
    return scale


def _collect_ports(entity: Any, length_scale: float) -> list[_Port] | None:
    """Collect SOURCE/SINK ports with usable placements.

    Ports attached via `IfcRelNests` or `IfcRelConnectsPortToElement` are both
    supported. Ports with another flow direction are ignored. Returns `None` when
    a participating SOURCE or SINK port has no usable world-space placement.
    Port elevations are converted into metres using `length_scale`.
    """
    candidates: list[Any] = []
    seen_ids: set[int] = set()

    for relation in getattr(entity, "IsNestedBy", None) or []:
        if relation.is_a() != "IfcRelNests":
            continue
        for port in relation.RelatedObjects or []:
            if port.is_a() == "IfcDistributionPort" and port.id() not in seen_ids:
                seen_ids.add(port.id())
                candidates.append(port)

    for relation in getattr(entity, "HasPorts", None) or []:
        port = getattr(relation, "RelatingPort", None)
        if (
            port is not None
            and port.is_a() == "IfcDistributionPort"
            and port.id() not in seen_ids
        ):
            seen_ids.add(port.id())
            candidates.append(port)

    ports: list[_Port] = []
    for port in candidates:
        flow_direction = getattr(port, "FlowDirection", None)
        if flow_direction not in ("SOURCE", "SINK"):
            continue
        elevation = _port_elevation(port, length_scale)
        if elevation is None:
            return None
        ports.append(
            _Port(
                express_id=port.id(),
                flow_direction=flow_direction,
                elevation=elevation,
            )
        )
    return ports


def _port_elevation(port: Any, length_scale: float) -> float | None:
    """World-space z coordinate of a port in metres, or `None` when unavailable."""
    placement = getattr(port, "ObjectPlacement", None)
    if placement is None:
        return None
    try:
        elevation = float(get_local_placement(placement)[2, 3]) * length_scale
    except (AttributeError, RuntimeError, TypeError, ValueError):
        return None
    if not math.isfinite(elevation):
        return None
    return elevation


def _ports_with_direction(ports: list[_Port], flow_direction: str) -> list[_Port]:
    return sorted(
        (port for port in ports if port.flow_direction == flow_direction),
        key=lambda port: port.express_id,
    )


def _pair_checks(
    settings: PipePortFlowCheckSettings,
    sources: list[_Port],
    sinks: list[_Port],
) -> list[PortFlowCheck]:
    """Check every SOURCE/SINK pair against the configured flow direction."""
    expected_value = _expected_value(settings)
    checks: list[PortFlowCheck] = []
    for sink in sinks:
        for source in sources:
            # Compare the reported (rounded) value so that pass/fail always
            # matches the displayed actual value; differences below half a
            # rounding step round to 0.0 and fail both directions.
            elevation_difference = _normalize_difference(
                source.elevation - sink.elevation
            )
            if settings.flow_direction == "rising":
                passed = elevation_difference > 0
            else:
                passed = elevation_difference < 0
            checks.append(
                PortFlowCheck(
                    key=f"sink_{sink.express_id}_source_{source.express_id}",
                    check_parameter="elevation difference",
                    expected_value=expected_value,
                    actual_value=str(elevation_difference),
                    unit="m",
                    missing=False,
                    passed=passed,
                )
            )
    return checks


def _unmeasurable_element(
    reference: str,
    class_name: str,
    reason: UnmeasurableReason,
    settings: PipePortFlowCheckSettings,
) -> PortFlowElement:
    return PortFlowElement(
        express_ids=[reference],
        class_name=class_name,
        failed=True,
        checks=[_unmeasurable_check(settings, reason)],
    )


def _unmeasurable_check(
    settings: PipePortFlowCheckSettings, reason: UnmeasurableReason
) -> PortFlowCheck:
    return PortFlowCheck(
        key=f"flow_{reason}",
        check_parameter="elevation difference",
        expected_value=_expected_value(settings),
        actual_value="unmeasurable",
        unit="m",
        missing=True,
        passed=False,
    )


def _normalize_difference(elevation_difference: float) -> float:
    """Round an elevation difference to the reported precision (0.1 mm)."""
    rounded = round(elevation_difference, _ELEVATION_PRECISION_DECIMALS)
    return 0.0 if rounded == 0 else rounded


def _expected_value(settings: PipePortFlowCheckSettings) -> str:
    if settings.flow_direction == "rising":
        return "SOURCE more than 0 m above SINK"
    return "SOURCE more than 0 m below SINK"
