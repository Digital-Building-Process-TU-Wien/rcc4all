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
  supported. Port positions come from `ObjectPlacement`.
- For elements with multiple ports, every `SOURCE` × `SINK` combination is
  checked separately; the element passes only if every pair passes.
- Ports with `NOTDEFINED` or `SOURCEANDSINK` flow direction are ignored.
- Missing or unknown entities, missing ports, missing/invalid port placements, and
  elements without at least one `SOURCE` and one `SINK` port fail closed with one
  `unmeasurable` check.
- A horizontal pair fails for both directions because the elevation difference
  must be strictly positive or negative.

## Example

TRVB H 105 flue-gas pipes should rise in the flow direction. Configure an
upstream `tilt_of_components` Node with category `1d`, comparison method
`less_than_upper`, and upper limit `1°`, then bind its `passed_express_ids`
output to this node with `flow_direction = rising`. Pipes that
are too flat are already filtered upstream; pipes whose `SOURCE` port is below
their `SINK` port are flagged here.