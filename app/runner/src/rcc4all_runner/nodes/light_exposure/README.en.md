---
title: Light Exposure
description: OIB-RL-3 style light exposure check on opening surfaces; per space the exposed opening area is compared to the floor area against a required ratio raised by overhang and room depth.
categories: geometry,validation
---

The `light_exposure` node checks the light exposure (Tageslicht, OIB-RL-3) of openings produced by the `opening_surface` node. Bind `opening_surface`'s `openings` output; run it with `output_type="caps"` and bound spaces (recommended `space_surface="opposite"` so the caps face away from the space). For each opening cap the exposed area is what remains of the cap after subtracting the projected shadows of the bound obstacles under:

1. **Clear view** — a straight prism along the cap normal (`clear_view_distance`).
2. **Angled light incidence** — prisms at `vertical_angle` elevation above the global XY plane (OIB 3.9.1.2: 45° to the horizontal, independent of the cap's tilt), anchored on the cap normal's horizontal azimuth and swept to each side by up to `horizontal_angle` in `angle_step` steps (`light_incidence_distance`). Horizontal caps (light domes) get a single prism perpendicular to the opening surface.

Per space (rooms of interconnected spaces: volumes that intersect or share an element-less `IfcRelSpaceBoundary`), each opening contributes its best exposure at or below a required-ratio level, and the room passes when the accumulated used openings' exposed areas reach the required ratio × floor area (floor area from the spaces' XY footprints). With `planar_clear_view_enabled` (on by default) the room must also pass the **planar clear view** (OIB 3.9.1.1 at a specific height): at least `planar_min_passed_windows` of its openings must provide an unobstructed sight band at `planar_clear_view_height` above the floor elevation, extruded outward by `planar_clear_view_distance` (see below).

## Planar clear view

For each opening used by the room check, a thin horizontal sight band is sliced from the opening's exposed light entry area at the sight height — the floor elevation (the highest `FLOORING` covering matching the opening's footprint, else the space's bottom) plus `planar_clear_view_height`. The band is extruded horizontally away from the facade by `planar_clear_view_distance`; the opening passes when no bound obstacle intersects that sight slab. Because the band is sliced from the already-reduced exposed area, obstructions the exposure check removed (e.g. a column right in front of the window) cannot block it either.

If the used openings do not provide enough unobstructed sight bands, the room check escalates: the unused opening with the smallest required-ratio level joins the used set and the ratio check is redone with it forced — one opening per round, until the requirement is met or no candidates remain. Each opening's status (`passed`, `obstructed`, `wrong_elevation` — nothing exposed at the sight height, or `unsuitable` — horizontal caps/light domes) is reported in the result.

## Required ratio ladder

The required ratio starts at the standard `required_ratio` (0.12 by default). With `overhang_bonus_enabled` it rises with the overhang in front of the opening (the largest obstruction distance of the bound `overhang_obstacles` in the cap plane): above `overhang_bound1` it becomes `overhang_ratio2`, above `overhang_bound2` it becomes `overhang_ratio2` plus `overhang_extra_ratio` per started `overhang_extra_distance`. With `room_depth_increase_enabled`, deep rooms add `room_depth_extra_ratio` per started `room_depth_interval` beyond `room_depth_limit`. Only the elements bound to `overhang_obstacles` raise the ladder, and only when they are of the **same building as the space** (resolved from the opening's host; unresolvable counts as same). A same-building element bound to both lists is demoted to overhang-only — it is removed from the light-obstruction set (casts no shadow) — while a different-building overhang element still obstructs light when bound to `obstacles`; all bound `obstacles` obstruct light.

## Inputs

| Name | Type | Description |
|------|------|-------------|
| `openings` | `list[OpeningSurface]` | Opening surfaces from `opening_surface` (bind its `openings` output) |
| `obstacles` | `list[str]` | Fully qualified references of obstructing elements (walls, slabs, roofs, columns, balconies, neighbouring buildings) |
| `overhang_obstacles` | `list[str]` | Fully qualified references of the projecting elements (balconies, slabs, roofs, canopies) of the same building as the space, which raise the overhang ladder |

`openings` and `obstacles` are required; `overhang_obstacles` is optional (defaults to none) and only matters while `overhang_bonus_enabled`. All obstacle inputs are explicit binding only — there is no whole-model fallback. Openings without an `adjacent_space_ref` (space selection inactive) fail validation.

## Result

- `summary_space_count` / `summary_passed_count` / `summary_failed_count` — rooms checked / passed / failed (failed = ratio or planar check failed).
- `summary_planar_passed_count` / `summary_planar_failed_count` — rooms that passed / failed the planar clear view check.
- `passed_space_express_ids` / `failed_space_express_ids` — member spaces of passed/failed rooms.
- `elements` — per-room harmonized check results (`light_exposure_ratio` plus `planar_clear_view` while enabled), bindable to `bcf_output` elements; each room also carries its space names, floor area, combined exposed area, ratio, deciding required ratio, the last-added used opening's room depth and its sight windows (`planar_passed_windows` / `planar_required_windows`).
- `openings` — per-opening data: cap area, exposed area, best angle, overhang distance, required-ratio level, room depth, the light entry area per required-ratio level (`levels`, one entry per distinct overhang level), `used_for_check` (true when the opening is in the final escalation round's used set), both prisms' direction elevation and extrusion length (`clear_prism`, `light_prism`), the planar clear view status (`planar_clear_view`) and its sight-slab geometry key (`planar_prism_key`).
- `errors` — per-opening/space/obstacle failures; affected entries are skipped.

## Workflow

`File Input` → `Ifc Element Filter` (hosts) → `opening_surface` (`output_type="caps"`, `space_surface="opposite"`, spaces bound via a second `Ifc Element Filter` on `IFCSPACE`) → `openings` → **light_exposure** ← `obstacles` ← `Ifc Element Filter` (potentially obstructing elements incl. columns) ← `overhang_obstacles` ← `Ifc Element Filter` (only the projecting elements that raise the overhang ladder; optional). Optionally: `elements` → `bcf_output`; or `openings` + `elements` → `light_exposure_ifc_generator`.

## Notes

- Openings whose cap geometry is missing or degenerate are reported in `errors` and excluded; the room check proceeds with the remaining openings.
- Rooms whose floor area cannot be determined fail with missing checks (ratio and planar).
- An opening is `used_for_check` when it is in the final escalation round's used set; failed rooms report their closest attempt's used set.
- Obstacles that cannot be repaired watertight, or whose boolean intersection fails, are reported in `errors` and skipped.
- Horizontal caps (light domes) get a single light direction perpendicular to the opening surface, with no horizontal sweep; tilted caps (skylights) share the vertical windows' `vertical_angle`-to-XY light directions.
- Horizontal caps are `unsuitable` for the planar clear view; openings with nothing exposed at the sight height are `wrong_elevation`. All bound `obstacles` count for the planar obstruction test; `overhang_obstacles` never block the sight band (a same-building element bound to both lists is demoted to overhang-only).
