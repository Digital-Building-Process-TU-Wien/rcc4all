---
title: Tilt of Components
description: Measures the tilt of building components (walls/slabs as 2D surfaces, elongated elements as 1D axes, pipe fittings as traced paths with slope and sag checks) and flags components whose tilt violates the configured comparison threshold.
categories: geometry
---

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
  **sag** — the depth of any interior dip along the
  path, which an endpoint-based slope cannot see. The check is fail-closed: a
  fitting with fewer than two sockets, an incomplete path, or any socket not
  covered by a completed trace — as well as missing or empty geometry — is
  flagged with `actual_value="unmeasurable"` and counts as failed.

## Use case example

- Check whether all walls in a model are vertical (2D category, "greater than
  lower limit" with lower limit `89°`).
- Check whether all columns are plumb (1D category).
- Verify that beams are horizontal rather than sagging.
- Check that drainage pipes have the required slope (1D category).
- Check that flue-gas pipe fittings are inclined by at least `1°` without
  interior sags. Set `tolerance` to `0` for a strict `1°` minimum —
  the shared tolerance shifts the effective angle limit (default `0.1°`
  lowers it to `0.9°`). Pair this node with `pipe_port_flow_check` when the
  fitting must also rise in the flow direction.

## Settings

| Setting | Type | Default | Description |
|---------|------|---------|-------------|
| Element category | `2d` / `1d` / `pipe_fittings` | `2d` | `2d` measures walls & slabs (two largest surfaces); `1d` measures elongated elements (longitudinal axis); `pipe_fittings` traces the pipe path of fittings (bends, tees, reducers) between their sockets. |
| Comparison method | enum | `greater_than_lower` | How the measured tilt is checked against the limits (see below). |
| Limit unit | `deg` / `slope_percent` | `deg` | Unit of the limits below. `slope_percent` is percent slope (rise over horizontal run × 100), converted to degrees before comparison. Tolerance and the horizontal separation angle always use degrees; results are always reported in degrees. |
| Lower limit | `number` | `0` | Tilt is flagged when it is greater than this value (method `greater_than_lower`). Entered in the limit unit. |
| Upper limit | `number` | `90` | Tilt is flagged when it is below this value (method `less_than_upper`). Entered in the limit unit. |
| Interval lower | `number` | `0` | Lower barrier for the interval methods. Entered in the limit unit. |
| Interval upper | `number` | `90` | Upper barrier for the interval methods. Entered in the limit unit. |
| Exact value | `number` | `0` | Target value for method `exact_value`: a deviation from it larger than the tolerance is flagged. Entered in the limit unit. |
| Horizontal separation angle (°) | `number` | `5` | Maximum horizontal angle deviation between two triangles to still count as the same surface (merges facets of curved/round objects). Only used by the 2d category. |
| Sag tolerance (m) | `number` | `0.001` | Maximum depth of a local dip along a traced fitting path before it is flagged. Only used by the pipe_fittings category. |
| Tolerance (°) | `number` | `0.1` | Shared tolerance added to/subtracted from the angle limits when flagging. Does not apply to the pipe_fittings sag check (see Sag tolerance). |

### Comparison methods

| Value | Flags when |
|-------|-----------|
| `greater_than_lower` | `tilt > lower_limit + tolerance` |
| `less_than_upper` | `tilt < upper_limit - tolerance` |
| `inside_interval` | `interval_lower - tolerance < tilt < interval_upper + tolerance` |
| `outside_interval` | `tilt < interval_lower - tolerance` or `tilt > interval_upper + tolerance` |
| `exact_value` | `abs(tilt - exact_value) > tolerance` |

A single interval pair is reused by both interval methods because only one
comparison method is active at a time.

With `limit_unit = slope_percent`, each limit is converted with
`degrees(atan(value / 100))` before the comparison above (e.g. `1 %` ≈
`0.5729°`, `100 %` = `45°`); the formulas then use degrees and the degree-based
tolerance. No finite percentage reaches `90°`, so vertical limits must be
entered in degrees.

## Inputs

- **Express IDs** (required): a list of fully qualified element references
  (`<slug>:expr:<id>`). Typically connected to the output of an
  `ifc_element_filter`. Each reference resolves against the model named inside
  it, so mixed-model lists are allowed. An unbound required input fails input
  validation; an empty bound list processes zero elements.

## Outputs

The result is a slim, structured check per element. The executor wraps every
node result in an envelope `{ label, type, result }`, where `label`
(runtime-assigned name) and `type` (`"tilt_of_components"`) live on the outer
envelope — the node's `result` object itself carries only the fields below:

- `summary_element_count` (elements processed), `summary_passed_count` /
  `summary_failed_count` (element-level: elements with at least one flagged
  surface/axis/path vs. none), and `summary_check_count` (total number of
  surface/axis/path checks across all elements).
- `passed_express_ids`, `failed_express_ids`: flat lists of qualified references
  partitioning the measured elements.
- `elements`: ordered list of
  - `express_ids` (list, normally a single qualified reference), `class_name`
    (IFC class or `unknown`)
  - `failed`: true when at least one check was flagged
  - `checks`: list of `TiltCheck`:
    - `key`: `"surface_0"` / `"surface_1"` (2D), `"axis"` (1D), or
      `"path_{i}_slope"` / `"path_{i}_sag"` per traced path (pipe fittings)
    - `check_parameter`: `"angle"` (slope) or `"dip depth"` (sag)
    - `expected_value`: human-readable pass condition combined from the
      comparison method and limits (e.g. "less than or equal to X")
    - `actual_value` (° or m, as string), `unit` (`"deg"` or `"m"`), `missing`
      (`true` for unmeasurable checks), `passed`
    - `expected_value_condition`, `expected_value_min`, `expected_value_max`:
      always `""` (the whole expectation is captured in `expected_value`)

A 2D element yields up to two checks (front/back surfaces); a 1D element yields
one check (its axis); a pipe fitting yields two checks per traced path (slope +
sag) — one path with two checks for a two-socket fitting, one path per socket
for tees and crosses.
`summary_check_count` counts individual checks, not elements.

A 1D `actual_value` is either the measured angle or `"unmeasurable"` (no dominant
elongation direction); unmeasurable elements always count as failed. The same
applies to pipe fittings whose sockets or paths cannot be fully traced, and to
pipe fittings without any geometry at all.

### Pipe-fitting path checks

The **slope** of a traced path is the direction-agnostic angle between its
endpoints (`atan(rise / horizontal run)`), compared with the configured
comparison method — e.g. "less than upper limit" with upper limit `1°` fails
paths that rise by less than `1°`. For tees and crosses each arm is measured
from its socket to the estimated junction point, so a horizontal main run is
flagged independently of a rising branch. The **sag** check measures the deepest
interior local minimum of the traced profile below the maxima on both sides; a
dip deeper than the sag tolerance is flagged even when the overall slope is
sufficient (an S-bend with an interior dip would pass the slope check alone).
Slices contaminated by junctions or miter corners are excluded from the sag
profile, and the sag tolerance (`1 mm` by default) absorbs tessellation noise.
Slope is rounded to 2 decimals and dip depth to 4 decimals (0.1 mm) before
comparison, so the reported `actual_value` always matches the pass/fail
decision; the sag check uses only `sag_tolerance`, not the angle `tolerance`.

## Helper geometry

Flagged checks store a helper geometry in the geometry cache for visualization:

- 2D: the flagged surface triangles under `inter:tilt_surface_<ref>_<index>`
- 1D: a thin axis cylinder under `inter:tilt_axis_<ref>`
- Pipe fittings: a thin tube along each failed traced path under
  `inter:tilt_path_<ref>_<index>`

where `<ref>` is the element's full qualified reference (`<slug>:expr:<id>`).

Unmeasurable 1D elements and pipe fittings cache nothing (there is no
meaningful axis/path to draw).

These are `inter:` helper keys and can be passed to geometry consumers such as the collision and measurement nodes.

## Notes on openings

For walls containing window/door openings, the opening void is already subtracted
from the wall mesh, so the two-largest-surfaces approach still identifies the
correct front/back faces. Dedicated openings (`IfcRelVoidsElement`) handling is
not implemented in this version.

## Composite / decomposed elements

Some models express a composite element (e.g. a multi-layer wall) as an element
decomposed via `IfcRelAggregates` (or nested via `IfcRelNests`) into
`IfcBuildingElementPart` sub-elements, each with its own Body geometry. When
such an element has no own tessellated `Body` mesh, the shared geometry cache
synthesizes a combined mesh from all of its parts (recursively, using boolean
union) before the node measures it as a whole. The parts themselves remain
listed and measured independently, so a whole wall and its layers both appear
in the result.
