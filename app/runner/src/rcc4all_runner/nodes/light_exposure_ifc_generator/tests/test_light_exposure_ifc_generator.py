from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import ifcopenshell
import pytest

from rcc4all_runner.inspect_models import MODELS_ROOT
from rcc4all_runner.nodes.base import ExecutionContext
from rcc4all_runner.nodes.bcf_output.harmonized import HarmonizedCheckResult
from rcc4all_runner.nodes.light_exposure._models import (
    LightExposureOpening,
    LightExposureResult,
    LightExposureSpace,
)
from rcc4all_runner.nodes.light_exposure.light_exposure import (
    LightExposureInputs,
    LightExposureSettings,
    light_exposure,
)
from rcc4all_runner.nodes.light_exposure_ifc_generator.light_exposure_ifc_generator import (
    LightExposureIfcGeneratorInputs,
    LightExposureIfcGeneratorResult,
    LightExposureIfcGeneratorSettings,
    light_exposure_ifc_generator,
)
from rcc4all_runner.nodes.opening_surface.opening_surface import (
    OpeningSurfaceInputs,
    OpeningSurfaceSettings,
    opening_surface,
)
from rcc4all_runner.util.geometry import build_geometry_cache

_REAL_MODEL = MODELS_ROOT / "specific" / "Testmodell-LightExposureSmall.ifc"


def _run(
    settings: LightExposureIfcGeneratorSettings,
    inputs: LightExposureIfcGeneratorInputs,
    context: ExecutionContext,
) -> LightExposureIfcGeneratorResult:
    return asyncio.run(light_exposure_ifc_generator(settings, inputs, context))


@pytest.fixture(scope="module")
def real_context(tmp_path_factory: pytest.TempPathFactory) -> ExecutionContext:
    model = ifcopenshell.open(str(_REAL_MODEL))
    return ExecutionContext(
        ifc_model=cast(Any, model),
        node_outputs={},
        geometry_cache=build_geometry_cache(model),
        output_dir=tmp_path_factory.mktemp("out"),
    )


def _host_refs(model: Any, *types: str) -> list[str]:
    return [
        f"main:expr:{entity.id()}"
        for entity_type in types
        for entity in model.by_type(entity_type)
    ]


@dataclass
class _RealExposure:
    """The light_exposure run feeding the generator: openings plus rooms."""

    openings: list[LightExposureOpening]
    spaces: list[LightExposureSpace]


@pytest.fixture(scope="module")
def real_exposure(real_context: ExecutionContext) -> _RealExposure:
    """Run the real opening_surface → light_exposure pipeline for the export."""
    model = cast(Any, real_context.ifc_model)
    hosts = _host_refs(model, "IfcWall", "IfcSlab", "IfcRoof")
    spaces = _host_refs(model, "IfcSpace")
    surfaces = asyncio.run(
        opening_surface(
            OpeningSurfaceSettings(output_type="caps", space_surface="opposite"),
            OpeningSurfaceInputs(express_ids=hosts, space_express_ids=spaces),
            real_context,
        )
    )
    result: LightExposureResult = asyncio.run(
        light_exposure(
            LightExposureSettings(overhang_bonus_enabled=False),
            LightExposureInputs(openings=surfaces.openings, obstacles=hosts),
            real_context,
        )
    )
    return _RealExposure(openings=result.openings, spaces=result.elements)


def _run_real(
    real_context: ExecutionContext,
    exposure: _RealExposure,
) -> LightExposureIfcGeneratorResult:
    return _run(
        LightExposureIfcGeneratorSettings(output_filename="result.ifc"),
        LightExposureIfcGeneratorInputs(
            openings=exposure.openings, spaces=exposure.spaces
        ),
        real_context,
    )


def _open(path: str) -> Any:
    return ifcopenshell.open(path)


def _property_sets(entity: Any) -> dict[str, Any]:
    """The entity's property sets and quantity sets by name."""
    definitions = [rel.RelatingPropertyDefinition for rel in entity.IsDefinedBy or ()]
    return {definition.Name: definition for definition in definitions}


def _properties(definition: Any) -> dict[str, Any]:
    return {prop.Name: prop for prop in definition.HasProperties or ()}


def _check(space: LightExposureSpace, key: str) -> HarmonizedCheckResult | None:
    """The room's check entry with ``key``, or None."""
    return next((check for check in space.checks if check.key == key), None)


def _value(space: LightExposureSpace, key: str) -> Any | None:
    """The room's check ``actual_value`` for ``key`` (typed), or None."""
    check = _check(space, key)
    return check.actual_value if check is not None else None


def _expected(space: LightExposureSpace, key: str) -> Any | None:
    """The room's check ``expected_value`` for ``key`` (typed), or None."""
    check = _check(space, key)
    return check.expected_value if check is not None else None


def _names(space: LightExposureSpace) -> list[str]:
    """The room's split ``space_names`` value, or an empty list."""
    value = _value(space, "space_names")
    return value.split("; ") if isinstance(value, str) and value else []


def _is_wintergarden(space: LightExposureSpace) -> bool:
    """The room's ``is_wintergarden`` flag, or False when absent."""
    return bool(_value(space, "is_wintergarden"))


def test_real_model_generates_prism_and_area_proxies(
    real_context: ExecutionContext, real_exposure: _RealExposure
) -> None:
    result = _run_real(real_context, real_exposure)

    assert Path(result.output_path).exists()
    # 16 openings * (clear + light prisms) + 15 exposed areas (1 fully
    # shadowed) + 5 sight slabs (the used openings with a planar slab).
    assert result.element_count == 52
    assert len(result.elements) == 53
    error_parts = {
        (element.opening_ref, element.part)
        for element in result.elements
        if element.error is not None
    }
    assert error_parts == {("main:expr:2041", "exposed_area")}
    assert all(
        element.error is None
        for element in result.elements
        if element.part != "exposed_area"
    )


def test_real_model_prisms_are_spatial_zones_and_areas_are_proxies(
    real_context: ExecutionContext, real_exposure: _RealExposure
) -> None:
    result = _run_real(real_context, real_exposure)
    model = _open(result.output_path)

    # The two prisms per opening plus the sight slabs are IfcSpatialZones
    # with PredefinedType LIGHTING.
    zones = model.by_type("IfcSpatialZone")
    assert len(zones) == 37
    assert all(zone.PredefinedType == "LIGHTING" for zone in zones)
    zone_types = {zone.ObjectType for zone in zones}
    assert "ClearViewPrism" in zone_types
    assert "PlanarClearViewSlab" in zone_types
    assert any(type_.startswith("LightIncidencePrism_") for type_ in zone_types)

    # The reduced exposed area is a plain element proxy.
    proxies = model.by_type("IfcBuildingElementProxy")
    assert len(proxies) == 15
    assert {proxy.ObjectType for proxy in proxies} == {"ExposedArea"}

    for entity in [*zones, *proxies]:
        shape = entity.Representation
        assert shape is not None
        body = [
            rep
            for rep in shape.Representations
            if rep.RepresentationIdentifier == "Body"
        ]
        assert len(body) == 1
        assert body[0].RepresentationType == "Tessellation"
        assert all(item.is_a("IfcPolygonalFaceSet") for item in body[0].Items)


def test_real_model_has_coordinate_reference_system(
    real_context: ExecutionContext, real_exposure: _RealExposure
) -> None:
    """GRF003: a model with spatial entities must declare a CRS.

    The exported model replicates an IfcBuilding, so it must carry at least one
    IfcCoordinateReferenceSystem (here an IfcProjectedCRS) plus a matching
    IfcMapConversion.
    """
    result = _run_real(real_context, real_exposure)
    model = _open(result.output_path)

    assert len(model.by_type("IfcBuilding")) >= 1
    assert len(model.by_type("IfcCoordinateReferenceSystem")) >= 1
    assert len(model.by_type("IfcProjectedCRS")) == 1

    conversions = model.by_type("IfcMapConversion")
    assert len(conversions) == 1
    conversion = conversions[0]
    assert conversion.SourceCRS.is_a("IfcGeometricRepresentationContext")
    assert conversion.SourceCRS.ContextType == "Model"
    assert conversion.TargetCRS.is_a("IfcProjectedCRS")


def test_real_model_assigns_zdb_quantities(
    real_context: ExecutionContext, real_exposure: _RealExposure
) -> None:
    """The ZDB_LightEntryQuantities sets replace the old volume/area scheme."""
    result = _run_real(real_context, real_exposure)
    model = _open(result.output_path)

    # No volume quantities anywhere; the prisms lost their volume.
    assert model.by_type("IfcQuantityVolume") == []

    # Every quantity set is a ZDB_LightEntryQuantities set.
    quantity_sets = model.by_type("IfcElementQuantity")
    assert {quantity_set.Name for quantity_set in quantity_sets} == {
        "ZDB_LightEntryQuantities"
    }

    areas = model.by_type("IfcQuantityArea")
    lengths = model.by_type("IfcQuantityLength")
    # 15 light entry areas with LightEntryArea + OriginalArea; 32 prism and
    # 5 sight-slab lengths.
    assert {quantity.Name for quantity in areas} == {"LightEntryArea", "OriginalArea"}
    assert len(areas) == 30
    assert {quantity.Name for quantity in lengths} == {"Length"}
    assert len(lengths) == 37


def test_real_model_light_entry_areas_carry_zdb_properties(
    real_context: ExecutionContext, real_exposure: _RealExposure
) -> None:
    result = _run_real(real_context, real_exposure)
    model = _open(result.output_path)
    proxies = {proxy.Name: proxy for proxy in model.by_type("IfcBuildingElementProxy")}

    written = [
        (index, opening)
        for index, opening in enumerate(real_exposure.openings)
        if opening.exposed_geometry_key is not None
    ]
    assert len(written) == 15
    for index, opening in written:
        proxy = proxies[f"ExposedArea_{index}"]
        definitions = _property_sets(proxy)
        assert set(definitions) == {"ZDB_LightEntryData", "ZDB_LightEntryQuantities"}
        properties = _properties(definitions["ZDB_LightEntryData"])
        assert set(properties) == {
            "OverhangDistance",
            "RoomDepth",
            "LightEntryToFloorRatio",
            "LightEntryAreaPerRequiredRatio",
            "UsedForCheck",
        }
        assert properties["OverhangDistance"].NominalValue.wrappedValue == (
            pytest.approx(opening.overhang_distance or 0.0)
        )
        assert (
            properties["UsedForCheck"].NominalValue.wrappedValue
            is opening.used_for_check
        )
        assert properties["RoomDepth"].NominalValue.wrappedValue == (
            pytest.approx(opening.room_depth or 0.0)
        )
        assert properties["LightEntryToFloorRatio"].NominalValue.wrappedValue == (
            pytest.approx(opening.required_ratio or 0.0)
        )
        table = properties["LightEntryAreaPerRequiredRatio"]
        assert table.is_a("IfcPropertyTableValue")
        # Typed measure values, rounded to at most 4 decimals.
        assert all(
            value.is_a("IfcPositiveRatioMeasure") for value in table.DefiningValues
        )
        assert all(value.is_a("IfcAreaMeasure") for value in table.DefinedValues)
        assert [value.wrappedValue for value in table.DefiningValues] == [
            round(level.required_ratio, 4) for level in opening.levels
        ]
        assert [value.wrappedValue for value in table.DefinedValues] == [
            round(level.area, 4) for level in opening.levels
        ]

        quantities = {
            quantity.Name: quantity
            for quantity in definitions["ZDB_LightEntryQuantities"].Quantities
        }
        assert set(quantities) == {"LightEntryArea", "OriginalArea"}
        assert quantities["LightEntryArea"].AreaValue == pytest.approx(
            opening.exposed_area or 0.0
        )
        assert quantities["OriginalArea"].AreaValue == pytest.approx(
            opening.surface_area or 0.0
        )


def test_real_model_styles_used_light_entry_areas_yellow(
    real_context: ExecutionContext, real_exposure: _RealExposure
) -> None:
    result = _run_real(real_context, real_exposure)
    model = _open(result.output_path)

    written = [
        opening for opening in real_exposure.openings if opening.exposed_geometry_key
    ]
    # The export covers both flagged and unflagged light entry areas.
    assert any(opening.used_for_check for opening in written)
    assert any(not opening.used_for_check for opening in written)

    # One yellow surface style for the used light entry areas and one for the
    # passed sight slabs.
    styles = {style.Name: style for style in model.by_type("IfcSurfaceStyle")}
    assert set(styles) == {"UsedLightEntryArea", "UsedPlanarClearViewSlab"}
    yellow = styles["UsedLightEntryArea"]
    for name in styles.values():
        shading = name.Styles[0]
        assert shading.is_a("IfcSurfaceStyleShading")
        colour = shading.SurfaceColour
        assert (colour.Red, colour.Green, colour.Blue) == pytest.approx((1.0, 1.0, 0.0))

    styled_items = {styled.Item: styled for styled in model.by_type("IfcStyledItem")}
    proxies = {proxy.Name: proxy for proxy in model.by_type("IfcBuildingElementProxy")}
    for index, opening in enumerate(real_exposure.openings):
        proxy = proxies.get(f"ExposedArea_{index}")
        if proxy is None:
            continue
        items = proxy.Representation.Representations[0].Items
        for item in items:
            styled = styled_items.get(item)
            if opening.used_for_check:
                assert styled is not None
                assert yellow in styled.Styles
            else:
                assert styled is None

    # The prisms keep the default look (the sight slabs are checked separately).
    for zone in model.by_type("IfcSpatialZone"):
        if zone.Representation is None or zone.ObjectType == "PlanarClearViewSlab":
            continue
        for representation in zone.Representation.Representations:
            for item in representation.Items:
                assert item not in styled_items


def test_real_model_prisms_carry_zdb_properties(
    real_context: ExecutionContext, real_exposure: _RealExposure
) -> None:
    result = _run_real(real_context, real_exposure)
    model = _open(result.output_path)
    zones = {zone.Name: zone for zone in model.by_type("IfcSpatialZone")}

    for index, opening in enumerate(real_exposure.openings):
        angle_suffix = (
            f"_{round(opening.best_angle, 2)}deg"
            if opening.best_angle is not None
            else ""
        )
        for name, prism, horizontal in (
            (f"LightClearViewPrism_{index}", opening.clear_prism, 0.0),
            (
                f"LightIncidencePrism_{index}{angle_suffix}",
                opening.light_prism,
                opening.best_angle,
            ),
        ):
            zone = zones[name]
            definitions = _property_sets(zone)
            assert set(definitions) == {
                "ZDB_LightEntryData",
                "ZDB_LightEntryQuantities",
            }
            properties = _properties(definitions["ZDB_LightEntryData"])
            assert set(properties) == {"VerticalAngle", "HorizontalAngle"}
            assert prism is not None
            assert properties["VerticalAngle"].NominalValue.wrappedValue == (
                pytest.approx(prism.vertical_angle or 0.0)
            )
            assert properties["HorizontalAngle"].NominalValue.wrappedValue == (
                pytest.approx(horizontal or 0.0)
            )
            quantities = {
                quantity.Name: quantity
                for quantity in definitions["ZDB_LightEntryQuantities"].Quantities
            }
            assert set(quantities) == {"Length"}
            assert quantities["Length"].LengthValue == pytest.approx(
                prism.length or 0.0
            )


def test_real_model_sight_slabs_carry_zdb_data(
    real_context: ExecutionContext, real_exposure: _RealExposure
) -> None:
    result = _run_real(real_context, real_exposure)
    model = _open(result.output_path)
    slabs = {
        zone.Name: zone
        for zone in model.by_type("IfcSpatialZone")
        if zone.ObjectType == "PlanarClearViewSlab"
    }

    written = [
        opening
        for opening in real_exposure.openings
        if opening.used_for_check and opening.planar_prism_key is not None
    ]
    # Room 1160 contributes 1432 (obstructed) + 1442 (passed); room 2258
    # contributes 1853 + 1871 (both passed) + 2069 (obstructed) — three
    # passed and two obstructed sight bands in total.
    assert len(written) == 5
    assert sum(opening.planar_clear_view == "passed" for opening in written) == 3
    assert sum(opening.planar_clear_view == "obstructed" for opening in written) == 2
    for index, opening in enumerate(real_exposure.openings):
        slab = slabs.get(f"PlanarClearViewSlab_{index}")
        if not (opening.used_for_check and opening.planar_prism_key is not None):
            assert slab is None
            continue
        definitions = _property_sets(slab)
        assert set(definitions) == {"ZDB_LightEntryData", "ZDB_LightEntryQuantities"}
        properties = _properties(definitions["ZDB_LightEntryData"])
        assert set(properties) == {"HeightAboveFloor", "ProvidesClearView"}
        assert properties["HeightAboveFloor"].NominalValue.wrappedValue == (
            pytest.approx(opening.planar_slab_height or 0.0)
        )
        assert properties["ProvidesClearView"].NominalValue.wrappedValue is (
            opening.planar_clear_view == "passed"
        )
        quantities = {
            quantity.Name: quantity
            for quantity in definitions["ZDB_LightEntryQuantities"].Quantities
        }
        assert set(quantities) == {"Length"}
        assert quantities["Length"].LengthValue == pytest.approx(
            opening.planar_slab_length or 0.0
        )


def test_real_model_styles_passed_sight_slabs_yellow(
    real_context: ExecutionContext, real_exposure: _RealExposure
) -> None:
    result = _run_real(real_context, real_exposure)
    model = _open(result.output_path)
    slabs = {
        zone.Name: zone
        for zone in model.by_type("IfcSpatialZone")
        if zone.ObjectType == "PlanarClearViewSlab"
    }
    styles = {style.Name: style for style in model.by_type("IfcSurfaceStyle")}
    slab_yellow = styles["UsedPlanarClearViewSlab"]
    styled_items = {styled.Item: styled for styled in model.by_type("IfcStyledItem")}

    for index, opening in enumerate(real_exposure.openings):
        slab = slabs.get(f"PlanarClearViewSlab_{index}")
        if slab is None:
            continue
        items = slab.Representation.Representations[0].Items
        if opening.planar_clear_view == "passed":
            for item in items:
                styled = styled_items[item]
                assert styled is not None
                assert slab_yellow in styled.Styles
        else:
            for item in items:
                assert item not in styled_items


def test_real_model_groups_rooms_with_all_parts(
    real_context: ExecutionContext, real_exposure: _RealExposure
) -> None:
    result = _run_real(real_context, real_exposure)
    model = _open(result.output_path)

    groups = model.by_type("IfcGroup")
    assert len(groups) == 2
    assert result.group_count == 2
    assert sum(group.member_count for group in result.groups) == result.element_count

    group_by_guid = {str(group.GlobalId): group for group in groups}
    for group_result in result.groups:
        space = next(
            space
            for space in real_exposure.spaces
            if space.express_ids == group_result.space_refs
        )
        group = group_by_guid[group_result.group_guid]
        assert group.Name == _names(space)[0]

        # The group relates exactly the room's light entry areas, prisms and slabs.
        room_opening_refs = {
            opening.express_id
            for opening in real_exposure.openings
            if opening.adjacent_space_ref in space.express_ids
        }
        expected_members = {
            element.element_guid
            for element in result.elements
            if element.error is None and element.opening_ref in room_opening_refs
        }
        assignments = [
            rel
            for rel in model.by_type("IfcRelAssignsToGroup")
            if rel.RelatingGroup == group
        ]
        assert len(assignments) == 1
        related = {entity.GlobalId for entity in assignments[0].RelatedObjects}
        assert related == expected_members
        assert len(related) == group_result.member_count

        definitions = _property_sets(group)
        properties = _properties(definitions["ZDB_LightEntryData"])
        assert properties["LightEntryToFloorRatio"].NominalValue.wrappedValue == (
            pytest.approx(_value(space, "light_exposure_ratio"))
        )
        assert properties[
            "RequiredLightEntryToFloorRatio"
        ].NominalValue.wrappedValue == (
            pytest.approx(_expected(space, "light_exposure_ratio"))
        )
        assert properties["SpaceNames"].NominalValue.wrappedValue == "; ".join(
            _names(space)
        )
        assert properties["RoomArea"].NominalValue.wrappedValue == pytest.approx(
            _value(space, "floor_area")
        )
        assert properties["TotalLightEntryArea"].NominalValue.wrappedValue == (
            pytest.approx(_value(space, "exposed_area"))
        )
        assert properties["RelevantRoomDepth"].NominalValue.wrappedValue == (
            pytest.approx(_value(space, "room_depth") or 0.0)
        )
        assert properties[
            "IsWintergarden"
        ].NominalValue.wrappedValue is _is_wintergarden(space)
        assert group_result.is_wintergarden is _is_wintergarden(space)

        # The group is referenced in a storey.
        references = [
            rel
            for rel in model.by_type("IfcRelReferencedInSpatialStructure")
            if group in rel.RelatedElements
        ]
        assert len(references) == 1
        assert references[0].RelatingStructure.is_a("IfcBuildingStorey")


def test_wintergarden_room_group_carries_flag(
    real_context: ExecutionContext, real_exposure: _RealExposure
) -> None:
    source = next(op for op in real_exposure.openings if op.exposed_geometry_key)
    garden_space = next(
        space
        for space in real_exposure.spaces
        if source.adjacent_space_ref in space.express_ids
    ).model_copy(deep=True)
    # Mark the room as a wintergarden via the aligned checks shape (there is no
    # separate flat ``is_wintergarden`` field anymore). Replace the room's own
    # (False) wintergarden entry so the group picks up the flag.
    garden_space.checks = [
        check for check in garden_space.checks if check.key != "is_wintergarden"
    ] + [
        HarmonizedCheckResult(
            key="is_wintergarden",
            check_parameter="wintergarden",
            actual_value=True,
            passed=True,
        ),
    ]
    exposure = _RealExposure(openings=[source], spaces=[garden_space])
    result = _run_real(real_context, exposure)

    assert result.group_count == 1
    group_result = result.groups[0]
    assert group_result.is_wintergarden is True

    model = _open(result.output_path)
    group = next(
        group
        for group in model.by_type("IfcGroup")
        if str(group.GlobalId) == group_result.group_guid
    )
    properties = _properties(_property_sets(group)["ZDB_LightEntryData"])
    assert properties["IsWintergarden"].NominalValue.wrappedValue is True


def test_real_model_replicates_storeys_and_containment(
    real_context: ExecutionContext, real_exposure: _RealExposure
) -> None:
    result = _run_real(real_context, real_exposure)
    model = _open(result.output_path)

    storeys = model.by_type("IfcBuildingStorey")
    containment = model.by_type("IfcRelContainedInSpatialStructure")

    assert result.storey_count == 2
    assert result.storey_count == len(storeys)
    # One containment relationship per written proxy (like opening_surface_ifc_generator).
    assert len(containment) == result.element_count
    contained_storey_ids = {rel.RelatingStructure.id() for rel in containment}
    assert contained_storey_ids == {storey.id() for storey in storeys}
    successful = [element for element in result.elements if element.error is None]
    assert all(element.storey_ref is not None for element in successful)


def test_output_filename_traversal_stays_in_output_dir(
    real_context: ExecutionContext, real_exposure: _RealExposure
) -> None:
    result = _run(
        LightExposureIfcGeneratorSettings(output_filename="../../evil.ifc"),
        LightExposureIfcGeneratorInputs(
            openings=real_exposure.openings, spaces=real_exposure.spaces
        ),
        real_context,
    )
    output_path = Path(result.output_path)
    assert real_context.output_dir is not None
    assert output_path.is_absolute()
    assert output_path.is_relative_to(Path(real_context.output_dir).resolve())
    assert output_path.name == "evil.ifc"
    assert output_path.exists()


# --- input validation -------------------------------------------------------------


def test_missing_openings_raises(real_context: ExecutionContext) -> None:
    with pytest.raises(ValueError, match="requires openings"):
        _run(
            LightExposureIfcGeneratorSettings(),
            LightExposureIfcGeneratorInputs(openings=[], spaces=[]),
            real_context,
        )


def test_missing_spaces_raises(
    real_context: ExecutionContext, real_exposure: _RealExposure
) -> None:
    with pytest.raises(ValueError, match="requires spaces"):
        _run(
            LightExposureIfcGeneratorSettings(),
            LightExposureIfcGeneratorInputs(openings=real_exposure.openings, spaces=[]),
            real_context,
        )


def test_missing_output_dir_raises(real_exposure: _RealExposure) -> None:
    context = ExecutionContext(
        ifc_model=cast(Any, ifcopenshell.open(str(_REAL_MODEL))),
        node_outputs={},
        geometry_cache={},
    )
    with pytest.raises(ValueError, match="requires an output directory"):
        _run(
            LightExposureIfcGeneratorSettings(),
            LightExposureIfcGeneratorInputs(
                openings=real_exposure.openings, spaces=real_exposure.spaces
            ),
            context,
        )


def test_opening_without_geometry_is_reported(
    real_context: ExecutionContext,
) -> None:
    broken = LightExposureOpening(
        express_id="main:expr:999",
        host_express_id="main:expr:1",
    )
    exposure = _RealExposure(
        openings=[broken],
        spaces=[
            LightExposureSpace(
                express_ids=["main:expr:998"], class_name="IFCSPACE", failed=False
            )
        ],
    )
    result = _run_real(real_context, exposure)

    # No cached prism / exposed geometry: all three parts error out, nothing written.
    assert result.element_count == 0
    assert result.group_count == 0
    assert len(result.elements) == 3
    assert {element.part for element in result.elements} == {
        "clear_prism",
        "light_prism",
        "exposed_area",
    }
    assert all(element.error is not None for element in result.elements)
    assert all(element.element_guid == "" for element in result.elements)


def test_connecting_opening_exports_only_light_entry_area(
    real_context: ExecutionContext, real_exposure: _RealExposure
) -> None:
    source = next(op for op in real_exposure.openings if op.exposed_geometry_key)
    connecting = source.model_copy(
        update={
            "connecting": True,
            "paired_garden_ref": "main:expr:1",  # inner-room side
            "planar_prism_key": None,
            "planar_clear_view": None,
        }
    )
    exposure = _RealExposure(
        openings=[connecting],
        spaces=[
            space
            for space in real_exposure.spaces
            if connecting.adjacent_space_ref in space.express_ids
        ],
    )
    result = _run_real(real_context, exposure)

    # A connecting opening carries no prisms and no sight slab: only its light
    # entry area is written, and the skipped prism parts produce no error
    # elements.
    assert result.element_count == 1
    assert [(element.part, element.error) for element in result.elements] == [
        ("exposed_area", None)
    ]


def test_connecting_garden_side_exports_nothing(
    real_context: ExecutionContext, real_exposure: _RealExposure
) -> None:
    source = next(op for op in real_exposure.openings if op.exposed_geometry_key)
    garden_side = source.model_copy(
        update={
            "connecting": True,
            "paired_garden_ref": None,  # garden side: not a light entry area
            "exposed_geometry_key": None,
            "planar_prism_key": None,
            "planar_clear_view": None,
        }
    )
    exposure = _RealExposure(
        openings=[garden_side],
        spaces=[
            space
            for space in real_exposure.spaces
            if garden_side.adjacent_space_ref in space.express_ids
        ],
    )
    result = _run_real(real_context, exposure)

    # The garden-side entry of a connecting opening is not a light entry area:
    # nothing is written for it — no prisms, no ExposedArea, no error elements.
    assert result.element_count == 0
    assert result.elements == []
    assert result.group_count == 0


def test_used_opening_with_unresolvable_slab_geometry_is_reported(
    real_context: ExecutionContext,
) -> None:
    used = LightExposureOpening(
        express_id="main:expr:1442",
        host_express_id="main:expr:1",
        used_for_check=True,
        planar_prism_key="gen:broken",
        planar_clear_view="passed",
        planar_slab_length=6.0,
        planar_slab_height=1.2,
    )
    exposure = _RealExposure(
        openings=[used],
        spaces=[
            LightExposureSpace(
                express_ids=["main:expr:1441"], class_name="IFCSPACE", failed=False
            )
        ],
    )
    result = _run_real(real_context, exposure)

    # The used opening's slab key does not resolve: its part errors out
    # (the other parts have no geometry either), nothing is written.
    slab_errors = [
        element for element in result.elements if element.part == "planar_slab"
    ]
    assert len(slab_errors) == 1
    assert slab_errors[0].error == "unresolvable geometry 'gen:broken'"
    assert result.element_count == 0
    assert result.group_count == 0
