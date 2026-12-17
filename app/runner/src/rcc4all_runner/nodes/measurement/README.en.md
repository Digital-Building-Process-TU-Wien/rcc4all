---
title: Measurement
description: Compute geometric measurements (volume, surface area, component height, minimum distance between elements, distance to reference) of IFC elements or cached geometries.
categories: Measurement
---

The `measurement` node computes geometric measurements of IFC elements or other cached geometries (e.g., intersection meshes from the collision node). Each measurement is reported per element with its reference, value, and any error. The node supports volume, surface area, component height, minimum distance between elements, and distance to reference computations.

## Use case example

- Compute the volume of all walls in a model
- Measure surface areas of elements for material estimation
- Measure the volume of collision intersection meshes to quantify overlap
- Measure the minimum distance between elements (e.g., to verify clearance between components)

## Settings

### Measurement type

The type of measurement to compute.

| Value | Label | When to use |
|-------|-------|-------------|
| `volume` | **Volume** | Compute the 3D volume of each element. Requires watertight geometry; non-watertight meshes are repaired or reported as errors. |
| `surface_area` | **Surface area** | Compute the total surface area of each element. Works on any mesh. |
| `component_height` | **Component height** | Compute the extent of an element along a direction vector. Default direction [0,0,1] computes vertical height. Works on any mesh. |
| `distance_between` | **Minimum distance between elements** | Compute the minimal surface-to-surface distance between element pairs using the List A / List B pattern. See Notes for details. Works on any mesh. |
| `distance_to_reference` | **Distance to reference** | Compute the minimal distance from each element to a reference point or plane. See Notes for details. Works on any mesh. |

### Direction

Only used when **Measurement type** is `component_height`. Specifies the direction vector for extent computation.

- **Default**: `[0.0, 0.0, 1.0]` (vertical height)
- **Format**: List of 3 finite floats `[x, y, z]` (wrong lengths and non-finite values are rejected at validation)
- **Normalization**: The direction is normalized internally; only the direction matters, not the magnitude
- **Zero direction**: If the direction is zero-length (e.g., `[0.0, 0.0, 0.0]`), an error entry `undefined direction` is produced per element
- **Examples**:
  - `[0, 0, 1]` → Vertical height (Z extent)
  - `[1, 0, 0]` → Horizontal extent along X axis
  - `[0, 1, 0]` → Horizontal extent along Y axis

### Reference type

Only used when **Measurement type** is `distance_to_reference`. Specifies whether to compute distance to a point or a plane.

- **Default**: `point`
- **Format**: String enum: `"point"` | `"plane"`

### Reference point

Only used when **Measurement type** is `distance_to_reference`. Specifies the reference point for distance computation.

- **Default**: `[0.0, 0.0, 0.0]` (world origin)
- **Format**: List of 3 finite floats `[x, y, z]` in metres (wrong lengths and non-finite values are rejected at validation)
- **Usage**:
  - For `reference_type: point` → Distance computed to this point
  - For `reference_type: plane` → This point serves as the plane origin

### Reference normal

Only used when **Measurement type** is `distance_to_reference` and **Reference type** is `plane`. Specifies the normal vector of the reference plane.

- **Default**: `[0.0, 0.0, 1.0]` (XY plane, horizontal)
- **Format**: List of 3 finite floats `[x, y, z]` (wrong lengths and non-finite values are rejected at validation)
- **Normalization**: The normal is normalized internally; only the direction matters, not the magnitude
- **Zero normal**: If the normal is zero-length (e.g., `[0.0, 0.0, 0.0]`), an error entry `undefined normal` is produced per element

## Inputs

- **List A** (optional): First list of fully qualified geometry cache keys
  (`<slug>:expr:<id>` for IFC elements, `gen:<object_id>` for generated geometry,
  `inter:<id>` for helper/intersection geometry). IFC references resolve against the
  model named inside them; `gen:` and `inter:` keys are read from the shared geometry
  cache. Mixed-model lists are allowed. An empty list yields zero measurements.
  - **Dict input**: Also accepts a dict (e.g., the `operation_meshes` output from the collision node). The dict's non-null values (stored operation-mesh cache keys) are used.
- **List B** (optional): Second list of element references (same format as List A). When empty, pairs are formed within List A (both directions). When non-empty, computes cartesian product A×B (one direction per pair). A dict whose values are all null is treated like an empty List B. **Only used in `minimum distance between elements` mode; ignored in all other modes.**

## Outputs

- **Type**: The measurement type used (e.g., `volume`, `surface_area`, `component_height`, `distance_between`, `distance_to_reference`)
- **Unit**: The unit of measurement (`volume_unit` for volume, `area_unit` for surface area, `length_unit` for component height, minimum distance between elements, and distance to reference; values are in metres, m³ and m² respectively)
- **Measurements**: List of measurements, each containing:
  - `reference`: The geometry cache key (e.g., `main:expr:123`, `gen:abc`), or for `distance_between`: `<keyA>_<keyB>` (directional, **NOT** sorted)
  - `value`: The measured value (null if geometry missing or measurement failed)
  - `error`: Error reason if measurement failed (e.g., `no cached geometry`, `non-watertight`, `empty geometry`)

## Example Configuration

### Example 1: Volume of specific elements

**Settings:**
- Measurement type: `volume`

**Inputs:**
- List A: `["main:expr:101", "main:expr:102", "main:expr:103"]` (three walls)

**Output:**
```json
{
  "type": "volume",
  "unit": "volume_unit",
  "measurements": [
    { "reference": "main:expr:101", "value": 2.5, "error": null },
    { "reference": "main:expr:102", "value": 3.1, "error": null },
    { "reference": "main:expr:103", "value": 1.8, "error": null }
  ]
}
```

### Example 2: Surface area of multiple elements

**Settings:**
- Measurement type: `surface_area`

**Inputs:**
- List A: `["main:expr:1", "main:expr:2"]`

**Output:**
```json
{
  "type": "surface_area",
  "unit": "area_unit",
  "measurements": [
    { "reference": "main:expr:1", "value": 45.2, "error": null },
    { "reference": "main:expr:2", "value": 12.8, "error": null },
    ...
  ]
}
```

### Example 3: Component height (vertical)

**Settings:**
- Measurement type: `component_height`
- Direction: `[0.0, 0.0, 1.0]` (vertical height)

**Inputs:**
- List A: `["main:expr:101"]` (one wall)

**Output:**
```json
{
  "type": "component_height",
  "unit": "length_unit",
  "measurements": [
    { "reference": "main:expr:101", "value": 2.8, "error": null }
  ]
}
```

### Example 4: Volume of collision intersection meshes

**Scenario:** A `collision` node (in `intersection_mesh` mode) produced intersection meshes. You want to measure the volume of each overlap.

**Settings:**
- Measurement type: `volume`

**Inputs:**
- List A: `{"main:expr:1__main:expr:2": "inter:intersection_main:expr:1_main:expr:2", "main:expr:3__main:expr:4": "inter:intersection_main:expr:3_main:expr:4"}`

**Output:**
```json
{
  "type": "volume",
  "unit": "volume_unit",
  "measurements": [
    { "reference": "inter:intersection_main:expr:1_main:expr:2", "value": 0.05, "error": null },
    { "reference": "inter:intersection_main:expr:3_main:expr:4", "value": 0.12, "error": null }
  ]
}
```

### Example 5: Distance between two elements (both directions)

**Settings:**
- Measurement type: `distance_between`

**Inputs:**
- List A: `["main:expr:101", "main:expr:102"]` (two separated walls)
- List B: `[]` (empty → pairs within List A, both directions)

**Output:**
```json
{
  "type": "distance_between",
  "unit": "length_unit",
  "measurements": [
    { "reference": "main:expr:101_main:expr:102", "value": 2.5, "error": null },
    { "reference": "main:expr:102_main:expr:101", "value": 2.5, "error": null }
  ]
}
```

### Example 6: Distance to reference point

**Settings:**
- Measurement type: `distance_to_reference`
- Reference type: `point`
- Reference point: `[0.0, 0.0, 0.0]` (world origin)

**Inputs:**
- List A: `["main:expr:101", "main:expr:102"]`

**Output:**
```json
{
  "type": "distance_to_reference",
  "unit": "length_unit",
  "measurements": [
    { "reference": "main:expr:101", "value": 5.2, "error": null },
    { "reference": "main:expr:102", "value": 8.7, "error": null }
  ]
}
```

### Example 7: Error handling

**Settings:**
- Measurement type: `volume`

**Inputs:**
- List A: `["main:expr:101", "main:expr:999"]` (`main:expr:999` has no cached geometry)

**Output:**
```json
{
  "type": "volume",
  "unit": "volume_unit",
  "measurements": [
    { "reference": "main:expr:101", "value": 2.5, "error": null },
    { "reference": "main:expr:999", "value": null, "error": "no cached geometry" }
  ]
}
```

Other error cases:
- `non-watertight` — Volume computation failed due to non-repairable mesh
- `undefined normal` — Distance to reference with plane + zero-length normal
- `undefined direction` — Component height with zero-length direction
- `empty geometry` — The cached mesh has no vertices or no faces (component height, distance to reference, distance between)
- `distance computation failed` — The exact surface-distance backend (FCL) failed for a pair; the reason is logged to stderr
- `measurement failed` — An unexpected per-element computation error; the reason is logged to stderr

## Units

Cached IFC geometry is tessellated by IfcOpenShell in **metres** (the geometry cache does not convert coordinates back to the model's native units), so all measured values are based on metres:

- **Volume**: reported as `volume_unit` — cubic metres (m³)
- **Area** (surface area): reported as `area_unit` — square metres (m²)
- **Distance** (component height, minimum distance between elements, distance to reference): reported as `length_unit` — metres (m)

## Notes

- **Projected area**: To measure the flat footprint (projected area) of an element, use the `geometry_projection` node to generate the projected footprint mesh, then measure it with the `surface_area` mode here.
- **Watertight requirement**: Volume computation requires watertight geometry. The node attempts to repair non-watertight meshes automatically. If repair fails, the measurement is reported with an error. All other modes work on any mesh.
- **Distance between**: References follow `<keyA>_<keyB>` (directional, **NOT** sorted). With empty List B, each unordered pair is emitted in **both directions** (the distance itself is computed once per unordered pair and reused for both). With non-empty List B, one direction per A×B pair. Distances are exact surface-to-surface distances via FCL triangle BVHs: touching or overlapping surfaces return exactly `0.0`, and a mesh wholly inside another (without touching) reports its positive surface gap. Closest points may lie in face/edge interiors — vertex positions are never used as an approximation. Only elements with tessellated Body geometry are measurable.
- **Distance to reference**: For `plane` mode, the distance is measured from the vertices referenced by the mesh's faces (unreferenced vertices are ignored); if the plane crosses the mesh (min ≤ 0 ≤ max over referenced vertices), distance = 0. Zero normal (e.g. `[0.0, 0.0, 0.0]`) produces error `undefined normal`. Only elements with tessellated Body geometry are measurable.
- **Empty list**: An empty `List A` yields zero measurements.
