---
title: Light Exposure
description: OIB-RL-3 style light exposure check on opening surfaces; per space the exposed opening area is compared to the floor area against a required ratio raised by overhang and room depth.
categories: geometry,validation
---

The `light_exposure` node checks the light exposure (Tageslicht, OIB-RL-3) of openings produced by the `opening_surface` node. Bind `opening_surface`'s `openings` output; run it with `output_type="caps"` and bound spaces (recommended `space_surface="opposite"` so the caps face away from the space). For each opening cap the exposed area is what remains of the cap after subtracting the projected shadows of the bound obstacles under:

1. **Clear view** — a straight prism along the cap normal (`clear_view_distance`).
2. **Angled light incidence** — prisms at `vertical_angle` elevation above the global XY plane (OIB 3.9.1.2: 45° to the horizontal, independent of the cap's tilt), anchored on the cap normal's horizontal azimuth and swept to each side by up to `horizontal_angle`. Horizontal caps (light domes) get a single prism perpendicular to the opening surface.

Per room, each opening contributes its best exposure at or below a required-ratio level, and the room passes when the accumulated used openings' exposed areas reach the required ratio × floor area (floor area from the spaces' XY footprints). Rooms are a group of interconnected spaces: volumes that intersect or share an element-less `IfcRelSpaceBoundary`.

## Required ratio ladder

The required ratio is dependend on overhanging objects from the same building and the depth of the room itself. The required ratio starts at the standard `required_ratio` (0.12 by default). With `overhang_bonus_enabled` it rises with the overhang in front of the opening (the largest obstruction distance of the bound `overhang_obstacles` in the cap plane): above `overhang_bound1` it becomes `overhang_ratio2`, above `overhang_bound2` it becomes `overhang_ratio2` plus `overhang_extra_ratio` per started `overhang_extra_distance`. Only the elements bound to `overhang_obstacles` raise the ladder, and only when they are of the **same building as the space** (resolved from the opening's host; unresolvable counts as same) and their vertical span overlaps the opening's cap z-range. A same-building element bound to both lists is demoted to overhang-only — it is removed from the light-obstruction set (casts no shadow) — while a different-building overhang element still obstructs light when bound to `obstacles`; all bound `obstacles` obstruct light.   With `room_depth_increase_enabled`, deep rooms add `room_depth_extra_ratio` per started `room_depth_interval` beyond `room_depth_limit`. As each opening may have a different overhang and a different depth, the required percentage of the opening area depends on the specific opening.

## Planar clear view

For each opening used by the room check, a thin horizontal sight band is sliced from the opening's exposed light entry area at the sight height — the floor elevation (the highest `FLOORING` covering matching the opening's footprint, else the space's bottom) plus `planar_clear_view_height`. The band is extruded horizontally away from the facade by `planar_clear_view_distance`; the opening passes when no bound obstacle intersects that sight slab. Because the band is sliced from the already-reduced exposed area, obstructions the exposure check removed (e.g. a column right in front of the window) cannot block it either.

If the used openings do not provide enough unobstructed sight bands, the room check escalates: the unused opening with the smallest required-ratio level joins the used set and the ratio check is redone with it forced — one opening per round, until the requirement is met or no candidates remain. Each opening's status (`passed`, `obstructed`, `wrong_elevation` — nothing exposed at the sight height, or `unsuitable` — horizontal caps/light domes) is reported in the result.

## Room shape coefficient (a/c)

With `room_shape_coefficient_enabled` (off by default) the room is flagged for manual verification when its shape is irregular: in a non-rectangular room the depth in front of the light entry objects can differ from the actual room depth. The node computes the **room shape coefficient** `a/c` — the room's `room_depth` (`a`, the maximum used-opening depth) divided by the **maximum distance between two vertices** of the room footprint (`c`, holes removed) — and the room fails when it drops below the configured `room_shape_coefficient` threshold (default `0.7`; valid range `0` to `1`). A square room with windows on one side gives `a/c ≈ 0.707`, the reference value. When `a` cannot be determined or `c` is zero the check is reported missing (the room already fails on the ratio); an unmeasurable (100 m fallback) cast keeps `a/c ≥ 1`, so it passes rather than being flagged as irregular.

## Inputs

| Name | Type | Description |
|------|------|-------------|
| `openings` | `list[OpeningSurface]` | Opening surfaces from `opening_surface` (bind its `openings` output) |
| `obstacles` | `list[str]` | Fully qualified references of obstructing elements (walls, slabs, roofs, columns, balconies, neighbouring buildings) |
| `overhang_obstacles` | `list[str]` | Fully qualified references of the projecting elements (balconies, slabs, roofs, canopies) of the same building as the space, which raise the overhang ladder |
| `wintergarden_spaces` | `list[str] \| None` | Fully qualified space references of glazed anterooms (wintergardens), e.g. from a `Name` filter on `IFCSPACE`. Each must also be bound to `opening_surface`'s spaces, else the node fails hard |

`openings` and `obstacles` are required; `wintergarden_spaces` is optional (defaults to none). `overhang_obstacles` is required while `overhang_bonus_enabled` is on (and stays optional while the bonus is disabled): an enabled overhang bonus with no overhang filter bound is a hard `ValueError`. All obstacle/space inputs are explicit binding only — there is no whole-model fallback. Openings without an `adjacent_space_ref` (space selection inactive) fail validation.

## Wintergarden (glazed anteroom)

A space bound in `wintergarden_spaces` is treated as a wintergarden — it forwards daylight via openings to normal rooms. An opening between a bound space and an ordinary room is a **connecting** opening (detected by pairing both side-entries of one opening, which share an `express_id`, where one side is a wintergarden space): it is credited to the inner room at **full cap area** at a single required-ratio level — the standard (unobstructed) ratio plus the room-depth extra measured into that room — with no obstruction analysis, no prisms and no slant/overhang credit. Only the **inner-room side** is a light entry area (it carries the full-cap exposed area and the `paired_garden_ref`); the wintergarden-side entry is not a light entry area — its incidence is blocked behind the inner room, so it carries no exposure and no geometry, and is never usable for the wintergarden room itself, carries no planar-sight-band status, and is excluded from the planar escalation candidates and from `planar_min_passed_windows`. A window **between two wintergardens** (two wintergarden sides, no ordinary side) is also a connecting opening but **fully obstructed in both directions**: neither side is a light entry area, so the window is excluded from both wintergardens' checks. A wintergarden's single-side exterior glazing stays a standard analysis.

The inner room is first checked with its standard openings only; when that ratio check fails it is re-checked with the connecting opening. The room counts as *connected* to the wintergarden exactly when a connecting opening ends up in its used set — even if the re-check still fails.

Wintergarden rooms are checked afterwards. A wintergarden with a connected room is checked against the **combined floor area** of the wintergarden plus every connected room (the union of their footprints), using only the wintergarden's standard glazing re-based onto a **combined depth**. Connecting openings join the habitable room's greedy walk **last**, so the wintergarden is only combined when the room actually falls back on a connecting window. The combined depth is the deepest connecting opening between the wintergarden and a connected room, `max(inner-side cast depth + wintergarden-side cast depth)` over the used connecting openings to it. A wintergarden with no connected room is still checked, but **standalone** with only its own floor area, its own standard glazing used as-is (no combined-depth re-base) and its own deciding depth; `connected_space_refs` stays empty and its required ratio is not raised by any combined depth. A bound wintergarden reference that is missing from `opening_surface`'s spaces fails the node hard (`ValueError`) rather than silently running without it.

## Result

- `summary_space_count` / `summary_passed_count` / `summary_failed_count` — rooms checked / passed / failed (failed = ratio or planar check failed).
- `summary_planar_passed_count` / `summary_planar_failed_count` — rooms that passed / failed the planar clear view check.
- `passed_space_express_ids` / `failed_space_express_ids` — member spaces of passed/failed rooms.
- `elements` — per-room harmonized check results, each a `LightExposureSpace` that is exactly the BCF ground-truth `HarmonizedElement` (`express_ids`, `class_name`, `failed`, `checks`), bindable directly to `bcf_output` elements; `checks` carries the `light_exposure_ratio` check plus `planar_clear_view` and `room_shape_coefficient` while enabled, and the room's quantities as informational entries: `floor_area`, `exposed_area`, `room_depth`, `max_room_distance`, `space_names` (member space names, `"; "`-joined), `is_wintergarden` and `connected_space_refs` (wintergarden rooms only: the member spaces of the rooms combined into their check via a connecting opening). The same `checks` entries feed the `light_exposure_ifc_generator`.
- `openings` — per-opening data: cap area, exposed area, best angle, overhang distance, required-ratio level, room depth, the light entry area per required-ratio level (`levels`, one entry per distinct overhang level), `used_for_check` (true when the opening is in the final escalation round's used set), both prisms' direction elevation and extrusion length (`clear_prism`, `light_prism`), the planar clear view status (`planar_clear_view`) and its sight-slab geometry key (`planar_prism_key`). `connecting` marks a connecting wintergarden opening (full-cap credit, no prisms, no sight band) — the inner-room side of a normal↔garden link carries `paired_garden_ref` (the wintergarden it links to), while the wintergarden side and both sides of a wintergarden↔garden link carry `None` and no exposure and no `exposed_geometry_key` (not light entry areas).
- `errors` — per-opening/space/obstacle failures; affected entries are skipped.

## Workflow

`File Input` → `Ifc Element Filter` (hosts) → `opening_surface` (`output_type="caps"`, `space_surface="opposite"`, spaces bound via a second `Ifc Element Filter` on `IFCSPACE`) → `openings` → **light_exposure** ← `obstacles` ← `Ifc Element Filter` (potentially obstructing elements incl. columns) ← `overhang_obstacles` ← `Ifc Element Filter` (only the projecting elements that raise the overhang ladder; optional) ← `wintergarden_spaces` ← `Ifc Element Filter` (spaces; optional — e.g. a `Name` filter containing "Wintergarten"). Optionally: `elements` → `bcf_output`; or `openings` + `elements` → `light_exposure_ifc_generator`.

## Notes

- Openings whose cap geometry is missing or degenerate are reported in `errors` and excluded; the room check proceeds with the remaining openings.
- Rooms whose floor area cannot be determined fail with missing checks (ratio and planar).
- An opening is `used_for_check` when it is in the final escalation round's used set; failed rooms report their closest attempt's used set.
- Obstacles that cannot be repaired watertight, or whose boolean intersection fails, are reported in `errors` and skipped.
- Horizontal caps (light domes) get a single light direction perpendicular to the opening surface, with no horizontal sweep; tilted caps (skylights) share the vertical windows' `vertical_angle`-to-XY light directions.
