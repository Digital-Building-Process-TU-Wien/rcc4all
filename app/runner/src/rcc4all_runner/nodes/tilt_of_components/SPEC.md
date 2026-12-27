# Tilt of Components (`tilt_of_components`) — Specification

The `tilt_of_components` node measures the tilt of IFC building components relative
to the horizontal plane and flags components that fall outside a configured limit.
The tilt value always represents the **smaller angle between the component's
dominant surface/axis and the horizontal plane**: a vertical wall or column
measures `90°`, a horizontal slab, beam or pipe measures `0°`.

An **element category** selector decides which algorithm is used for every input
element:

- **2D (walls & slabs):** the mesh triangles are grouped into surfaces by their
  normal vectors. The two largest surfaces (front/back) are measured. Each
  surface's tilt is the average angle of its triangle normals against the
  horizontal plane (complemented to stay under `90°`).
- **1D (elongated elements):** the longitudinal axis is determined as the
  principal component of the element's surface, integrated over its triangles
  weighted by area (area-weighted PCA — the direction of greatest spread), and
  the axis's deviation from the horizontal plane is measured. This works for
  beams, columns, pipes, ducts and other elongated elements regardless of how
  the surface is tessellated, including open tube meshes without end caps. If
  the surface has no dominant elongation direction (e.g. a stub shorter than
  its diameter), the axis is not measurable: the element is **flagged** with
  `actual_value="unmeasurable"` and `missing=true`.
- **Pipe fittings (bends, tees, reducers):** the fitting's sockets (its open
  mouths) are found by clustering the mesh's boundary loops, and the pipe path
  is traced by slicing the mesh with planes perpendicular to the local
  direction (no flow direction is read — the check is direction-agnostic). A
  fitting with two sockets yields one socket-to-socket path; fittings with more
  sockets (tees, crosses) yield one socket-to-junction arm per socket. Each
  traced path yields two checks: the **slope** between its endpoints and the
  **sag** — the depth of any interior dip along the path, which an
  endpoint-based slope cannot see. The check is fail-closed: a fitting with fewer
  than two sockets, an incomplete path, or any socket not covered by a completed
  trace — as well as missing or empty geometry — is flagged with
  `actual_value="unmeasurable"` and counts as failed.

## Settings

| Setting | Type | Default | Description |
|---------|------|---------|-------------|
| Element category (`element_category`) | `2d` / `1d` / `pipe_fittings` | `2d` | `2d` measures walls & slabs (two largest surfaces); `1d` measures elongated elements (longitudinal axis); `pipe_fittings` traces the pipe path of fittings (bends, tees, reducers) between their sockets. |
| Comparison method (`comparison_method`) | enum | `greater_than_lower` | How the measured tilt is checked against the limits (see below). |
| Limit unit (`limit_unit`) | `deg` / `slope_percent` | `deg` | Unit of the limits below. `slope_percent` is percent slope (rise over horizontal run × 100), converted to degrees before comparison. Tolerance and the horizontal separation angle always use degrees; results are always reported in degrees. |
| Lower limit (`lower_limit`) | `number` | `0` | Tilt is flagged when it is greater than this value (`greater_than_lower`). Entered in the limit unit. |
| Upper limit (`upper_limit`) | `number` | `90` | Tilt is flagged when it is below this value (`less_than_upper`). Entered in the limit unit. |
| Interval lower (`interval_lower`) | `number` | `0` | Lower barrier for the interval methods. Entered in the limit unit. |
| Interval upper (`interval_upper`) | `number` | `90` | Upper barrier for the interval methods. Entered in the limit unit. |
| Exact value (`exact_value`) | `number` | `0` | Target value for `exact_value`: a deviation from it larger than the tolerance is flagged. Entered in the limit unit. |
| Horizontal separation angle (`horizontal_separation_angle`) | `number` (°) | `5` | Maximum horizontal angle deviation between two triangles to still count as the same surface. Only used by `2d`. |
| Sag tolerance (`sag_tolerance`) | `number` (m) | `0.001` | Maximum depth of a local dip along a traced fitting path before it is flagged. Only used by `pipe_fittings`. |
| Tolerance (`tolerance`) | `number` (°) | `0.1` | Shared tolerance added to/subtracted from the angle limits when flagging. Does not apply to the `pipe_fittings` sag check. |

### Comparison methods

| Value | Flags when |
|-------|-----------|
| `greater_than_lower` | `tilt > lower_limit + tolerance` |
| `less_than_upper` | `tilt < upper_limit - tolerance` |
| `inside_interval` | `interval_lower - tolerance < tilt < interval_upper + tolerance` |
| `outside_interval` | `tilt < interval_lower - tolerance` or `tilt > interval_upper + tolerance` |
| `exact_value` | `abs(tilt - exact_value) > tolerance` |

With `limit_unit = slope_percent`, each limit is converted with `degrees(atan(value / 100))` before the comparison above (`1 %` ≈ `0.5729°`, `100 %` = `45°`). No finite percentage reaches `90°`, so vertical limits must be entered in degrees.

## Inputs

- `express_ids` (required): qualified element references (`<slug>:expr:<id>`). Unbound input fails validation; an empty bound list processes zero elements.

## Outputs

- `summary_element_count`, `summary_passed_count`, `summary_failed_count`, `summary_check_count`
- `passed_express_ids`, `failed_express_ids`
- `elements`: ordered list of harmonized `TiltsElement` items with `checks`:
  - `key`: `"surface_0"` / `"surface_1"` (2D), `"axis"` (1D), or `"path_{i}_slope"` / `"path_{i}_sag"` (pipe fittings)
  - `check_parameter`: `"angle"` (slope) or `"dip depth"` (sag)
  - `expected_value`, `actual_value` (`"deg"` or `"m"`, or `"unmeasurable"`), `unit`, `missing`, `passed`

### Pipe-fitting path checks

The **slope** of a traced path is the direction-agnostic angle between its endpoints (`atan(rise / horizontal run)`). For tees and crosses each arm is measured from its socket to the estimated junction point. The **sag** check measures the deepest interior local minimum of the traced profile below the maxima on both sides; slices contaminated by junctions or miter corners are excluded. Slope is rounded to 2 decimals and dip depth to 4 decimals (0.1 mm) before comparison.

## Helper geometry

Flagged checks cache helper geometry for visualization:

- 2D: `inter:tilt_surface_<ref>_<index>`
- 1D: `inter:tilt_axis_<ref>`
- Pipe fittings: `inter:tilt_path_<ref>_<index>`

Unmeasurable 1D elements and pipe fittings cache nothing.

## Notes on openings & composite elements

For walls with openings, the opening void is already subtracted from the wall mesh. Composite elements decomposed via `IfcRelAggregates` or nested via `IfcRelNests` into `IfcBuildingElementPart` sub-elements without an own Body mesh are synthesized by the shared geometry cache via boolean union.
