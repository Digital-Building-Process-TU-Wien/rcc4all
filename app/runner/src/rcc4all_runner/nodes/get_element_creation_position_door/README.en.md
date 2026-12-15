---
title: Get Element Creation Position Door
description: Retrieves footprint points (P1-P7) of IFC door openings for element creation.
categories: IFC, Geometry
---

The `get_element_creation_position_door` node extracts footprint points from the footprint of IFC door openings. It uses each opening's `ObjectPlacement` to calculate world coordinates at bottom elevation.

When **Space express IDs** are bound, the points describe the side facing the matched adjacent space instead of the placement-based default: P1–P6 move to the space-facing side (or the opposite one, per the **Space surface** setting), P7 stays the centroid. Spaces on both sides yield one entry per side.

## The 7 Points

```
     Front
     ┌───────────┬───────────┐
    P1           P5          P2
     │           │           │
     │   ╲       │       ╱   │
     │     ╲     │     ╱     │
     │       ╲   │   ╱       │
     │         ╲ │ ╱         │
     │     P7  ● │           │  ← Center (Centroid)
     │         ╱ │ ╲         │
     │       ╱   │   ╲       │
     │     ╱     │     ╲     │
     │   ╱       │       ╲   │
     │           │           │
    P4           P6          P3
     └───────────┴───────────┘
     Back
```

**Notes:**
- P1-P4: 4 corner points (clockwise sorted, starting from corner closest to placement location)
- P5: Midpoint between P1 and P2
- P6: Midpoint between P3 and P4
- P7: Centroid (geometric center)
- P1-P6 require at least 4 bottom vertices
- For openings with 3 bottom vertices, only P7 is calculated
- For >4 bottom vertices: OBB-based (Oriented Bounding Box) corner finding
- "Front" is the opening direction (the placement's local +Y); with a bound space input it is the side facing the matched adjacent space (one entry per side when spaces lie on both sides)

## Settings

| Name | Type | Default | Description |
|------|------|---------|-------------|
| `point_index` | `1-7` | `7` | Which footprint point to return: 1-4 = corners (clockwise), 5-6 = midpoints, 7 = center point. P1-P6 require at least 4 bottom vertices. |
| `space_surface` | `"facing_space" \| "opposite"` | `"facing_space"` | Which footprint side the points describe when the space input is bound: the side facing the matched adjacent space or the opposite side. P1-P6 move to the selected side, P7 stays the centroid. Inert when the space input is unbound. |

## Inputs

| Name | Type | Description |
|------|------|-------------|
| `express_ids` | `list[str]` | List of IFC door (or wall) references in format `<slug>:expr:<id>` (e.g. `main:expr:18334`). All IDs in the list are processed. |
| `space_express_ids` | `list[str] \| None` | Optional list of IFC space references (`<slug>:expr:<id>`) that select which footprint side the points describe. Bind an `ifc_element_filter` output (spaces) here. A **bound** input activates the selection — even bound empty, in which case no space can match and every element is skipped (empty result); an **unbound** input (the default) keeps the placement-based side. |

## Outputs

| Name | Type | Description |
|------|------|-------------|
| `elements` | `list[ElementPositionResult]` | List of element positions. One entry per processed element — one per side when bound spaces lie on both sides of the host. |

## ElementPositionResult Structure

| Name | Type | Description |
|------|------|-------------|
| `element_type` | `str` | The IFC entity type (IfcDoor, IfcWall). |
| `express_id` | `str` | The qualified element reference (`<slug>:expr:<id>`). Shared by both entries when spaces lie on both sides. |
| `point_index` | `int` | Which point was returned (1-7). P1-P6 require at least 4 bottom vertices. |
| `position` | `list[float]` | World coordinates `[x, y, z]` in meters at bottom elevation (rounded to 3 decimals). |
| `rotation` | `ElementRotation \| None` | Euler rotation angles (X°, Y°, Z°) in degrees (0-360). None if placement not available. |
| `selected_surface` | `"front" \| "back" \| None` | Which footprint side the point describes with space selection active: `front` (the side facing this entry's matched adjacent space) or `back` (the opposite side). None without space selection. |
| `adjacent_space_ref` | `str \| None` | Qualified reference of the matched adjacent space that selected this entry's side. None without space selection. |

## ElementRotation Structure

| Name | Type | Description |
|------|------|-------------|
| `rotation_x` | `float` | Rotation around global X-axis in degrees (0-360). |
| `rotation_y` | `float` | Rotation around global Y-axis in degrees (0-360). |
| `rotation_z` | `float` | Rotation around global Z-axis in degrees (0-360). |

## Example

### Single Door (P7)

Input:
```json
{
  "settings": {
    "point_index": 7
  },
  "inputs": {
    "express_ids": ["main:expr:18334"]
  }
}
```

Output:
```json
{
  "elements": [
    {
      "element_type": "IfcDoor",
      "express_id": "main:expr:18334",
      "point_index": 7,
      "position": [0.906, 0.0, 0.0],
      "rotation": {
        "rotation_x": 0.0,
        "rotation_y": 0.0,
        "rotation_z": 90.0
      }
    }
  ]
}
```

## Adjacent-space selection

A **bound** **Space express IDs** input redefines which side of the footprint
is "front": the node reads the host's `IfcRelSpaceBoundary` records for the
bound spaces and resolves which side of the host they lie on. An **unbound**
input keeps the placement-based default side.

- With `space_surface = "facing_space"` (default), P1/P2/P5 describe the side
  facing the matched space; with `"opposite"` they describe the far side. P7
  (centroid) never moves.
- Spaces on **both sides** of the host yield **two entries**, one per side: each
  describes the points facing its own space (`adjacent_space_ref` names it), so
  with `point_index = 1` one entry sits on each face of the wall. For P7 both
  entries carry the identical centroid. Consumers counting elements should
  de-duplicate by `express_id`.
- Elements whose host is not bounded by any bound space are **skipped**: no
  result entry, no count. A bound but **empty** space list matches no host, so
  every element is skipped and the result is empty.
- The side is only flipped when it is unambiguous: the facing direction must
  run parallel to the opening's local Y axis (the opening direction).
  Otherwise the element is skipped rather than guessed.

Doors resolve their side via the wall that hosts their opening; `IfcWall`
inputs are their own host. Typical wiring: an `ifc_element_filter` with
`IfcDoor` (or `IfcWall`) feeds **Express IDs**, and a second `ifc_element_filter`
with `IfcSpace` — e.g. all spaces of one fire compartment — feeds **Space
express IDs**.

## Algorithm

1. Load each `IfcDoor` entity by express ID and find the associated `IfcOpeningElement` via `IfcRelFillsElement` relation
2. Find associated wall via `IfcRelVoidsElement` relation (for thickness detection and space-side resolution)
3. Tessellate 3D geometry of the opening and extract bottom vertices (minimum Z elevation)
4. For 4+ bottom vertices: Transform vertices to local coordinate system, use the front axis (local +Y, or the space-facing direction when spaces are bound) as front/back separator, assign P1-P4 via X-min/max, calculate P5-P6 midpoints and P7 centroid, transform back to world coordinates
5. For >4 bottom vertices: Calculate OBB (Oriented Bounding Box) and determine 4 extreme corners via min/max
6. Thickness Detection: Compare opening and wall thickness, clip opening vertices to wall bounds (>1% tolerance, placement-aligned)
7. For <4 bottom vertices: Only calculate P7 (centroid)
8. Rotation: Calculate full placement matrix from `ObjectPlacement`, extract Euler angles (X, Y, Z) and store in result
9. Return requested point

## Notes

- All express IDs in the input list are processed
- Invalid express IDs are silently skipped
- Non-IfcDoor/IfcWall entity types are silently skipped
- Doors without associated openings are silently skipped
- **P1-P6:** Require at least 4 bottom vertices
- **P7:** Available for all openings (including those with 3 bottom vertices)
- The algorithm supports IFC2x3 and IFC4 schemas
- Full 3D rotation is supported via placement matrix calculation
- Corner points are sorted clockwise (starting from corner closest to placement location)
- **Thickness Detection:** Openings thicker than the wall (>1% tolerance) are automatically clipped to wall thickness
- **Clipping Method:** Placement-aligned (oriented to wall placement, not symmetric)
- Rotation is only calculated if `ObjectPlacement` is available
- **Space selection:** with a bound space input, elements without a matching adjacent space are skipped; spaces on both sides yield one entry per side, and a bound-empty list skips every element
- `express_id` format: `<slug>:expr:<id>` (e.g. `main:expr:18334`)
- Position coordinates are rounded to 3 decimals (millimeter precision)
