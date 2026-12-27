---
title: Pipe Port Flow Check
description: Checks whether IFC SOURCE/SINK distribution ports point the configured way — rising keeps the SOURCE above the SINK, falling below.
categories: geometry
---

The `pipe_port_flow_check` node validates the flow direction of IFC elements by
comparing the world-space elevations of their `IfcDistributionPort` pairs. In IFC,
`SOURCE` means flow **leaves** the element and `SINK` means flow **enters** it.

Use it downstream of `tilt_of_components`: bind
`tilt_of_components.passed_express_ids` to this node's `express_ids` input. The
tilt check measures the slope magnitude; this node checks that the measured
slope has the correct sign. Together they verify that, for example, flue-gas
pipes rise continuously in the flow direction.

## Settings

| Setting | Type | Default | Description |
|---------|------|---------|-------------|
| Flow direction | `rising` / `falling` | `rising` | `rising` requires the `SOURCE` port above the `SINK` port; `falling` requires it below. |

A rising check passes only when `z(SOURCE) - z(SINK) > 0`; a falling check passes
only when `z(SOURCE) - z(SINK) < 0`. Equal elevations fail both directions.
Elevation differences are rounded to 0.1 mm (4 decimal places in metres)
before comparison, so differences smaller than 0.05 mm round to `0.0` and fail
both directions. Port elevations are read from `ObjectPlacement` and converted
from the model's project length unit into metres.

## Inputs

- **Express IDs** (required): qualified element references (`<slug>:expr:<id>`).
  Typically bound to `tilt_of_components.passed_express_ids`. An empty bound list
  produces zero elements.

## Outputs

The node reuses the harmonized check schema shared with `tilt_of_components` and
`loi_check`, so `bcf_output` can consume the result directly:

- `summary_element_count`, `summary_passed_count`, `summary_failed_count`,
  `summary_check_count`
- `passed_express_ids`, `failed_express_ids`
- `elements`: one harmonized element per input reference, each with a check per
  `SOURCE`/`SINK` pair:
  - `key`: `sink_<sink_id>_source_<source_id>`
  - `check_parameter`: `"elevation difference"`
  - `actual_value`: signed `z(SOURCE) - z(SINK)` in metres
  - `unit`: `"m"`
  - `expected_value`: e.g. `"SOURCE more than 0 m above SINK"`

## Behavior and edge cases

- Any IFC entity with `SOURCE`/`SINK` ports is supported, including straight pipe
  segments and fittings such as bends, tees, and crosses.
- Ports attached through `IfcRelNests` or `IfcRelConnectsPortToElement` are
  supported. Port positions come from `ObjectPlacement` and are converted
  from the model's project length unit into metres.
- For elements with multiple ports, every `SOURCE` × `SINK` combination is
  checked separately; the element passes only if every pair passes. This is a
  net port-elevation check, not a continuous path check; local slope and sag
  along fittings are covered by `tilt_of_components` (`pipe_fittings`).
- Ports with `NOTDEFINED` or `SOURCEANDSINK` flow direction are ignored.
- Missing or unknown entities, missing ports, missing/invalid port placements,
  and elements without at least one `SOURCE` and one `SINK` port fail closed
  with one synthetic `unmeasurable` check (key `flow_unknown_entity`,
  `flow_missing_ports`, or `flow_missing_placement`). Unmeasurable elements
  count as failed and contribute one check to `summary_check_count`.
- A horizontal pair fails for both directions because the elevation difference
  must be strictly positive or negative. Differences below 0.05 mm round to
  `0.0` and are treated as equal.