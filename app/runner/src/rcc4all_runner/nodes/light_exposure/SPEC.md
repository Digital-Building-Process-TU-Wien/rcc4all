# Light Exposure (`light_exposure`) — Specification

The `light_exposure` node checks the light exposure (Tageslicht, OIB-RL-3) of openings produced by the `opening_surface` node. Bind `opening_surface`'s `openings` output; run it with `output_type="caps"` and bound spaces (recommended `space_surface="opposite"` so the caps face away from the space). For each opening cap the exposed area is what remains of the cap after subtracting the projected shadows of the bound obstacles under:

1. **Clear view** — a straight prism along the cap normal (`clear_view_distance`).
2. **Angled light incidence** — prisms at `vertical_angle` elevation above the global XY plane (OIB 3.9.1.2: 45° to the horizontal, independent of the cap's tilt), anchored on the cap normal's horizontal azimuth and swept to each side by up to `horizontal_angle`. Horizontal caps (light domes) get a single prism perpendicular to the opening surface.

Per room, each opening contributes its best exposure at or below a required-ratio level, and the room passes when the accumulated used openings' exposed areas reach the required ratio × floor area (floor area from the spaces' XY footprints). Rooms are a group of interconnected spaces: volumes that intersect or share an element-less `IfcRelSpaceBoundary`.

## Required ratio ladder

The required ratio depends on overhanging objects from the same building and the depth of the room itself. The required ratio starts at the standard `required_ratio` (0.12 by default). With `overhang_bonus_enabled` it rises with the overhang in front of the opening (the largest obstruction distance of the bound `overhang_obstacles` in the cap plane): above `overhang_bound1` it becomes `overhang_ratio2`, above `overhang_bound2` it becomes `overhang_ratio2` plus `overhang_extra_ratio` per started `overhang_extra_distance`. Only the elements bound to `overhang_obstacles` raise the ladder, and only when they are of the **same building as the space** (resolved from the opening's host; unresolvable counts as same) and their top lies above the opening's cap bottom. A same-building element bound to both lists is demoted to overhang-only — it is removed from the light-obstruction set (casts no shadow) — while a different-building overhang element still obstructs light when bound to `obstacles`; all bound `obstacles` obstruct light. With `room_depth_increase_enabled`, deep rooms add `room_depth_extra_ratio` per started `room_depth_interval` beyond `room_depth_limit`.

## Planar clear view

For each opening used by the room check, a thin horizontal sight band is sliced from the opening's exposed light entry area at the sight height — the floor elevation (the highest `FLOORING` covering matching the opening's footprint, else the space's bottom) plus `planar_clear_view_height`. The band is extruded horizontally away from the facade by `planar_clear_view_distance`; the opening passes when no bound obstacle intersects that sight slab.

If the used openings do not provide enough unobstructed sight bands, the room check escalates: the unused opening with the smallest required-ratio level joins the used set and the ratio check is redone with it forced — one opening per round, until the requirement is met or no candidates remain. Each opening's status (`passed`, `obstructed`, `wrong_elevation`, or `unsuitable`) is reported in the result.

## Room shape coefficient (a/c)

With `room_shape_coefficient_enabled` (off by default) the room is flagged for manual verification when its shape is irregular. The node computes `a/c` — the room's `room_depth` (`a`, maximum used-opening depth) divided by the maximum distance between two vertices of the room footprint (`c`, holes removed) — and fails when below `room_shape_coefficient` (default `0.7`; valid range `0` to `1`).

## Inputs

| Name | Type | Description |
|------|------|-------------|
| `openings` | `list[OpeningSurface]` | Opening surfaces from `opening_surface` (bind its `openings` output) |
| `obstacles` | `list[str]` | Fully qualified references of obstructing elements |
| `overhang_obstacles` | `list[str]` | Fully qualified references of same-building projecting elements (required while `overhang_bonus_enabled` is on) |
| `wintergarden_spaces` | `list[str] \| None` | Optional space references of glazed anterooms (wintergardens); each must also be bound to `opening_surface`'s spaces |

## Wintergarden (glazed anteroom)

A space bound in `wintergarden_spaces` forwards daylight via connecting openings to ordinary rooms. Only the inner-room side is a light entry area (full-cap credit, no prisms, no sight band); the wintergarden side and both sides of a wintergarden↔wintergarden window are excluded. Inner rooms are checked first with standard openings and only fall back on connecting openings if that fails. Wintergarden rooms with connected rooms are checked afterwards against the combined floor area and combined depth (`max(inner-side cast depth + wintergarden-side cast depth)`).

## Result

- `summary_space_count`, `summary_passed_count`, `summary_failed_count`, `summary_planar_passed_count`, `summary_planar_failed_count`
- `passed_space_express_ids`, `failed_space_express_ids`
- `elements`: per-room harmonized `LightExposureSpace` (`HarmonizedElement`) results bindable to `bcf_output` and `light_exposure_ifc_generator`
- `openings`: per-opening measurements, prism keys (`clear_prism_key`, `light_prism_key`, `exposed_geometry_key`, `planar_prism_key`), and status
- `errors`: per-opening/space/obstacle failures; affected entries are skipped

## Notes

- Openings whose cap geometry is missing or degenerate are reported in `errors` and excluded.
- Rooms whose floor area cannot be determined fail with missing checks.
- Obstacles that cannot be repaired watertight or fail boolean intersection are reported in `errors` and skipped.
- Horizontal caps (light domes) get a single light direction perpendicular to the opening surface, with no horizontal sweep.
