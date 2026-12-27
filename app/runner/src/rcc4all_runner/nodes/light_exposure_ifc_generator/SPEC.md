# Light Exposure IFC Generator (`light_exposure_ifc_generator`) — Specification

The `light_exposure_ifc_generator` node builds a self-contained IFC4X3 model in
which each opening's light-exposure geometry is written into the source model's
spatial structure. Bind the `light_exposure` node's **openings** output and its
**elements** output (per-room results) to `openings` and `spaces`.

## What it writes

For every opening the node writes, into the storey that contains the opening's
host:

- **ClearViewPrism** — straight clear-view prism as `IfcSpatialZone` (`PredefinedType = LIGHTING`).
- **LightIncidencePrism_&lt;index&gt;_&lt;angle&gt;deg** — light-incidence prism at the reported sweep angle as `IfcSpatialZone` (`PredefinedType = LIGHTING`).
- **ExposedArea** — reduced exposed light entry area as an open `IfcPolygonalFaceSet` on `IfcBuildingElementProxy` (styled yellow `UsedLightEntryArea` when `UsedForCheck = true`).
- **PlanarClearViewSlab** — horizontal sight slab for used openings evaluated as `passed` or `obstructed` as `IfcSpatialZone` (`PredefinedType = LIGHTING`, styled yellow `UsedPlanarClearViewSlab` when `ProvidesClearView = true`).

Every element carries `ZDB_LightEntryData` properties and `ZDB_LightEntryQuantities` quantities:

- **Light entry area**: `LightEntryArea`, `OriginalArea`, `OverhangDistance`, `RoomDepth`, `LightEntryToFloorRatio`, `LightEntryAreaPerRequiredRatio` (`IfcPropertyTableValue`), `UsedForCheck`.
- **Prisms**: `VerticalAngle`, `HorizontalAngle`, `Length`.
- **Sight slab**: `Length`, `HeightAboveFloor`, `ProvidesClearView`.

Per room the node writes an `IfcGroup` (`IfcRelAssignsToGroup` + `IfcRelReferencedInSpatialStructure`) carrying `ZDB_LightEntryData`: `IsWintergarden`, `LightEntryToFloorRatio`, `RequiredLightEntryToFloorRatio`, `SpaceNames`, `RoomArea`, `TotalLightEntryArea`, `RelevantRoomDepth`.

## How it works

Resolves cached meshes (`clear_prism_key`, `light_prism_key`, `exposed_geometry_key`, `planar_prism_key`) from `light_exposure` and flattens planar face groups into `IfcPolygonalFaceSet` representations.

## Notes

- Requires `output_dir` on the execution context.
- Missing geometry produces an error element while remaining parts still export.
- Connecting openings carry no prisms or sight slabs; normal↔wintergarden links write only the inner-room `ExposedArea` (full cap area); wintergarden↔wintergarden links write nothing.
