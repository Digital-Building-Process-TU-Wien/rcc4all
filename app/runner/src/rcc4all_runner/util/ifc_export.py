"""Shared helpers for writing IFC geometry-export models.

Used by the ``*_ifc_generator`` nodes (e.g. ``opening_surface_ifc_generator``
and ``light_exposure_ifc_generator``): they all build a self-contained IFC4X3
model whose elements mirror geometry the source model produced or the node
computed. This module centralizes the common machinery — model shell, spatial
structure replication, polygonal face sets, quantity sets and storey
containment — so each export node only supplies its own element geometry and
result model.

The polygon-flattening helpers here mirror ``geometry_projection``'s approach:
planar face groups of a tessellated mesh are collapsed into Shapely polygons
that are written back as one ``IfcPolygonalFaceSet`` per planar region
(preserving any holes).
"""

from __future__ import annotations

import math
from typing import Any

import ifcopenshell
import ifcopenshell.api.context
import ifcopenshell.api.georeference
import ifcopenshell.api.root
import ifcopenshell.api.style
import ifcopenshell.api.unit
import ifcopenshell.guid
import ifcopenshell.util.unit
import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union

from rcc4all_runner.nodes.base import ExecutionContext
from rcc4all_runner.util.references import split_expr_key

_ALIGNED_COS = math.cos(math.pi / 180.0)
_PLANE_TOLERANCE = 0.01


# ---------------------------------------------------------------------------
# IFC model shell / spatial structure
# ---------------------------------------------------------------------------


def create_model_shell(
    project_name: str, source_models: dict[str, Any] | None = None
) -> Any:
    """Create an empty IFC4X3 model with units, contexts, and georeferencing.

    The returned shell is georeferenced: when a source model already declares a
    coordinate reference system it is replicated into the shell, otherwise a
    minimal default ``IfcProjectedCRS`` + ``IfcMapConversion`` is created (see
    :func:`add_georeferencing`). This keeps exported models GRF003-compliant
    (CRS presence with spatial entities).
    """
    model = ifcopenshell.file(schema="IFC4X3")
    model.header.file_description.description = ("ViewDefinition[]",)
    ifcopenshell.api.root.create_entity(
        model, ifc_class="IfcProject", name=project_name
    )
    length = ifcopenshell.api.unit.add_si_unit(model, unit_type="LENGTHUNIT")
    area = ifcopenshell.api.unit.add_si_unit(model, unit_type="AREAUNIT")
    volume = ifcopenshell.api.unit.add_si_unit(model, unit_type="VOLUMEUNIT")
    ifcopenshell.api.unit.assign_unit(model, units=[length, area, volume])
    model_context = ifcopenshell.api.context.add_context(model, context_type="Model")
    ifcopenshell.api.context.add_context(
        model,
        context_type="Model",
        context_identifier="Body",
        target_view="MODEL_VIEW",
        parent=model_context,
    )
    add_georeferencing(model, source_models=source_models)
    return model


def body_context(model: Any) -> Any:
    """The Body geometric representation sub-context of a model shell."""
    return model.by_type("IfcGeometricRepresentationSubContext")[0]


# ---------------------------------------------------------------------------
# Georeferencing (coordinate reference system) presence
# ---------------------------------------------------------------------------


def add_georeferencing(
    new_model: Any, source_models: dict[str, Any] | None = None
) -> None:
    """Ensure ``new_model`` declares a coordinate reference system.

    When a source model already georeferences itself, its CRS (and map
    conversion) is replicated so the result model stays consistent with its
    source. Otherwise a minimal default ``IfcProjectedCRS`` + ``IfcMapConversion``
    is created via ifcopenshell (satisfies GRF003 — CRS presence with spatial
    entities). Idempotent: does nothing when an ``IfcProjectedCRS`` already
    exists.
    """
    if new_model.by_type("IfcProjectedCRS"):
        return
    source_model, source_crs = _first_source_crs(source_models)
    if source_crs is not None and source_crs.is_a("IfcProjectedCRS"):
        _replicate_georeferencing(new_model, source_model, source_crs)
    else:
        ifcopenshell.api.georeference.add_georeferencing(new_model)


def _first_source_crs(
    source_models: dict[str, Any] | None,
) -> tuple[Any | None, Any | None]:
    if not source_models:
        return None, None
    for model in source_models.values():
        try:
            crs_list = model.by_type("IfcCoordinateReferenceSystem")
        except RuntimeError:
            # IfcCoordinateReferenceSystem only exists from IFC4 onward, so
            # IFC2X3 source models cannot be queried for it. Those models fall
            # through and get a default IfcProjectedCRS instead.
            continue
        for crs in crs_list:
            return model, crs
    return None, None


def _replicate_georeferencing(
    new_model: Any, source_model: Any, source_crs: Any
) -> None:
    source_context = _model_context(new_model)
    if source_context is None:
        ifcopenshell.api.georeference.add_georeferencing(new_model)
        return
    projected_crs = new_model.create_entity(
        "IfcProjectedCRS",
        Name=getattr(source_crs, "Name", None),
        Description=getattr(source_crs, "Description", None),
        GeodeticDatum=getattr(source_crs, "GeodeticDatum", None),
        VerticalDatum=getattr(source_crs, "VerticalDatum", None),
        MapProjection=getattr(source_crs, "MapProjection", None),
        MapZone=getattr(source_crs, "MapZone", None),
        MapUnit=_clone_named_unit(new_model, getattr(source_crs, "MapUnit", None)),
    )
    source_op = _first_source_operation(source_model, source_crs)
    operation: dict[str, Any] = {
        "SourceCRS": source_context,
        "TargetCRS": projected_crs,
        "Eastings": _source_value(source_op, "Eastings", 0.0),
        "Northings": _source_value(source_op, "Northings", 0.0),
        "OrthogonalHeight": _source_value(source_op, "OrthogonalHeight", 0.0),
    }
    if source_op is not None:
        for attr in ("XAxisAbscissa", "XAxisOrdinate", "Scale"):
            value = getattr(source_op, attr, None)
            if value is not None:
                operation[attr] = value
    new_model.create_entity("IfcMapConversion", **operation)


def _model_context(new_model: Any) -> Any | None:
    for context in new_model.by_type(
        "IfcGeometricRepresentationContext", include_subtypes=False
    ):
        if context.ContextType == "Model":
            return context
    return None


def _first_source_operation(source_model: Any, source_crs: Any) -> Any | None:
    # A CRS is referenced as the TargetCRS of an IfcMapConversion.
    for operation in source_model.by_type("IfcCoordinateOperation"):
        if operation.TargetCRS == source_crs:
            return operation
    return None


def _source_value(entity: Any | None, attr: str, default: float) -> float | None:
    if entity is None:
        return default
    value = getattr(entity, attr, None)
    return default if value is None else value


def _clone_named_unit(new_model: Any, named_unit: Any) -> Any | None:
    if named_unit is None:
        return None
    if named_unit.is_a("IfcSIUnit"):
        return new_model.create_entity(
            "IfcSIUnit",
            Dimensions=None,
            UnitType=named_unit.UnitType,
            Prefix=getattr(named_unit, "Prefix", None),
            Name=named_unit.Name,
        )
    return None


def replicate_spatial_structure(
    context: ExecutionContext, new_model: Any
) -> dict[str, dict[int, Any]]:
    """Replicate the project/site/building/storey skeleton into ``new_model``.

    Returns a mapping ``{slug: {source_storey_id: new_storey_entity}}`` so each
    generated element can be contained in the new storey that mirrors the
    source storey holding its host.

    Spatial placements are re-expressed in the exported model's SI metres, so
    source models whose length unit is not metres (e.g. mm or cm) are scaled
    by :func:`_source_length_scale`.
    """
    storey_maps: dict[str, dict[int, Any]] = {}
    new_project = new_model.by_type("IfcProject")[0]

    for slug, model in context.models.items():
        source_project = _first_project(model)
        if source_project is None:
            continue
        storey_map: dict[int, Any] = {}
        scale = _source_length_scale(model)
        _replicate_level(
            new_model, new_project, source_project, None, storey_map, scale
        )
        if storey_map:
            storey_maps[slug] = storey_map

    return storey_maps


def _source_length_scale(model: Any) -> float:
    """The factor converting a source model's length unit into metres."""
    try:
        return ifcopenshell.util.unit.calculate_unit_scale(model)
    except Exception:
        return 1.0


def _first_project(model: Any) -> Any | None:
    projects = model.by_type("IfcProject")
    return projects[0] if projects else None


def _replicate_level(
    new_model: Any,
    new_parent: Any,
    source_parent: Any,
    new_parent_placement: Any,
    storey_map: dict[int, Any],
    scale: float,
) -> None:
    for relationship in getattr(source_parent, "IsDecomposedBy", None) or []:
        for source_child in relationship.RelatedObjects or []:
            if not source_child.is_a("IfcSpatialStructureElement"):
                continue
            if source_child.is_a("IfcSpace"):
                continue
            new_placement = _replicate_placement(
                new_model, source_child, new_parent_placement, scale
            )
            new_child = _new_spatial_entity(new_model, source_child, new_placement)
            if new_child is None:
                continue
            new_model.createIfcRelAggregates(
                ifcopenshell.guid.new(),
                None,
                None,
                None,
                new_parent,
                [new_child],
            )
            if source_child.is_a("IfcBuildingStorey"):
                storey_map[source_child.id()] = new_child
            _replicate_level(
                new_model, new_child, source_child, new_placement, storey_map, scale
            )


def _new_spatial_entity(
    new_model: Any, source_entity: Any, placement: Any
) -> Any | None:
    entity_class = source_entity.is_a()
    name = source_entity.Name
    if entity_class == "IfcSite":
        return new_model.createIfcSite(
            ifcopenshell.guid.new(),
            None,
            name,
            None,
            None,
            placement,
            None,
            None,
            "ELEMENT",
        )
    if entity_class == "IfcBuilding":
        return new_model.createIfcBuilding(
            ifcopenshell.guid.new(),
            None,
            name,
            None,
            None,
            placement,
            None,
            None,
            "ELEMENT",
        )
    if entity_class == "IfcBuildingStorey":
        return new_model.createIfcBuildingStorey(
            ifcopenshell.guid.new(),
            None,
            name,
            None,
            None,
            placement,
            None,
            None,
            "ELEMENT",
        )
    return None


def _replicate_placement(
    new_model: Any, source_entity: Any, new_parent_placement: Any, scale: float
) -> Any:
    source_placement = getattr(source_entity, "ObjectPlacement", None)
    if source_placement is None or not source_placement.is_a("IfcLocalPlacement"):
        return local_placement(
            new_model, (0.0, 0.0, 0.0), relative_to=new_parent_placement
        )

    relative = source_placement.RelativePlacement
    point = _vec3(relative.Location.Coordinates or (0.0, 0.0, 0.0))
    point = (point[0] * scale, point[1] * scale, point[2] * scale)
    axis = (
        _vec3(relative.Axis.DirectionRatios)
        if relative.Axis is not None
        else (0.0, 0.0, 1.0)
    )
    ref_direction = (
        _vec3(relative.RefDirection.DirectionRatios)
        if relative.RefDirection is not None
        else (1.0, 0.0, 0.0)
    )
    return local_placement(
        new_model, point, axis, ref_direction, relative_to=new_parent_placement
    )


def _vec3(value: Any) -> tuple[float, float, float]:
    coordinates = tuple(float(component) for component in value)
    if len(coordinates) < 3:
        return (0.0, 0.0, 0.0)
    return (coordinates[0], coordinates[1], coordinates[2])


def local_placement(
    new_model: Any,
    point: tuple[float, float, float],
    axis: tuple[float, float, float] = (0.0, 0.0, 1.0),
    ref_direction: tuple[float, float, float] = (1.0, 0.0, 0.0),
    relative_to: Any | None = None,
) -> Any:
    """Create an ``IfcLocalPlacement`` at ``point`` aligned to ``axis``."""
    placement_point = new_model.createIfcCartesianPoint(point)
    axis_direction = new_model.createIfcDirection(axis)
    ref_direction3d = new_model.createIfcDirection(ref_direction)
    axis_placement = new_model.createIfcAxis2Placement3D(
        placement_point, axis_direction, ref_direction3d
    )
    return new_model.createIfcLocalPlacement(relative_to, axis_placement)


# ---------------------------------------------------------------------------
# Polygonal face set / quantities / storey containment
# ---------------------------------------------------------------------------


def build_polygonal_face_set(
    new_model: Any, body_context: Any, solid_hole_pairs: dict[int, dict[str, Any]]
) -> Any:
    """Build an ``IfcProductDefinitionShape`` from flattened polygon outlines."""
    face_set_list = []
    for pair in solid_hole_pairs.values():
        if len(pair["outline_indices"]) < 3:
            # Degenerate outlines (fewer than 3 vertices) are invalid in IFC.
            continue
        point_list = new_model.createIfcCartesianPointList3d(pair["vertices"])
        if pair["hole_indices"]:
            indexed_face = new_model.createIfcIndexedPolygonalFaceWithVoids(
                pair["outline_indices"], pair["hole_indices"]
            )
        else:
            indexed_face = new_model.createIfcIndexedPolygonalFace(
                pair["outline_indices"]
            )
        face_set = new_model.createIfcPolygonalFaceSet(
            point_list, None, [indexed_face], None
        )
        face_set_list.append(face_set)
    representation = new_model.createIfcShapeRepresentation(
        body_context, "Body", "Tessellation", face_set_list
    )
    return new_model.createIfcProductDefinitionShape(None, None, [representation])


def area_quantity(new_model: Any, quantity_name: str, area: float | None) -> Any | None:
    """An ``IfcQuantityArea`` of ``area`` in m², or None when not available."""
    if area is None:
        return None
    return new_model.createIfcQuantityArea(quantity_name, None, None, area, None)


def length_quantity(
    new_model: Any, quantity_name: str, length: float | None
) -> Any | None:
    """An ``IfcQuantityLength`` of ``length`` in m, or None when not available."""
    if length is None:
        return None
    return new_model.createIfcQuantityLength(quantity_name, None, None, length, None)


def attach_quantities(
    new_model: Any, element: Any, set_name: str, quantities: list[Any]
) -> None:
    """Attach pre-built quantities to ``element`` in a named quantity set.

    When ``element`` already carries an ``IfcElementQuantity`` with the same
    ``set_name`` the quantities are appended to it instead of creating a second
    same-named set (readers keying by set name would otherwise not merge them).
    """
    quantities = [quantity for quantity in quantities if quantity is not None]
    if not quantities:
        return
    existing_set = _element_quantity_set(element, set_name)
    if existing_set is not None:
        existing_set.Quantities = list(existing_set.Quantities) + quantities
        return
    quantity_set = new_model.createIfcElementQuantity(
        ifcopenshell.guid.new(),
        None,
        set_name,
        None,
        None,
        quantities,
    )
    new_model.createIfcRelDefinesByProperties(
        ifcopenshell.guid.new(), None, None, None, [element], quantity_set
    )


def _element_quantity_set(element: Any, set_name: str) -> Any | None:
    """The ``IfcElementQuantity`` named ``set_name`` already on ``element``."""
    for relationship in getattr(element, "IsDefinedBy", None) or []:
        definition = getattr(relationship, "RelatingPropertyDefinition", None)
        if (
            definition is not None
            and definition.is_a("IfcElementQuantity")
            and definition.Name == set_name
        ):
            return definition
    return None


def add_area_quantity(
    new_model: Any,
    proxy: Any,
    area: float | None,
    quantity_name: str = "Area",
    set_name: str = "Quantities",
) -> None:
    """Attach an ``IfcQuantityArea`` to ``proxy`` in a named quantity set."""
    quantity = area_quantity(new_model, quantity_name, area)
    attach_quantities(new_model, proxy, set_name, [quantity])


def add_length_quantity(
    new_model: Any,
    proxy: Any,
    length: float | None,
    quantity_name: str = "Length",
    set_name: str = "Quantities",
) -> None:
    """Attach an ``IfcQuantityLength`` to ``proxy`` in a named quantity set."""
    quantity = length_quantity(new_model, quantity_name, length)
    attach_quantities(new_model, proxy, set_name, [quantity])


def add_volume_quantity(
    new_model: Any,
    proxy: Any,
    volume: float | None,
    quantity_name: str = "Volume",
    set_name: str = "Quantities",
) -> None:
    """Attach an ``IfcQuantityVolume`` to ``proxy`` in a named quantity set."""
    if volume is None or volume <= 0.0:
        return
    quantity_volume = new_model.createIfcQuantityVolume(
        quantity_name, None, None, volume, None
    )
    attach_quantities(new_model, proxy, set_name, [quantity_volume])


def length_property(
    new_model: Any, name: str, description: str, value: float | None
) -> Any | None:
    """An ``IfcPropertySingleValue`` wrapping a length in m, or None."""
    if value is None:
        return None
    return new_model.createIfcPropertySingleValue(
        name, description, new_model.createIfcLengthMeasure(value), None
    )


def real_property(
    new_model: Any, name: str, description: str, value: float | None
) -> Any | None:
    """An ``IfcPropertySingleValue`` wrapping a plain real, or None."""
    if value is None:
        return None
    return new_model.createIfcPropertySingleValue(
        name, description, new_model.createIfcReal(value), None
    )


def ratio_property(
    new_model: Any, name: str, description: str, value: float | None
) -> Any | None:
    """An ``IfcPropertySingleValue`` wrapping a positive ratio, or None."""
    if value is None:
        return None
    return new_model.createIfcPropertySingleValue(
        name, description, new_model.createIfcPositiveRatioMeasure(value), None
    )


def area_property(
    new_model: Any, name: str, description: str, value: float | None
) -> Any | None:
    """An ``IfcPropertySingleValue`` wrapping an area in m², or None."""
    if value is None:
        return None
    return new_model.createIfcPropertySingleValue(
        name, description, new_model.createIfcAreaMeasure(value), None
    )


def label_property(
    new_model: Any, name: str, description: str, value: str | None
) -> Any | None:
    """An ``IfcPropertySingleValue`` wrapping a text label, or None."""
    if not value:
        return None
    return new_model.createIfcPropertySingleValue(
        name, description, new_model.createIfcLabel(value), None
    )


def boolean_property(
    new_model: Any, name: str, description: str, value: bool | None
) -> Any | None:
    """An ``IfcPropertySingleValue`` wrapping a boolean, or None."""
    if value is None:
        return None
    return new_model.createIfcPropertySingleValue(
        name, description, new_model.createIfcBoolean(value), None
    )


def attach_properties(
    new_model: Any, element: Any, set_name: str, properties: list[Any]
) -> None:
    """Attach pre-built properties to ``element`` in a named property set."""
    properties = [prop for prop in properties if prop is not None]
    if not properties:
        return
    property_set = new_model.createIfcPropertySet(
        ifcopenshell.guid.new(), None, set_name, None, properties
    )
    new_model.createIfcRelDefinesByProperties(
        ifcopenshell.guid.new(), None, None, None, [element], property_set
    )


def surface_style(new_model: Any, name: str, rgb: tuple[float, float, float]) -> Any:
    """An opaque ``IfcSurfaceStyle`` with a flat shading of ``rgb``."""
    style = ifcopenshell.api.style.add_style(new_model, name=name)
    ifcopenshell.api.style.add_surface_style(
        new_model,
        style=style,
        ifc_class="IfcSurfaceStyleShading",
        attributes={
            "SurfaceColour": {
                "Name": None,
                "Red": rgb[0],
                "Green": rgb[1],
                "Blue": rgb[2],
            },
            "Transparency": 0.0,
        },
    )
    return style


def assign_surface_style(new_model: Any, element: Any, style: Any) -> None:
    """Style every body representation item of ``element`` with ``style``."""
    representation = element.Representation.Representations[0]
    ifcopenshell.api.style.assign_representation_styles(
        new_model, shape_representation=representation, styles=[style]
    )


def result_storey(
    context: ExecutionContext,
    storey_maps: dict[str, dict[int, Any]],
    host_express_id: str,
) -> tuple[str | None, Any | None]:
    """Resolve the source storey of ``host_express_id`` and its replica.

    Returns ``(source_storey_ref, new_storey)``; ``(None, None)`` when the host
    is unresolvable, not contained in a source storey, or its storey was not
    replicated into the new model (so the proxy would have no spatial
    containment to report).
    """
    parsed = split_expr_key(host_express_id)
    if parsed is None:
        return None, None
    slug, host_id = parsed
    try:
        model = context.resolve_model(slug)
    except ValueError:
        return None, None
    try:
        host = model.by_id(host_id)
    except RuntimeError:
        return None, None

    source_storey = _source_storey(host)
    if source_storey is None:
        return None, None
    new_storey = (storey_maps.get(slug) or {}).get(source_storey.id())
    if new_storey is None:
        return None, None
    return f"{slug}:expr:{source_storey.id()}", new_storey


def _source_storey(host: Any) -> Any | None:
    for relationship in getattr(host, "ContainedInStructure", None) or []:
        structure = getattr(relationship, "RelatingStructure", None)
        if structure is None:
            continue
        storey = _ascend_to_storey(structure)
        if storey is not None:
            return storey
    part = _containing_part(host)
    if part is not None:
        return _source_storey(part)
    return None


def _containing_part(entity: Any) -> Any | None:
    for relationship in getattr(entity, "Decomposes", None) or []:
        relating = getattr(relationship, "RelatingObject", None)
        if relating is not None:
            return relating
    for relationship in getattr(entity, "Nests", None) or []:
        relating = getattr(relationship, "RelatingObject", None)
        if relating is not None:
            return relating
    return None


def _ascend_to_storey(entity: Any) -> Any | None:
    current = entity
    seen: set[int] = set()
    while current is not None and current.id() not in seen:
        seen.add(current.id())
        if current.is_a("IfcBuildingStorey"):
            return current
        current = _containing_part(current)
    return None


# ---------------------------------------------------------------------------
# Triangle -> polygon outline flattening
# ---------------------------------------------------------------------------


def _compute_triangle_normal(triangle: np.ndarray) -> np.ndarray:
    v1 = triangle[1] - triangle[0]
    v2 = triangle[2] - triangle[0]
    normal = np.cross(v1, v2)
    norm = np.linalg.norm(normal)
    if norm > 1e-10:
        normal = normal / norm
    return normal


def _plane_basis_and_projection(
    triangles: np.ndarray, normal: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[np.ndarray]]:
    abs_normal = np.abs(normal)
    if abs_normal[0] >= abs_normal[1] and abs_normal[0] >= abs_normal[2]:
        u = np.array([0.0, 1.0, 0.0], dtype=float)
    elif abs_normal[1] >= abs_normal[0] and abs_normal[1] >= abs_normal[2]:
        u = np.array([1.0, 0.0, 0.0], dtype=float)
    else:
        u = np.array([1.0, 0.0, 0.0], dtype=float)

    u = u - float(np.dot(u, normal)) * normal
    u_norm = np.linalg.norm(u)
    if u_norm > 1e-10:
        u = u / u_norm
    else:
        u = np.array([0.0, 1.0, 0.0], dtype=float)
        u = u - float(np.dot(u, normal)) * normal
        u = u / np.linalg.norm(u)

    v = np.cross(normal, u)
    v = v / np.linalg.norm(v)

    origin = triangles[0][0]
    triangles_2d = []
    for tri in triangles:
        tri_2d = np.zeros((3, 2))
        for i in range(3):
            vec = tri[i] - origin
            tri_2d[i, 0] = float(np.dot(vec, u))
            tri_2d[i, 1] = float(np.dot(vec, v))
        triangles_2d.append(tri_2d)
    return u, v, origin, triangles_2d


def _transform_2d_to_3d(
    coords_2d: np.ndarray, u: np.ndarray, v: np.ndarray, origin: np.ndarray
) -> np.ndarray:
    coords_3d = np.zeros((coords_2d.shape[0], 3))
    for i in range(coords_2d.shape[0]):
        coords_3d[i] = origin + coords_2d[i, 0] * u + coords_2d[i, 1] * v
    return coords_3d


def _merge_close_polygons(multipoly: Any, distance_threshold: float = 1e-3) -> Any:
    if multipoly.geom_type == "Polygon":
        return multipoly
    buffered = multipoly.buffer(distance_threshold / 2)
    merged = buffered.buffer(-distance_threshold / 2)
    if not merged.is_valid:
        merged = merged.buffer(0)
    return merged.simplify(distance_threshold / 10)


def process_triangles(
    triangles: np.ndarray,
) -> dict[int, dict[str, Any]]:
    """Flatten coplanar triangles into polygon outlines with holes.

    Returns ``{counter: {"vertices", "outline_indices", "hole_indices"}}`` for
    writing via :func:`build_polygonal_face_set`.
    """
    normals = np.array([_compute_triangle_normal(tri) for tri in triangles])
    avg_normal = normals.mean(axis=0)
    if np.linalg.norm(avg_normal) > 1e-10:
        avg_normal = avg_normal / np.linalg.norm(avg_normal)
    u, v, origin, triangles_2d = _plane_basis_and_projection(triangles, avg_normal)

    shapely_polys = [Polygon(tri_2d) for tri_2d in triangles_2d]
    merged = unary_union(shapely_polys)
    merged = _merge_close_polygons(merged)

    solid_hole_pairs: dict[int, dict[str, Any]] = {}
    counter = 0

    def extract(shape: Any) -> None:
        nonlocal counter
        outline_2d = _closed_ring(shape.exterior)
        if len(outline_2d) < 3:
            # An eroded sliver or empty result must not emit a face with fewer
            # than 3 vertices (IFC requires >= 3).
            return
        vertices = _transform_2d_to_3d(outline_2d, u, v, origin).tolist()
        outline_indices = [i + 1 for i in range(len(vertices))]
        hole_indices = []
        for interior in shape.interiors:
            hole_2d = _closed_ring(interior)
            if len(hole_2d) < 3:
                continue
            hole_vertices = _transform_2d_to_3d(hole_2d, u, v, origin).tolist()
            start_index = len(vertices) + 1
            vertices.extend(hole_vertices)
            hole_indices.append([start_index + i for i in range(len(hole_vertices))])
        solid_hole_pairs[counter] = {
            "vertices": vertices,
            "outline_indices": outline_indices,
            "hole_indices": hole_indices,
        }
        counter += 1

    if merged.geom_type == "Polygon":
        extract(merged)
    elif merged.geom_type == "MultiPolygon":
        for polygon in merged.geoms:
            extract(polygon)
    return solid_hole_pairs


def _closed_ring(ring: Any) -> np.ndarray:
    coords = np.array(ring.xy).T
    if coords.shape[0] > 1 and np.allclose(coords[0], coords[-1]):
        coords = coords[:-1]
    return coords


# ---------------------------------------------------------------------------
# Planar face grouping
# ---------------------------------------------------------------------------


def face_normals(vertices: np.ndarray, faces: np.ndarray) -> np.ndarray:
    v0 = vertices[faces[:, 0]]
    v1 = vertices[faces[:, 1]]
    v2 = vertices[faces[:, 2]]
    cross = np.cross(v1 - v0, v2 - v0)
    lengths = np.linalg.norm(cross, axis=1)
    normals = np.zeros_like(cross)
    np.divide(cross, lengths[:, None], out=normals, where=lengths[:, None] > 0)
    return normals


def planar_groups(
    vertices: np.ndarray, faces: np.ndarray, normals: np.ndarray
) -> list[list[int]]:
    """Group faces into coplanar, aligned clusters (for polygon flattening)."""
    first_points = vertices[faces[:, 0]]
    assigned = np.zeros(len(faces), dtype=bool)
    groups: list[list[int]] = []
    for seed in range(len(faces)):
        if assigned[seed]:
            continue
        normal = normals[seed]
        offsets = (first_points - first_points[seed]) @ normal
        same = (
            (normals @ normal >= _ALIGNED_COS)
            & (np.abs(offsets) <= _PLANE_TOLERANCE)
            & ~assigned
        )
        same[seed] = True
        assigned |= same
        groups.append(np.flatnonzero(same).tolist())
    return groups


def polygonal_face_pairs(
    vertices: np.ndarray,
    faces: np.ndarray,
    min_area: float = 1e-12,
) -> dict[int, dict[str, Any]]:
    """Flatten a tessellated mesh's planar groups into polygon outlines.

    Returns ``{counter: {"vertices", "outline_indices", "hole_indices"}}``
    ready for :func:`build_polygonal_face_set`. Degenerate (zero-area)
    triangles — slivers in a lofted side or a triangulated cap — are dropped so
    they do not collapse under the 2D projection.
    """
    normals = face_normals(vertices, faces)
    groups = planar_groups(vertices, faces, normals)
    solid_hole_pairs: dict[int, dict[str, Any]] = {}
    counter = 0
    for group in groups:
        triangles = vertices[faces[group]]
        first = triangles[:, 0, :]
        edge_a = triangles[:, 1, :] - first
        edge_b = triangles[:, 2, :] - first
        areas = np.linalg.norm(np.cross(edge_a, edge_b), axis=1)
        triangles = triangles[areas > min_area]
        if len(triangles) == 0:
            continue
        produced = process_triangles(triangles)
        for pair in produced.values():
            solid_hole_pairs[counter] = pair
            counter += 1
    return solid_hole_pairs


__all__ = [
    "_merge_close_polygons",
    "add_area_quantity",
    "add_georeferencing",
    "add_length_quantity",
    "add_volume_quantity",
    "area_property",
    "area_quantity",
    "assign_surface_style",
    "attach_properties",
    "attach_quantities",
    "body_context",
    "boolean_property",
    "build_polygonal_face_set",
    "create_model_shell",
    "face_normals",
    "label_property",
    "length_property",
    "length_quantity",
    "local_placement",
    "planar_groups",
    "polygonal_face_pairs",
    "process_triangles",
    "ratio_property",
    "real_property",
    "replicate_spatial_structure",
    "result_storey",
    "surface_style",
]
