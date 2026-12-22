---
title: Get Element Creation Position Door
description: Retrieves footprint points (P1-P7) of IFC door openings for element creation.
categories: IFC, Geometry
---

The `get_element_creation_position_door` node extracts footprint points from the footprint of IFC door openings. It uses each opening's `ObjectPlacement` to calculate world coordinates at bottom elevation; in the default (unbound) case a **door** anchors its front/back split to the **door's** positive local Y-axis, falling back to the opening axis only when the door direction is not (near-)parallel to the opening's through-wall axis (the element is then skipped).

When **Space express IDs** are bound, the points describe the side facing the matched adjacent space instead of the placement-based default: P1–P6 move to the space-facing side. Spaces on both sides yield one entry per side. **Center mode (P7) is fully independent of the space input**: it always returns exactly one centroid entry per element — no filtering, no per-side duplication.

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
- P1-P4: 4 corner points — P1 is the LEFT corner of the front side as seen by an observer looking along the front direction, then P1 → P2 → P3 → P4 runs clockwise in plan view
- P1/P2/P5 always describe the front (space-facing) side; P3/P4/P6 the opposite back side
- P5: Midpoint between P1 and P2
- P6: Midpoint between P3 and P4
- P7: Centroid (geometric center)
- P1-P6 require at least 4 bottom vertices; fewer yield an error entry in side modes (P7 still works from the centroid)
- For >4 bottom vertices: OBB-based (Oriented Bounding Box) corner finding
- "Front" is the placement's local +Y; for a **door** without a bound space input this is the **door's** positive Y-axis (its placement), falling back to the opening's axis only when the door direction is not (near-)parallel to the opening's through-wall axis — in which case the element is skipped. For a **wall**, and in the opening-referenced default, "Front" is the opening direction (the placement's local +Y). With a bound space input it is the side facing the matched adjacent space (P1–P6 only, one entry per side when spaces lie on both sides), anchored to the opening.

## Settings

| Name | Type | Default | Description |
|------|------|---------|-------------|
| `point_index` | `1-7` | `7` | Which footprint point to return: 1-4 = corners (P1 = left corner of the front side as seen looking along the front direction, then clockwise), 5-6 = midpoints, 7 = center point. P1-P6 require at least 4 bottom vertices. Point 7 is independent of the space input: exactly one entry per element. |

## Inputs

| Name | Type | Description |
|------|------|-------------|
| `express_ids` | `list[str]` | List of IFC element references in format `<slug>:expr:<id>` (e.g. `main:expr:18334`). Side modes (P1–P6) process doors and walls; center mode (P7) processes any element type. All IDs in the list are processed. |
| `space_express_ids` | `list[str] \| None` | Optional list of IFC space references (`<slug>:expr:<id>`) that select which footprint side the points describe. Bind an `ifc_element_filter` output (spaces) here. A **bound** input activates the selection — even bound empty, in which case no space can match and every element is skipped (empty result); an **unbound** input (the default) keeps the placement-based side. Inert for point_index 7 (center mode). |

## Outputs

| Name | Type | Description |
|------|------|-------------|
| `elements` | `list[ElementPositionResult]` | List of element positions. One entry per successfully processed element — one per side (P1–P6 only) when bound spaces lie on both sides of the host; center mode always yields exactly one entry per element. |
| `errors` | `list[ElementPositionError]` | Per-element failures with a reason; the affected elements are not part of `elements`. The room-side filter (no matching bound space) is intentional and stays out of `errors`. |

## ElementPositionResult Structure

| Name | Type | Description |
|------|------|-------------|
| `element_type` | `str` | The IFC entity type (IfcDoor, IfcWall; any element type in center mode). |
| `express_id` | `str` | The qualified element reference (`<slug>:expr:<id>`). Shared by both entries when spaces lie on both sides. |
| `point_index` | `int` | Which point was returned (1-7). P1-P6 require at least 4 bottom vertices. |
| `position` | `list[float]` | World coordinates `[x, y, z]` in meters at bottom elevation (rounded to 3 decimals). |
| `rotation` | `ElementRotation \| None` | Euler rotation angles (X°, Y°, Z°) in degrees (0-360). None if placement not available. |
| `selected_surface` | `"front" \| None` | Which footprint side the point describes with space selection active: always `front` (the side facing this entry's matched adjacent space). None without space selection. |
| `adjacent_space_ref` | `str \| None` | Qualified reference of the matched adjacent space that selected this entry's side. None without space selection. |

## ElementRotation Structure

| Name | Type | Description |
|------|------|-------------|
| `rotation_x` | `float` | Rotation around global X-axis in degrees (0-360). |
| `rotation_y` | `float` | Rotation around global Y-axis in degrees (0-360). |
| `rotation_z` | `float` | Rotation around global Z-axis in degrees (0-360). |

## ElementPositionError Structure

| Name | Type | Description |
|------|------|-------------|
| `express_id` | `str` | The qualified element reference (`<slug>:expr:<id>`) that could not be processed. |
| `element_type` | `str \| None` | IFC entity type when the element could be resolved; None for unknown references. |
| `point_index` | `int` | The requested footprint point (1-7). |
| `error` | `str` | Fixed failure reason: `invalid element reference`, `element not found`, `unsupported element type` (side modes accept doors and walls only), `door has no associated opening`, `no adjacent space bounds this door` (space-side resolution), `door direction not parallel to opening` (default door-placement split), `space direction not parallel to opening` (room-side resolution), `no tessellatable geometry`, `fewer than 4 bottom vertices`, `no object placement`, `degenerate footprint`, `wall clipping failed`, `footprint points cannot be computed`, `curved wall door footprint cannot be reconstructed` or `geometry processing failed`. |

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

Doors resolve their side through a **source cascade**: the **door product's
own** `IfcRelSpaceBoundary` records first, then the opening void's — the host
wall is never consulted, so a wall spanning several rooms never over-assigns a
door to a room the door itself does not bound. `IfcWall` inputs are their own
host. A door with no boundary at door or opening level is reported as an error
(`no adjacent space bounds this door`); a door whose boundaries exist but
match no bound space stays an intentional silent skip.

- P1/P2/P5 always describe the side facing the matched space (P3/P4/P6 the
  opposite side); the former `space_surface = "opposite"` option was removed.
  P7 (centroid) never moves — and is fully independent of the space input:
  center mode always returns exactly one entry per element, without filtering
  or per-side duplication.
- Spaces on **both sides** of the host yield **two entries**, one per side
  (P1–P6 only): each describes the points facing its own space
  (`adjacent_space_ref` names it), so with `point_index = 1` one entry sits on
  each face of the wall. Consumers counting elements should de-duplicate by
  `express_id`.
- Elements whose host is not bounded by any bound space are **skipped**
  (P1–P6 only): no result entry, no count. A bound but **empty** space list
  matches no host, so every element is skipped and the result is empty. Center
  mode (P7) ignores the space input entirely.
- The side is only flipped when it is unambiguous: the facing direction must
  run parallel to the opening's local Y axis (the opening direction).
  Otherwise the element is reported as a per-element error
  (`space direction not parallel to opening`) rather than guessed.

Typical wiring: an `ifc_element_filter` with
`IfcDoor` (or `IfcWall`) feeds **Express IDs**, and a second `ifc_element_filter`
with `IfcSpace` — e.g. all spaces of one fire compartment — feeds **Space
express IDs**.

## Algorithm

In center mode (point_index = 7) each element directly yields its footprint
centroid — doors from their hosting opening (clipped to the wall when
over-thick), everything else from its own geometry — and the adjacent-space
selection is skipped entirely. The steps below describe the side-point path:

1. Load each `IfcDoor` entity by express ID and find the associated `IfcOpeningElement` via `IfcRelFillsElement` relation
2. Find associated wall via `IfcRelVoidsElement` relation (for thickness detection only; the host wall is never used for space-boundary resolution)
3. Tessellate 3D geometry of the opening and extract bottom vertices (minimum Z elevation)
4. For 4+ bottom vertices: Transform vertices to local coordinate system, use the front axis (the **door's** positive local +Y without a bound space input, the opening's local +Y otherwise, or the space-facing direction when spaces are bound) as front/back separator, assign P1-P4 via the world lateral axis (left/right of an observer looking along the front axis), calculate P5-P6 midpoints and P7 centroid
5. For >4 bottom vertices: Calculate OBB (Oriented Bounding Box) and determine 4 extreme corners via min/max
6. Thickness Detection: Compare opening and wall thickness, clip opening vertices to wall bounds (>1% tolerance, placement-aligned)
7. Fewer than 4 bottom vertices or a missing `ObjectPlacement` produce an error entry instead of a result (no centroid fallback)
8. Rotation: Calculate full placement matrix from `ObjectPlacement`, extract Euler angles (X, Y, Z) and store in result
9. Return requested point; elements that cannot be processed are collected in `errors` with a reason

## Curved-wall doors (faceted host)

A door whose host wall is a curved (faceted) surface — e.g. a round wall whose
cylinder band is tessellated into thin facets — is a radial wedge: its opening
has a fanned base with fewer than 4 bottom vertices, so the flat-wall OBB
footprint cannot represent it. The node detects this host geometry and
reconstructs the annular-sector footprint from the host wall band instead:

- **Detection:** the host mesh is grouped into smooth surface regions; a region
  whose normals span more than ~2° counts as curved. The host is treated as
  curved for this door when a curved region's bounding box overlaps the opening
  cutter *and* the curved area share reaches the 25% minimum — a flat wall with a
  tiny rounded corner near the opening stays on the flat path.
- **Side modes (P1–P6):** the footprint is replaced by the reconstructed
  annular-sector corners — outer/inner arc points at the jamb angles, bounded by
  the host wall band within the opening's angular span. The flat-wall OBB corner
  extraction and the thickness/clipping step are skipped, because the footprint
  already follows the real curve. P5/P6 are the arc midpoints (the angular
  bisector at the shared radius), not the midpoints of the straight jamb chord.
- **Center mode (P7):** the centroid is the reconstructed sector's centre point at
  the wall band mid-depth (radial) on the angular bisector — not the 3D mesh
  centroid, which is geometrically wrong for a wedge opening.
- **Fallback:** when the sector cannot be reconstructed (missing geometry,
  insufficient bottom vertices, an unmeasurable wall band) the element is
  reported per element as `curved wall door footprint cannot be reconstructed`.
  It is never silently degraded to the flat-wall OBB path, which would lose the
  curvature and yield geometrically wrong points without an error.

## Notes

- All express IDs in the input list are processed
- **Error reporting:** elements that cannot be processed are reported in `errors` (with a fixed reason) and omitted from `elements`: invalid element references (`invalid element reference`), unknown references (`element not found`), unsupported element types (side modes), doors without associated openings, doors with no space boundary at door or opening level (room mode), missing tessellatable geometry, fewer than 4 bottom vertices, or a missing placement. The room-side filter (boundaries exist but no matching bound space) remains an intentional silent skip, and a wall without any space boundary stays a silent skip in room mode too. A non-parallel resolved room direction is reported as `space direction not parallel to opening`. Degenerate wall clipping is reported per element as `wall clipping failed`, footprint vertex extraction failures as `footprint points cannot be computed` or `degenerate footprint`, an unreconstructable curved-wall sector as `curved wall door footprint cannot be reconstructed`, and unexpected geometry resolution errors as `geometry processing failed`, instead of failing the entire run
- **P1-P6:** Require at least 4 bottom vertices
- **P7:** Available for all elements with geometry (including openings with 3 bottom vertices). A door whose hosting opening degenerates to fewer than 4 bottom vertices during wall-clipping is still a per-element error, even in center mode
- **Geometry fallback:** If tessellation fails for every context type, P1–P6 are derived from the world-axis-aligned bounding-box rectangle — an approximation for rotated elements; P7 (bbox center) stays correct for centrally symmetric shapes
- **Curved-wall doors:** a door in a curved (faceted) host wall is placed on a reconstructed annular-sector footprint (see “Curved-wall doors (faceted host)”). When the sector cannot be reconstructed the element is reported as `curved wall door footprint cannot be reconstructed`
- The algorithm supports IFC2x3 and IFC4 schemas
- Full 3D rotation is supported via placement matrix calculation
- Corner points run clockwise starting from P1, the left corner of the front side (observer looking along the front direction / toward the bound space)
- **Thickness Detection:** Openings thicker than the wall (>1% tolerance) are automatically clipped to wall thickness
- **Clipping Method:** Placement-aligned (oriented to wall placement, not symmetric)
- Rotation is only calculated if `ObjectPlacement` is available
- **Space selection (P1–P6 only):** with a bound space input, elements without a matching adjacent space are skipped; spaces on both sides yield one entry per side, and a bound-empty list skips every element. Center mode (P7) ignores the space input entirely
- `express_id` format: `<slug>:expr:<id>` (e.g. `main:expr:18334`)
- Position coordinates are rounded to 3 decimals (millimeter precision)
