from __future__ import annotations

from typing import Any

import ifcopenshell
import ifcopenshell.api.context
import ifcopenshell.api.unit
import ifcopenshell.guid
import numpy as np
from ifcopenshell.util.element import get_psets

from rcc4all_runner.nodes.base import ExecutionContext
from rcc4all_runner.util.ifc_export import (
    add_area_quantity,
    add_volume_quantity,
    body_context,
    build_polygonal_face_set,
    create_model_shell,
    local_placement,
    process_triangles,
    replicate_spatial_structure,
    result_storey,
)


def _spatial_model(unit_prefix: str | None = None, storey_z: float = 3.0) -> Any:
    """A minimal Site -> Building -> Storey hierarchy on an IFC4X3 file."""
    model = ifcopenshell.file(schema="IFC4X3")
    project = model.createIfcProject(ifcopenshell.guid.new(), None, "TestProject")
    if unit_prefix is not None:
        unit = ifcopenshell.api.unit.add_si_unit(
            model, unit_type="LENGTHUNIT", prefix=unit_prefix
        )
        ifcopenshell.api.unit.assign_unit(model, units=[unit])
    site = model.createIfcSite(
        ifcopenshell.guid.new(),
        None,
        "Site",
        None,
        None,
        local_placement(model, (0.0, 0.0, 0.0)),
        None,
        None,
        "ELEMENT",
    )
    building = model.createIfcBuilding(
        ifcopenshell.guid.new(),
        None,
        "Building",
        None,
        None,
        local_placement(model, (0.0, 0.0, 0.0)),
        None,
        None,
        "ELEMENT",
    )
    storey = model.createIfcBuildingStorey(
        ifcopenshell.guid.new(),
        None,
        "Storey",
        None,
        None,
        local_placement(model, (0.0, 0.0, storey_z)),
        None,
        None,
        "ELEMENT",
    )
    model.createIfcRelAggregates(
        ifcopenshell.guid.new(), None, None, None, project, [site]
    )
    model.createIfcRelAggregates(
        ifcopenshell.guid.new(), None, None, None, site, [building]
    )
    model.createIfcRelAggregates(
        ifcopenshell.guid.new(), None, None, None, building, [storey]
    )
    return model


def _context(model: Any) -> ExecutionContext:
    return ExecutionContext(models={"main": model}, node_outputs={}, geometry_cache={})


def test_create_model_shell_with_ifc2x3_source_does_not_crash() -> None:
    """IFC2X3 sources cannot be queried for IfcCoordinateReferenceSystem."""
    source = ifcopenshell.file(schema="IFC2X3")
    shell = create_model_shell("Result", source_models={"main": source})
    assert len(shell.by_type("IfcProjectedCRS")) == 1


def test_replicate_spatial_structure_scales_mm_placements_to_metres() -> None:
    """Spatial placements are re-expressed in the exported SI metre model."""
    model = _spatial_model(unit_prefix="MILLI", storey_z=3000.0)
    context = _context(model)
    shell = create_model_shell("Shell", source_models={"main": model})
    storey_maps = replicate_spatial_structure(context, shell)
    source_storey_id = model.by_type("IfcBuildingStorey")[0].id()
    new_storey = storey_maps["main"][source_storey_id]
    assert new_storey.ObjectPlacement.RelativePlacement.Location.Coordinates == (
        0.0,
        0.0,
        3.0,
    )


def test_replicate_spatial_structure_leaves_metre_placements_unchanged() -> None:
    model = _spatial_model(storey_z=3.0)
    context = _context(model)
    shell = create_model_shell("Shell", source_models={"main": model})
    storey_maps = replicate_spatial_structure(context, shell)
    source_storey_id = model.by_type("IfcBuildingStorey")[0].id()
    new_storey = storey_maps["main"][source_storey_id]
    assert new_storey.ObjectPlacement.RelativePlacement.Location.Coordinates == (
        0.0,
        0.0,
        3.0,
    )


def test_attach_quantities_merges_into_existing_same_named_set() -> None:
    """Two quantity additions to the same set name collapse into one set."""
    model = ifcopenshell.file(schema="IFC4X3")
    proxy = model.createIfcBuildingElementProxy(
        ifcopenshell.guid.new(), None, "P", None, None, None, None, None
    )
    add_area_quantity(
        model,
        proxy,
        2.5,
        quantity_name="OpeningArea",
        set_name="OpeningSurfaceQuantities",
    )
    add_volume_quantity(
        model,
        proxy,
        1.5,
        quantity_name="OpeningSurface",
        set_name="OpeningSurfaceQuantities",
    )
    quantity_sets = [
        relation.RelatingPropertyDefinition
        for relation in proxy.IsDefinedBy
        if relation.RelatingPropertyDefinition.is_a("IfcElementQuantity")
    ]
    assert len(quantity_sets) == 1
    assert quantity_sets[0].Name == "OpeningSurfaceQuantities"
    assert {quantity.Name for quantity in quantity_sets[0].Quantities} == {
        "OpeningArea",
        "OpeningSurface",
    }
    psets = get_psets(proxy)
    assert psets["OpeningSurfaceQuantities"]["OpeningArea"] == 2.5
    assert psets["OpeningSurfaceQuantities"]["OpeningSurface"] == 1.5


def test_attach_quantities_creates_separate_sets_for_different_names() -> None:
    model = ifcopenshell.file(schema="IFC4X3")
    proxy = model.createIfcBuildingElementProxy(
        ifcopenshell.guid.new(), None, "P", None, None, None, None, None
    )
    add_area_quantity(model, proxy, 2.5, quantity_name="A", set_name="SetA")
    add_area_quantity(model, proxy, 3.5, quantity_name="B", set_name="SetB")
    quantity_sets = [
        relation.RelatingPropertyDefinition
        for relation in proxy.IsDefinedBy
        if relation.RelatingPropertyDefinition.is_a("IfcElementQuantity")
    ]
    assert len(quantity_sets) == 2


def test_replicate_georeferencing_copies_valid_map_conversion_attributes() -> None:
    source = ifcopenshell.file(schema="IFC4X3")
    source.createIfcProject(ifcopenshell.guid.new(), None, "TestProject")
    source_context = ifcopenshell.api.context.add_context(source, context_type="Model")
    source_crs = source.createIfcProjectedCRS(Name="ETRS89")
    source.createIfcMapConversion(
        source_context, source_crs, 1.0, 2.0, 3.0, 0.5, 0.86, 0.9996
    )

    shell = create_model_shell("Shell", source_models={"main": source})
    conversion = shell.by_type("IfcMapConversion")[0]
    assert conversion.Eastings == 1.0
    assert conversion.Northings == 2.0
    assert conversion.OrthogonalHeight == 3.0
    assert conversion.XAxisAbscissa == 0.5
    assert conversion.XAxisOrdinate == 0.86
    assert conversion.Scale == 0.9996
    # IFC4X3 IfcMapConversion has no ScaleY / ScaleZ; they must not be written.
    assert not hasattr(conversion, "ScaleY")
    assert not hasattr(conversion, "ScaleZ")


def test_build_polygonal_face_set_skips_degenerate_faces() -> None:
    model = create_model_shell("Shell")
    valid = {
        "vertices": [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]],
        "outline_indices": [1, 2, 3],
        "hole_indices": [],
    }
    degenerate = {"vertices": [], "outline_indices": [], "hole_indices": []}
    shape = build_polygonal_face_set(
        model, body_context(model), {0: valid, 1: degenerate}
    )
    assert len(shape.Representations[0].Items) == 1


def test_process_triangles_skips_too_small_outlines() -> None:
    """A sub-tolerance component must not produce a face with < 3 vertices."""
    triangles = np.array(
        [
            [[0.0, 0.0, 0.0], [0.02, 0.0, 0.0], [0.01, 0.02, 0.0]],
            # a sliver that erodes under the morphological close
            [[0.0012, 0.0, 0.0], [0.00124, 0.0, 0.0], [0.00122, 0.00003, 0.0]],
        ],
        dtype=np.float64,
    )
    pairs = process_triangles(triangles)
    for pair in pairs.values():
        assert len(pair["outline_indices"]) >= 3


def test_result_storey_returns_none_when_storey_not_replicated() -> None:
    model = _spatial_model()
    wall = model.createIfcWall(
        ifcopenshell.guid.new(),
        None,
        "Wall",
        None,
        None,
        local_placement(model, (0.0, 0.0, 0.0)),
        None,
        None,
    )
    model.createIfcRelContainedInSpatialStructure(
        ifcopenshell.guid.new(),
        None,
        None,
        None,
        [wall],
        model.by_type("IfcBuildingStorey")[0],
    )
    context = _context(model)
    storey_ref, new_storey = result_storey(context, {}, f"main:expr:{wall.id()}")
    assert storey_ref is None
    assert new_storey is None


def test_result_storey_returns_replica_when_replicated() -> None:
    model = _spatial_model()
    wall = model.createIfcWall(
        ifcopenshell.guid.new(),
        None,
        "Wall",
        None,
        None,
        local_placement(model, (0.0, 0.0, 0.0)),
        None,
        None,
    )
    model.createIfcRelContainedInSpatialStructure(
        ifcopenshell.guid.new(),
        None,
        None,
        None,
        [wall],
        model.by_type("IfcBuildingStorey")[0],
    )
    context = _context(model)
    shell = create_model_shell("Shell", source_models={"main": model})
    storey_maps = replicate_spatial_structure(context, shell)
    storey_ref, new_storey = result_storey(
        context, storey_maps, f"main:expr:{wall.id()}"
    )
    assert storey_ref is not None
    assert new_storey is not None
    assert new_storey.is_a("IfcBuildingStorey")
