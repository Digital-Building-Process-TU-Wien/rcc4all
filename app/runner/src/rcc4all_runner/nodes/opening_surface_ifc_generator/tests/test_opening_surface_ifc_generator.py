from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, cast

import ifcopenshell
import numpy as np
import pytest
import trimesh
from ifcopenshell.util.element import get_psets

from rcc4all_runner.inspect_models import MODELS_ROOT
from rcc4all_runner.nodes.base import ExecutionContext
from rcc4all_runner.nodes.opening_surface.opening_surface import (
    OpeningSurface,
    OpeningSurfaceInputs,
    OpeningSurfaceSettings,
    opening_surface,
)
from rcc4all_runner.nodes.opening_surface_ifc_generator.opening_surface_ifc_generator import (
    OpeningSurfaceIfcGeneratorInputs,
    OpeningSurfaceIfcGeneratorResult,
    OpeningSurfaceIfcGeneratorSettings,
    opening_surface_ifc_generator,
)
from rcc4all_runner.util.geometry import build_geometry_cache, cache_mesh

_REAL_MODEL = MODELS_ROOT / "specific" / "Testmodell-LightExposureSmall.ifc"


def _run(
    settings: OpeningSurfaceIfcGeneratorSettings,
    inputs: OpeningSurfaceIfcGeneratorInputs,
    context: ExecutionContext,
) -> OpeningSurfaceIfcGeneratorResult:
    return asyncio.run(opening_surface_ifc_generator(settings, inputs, context))


@pytest.fixture(scope="module")
def real_context(tmp_path_factory: pytest.TempPathFactory) -> ExecutionContext:
    model = ifcopenshell.open(str(_REAL_MODEL))
    return ExecutionContext(
        ifc_model=cast(Any, model),
        node_outputs={},
        geometry_cache=build_geometry_cache(model),
        output_dir=tmp_path_factory.mktemp("out"),
    )


def _host_refs(model: Any) -> list[str]:
    return [
        f"main:expr:{entity.id()}"
        for entity_type in ("IfcWall", "IfcSlab", "IfcRoof")
        for entity in model.by_type(entity_type)
    ]


@pytest.fixture(scope="module")
def real_volumes(real_context: ExecutionContext) -> list[OpeningSurface]:
    model = cast(Any, real_context.ifc_model)
    result = asyncio.run(
        opening_surface(
            OpeningSurfaceSettings(),
            OpeningSurfaceInputs(express_ids=_host_refs(model)),
            real_context,
        )
    )
    return result.openings


def _run_real(
    real_context: ExecutionContext, volumes: list[OpeningSurface]
) -> OpeningSurfaceIfcGeneratorResult:
    return _run(
        OpeningSurfaceIfcGeneratorSettings(output_filename="result.ifc"),
        OpeningSurfaceIfcGeneratorInputs(openings=volumes),
        real_context,
    )


def test_real_model_generates_one_proxy_per_opening(
    real_context: ExecutionContext, real_volumes: list[OpeningSurface]
) -> None:
    result = _run_real(real_context, real_volumes)

    assert Path(result.output_path).exists()
    assert result.element_count == len(real_volumes)
    assert len(result.elements) == len(real_volumes)
    assert all(element.error is None for element in result.elements)
    assert [element.opening_ref for element in result.elements] == [
        opening.express_id for opening in real_volumes
    ]


def test_real_model_proxies_have_tessellated_body(
    real_context: ExecutionContext, real_volumes: list[OpeningSurface]
) -> None:
    result = _run_real(real_context, real_volumes)
    model = ifcopenshell.open(result.output_path)

    proxies = model.by_type("IfcBuildingElementProxy")
    assert len(proxies) == len(real_volumes)
    for proxy in proxies:
        assert proxy.Name.startswith("OpeningSurface_")
        shape = proxy.Representation
        assert shape is not None
        body = [
            rep
            for rep in shape.Representations
            if rep.RepresentationIdentifier == "Body"
        ]
        assert len(body) == 1
        assert body[0].RepresentationType == "Tessellation"
        assert len(body[0].Items) >= 1
        assert all(item.is_a("IfcPolygonalFaceSet") for item in body[0].Items)
        assert all(len(item.Faces) > 0 for item in body[0].Items)


def test_real_model_assigns_volume_and_area_quantities(
    real_context: ExecutionContext, real_volumes: list[OpeningSurface]
) -> None:
    result = _run_real(real_context, real_volumes)
    model = ifcopenshell.open(result.output_path)

    volume_quantities = model.by_type("IfcQuantityVolume")
    assert len(volume_quantities) == len(real_volumes)
    for quantity in volume_quantities:
        assert quantity.VolumeValue > 0

    area_quantities = model.by_type("IfcQuantityArea")
    assert len(area_quantities) == len(real_volumes)
    for quantity in area_quantities:
        assert quantity.AreaValue > 0

    # Each proxy carries exactly one quantity set — the area and volume must
    # share a single "OpeningSurfaceQuantities" set rather than two same-named
    # sets that would overwrite each other in readers keying by set name.
    for proxy in model.by_type("IfcBuildingElementProxy"):
        quantity_sets = [
            rel.RelatingPropertyDefinition
            for rel in proxy.IsDefinedBy
            if rel.RelatingPropertyDefinition.is_a("IfcElementQuantity")
        ]
        assert len(quantity_sets) == 1
        assert quantity_sets[0].Name == "OpeningSurfaceQuantities"
        psets = get_psets(proxy)
        assert "OpeningArea" in psets["OpeningSurfaceQuantities"]


def test_output_filename_traversal_stays_in_output_dir(
    real_context: ExecutionContext, real_volumes: list[OpeningSurface]
) -> None:
    result = _run(
        OpeningSurfaceIfcGeneratorSettings(output_filename="../../evil.ifc"),
        OpeningSurfaceIfcGeneratorInputs(openings=real_volumes),
        real_context,
    )
    output_path = Path(result.output_path)
    assert real_context.output_dir is not None
    assert output_path.is_absolute()
    assert output_path.is_relative_to(Path(real_context.output_dir).resolve())
    assert output_path.name == "evil.ifc"
    assert output_path.exists()


def test_real_model_replicates_storeys_and_containment(
    real_context: ExecutionContext, real_volumes: list[OpeningSurface]
) -> None:
    result = _run_real(real_context, real_volumes)
    model = ifcopenshell.open(result.output_path)

    storeys = model.by_type("IfcBuildingStorey")
    containment = model.by_type("IfcRelContainedInSpatialStructure")

    assert result.storey_count > 0
    assert result.storey_count == len(storeys)
    assert len(containment) == len(real_volumes)
    contained_ids = {rel.RelatingStructure.id() for rel in containment}
    assert contained_ids == {storey.id() for storey in storeys}
    assert all(element.storey_ref is not None for element in result.elements)


def test_real_model_has_coordinate_reference_system(
    real_context: ExecutionContext, real_volumes: list[OpeningSurface]
) -> None:
    """GRF003: a model with spatial entities must declare a CRS.

    The exported model replicates an IfcBuilding, so it must carry at least one
    IfcCoordinateReferenceSystem (here an IfcProjectedCRS) plus a matching
    IfcMapConversion.
    """
    result = _run_real(real_context, real_volumes)
    model = ifcopenshell.open(result.output_path)

    assert len(model.by_type("IfcBuilding")) >= 1
    assert len(model.by_type("IfcCoordinateReferenceSystem")) >= 1
    assert len(model.by_type("IfcProjectedCRS")) == 1

    conversions = model.by_type("IfcMapConversion")
    assert len(conversions) == 1
    conversion = conversions[0]
    assert conversion.SourceCRS.is_a("IfcGeometricRepresentationContext")
    assert conversion.SourceCRS.ContextType == "Model"
    assert conversion.TargetCRS.is_a("IfcProjectedCRS")


# --- input validation -------------------------------------------------------------


def test_missing_openings_raises(real_context: ExecutionContext) -> None:
    with pytest.raises(ValueError, match="requires openings"):
        _run(
            OpeningSurfaceIfcGeneratorSettings(),
            OpeningSurfaceIfcGeneratorInputs(openings=[]),
            real_context,
        )


def test_missing_output_dir_raises(real_volumes: list[OpeningSurface]) -> None:
    context = ExecutionContext(
        ifc_model=cast(Any, ifcopenshell.open(str(_REAL_MODEL))),
        node_outputs={},
        geometry_cache={},
    )
    with pytest.raises(ValueError, match="requires an output directory"):
        _run(
            OpeningSurfaceIfcGeneratorSettings(),
            OpeningSurfaceIfcGeneratorInputs(openings=real_volumes),
            context,
        )


def test_opening_without_geometry_is_reported(real_context: ExecutionContext) -> None:
    broken = OpeningSurface(
        express_id="main:expr:999",
        guid="broken",
        host_express_id="main:expr:1",
        error="no cached geometry",
    )
    result = _run_real(real_context, [broken])

    assert result.element_count == 0
    assert len(result.elements) == 1
    assert result.elements[0].error == "no cached geometry"
    assert result.elements[0].element_guid == ""


def test_open_surface_result_type_writes_no_volume_quantity(
    tmp_path: Path,
) -> None:
    """A 'caps'/'ring' opening is written as a proxy with an area but no volume quantity."""
    context = ExecutionContext(
        ifc_model=cast(Any, ifcopenshell.open(str(_REAL_MODEL))),
        node_outputs={},
        geometry_cache={},
        output_dir=tmp_path,
    )
    vertices = np.array(
        [
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [1.0, 1.0, 0.0],
            [0.0, 1.0, 0.0],
            [0.0, 0.0, 1.0],
            [1.0, 0.0, 1.0],
            [1.0, 1.0, 1.0],
            [0.0, 1.0, 1.0],
        ],
        dtype=np.float64,
    )
    faces = np.array([[0, 1, 2], [0, 2, 3], [4, 5, 6], [4, 6, 7]], dtype=np.int64)
    cache_mesh(
        context,
        trimesh.Trimesh(vertices=vertices, faces=faces, process=False),
        key="gen:opening_caps",
    )
    opening = OpeningSurface(
        express_id="main:expr:2",
        guid="cap-guid",
        host_express_id="main:expr:1",
        geometry_key="gen:opening_caps",
        method="caps_only",
        result_type="caps",
        area=1.0,
    )

    result = _run(
        OpeningSurfaceIfcGeneratorSettings(),
        OpeningSurfaceIfcGeneratorInputs(openings=[opening]),
        context,
    )

    model = ifcopenshell.open(result.output_path)
    assert result.element_count == 1
    assert result.elements[0].error is None
    assert result.elements[0].result_type == "caps"
    assert result.elements[0].volume is None
    assert len(model.by_type("IfcQuantityVolume")) == 0
    assert len(model.by_type("IfcQuantityArea")) == 1
