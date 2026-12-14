from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import ifcopenshell
import ifcopenshell.guid
import numpy as np
from pydantic import Field

from rcc4all_runner.nodes.base import ExecutionContext, NodeModel, node
from rcc4all_runner.nodes.opening_surface.opening_surface import OpeningSurface
from rcc4all_runner.util.geometry import resolve_mesh
from rcc4all_runner.util.ifc_export import (
    add_area_quantity,
    add_volume_quantity,
    body_context,
    build_polygonal_face_set,
    create_model_shell,
    local_placement,
    polygonal_face_pairs,
    replicate_spatial_structure,
    result_storey,
)
from rcc4all_runner.util.paths import output_file_path


class OpeningSurfaceIfcGeneratorSettings(NodeModel):
    output_filename: str = Field(
        default="opening_surface_model.ifc",
        title="Output filename",
        description=(
            "Name of the generated IFC file. Written into the workflow output "
            "directory (the folder containing the workflow file)."
        ),
    )


class OpeningSurfaceIfcGeneratorInputs(NodeModel):
    openings: list[OpeningSurface] = Field(
        default=[],
        title="Openings",
        description=(
            "Opening closed-surface results of the opening_surface node. Bind its "
            "'openings' output here."
        ),
    )


class OpeningSurfaceIfcElementResult(NodeModel):
    opening_ref: str = Field(
        title="Opening reference",
        description="Qualified reference of the source opening (`<slug>:expr:<id>`).",
    )
    element_guid: str = Field(
        title="Element GUID",
        description="GlobalId of the generated IfcBuildingElementProxy.",
    )
    face_count: int = Field(
        default=0,
        title="Face count",
        description="Number of polygonal faces written for this opening closed "
        "surface.",
    )
    result_type: Literal["envelope", "caps", "ring"] = Field(
        default="envelope",
        title="Result type",
        description=(
            "Which source opening geometry this proxy carries: 'envelope' (the "
            "closed solid), 'caps' (the opening's cap faces), or 'ring' (the "
            "cut-surface tube / reveal faces)."
        ),
    )
    method: str | None = Field(
        default=None,
        title="Method",
        description=(
            "How the source geometry was derived: 'closed_cut_surface' or "
            "'lofted_caps' (envelope volumes); 'caps_closed' (path-a closing "
            "caps) or 'caps_only' (identified cap faces) for 'caps' results; "
            "'ring_surfaces' (path-a cut-surface tube) or 'ring_lofted' (path-b "
            "connector faces) for 'ring' results."
        ),
    )
    volume: float | None = Field(
        default=None,
        title="Volume",
        description=(
            "Volume of the opening solid written as an IfcQuantityVolume, in cubic "
            "metres. None for 'caps'/'ring' results (open face sets) or when it "
            "could not be retrieved."
        ),
    )
    host_ref: str | None = Field(
        default=None,
        title="Host reference",
        description="Qualified reference of the host element the opening voids.",
    )
    storey_ref: str | None = Field(
        default=None,
        title="Storey reference",
        description=(
            "Qualified reference of the source building storey replicated in "
            "the result and containing the proxy, or None when the host is not "
            "inside a storey or its storey was not replicated."
        ),
    )
    area: float | None = Field(
        default=None,
        title="Area",
        description="Opening area written as an IfcQuantityArea on the proxy.",
    )
    error: str | None = Field(
        default=None,
        title="Error",
        description="Error reason when the proxy could not be generated.",
    )


class OpeningSurfaceIfcGeneratorResult(NodeModel):
    output_path: str = Field(
        title="Output path",
        description="Absolute path of the generated IFC file.",
    )
    element_count: int = Field(
        title="Element count",
        description="Number of generated opening closed-surface proxies.",
    )
    storey_count: int = Field(
        title="Storey count",
        description="Number of building storeys replicated from the source model.",
    )
    elements: list[OpeningSurfaceIfcElementResult] = Field(
        default=[],
        title="Elements",
        description="Ordered list of generated proxies with their spatial relation.",
    )


@node()
async def opening_surface_ifc_generator(
    settings: OpeningSurfaceIfcGeneratorSettings,
    inputs: OpeningSurfaceIfcGeneratorInputs,
    context: ExecutionContext,
) -> OpeningSurfaceIfcGeneratorResult:
    if not inputs.openings:
        raise ValueError(
            "opening_surface_ifc_generator requires openings as its input. "
            "Connect the opening_surface node's openings output."
        )
    if context.output_dir is None:
        raise ValueError(
            "opening_surface_ifc_generator requires an output directory on the "
            "execution context."
        )

    new_model = create_model_shell(
        "Opening Surface Result", source_models=context.models
    )
    storey_maps = replicate_spatial_structure(context, new_model)
    body_ctx = body_context(new_model)

    elements: list[OpeningSurfaceIfcElementResult] = []
    for index, opening in enumerate(inputs.openings):
        elements.append(
            _generate_surface(
                context,
                new_model,
                storey_maps,
                body_ctx,
                opening,
                index,
            )
        )

    output_dir = Path(context.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_file_path(
        output_dir, settings.output_filename, default="opening_surface_model.ifc"
    )
    new_model.write(str(output_path))

    storey_count = len(
        {element.storey_ref for element in elements if element.storey_ref is not None}
    )
    return OpeningSurfaceIfcGeneratorResult(
        output_path=str(output_path),
        element_count=sum(1 for element in elements if element.error is None),
        storey_count=storey_count,
        elements=elements,
    )


def _generate_surface(
    context: ExecutionContext,
    new_model: Any,
    storey_maps: dict[str, dict[int, Any]],
    body_ctx: Any,
    opening: OpeningSurface,
    index: int,
) -> OpeningSurfaceIfcElementResult:
    """Generate one closing-opening closed-surface proxy for ``opening``.

    The cached mesh is the watertight opening closed surface (a closed
    cut-surface tube or a lofted-cap solid). Its planar face groups are flattened
    into polygonal
    faces of one ``IfcPolygonalFaceSet`` written as the Body of a single
    ``IfcBuildingElementProxy``, so the whole opening is one element.
    """
    if opening.geometry_key is None or opening.error is not None:
        return OpeningSurfaceIfcElementResult(
            opening_ref=opening.express_id,
            element_guid="",
            host_ref=opening.host_express_id,
            error=opening.error or "missing geometry",
        )

    try:
        mesh = resolve_mesh(context, opening.geometry_key)
    except ValueError:
        return OpeningSurfaceIfcElementResult(
            opening_ref=opening.express_id,
            element_guid="",
            host_ref=opening.host_express_id,
            error=f"unresolvable geometry '{opening.geometry_key}'",
        )

    vertices = np.asarray(mesh.vertices, dtype=np.float64)
    faces = np.asarray(mesh.faces, dtype=np.int64)
    if len(faces) == 0:
        return OpeningSurfaceIfcElementResult(
            opening_ref=opening.express_id,
            element_guid="",
            host_ref=opening.host_express_id,
            error="empty opening closed-surface mesh",
        )

    solid_hole_pairs = polygonal_face_pairs(vertices, faces)
    if not solid_hole_pairs:
        return OpeningSurfaceIfcElementResult(
            opening_ref=opening.express_id,
            element_guid="",
            host_ref=opening.host_express_id,
            error="no polygon outline derived from opening closed-surface faces",
        )

    shape = build_polygonal_face_set(new_model, body_ctx, solid_hole_pairs)
    proxy = _create_surface_proxy(new_model, shape, index)
    add_area_quantity(
        new_model,
        proxy,
        opening.area,
        quantity_name="OpeningArea",
        set_name="OpeningSurfaceQuantities",
    )
    # Open face sets ('caps'/'ring') enclose (near-)zero volume, so only the
    # closed envelope gets a volume quantity.
    is_envelope = opening.result_type == "envelope"
    volume = float(mesh.volume) if is_envelope else None
    add_volume_quantity(
        new_model,
        proxy,
        volume,
        quantity_name="OpeningSurface",
        set_name="OpeningSurfaceQuantities",
    )

    storey_ref = None
    new_storey = None
    if opening.host_express_id:
        storey_ref, new_storey = result_storey(
            context, storey_maps, opening.host_express_id
        )
    if new_storey is not None:
        new_model.createIfcRelContainedInSpatialStructure(
            ifcopenshell.guid.new(),
            None,
            None,
            None,
            [proxy],
            new_storey,
        )

    return OpeningSurfaceIfcElementResult(
        opening_ref=opening.express_id,
        element_guid=str(proxy.GlobalId),
        face_count=len(solid_hole_pairs),
        result_type=opening.result_type,
        method=opening.method,
        volume=volume,
        host_ref=opening.host_express_id,
        storey_ref=storey_ref,
        area=opening.area,
    )


def _create_surface_proxy(new_model: Any, shape: Any, index: int) -> Any:
    placement = local_placement(new_model, (0.0, 0.0, 0.0))
    return new_model.createIfcBuildingElementProxy(
        ifcopenshell.guid.new(),
        None,
        f"OpeningSurface_{index}",
        None,
        None,
        placement,
        shape,
        None,
        None,
    )
