---
title: Light Exposure IFC Generator
description: Builds a self-contained IFC4X3 model of the light-exposure geometry the light_exposure node computes (the clear-view prism, the best-angle light-incidence prism, the reduced exposed light entry area and the used openings' sight slabs) with ZDB-style data and per-room groups, placed into the source model's spatial structure.
categories: geometry
---

The `light_exposure_ifc_generator` node builds a self-contained IFC4X3 model in
which each opening's light-exposure geometry is written into the source model's
spatial structure. Bind the `light_exposure` node's **openings** output (run
with `output_type="caps"` and bound spaces) and its **elements** output (the
per-room results) here.

## What it writes

For every opening the node writes, into the storey that contains the opening's
host:

- **ClearViewPrism** — the straight clear-view prism, written as an
  `IfcSpatialZone` with `PredefinedType` `LIGHTING`.
- **LightIncidencePrism_&lt;angle&gt;deg** — the light-incidence prism at the
  best sweep angle (the one the reported exposure was measured at); the angle is
  part of the element name and `ObjectType`, and the part is written as an
  `IfcSpatialZone` with `PredefinedType` `LIGHTING`.
- **ExposedArea** — the reduced (exposed) light entry area at the best angle, as
  an open face set, written as an `IfcBuildingElementProxy`.
- **PlanarClearViewSlab** — the sight slab (the planar clear view band extruded
  by the planar sight distance) of every **used** opening the planar check
  evaluated as `passed` or `obstructed`; written as an `IfcSpatialZone` with
  `PredefinedType` `LIGHTING`. Unused openings and the other planar statuses
  write no slab.

Every element carries its light-exposure data in the property set
`ZDB_LightEntryData` and its measures in the quantity set
`ZDB_LightEntryQuantities`:

- **Light entry area** — quantities `LightEntryArea` (the remaining area) and
  `OriginalArea` (the original cap area); properties `OverhangDistance`
  (`IfcLengthMeasure`), `RoomDepth` (`IfcLengthMeasure`), `LightEntryToFloorRatio`
  (`IfcPositiveRatioMeasure`, the opening's resulting required ratio incl. its
  room-depth extra), `LightEntryAreaPerRequiredRatio`
  (`IfcPropertyTableValue`: the light entry area at each required-ratio level —
  one entry when no or one overhang level applies, several when several apply;
  values rounded to at most 4 decimals) and `UsedForCheck` (`IfcBoolean`, true
  when the area counted towards the room's check at the deciding level). Light
  entry areas with `UsedForCheck` = true are styled yellow (one shared
  `IfcSurfaceStyle` `UsedLightEntryArea`); all other elements keep the default
  look.
- **Prisms** — properties `VerticalAngle` and `HorizontalAngle` (`IfcReal`, the
  elevation of the prism direction above the global XY plane and the horizontal
  sweep angle); quantity `Length` (`IfcQuantityLength`, the extrusion length).
- **Sight slab** — quantity `Length` (`IfcQuantityLength`, the slab's horizontal
  extrusion length); properties `HeightAboveFloor` (`IfcLengthMeasure`, the sight
  band's height above the floor) and `ProvidesClearView` (`IfcBoolean`, true
  when the opening's planar clear view passed). Slabs with
  `ProvidesClearView` = true are styled yellow (one shared `IfcSurfaceStyle`
  `UsedPlanarClearViewSlab`); obstructed slabs keep the default look.

Per room the node writes an **IfcGroup** named after the room's first space,
relating all of the room's light entry areas, prisms and sight slabs
(`IfcRelAssignsToGroup`) and referenced in the room's storey
(`IfcRelReferencedInSpatialStructure`). Its `ZDB_LightEntryData` set carries the
combined check values: `LightEntryToFloorRatio` (the combined actual ratio),
`RequiredLightEntryToFloorRatio` (the deciding required ratio), `SpaceNames`
(`IfcLabel`, the room's space names joined with `"; "`), `RoomArea`,
`TotalLightEntryArea` (`IfcAreaMeasure`) and `RelevantRoomDepth`
(`IfcLengthMeasure`, the room depth of the opening whose required ratio decided
the check). Rooms whose floor area is not determinable keep the group but lose
the ratio and area properties.

## How it works

The `light_exposure` node caches the two prisms and the reduced area per opening
(through its result's `clear_prism_key`, `light_prism_key` and
`exposed_geometry_key` fields) plus the sight slab of every planar-evaluated
opening (`planar_prism_key`). This node resolves each cached mesh and flattens
its planar face groups into an `IfcPolygonalFaceSet`, written as the Body of one
element per part. All exported property and quantity values come from the
`light_exposure` node's result models.

## Notes

- Requires an `output_dir` on the execution context (set by the workflow).
- Just like `opening_surface_ifc_generator`, an opening whose geometry is
  missing produces an error element, while the other parts of that opening are
  still written.
- Openings whose adjacent space matches none of the bound rooms stay ungrouped
  (their elements are still written).
