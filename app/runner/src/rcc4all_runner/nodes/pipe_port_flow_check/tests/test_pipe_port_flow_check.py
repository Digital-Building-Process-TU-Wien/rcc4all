from __future__ import annotations

import asyncio
from typing import Any, cast

import ifcopenshell

from conftest import main_ref as _ref
from rcc4all_runner.nodes.base import ExecutionContext
from rcc4all_runner.nodes.pipe_port_flow_check.pipe_port_flow_check import (
    PipePortFlowCheckInputs,
    PipePortFlowCheckResult,
    PipePortFlowCheckSettings,
    pipe_port_flow_check,
)

_global_id_counter = 0


def _global_id(prefix: str = "0") -> str:
    global _global_id_counter
    _global_id_counter += 1
    return f"{prefix}{_global_id_counter:019d}"[:20]


def _model() -> ifcopenshell.file:
    return ifcopenshell.file(schema="IFC4")


def _placement(model: ifcopenshell.file, z: float) -> Any:
    axis = model.create_entity("IfcDirection", DirectionRatios=[0.0, 0.0, 1.0])
    reference_direction = model.create_entity(
        "IfcDirection", DirectionRatios=[1.0, 0.0, 0.0]
    )
    axis2_placement = model.create_entity(
        "IfcAxis2Placement3D",
        Location=model.create_entity("IfcCartesianPoint", Coordinates=[0.0, 0.0, z]),
        Axis=axis,
        RefDirection=reference_direction,
    )
    return model.create_entity(
        "IfcLocalPlacement",
        PlacementRelTo=None,
        RelativePlacement=axis2_placement,
    )


def _add_element(
    model: ifcopenshell.file,
    *,
    entity_type: str = "IfcPipeSegment",
    ports: list[tuple[str, float | None]],
) -> Any:
    element = model.create_entity(
        entity_type,
        GlobalId=_global_id(),
        OwnerHistory=None,
        Name="element",
        Description=None,
        ObjectType="Abgasrohr",
        ObjectPlacement=_placement(model, 0.0),
        Representation=None,
        Tag=None,
        PredefinedType="RIGIDSEGMENT" if entity_type == "IfcPipeSegment" else "BEND",
    )

    port_entities = []
    for flow_direction, elevation in ports:
        port_entities.append(
            model.create_entity(
                "IfcDistributionPort",
                GlobalId=_global_id("1"),
                OwnerHistory=None,
                Name=flow_direction,
                Description=None,
                ObjectPlacement=None
                if elevation is None
                else _placement(model, elevation),
                Representation=None,
                FlowDirection=flow_direction,
                PredefinedType=None,
                SystemType=None,
            )
        )

    if port_entities:
        model.create_entity(
            "IfcRelNests",
            GlobalId=_global_id("2"),
            OwnerHistory=None,
            Name=None,
            Description=None,
            RelatingObject=element,
            RelatedObjects=port_entities,
        )
    return element


def _run(
    model: ifcopenshell.file,
    express_ids: list[int],
    settings: PipePortFlowCheckSettings | None = None,
) -> PipePortFlowCheckResult:
    context = ExecutionContext(ifc_model=cast(Any, model), node_outputs={})
    return asyncio.run(
        pipe_port_flow_check(
            settings or PipePortFlowCheckSettings(),
            PipePortFlowCheckInputs(express_ids=[_ref(id) for id in express_ids]),
            context,
        )
    )


def test_rising_flow_passes_when_source_is_higher() -> None:
    model = _model()
    element = _add_element(model, ports=[("SINK", 0.0), ("SOURCE", 1.0)])

    result = _run(model, [element.id()])
    check = result.elements[0].checks[0]
    ports = {
        port.FlowDirection: port.id() for port in element.IsNestedBy[0].RelatedObjects
    }

    assert result.summary_element_count == 1
    assert result.summary_passed_count == 1
    assert result.summary_failed_count == 0
    assert result.summary_check_count == 1
    assert result.elements[0].express_ids == [_ref(element.id())]
    assert result.elements[0].class_name == "IfcPipeSegment"
    assert result.elements[0].failed is False
    assert check.key == f"sink_{ports['SINK']}_source_{ports['SOURCE']}"
    assert check.check_parameter == "elevation difference"
    assert check.expected_value == "SOURCE more than 0 m above SINK"
    assert check.actual_value == "1.0"
    assert check.unit == "m"
    assert check.missing is False
    assert check.passed is True


def test_rising_flow_fails_when_source_is_lower() -> None:
    model = _model()
    element = _add_element(model, ports=[("SINK", 1.0), ("SOURCE", 0.0)])

    result = _run(model, [element.id()])
    check = result.elements[0].checks[0]

    assert result.summary_failed_count == 1
    assert result.failed_express_ids == [_ref(element.id())]
    assert check.actual_value == "-1.0"
    assert check.passed is False


def test_falling_flow_passes_when_source_is_lower() -> None:
    model = _model()
    element = _add_element(model, ports=[("SINK", 1.0), ("SOURCE", 0.0)])

    result = _run(
        model,
        [element.id()],
        PipePortFlowCheckSettings(flow_direction="falling"),
    )
    check = result.elements[0].checks[0]

    assert result.summary_passed_count == 1
    assert check.expected_value == "SOURCE more than 0 m below SINK"
    assert check.actual_value == "-1.0"
    assert check.passed is True


def test_horizontal_pair_fails_for_both_directions() -> None:
    model = _model()
    rising_element = _add_element(model, ports=[("SINK", 0.0), ("SOURCE", 0.0)])
    falling_element = _add_element(model, ports=[("SINK", 0.0), ("SOURCE", 0.0)])

    rising = _run(model, [rising_element.id()])
    falling = _run(
        model,
        [falling_element.id()],
        PipePortFlowCheckSettings(flow_direction="falling"),
    )

    assert rising.elements[0].checks[0].actual_value == "0.0"
    assert rising.elements[0].failed is True
    assert falling.elements[0].checks[0].actual_value == "0.0"
    assert falling.elements[0].failed is True


def test_zero_elevation_difference_never_passes() -> None:
    model = _model()
    boundary_element = _add_element(model, ports=[("SINK", 0.0), ("SOURCE", 0.0)])
    beyond_element = _add_element(model, ports=[("SINK", 0.0), ("SOURCE", 0.1)])

    result = _run(
        model,
        [boundary_element.id(), beyond_element.id()],
    )

    assert [check.passed for check in result.elements[0].checks] == [False]
    assert [check.passed for check in result.elements[1].checks] == [True]
    assert result.summary_passed_count == 1
    assert result.summary_failed_count == 1


def test_all_source_sink_pairs_are_checked() -> None:
    model = _model()
    passing_element = _add_element(
        model,
        ports=[("SINK", 0.0), ("SINK", 0.5), ("SOURCE", 1.0)],
    )
    failing_element = _add_element(
        model,
        ports=[("SINK", 0.0), ("SINK", 0.5), ("SOURCE", 0.2)],
    )

    result = _run(model, [passing_element.id(), failing_element.id()])

    assert result.summary_check_count == 4
    assert len(result.elements[0].checks) == 2
    assert all(check.passed for check in result.elements[0].checks)
    assert len(result.elements[1].checks) == 2
    assert [check.passed for check in result.elements[1].checks] == [True, False]
    assert result.elements[1].failed is True


def test_non_source_sink_ports_are_ignored() -> None:
    model = _model()
    element = _add_element(
        model,
        ports=[
            ("SINK", 0.0),
            ("SOURCE", 1.0),
            ("NOTDEFINED", None),
            ("SOURCEANDSINK", None),
        ],
    )

    result = _run(model, [element.id()])

    assert result.summary_check_count == 1
    assert result.elements[0].failed is False


def test_ports_connected_via_ifc_rel_connects_port_to_element_are_supported() -> None:
    model = _model()
    element = model.create_entity(
        "IfcPipeFitting",
        GlobalId=_global_id(),
        OwnerHistory=None,
        Name="bend",
        Description=None,
        ObjectType="Abgasrohr",
        ObjectPlacement=_placement(model, 0.0),
        Representation=None,
        Tag=None,
        PredefinedType="BEND",
    )
    ports = [
        model.create_entity(
            "IfcDistributionPort",
            GlobalId=_global_id("1"),
            OwnerHistory=None,
            Name=flow_direction,
            Description=None,
            ObjectPlacement=_placement(model, elevation),
            Representation=None,
            FlowDirection=flow_direction,
            PredefinedType=None,
            SystemType=None,
        )
        for flow_direction, elevation in [("SINK", 0.0), ("SOURCE", 1.0)]
    ]
    for port in ports:
        model.create_entity(
            "IfcRelConnectsPortToElement",
            GlobalId=_global_id("2"),
            OwnerHistory=None,
            Name=None,
            Description=None,
            RelatingPort=port,
            RelatedElement=element,
        )

    result = _run(model, [element.id()])

    assert result.elements[0].class_name == "IfcPipeFitting"
    assert result.summary_check_count == 1
    assert result.elements[0].failed is False


def test_missing_port_placement_is_unmeasurable() -> None:
    model = _model()
    element = _add_element(model, ports=[("SINK", 0.0), ("SOURCE", None)])

    result = _run(model, [element.id()])
    check = result.elements[0].checks[0]

    assert result.summary_failed_count == 1
    assert result.elements[0].failed is True
    assert check.key == "flow"
    assert check.actual_value == "unmeasurable"
    assert check.missing is True
    assert check.passed is False


def test_missing_ports_are_unmeasurable() -> None:
    model = _model()
    element = _add_element(model, ports=[])

    result = _run(model, [element.id()])

    assert result.summary_failed_count == 1
    assert result.elements[0].checks[0].actual_value == "unmeasurable"


def test_unknown_entity_is_unmeasurable() -> None:
    model = _model()

    result = _run(model, [999])

    assert result.summary_element_count == 1
    assert result.summary_failed_count == 1
    assert result.elements[0].class_name == "unknown"
    assert result.elements[0].checks[0].actual_value == "unmeasurable"


def test_empty_input_produces_empty_result() -> None:
    result = _run(_model(), [])

    assert result.summary_element_count == 0
    assert result.summary_passed_count == 0
    assert result.summary_failed_count == 0
    assert result.summary_check_count == 0
    assert result.elements == []
    assert result.passed_express_ids == []
    assert result.failed_express_ids == []
