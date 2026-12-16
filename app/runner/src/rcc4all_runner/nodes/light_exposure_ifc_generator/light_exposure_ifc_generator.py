"""IFC export node for the light_exposure results (light prisms + reduced areas).

Consumes the ``light_exposure`` node's ``openings`` and ``elements`` outputs and
writes a self-contained IFC4X3 model in which each opening's light-exposure
geometry is written, placed into the source model's spatial structure:

- the straight clear-view prism (a closed solid), written as an
  ``IfcSpatialZone`` with ``PredefinedType`` ``LIGHTING``,
- the light-incidence prism at the best sweep angle (a closed solid), also an
  ``IfcSpatialZone`` with ``PredefinedType`` ``LIGHTING``,
- the exposed (reduced) light entry area face set (an open face set), written
  as an ``IfcBuildingElementProxy``,
- the sight slab of every used opening that has one (the planar clear view
  band as a closed solid), written as an ``IfcSpatialZone`` with
  ``PredefinedType`` ``LIGHTING``.

Every element carries its light-exposure data in the property set
``ZDB_LightEntryData`` and its measures in the quantity set
``ZDB_LightEntryQuantities``; per room an ``IfcGroup`` relates all of the
room's light entry areas, prisms and sight slabs. Light entry areas whose
area counted towards the room check carry ``UsedForCheck`` = true and are
styled yellow (an ``IfcSurfaceStyle``); sight slabs whose opening provides
the planar clear view carry ``ProvidesClearView`` = true and are styled
yellow as well; the rest keep the default look.

Connecting openings carry no prisms and no sight slab. A normal↔garden link
(a wintergarden links a normal room to it) writes only the un-obstructed light
entry area (``ExposedArea``), which equals the full cap area — and only on the
inner room's side (``paired_garden_ref`` set); the garden-side entry is not a
light entry area, so nothing is written for it. A garden↔garden link (a window
between two wintergardens) is fully obstructed in both directions: neither side
is a light entry area, so nothing is written for either side.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import ifcopenshell
import ifcopenshell.guid
import numpy as np

from rcc4all_runner.nodes.base import ExecutionContext, node
from rcc4all_runner.nodes.light_exposure._models import LightExposureOpening
from rcc4all_runner.nodes.light_exposure_ifc_generator._groups import write_room_groups
from rcc4all_runner.nodes.light_exposure_ifc_generator._models import (
    LightExposureIfcElementResult,
    LightExposureIfcGeneratorInputs,
    LightExposureIfcGeneratorResult,
    LightExposureIfcGeneratorSettings,
    PartTag,
)
from rcc4all_runner.nodes.light_exposure_ifc_generator._properties import (
    attach_area_data,
    attach_prism_data,
    attach_sight_slab_data,
)
from rcc4all_runner.util.geometry import resolve_mesh
from rcc4all_runner.util.ifc_export import (
    assign_surface_style,
    body_context,
    build_polygonal_face_set,
    create_model_shell,
    local_placement,
    polygonal_face_pairs,
    replicate_spatial_structure,
    result_storey,
    surface_style,
)
from rcc4all_runner.util.paths import output_file_path


@node()
async def light_exposure_ifc_generator(
    settings: LightExposureIfcGeneratorSettings,
    inputs: LightExposureIfcGeneratorInputs,
    context: ExecutionContext,
) -> LightExposureIfcGeneratorResult:
    if not inputs.openings:
        raise ValueError(
            "light_exposure_ifc_generator requires openings as its input. "
            "Connect the light_exposure node's openings output."
        )
    if not inputs.spaces:
        raise ValueError(
            "light_exposure_ifc_generator requires spaces as its input. "
            "Connect the light_exposure node's elements output."
        )
    if context.output_dir is None:
        raise ValueError(
            "light_exposure_ifc_generator requires an output directory on the "
            "execution context."
        )

    new_model = create_model_shell(
        "Light Exposure Result", source_models=context.models
    )
    storey_maps = replicate_spatial_structure(context, new_model)
    body_ctx = body_context(new_model)

    elements: list[LightExposureIfcElementResult] = []
    entities_by_opening: list[dict[PartTag, Any]] = []
    for index, opening in enumerate(inputs.openings):
        parts = _generate_parts(
            context, new_model, storey_maps, body_ctx, opening, index
        )
        elements.extend(result for result, _ in parts)
        entities_by_opening.append(
            {result.part: entity for result, entity in parts if entity is not None}
        )

    # Light entry areas whose area counted towards the room check turn yellow.
    used_areas = [
        entities["exposed_area"]
        for opening, entities in zip(inputs.openings, entities_by_opening, strict=True)
        if opening.used_for_check and "exposed_area" in entities
    ]
    if used_areas:
        yellow = surface_style(new_model, "UsedLightEntryArea", (1.0, 1.0, 0.0))
        for element in used_areas:
            assign_surface_style(new_model, element, yellow)

    # Sight slabs whose opening provides the planar clear view turn yellow.
    passed_slabs = [
        entities["planar_slab"]
        for opening, entities in zip(inputs.openings, entities_by_opening, strict=True)
        if opening.planar_clear_view == "passed" and "planar_slab" in entities
    ]
    if passed_slabs:
        slab_yellow = surface_style(
            new_model, "UsedPlanarClearViewSlab", (1.0, 1.0, 0.0)
        )
        for element in passed_slabs:
            assign_surface_style(new_model, element, slab_yellow)

    groups = write_room_groups(
        context,
        new_model,
        storey_maps,
        inputs.openings,
        entities_by_opening,
        inputs.spaces,
    )

    output_dir = Path(context.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_file_path(
        output_dir, settings.output_filename, default="light_exposure_model.ifc"
    )
    new_model.write(str(output_path))

    storey_count = len(
        {element.storey_ref for element in elements if element.storey_ref is not None}
    )
    return LightExposureIfcGeneratorResult(
        output_path=str(output_path),
        element_count=sum(1 for element in elements if element.error is None),
        group_count=len(groups),
        storey_count=storey_count,
        elements=elements,
        groups=groups,
    )


def _generate_parts(
    context: ExecutionContext,
    new_model: Any,
    storey_maps: dict[str, dict[int, Any]],
    body_ctx: Any,
    opening: LightExposureOpening,
    index: int,
) -> list[tuple[LightExposureIfcElementResult, Any | None]]:
    """Build the export elements for one opening's light-exposure geometry."""
    angle = opening.best_angle
    light_name = f"LightIncidencePrism_{index}"
    light_type = (
        f"LightIncidencePrism_{round(angle, 2)}deg"
        if angle is not None
        else "LightIncidencePrism"
    )
    parts: list[tuple[LightExposureIfcElementResult, Any | None]] = []
    # A non-light-entry-area connecting entry: a normal↔garden link's garden
    # side, or either side of a garden↔garden link (fully obstructed in both
    # directions). Nothing is written — no prisms, no sight slab, no ExposedArea,
    # no error elements.
    if opening.connecting and opening.paired_garden_ref is None:
        return parts
    # Connecting openings (a wintergarden links an inner room to it) carry no
    # prisms, so only their (un-obstructed) light entry area is exported.
    if not opening.connecting:
        parts.append(
            _write_proxy(
                context,
                new_model,
                storey_maps,
                body_ctx,
                opening,
                index,
                part="clear_prism",
                object_type="ClearViewPrism",
                name=f"LightClearViewPrism_{index}",
                geometry_key=opening.clear_prism_key,
            )
        )
        parts.append(
            _write_proxy(
                context,
                new_model,
                storey_maps,
                body_ctx,
                opening,
                index,
                part="light_prism",
                object_type=light_type,
                name=light_name,
                geometry_key=opening.light_prism_key,
                angle=angle,
            )
        )
    parts.append(
        _write_proxy(
            context,
            new_model,
            storey_maps,
            body_ctx,
            opening,
            index,
            part="exposed_area",
            object_type="ExposedArea",
            name=f"ExposedArea_{index}",
            geometry_key=opening.exposed_geometry_key,
        )
    )
    # Only used openings carry a sight slab (the planar check's used set).
    if opening.used_for_check and opening.planar_prism_key is not None:
        parts.append(
            _write_proxy(
                context,
                new_model,
                storey_maps,
                body_ctx,
                opening,
                index,
                part="planar_slab",
                object_type="PlanarClearViewSlab",
                name=f"PlanarClearViewSlab_{index}",
                geometry_key=opening.planar_prism_key,
            )
        )
    return parts


def _write_proxy(
    context: ExecutionContext,
    new_model: Any,
    storey_maps: dict[str, dict[int, Any]],
    body_ctx: Any,
    opening: LightExposureOpening,
    index: int,
    *,
    part: PartTag,
    object_type: str,
    name: str,
    geometry_key: str | None,
    angle: float | None = None,
) -> tuple[LightExposureIfcElementResult, Any | None]:
    """Write one IFC element for a cached mesh, contained in the host's storey.

    Solid parts (``clear_prism`` / ``light_prism`` / ``planar_slab``) are
    written as an ``IfcSpatialZone`` with ``PredefinedType`` ``LIGHTING``; the
    light entry area (reduced area) is written as an
    ``IfcBuildingElementProxy``. Every element carries its
    ``ZDB_LightEntryData`` property set and its ``ZDB_LightEntryQuantities``
    quantity set.
    """
    if geometry_key is None:
        return _error_result(opening, part, f"no geometry for {object_type}"), None
    try:
        mesh = resolve_mesh(context, geometry_key)
    except ValueError:
        return (
            _error_result(opening, part, f"unresolvable geometry '{geometry_key}'"),
            None,
        )
    vertices = np.asarray(mesh.vertices, dtype=np.float64)
    faces = np.asarray(mesh.faces, dtype=np.int64)
    if len(faces) == 0:
        return _error_result(opening, part, "empty part mesh"), None
    solid_hole_pairs = polygonal_face_pairs(vertices, faces)
    if not solid_hole_pairs:
        return _error_result(
            opening, part, "no polygon outline derived from part faces"
        ), None

    shape = build_polygonal_face_set(new_model, body_ctx, solid_hole_pairs)
    as_spatial_zone = part in ("clear_prism", "light_prism", "planar_slab")
    element = _create_entity(new_model, shape, name, object_type, as_spatial_zone)

    if part == "exposed_area":
        attach_area_data(new_model, element, opening)
    elif part == "clear_prism":
        attach_prism_data(new_model, element, opening.clear_prism, 0.0)
    elif part == "planar_slab":
        attach_sight_slab_data(new_model, element, opening)
    else:
        attach_prism_data(new_model, element, opening.light_prism, opening.best_angle)

    storey_ref, new_storey = result_storey(
        context, storey_maps, opening.host_express_id
    )
    if new_storey is not None:
        new_model.createIfcRelContainedInSpatialStructure(
            ifcopenshell.guid.new(),
            None,
            None,
            None,
            [element],
            new_storey,
        )
    return (
        LightExposureIfcElementResult(
            opening_ref=opening.express_id,
            part=part,
            element_guid=str(element.GlobalId),
            face_count=len(solid_hole_pairs),
            angle=angle,
            area=opening.exposed_area if part == "exposed_area" else None,
            host_ref=opening.host_express_id,
            storey_ref=storey_ref,
        ),
        element,
    )


def _create_entity(
    new_model: Any, shape: Any, name: str, object_type: str, as_spatial_zone: bool
) -> Any:
    placement = local_placement(new_model, (0.0, 0.0, 0.0))
    if as_spatial_zone:
        return new_model.createIfcSpatialZone(
            ifcopenshell.guid.new(),
            None,
            name,
            None,
            object_type,
            placement,
            shape,
            None,
            "LIGHTING",
        )
    return new_model.createIfcBuildingElementProxy(
        ifcopenshell.guid.new(),
        None,
        name,
        None,
        object_type,
        placement,
        shape,
        None,
        None,
    )


def _error_result(
    opening: LightExposureOpening, part: PartTag, reason: str
) -> LightExposureIfcElementResult:
    return LightExposureIfcElementResult(
        opening_ref=opening.express_id,
        part=part,
        element_guid="",
        error=reason,
        host_ref=opening.host_express_id,
    )


__all__ = ["light_exposure_ifc_generator"]
