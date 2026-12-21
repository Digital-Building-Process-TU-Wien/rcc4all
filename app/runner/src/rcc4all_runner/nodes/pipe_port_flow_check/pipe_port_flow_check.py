from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal

from ifcopenshell.util.placement import get_local_placement
from pydantic import Field

from rcc4all_runner.nodes.base import ExecutionContext, NodeModel, node
from rcc4all_runner.nodes.bcf_output.harmonized import (
    HarmonizedCheckResult,
    HarmonizedElement,
)
from rcc4all_runner.util.references import iter_resolved_elements

FlowDirection = Literal["rising", "falling"]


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
        description="Number of checked elements whose port pairs all passed.",
    )
    summary_failed_count: int = Field(
        title="Failed count",
        description="Number of checked elements with at least one failed port pair.",
    )
    summary_check_count: int = Field(
        title="Check count",
        description="Total number of SOURCE/SINK pair checks across all elements.",
    )
    passed_express_ids: list[str] = Field(
        default=[],
        title="Passed express IDs",
        description="Qualified references of elements whose checks all passed.",
    )
    failed_express_ids: list[str] = Field(
        default=[],
        title="Failed express IDs",
        description="Qualified references of elements with at least one failed check.",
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

    for element, model in iter_resolved_elements(
        inputs.express_ids, context, node="pipe_port_flow_check"
    ):
        reference = element.reference
        try:
            entity = model.by_id(element.express_id)
        except RuntimeError:
            elements.append(_unmeasurable_element(reference, "unknown", settings))
            continue

        class_name = entity.is_a()
        ports = _collect_ports(entity)
        sources = _ports_with_direction(ports, "SOURCE")
        sinks = _ports_with_direction(ports, "SINK")
        if ports is None or not sources or not sinks:
            elements.append(_unmeasurable_element(reference, class_name, settings))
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


def _collect_ports(entity: Any) -> list[_Port] | None:
    """Collect SOURCE/SINK ports with usable placements.

    Ports attached via `IfcRelNests` or `IfcRelConnectsPortToElement` are both
    supported. Ports with another flow direction are ignored. Returns `None` when
    a participating SOURCE or SINK port has no usable world-space placement.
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
        elevation = _port_elevation(port)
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


def _port_elevation(port: Any) -> float | None:
    """World-space z coordinate of a port, or `None` when unavailable."""
    placement = getattr(port, "ObjectPlacement", None)
    if placement is None:
        return None
    try:
        elevation = float(get_local_placement(placement)[2, 3])
    except (AttributeError, RuntimeError, TypeError, ValueError):
        return None
    if not math.isfinite(elevation):
        return None
    return elevation


def _ports_with_direction(
    ports: list[_Port] | None, flow_direction: str
) -> list[_Port]:
    if ports is None:
        return []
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
            elevation_difference = source.elevation - sink.elevation
            if settings.flow_direction == "rising":
                passed = elevation_difference > 0
            else:
                passed = elevation_difference < 0
            checks.append(
                PortFlowCheck(
                    key=f"sink_{sink.express_id}_source_{source.express_id}",
                    check_parameter="elevation difference",
                    expected_value=expected_value,
                    actual_value=_format_elevation_difference(elevation_difference),
                    unit="m",
                    missing=False,
                    passed=passed,
                )
            )
    return checks


def _unmeasurable_element(
    reference: str, class_name: str, settings: PipePortFlowCheckSettings
) -> PortFlowElement:
    return PortFlowElement(
        express_ids=[reference],
        class_name=class_name,
        failed=True,
        checks=[_unmeasurable_check(settings)],
    )


def _unmeasurable_check(settings: PipePortFlowCheckSettings) -> PortFlowCheck:
    return PortFlowCheck(
        key="flow",
        check_parameter="elevation difference",
        expected_value=_expected_value(settings),
        actual_value="unmeasurable",
        unit="m",
        missing=True,
        passed=False,
    )


def _format_elevation_difference(elevation_difference: float) -> str:
    value = round(elevation_difference, 4)
    return str(0.0 if value == 0 else value)


def _expected_value(settings: PipePortFlowCheckSettings) -> str:
    if settings.flow_direction == "rising":
        return "SOURCE more than 0 m above SINK"
    return "SOURCE more than 0 m below SINK"
