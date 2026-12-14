# light_exposure.md — Node Memory File

This is the durable home of the `light_exposure` node specification, decisions, and edge cases. Read this file at the start of every session before asking any questions. Scope rule: only modify files within the node's directory (plus the registration lines in `nodes/__init__.py`, `nodes.ts`, locale files, and generated schema output, which are part of node creation).

---

## Compressed prompt (governing workflow & constraints)

- A node exists in TWO places that must stay in sync: Python function in the runner (source of truth for logic/types) + Vue/Nuxt component in the web app. It is done only when both exist and register.
- Runner layout: `app/runner/src/rcc4all_runner/nodes/<name>/` with `__init__.py` (`from .<name> import <name>`), `<name>.py` (Pydantic `Settings`/`Inputs`/`Result` inheriting `NodeModel` (`extra="forbid"`), `@node()` decorator, `async def`, optional `ExecutionContext` last, max 3 params), `README.en.md` + `README.de.md` (frontmatter title/description/categories; German uses "Node", never "Knoten"), `tests/test_<name>.py`. Register import + `__all__` in `nodes/__init__.py`.
- Web layout: `app/web/app/nodes/<PascalName>/<PascalName>.vue` using `SchemaNodeType<'name'>`, `useScopedNode`, `Props` interface, Nuxt auto-imports, Tailwind tokens. Register in `app/web/app/utils/nodes.ts` (`nodeNameToComponent`). Add i18n keys `node.<camelName>.*` to BOTH `en.json` and `de.json`.
- Run `npm run generate:schema` (in `app/web`) after runner changes; Python is the single source of truth for types; reuse existing pydantic/TS types.
- Verification: runner — `uv sync`, `uv run pytest`, `uv run ruff check`, `uv run pyright`; web — `npm run lint`, `npm run typecheck`.
- Working files: `Plan.md` (execution steps + verification results), `Rules.md` (docs summary + standing constraints), `SessionHandoff.md` (session worklog) — repo root, git-ignored, never committed, local only.
- Constraints: follow existing conventions (naming, style, data types, registration, AGENTS.md); don't invent behavior/types/conventions; only modify node-scoped files; STOP and ask if a change outside the scope seems unavoidable; strict reviewer — clean, readable code; compact bilingual docs with realistic examples. Every source Python file stays within ~400-500 lines (hard cap 500) — split into private `_*.py` helper modules (like `opening_surface` does) when a file approaches the limit; test files are exempt and may run longer.
- Git: NEVER touch the main branch; NEVER commit/push/PR or any git operation — the user does all git work; only create/edit node files locally.
- If a python package does not exist, ask before implementing it.

---

## Node specification

| Field | Value |
|---|---|
| **Node name** | `light_exposure` |
| **Component** | `LightExposure.vue` → `app/web/app/nodes/LightExposure/LightExposure.vue` |
| **Category (README frontmatter)** | `geometry, validation` |
| **Purpose** | OIB-RL-3-style light exposure check (Tageslicht) on opening surfaces produced by the `opening_surface` node: computes each opening's light-exposed area (clear view ∩ angled light incidence, minus obstructions), checks the per-space ratio (Σ used opening areas / space floor area) against a required ratio raised by overhang and room-depth ladders, and — optionally (on by default) — the planar clear view at sight height (OIB 3.9.1.1). |
| **Reference implementation** | `.scratch/LightExposureRule/*.java` (Solibri rule). Opening/facade surface detection is NOT reimplemented — `opening_surface` provides it. |
| **Signature pattern** | Settings + Inputs + Context |

### Module layout (400-500-line cap per Python file)

| File | Content |
|---|---|
| `light_exposure.py` | `@node()` entry + orchestration (validation → exposure → rooms → room check with planar escalation → result) |
| `_models.py` | `LightExposureInputs` / `LightExposureResult` + `LightExposureSpace` / `LightExposureOpening` / `LightExposurePrism` / `LightExposureLevel` / `LightExposureError` (re-exports `LightExposureSettings`) |
| `_settings.py` | `LightExposureSettings` (split off `_models.py` at the line cap; re-exported there) |
| `_ladder.py` | Required-ratio ladder (overhang stages + room-depth extra, 2-decimal rounding) |
| `_cap_plane.py` | Cap plane frame: dominant normal, in-plane basis, 2D outline extraction (`CapPlane`, `cap_plane`, `cap_xy_outline`; split off `_exposure.py` at the line cap; re-exported there) |
| `_exposure.py` | Prism extrusion, manifold booleans, projection → visible area, overhang measurement per angle (re-exports `_cap_plane`) |
| `_export_geometry.py` | Reconstruct export meshes (exposed-area face set) so a downstream IFC generator can write them |
| `_rooms.py` | Node's space-entry resolver + room-depth casting; room merging (volume intersection / open shared `IfcRelSpaceBoundary`), room footprints + floor areas delegate to `util.spaces.merge_rooms` |
| `_roomcheck.py` | Greedy used-set room check (`check_room`, with forced openings) + planar escalation driver (`room_outcome`) |
| `_planar.py` | Planar clear view check: sight band/slab geometry, obstruction test, `FloorResolver` (FLOORING coverings), per-opening evaluator factory |
| `_summary.py` | Result-summary helpers: `Contribution` record, prism direction elevation, space-name resolution, building resolution, deciding room depth |
| `tests/test_light_exposure.py` | Unit tests (ladder math, projection/area math, room merging, depth casting, greedy/forced room check, planar check, edge cases) + integration test: `opening_surface` → `light_exposure` on `tests/testdata/models/specific/Testmodell-LightExposureSmall.ifc`; test files may exceed 500 lines |

### Inputs (`LightExposureInputs`)

| Field | Type | Description |
|---|---|---|
| `openings` | `list[OpeningSurface]` | Bind `opening_surface.openings` here. `opening_surface` must run with `output_type="caps"` and bound `space_express_ids` (recommended `space_surface="opposite"` so caps face outward); each entry carries `geometry_key` (the cap mesh), `area`, `host_express_id`, `adjacent_space_ref`. Reuses the `OpeningSurface` model via its public re-export `from rcc4all_runner.nodes.opening_surface.opening_surface import OpeningSurface` (same path `opening_surface_ifc_generator` uses; no new type). |
| `obstacles` | `list[str]` | Geometry-cache references (`<slug>:expr:<id>`) of obstructing elements (walls, slabs, roofs, columns, balconies, neighboring buildings). Bind `ifc_element_filter.express_ids` output here. Explicit binding only — no whole-model fallback (like `collision`). |

### Settings (`LightExposureSettings`) — defaults per user confirmation

| Field | Default | Meaning |
|---|---|---|
| `clear_view_distance` | `2.0` m | Required distance of clear view: extrusion length of the straight clear-view prism along the cap normal. |
| `light_incidence_distance` | `75.0` m | Extrusion length of the angled light-incidence prisms. |
| `vertical_angle` | `45.0`° | Elevation of the light-incidence direction above the global XY plane. |
| `horizontal_angle` | `30.0`° | Horizontal sweep, each side of the cap normal. |
| `angle_step` | `1.0`° | Step of the horizontal sweep. |
| `required_ratio` | `0.12` | Standard required exposed-area/floor-area ratio. |
| `overhang_bonus_enabled` | `True` | Raise the required ratio with the overhang (the overhang ladder). |
| `overhang_bound1` | `1.5` m | Overhang up to this keeps the standard ratio; above it `overhang_ratio2` applies. |
| `overhang_bound2` | `3.0` m | Overhang above this starts the per-step extra. |
| `overhang_ratio2` | `0.15` | Required ratio for an overhang beyond bound 1. |
| `overhang_extra_distance` | `1.0` m | Per-started-meter step beyond bound 2. |
| `overhang_extra_ratio` | `0.02` | Added to `overhang_ratio2` per step beyond bound 2. |
| `room_depth_increase_enabled` | `True` | Raise the required ratio for deep rooms. |
| `room_depth_limit` | `5.0` m | Room depth above which the ratio increases. |
| `room_depth_interval` | `1.0` m | Per-started-meter step beyond the limit. |
| `room_depth_extra_ratio` | `0.01` | Added per step of room depth beyond the limit. |
| `planar_clear_view_enabled` | `True` | Run the planar clear view check (OIB 3.9.1.1 at sight height) per room. |
| `planar_clear_view_height` | `1.2` m | Sight height above the floor elevation at which the sight band is sliced. |
| `planar_clear_view_distance` | `6.0` m | Horizontal extrusion length of the sight band away from the opening. |
| `planar_min_passed_windows` | `1` | Openings per room that must provide an unobstructed sight band. |

Ladder (mirrors `calculateRequiredRatioFromOverhang` / `calculateExtraRequiredRatioFromInside`): `r = required_ratio`; with `overhang_bonus_enabled`: if `d > bound1`: `r = ratio2`; if `d > bound2`: `r = ratio2 + ceil((d - bound2) / extra_distance) * extra_ratio` (Java `Precision.round(exceeded/extra, 0, 0)` = ROUND_UP = per **started** step), then rounded to 2 decimals **half-up** like the Java `Precision.round(r, 2)` (0.125 → 0.13; Python's built-in banker's rounding would give 0.12). Room-depth extra with `room_depth_increase_enabled`: if `depth > limit`: `r += floor(depth - limit + 0.9999) / interval * extra` (exact Java expression, unrounded). Levels are the sums `round_half_up_2(overhang) + depth_extra`. `overhang_ratio1` was removed (Dec 2026): bound 1 now raises straight to `overhang_ratio2`; a `model_validator(mode="before")` strips the legacy key so pre-existing workflows keep running.

### Algorithm

Per opening (cap):
1. Resolve the cap mesh from `geometry_key` (error entry if missing/empty). Compute the cap plane: area-weighted dominant face normal = outward normal `n`, **oriented winding-independently by the side the adjacent space's centroid is on** (normal points away from the space; `selected_surface` only decides the degenerate case where the centroid lies on the plane: `"front"` → against the dominant winding, else along it), plane origin = area-weighted centroid.
2. Cap outline: project cap faces into the cap plane → 2D Shapely polygons (shapely union per face-projected triangles; mirroring `geometry_projection`'s approach).
3. Clear view: prism = cap outline extruded along `n` by `clear_view_distance` (triangulated 2D polygons swept → trimesh solid). For each obstacle overlapping the prism AABB (mesh ensured watertight like `collision`): `prism ∩ obstacle` (manifold boolean; volume > epsilon); project intersection triangles onto the cap plane along the extrusion direction → 2D polygons; obstructed = union ∩ cap outline; `clear_visible = cap − obstructed`.
4. Light incidence, per angle θ ∈ {−horizontal_angle … +horizontal_angle} step `angle_step` (evaluated in order of |θ|): direction = at `vertical_angle` elevation above the **global XY plane** (OIB 3.9.1.2: 45° to the horizontal, independent of the cap's own tilt), anchored on `n`'s horizontal projection and rotated about +Z by θ; horizontal caps: direction = `n` (perpendicular to the opening surface), no sweep — single θ=0. Same prism/projection procedure → `light_visible(θ)`. `overall(θ) = clear_visible ∩ light_visible(θ)` (area `A(θ)`).
5. Overhang per θ: from the `overhang_obstacles` that actually intersected the θ-prism **and are of the same building as the opening's host** (unresolvable = same), keep those whose vertical span overlaps the opening's cap z-range. The overhang distance is measured by the **plan-view footprint-union** method (the Java reference's `getFootprintOfTriangleMesh`): per obstacle, project each triangle to the world XY plane, `unary_union` the projections (a triangle union, never a convex hull — a concave slab keeps its notch), then take the **largest overlap polygon** between that footprint and the prism footprint; the distance is the maximum facade-plane offset of that polygon's vertices (measured along the cap-plane normal). Horizontal light domes (`|n_z| ≥ HORIZONTAL_NORMAL_Z`) skip the ladder entirely (`overhang = 0`). Level `r(θ) = ladder(overhang(θ)) + room_depth_extra(depth_opening)`.
6. Per level r: keep max area among angles with that level → per-opening map `r → (area, angle, overhang)`.

Space grouping:
- Group the openings' `adjacent_space_ref` spaces into rooms: merge two spaces when their meshes' volumes intersect (> 1e-6 m³, AABB pre-filter, elevation overlap: bottom_a < top_b && top_a > bottom_b) OR they share an *open* `IfcRelSpaceBoundary` — one whose `RelatingBuildingElement` is `None` (element-less) or an `IfcVirtualElement` (both spaces bound the same virtual element) — with the same elevation-overlap condition. The merge seeds from the openings' spaces and expands transitively (BFS) through open boundaries so windowless connector spaces (no opening of their own) join the room. Shared-`IfcVirtualElement` pairing keys on the virtual element's express id (not just a matching plane key). Only the openings' spaces seed the merge and only same-slug spaces merge; the whole algorithm lives in `util.spaces.merge_rooms`.
- Room footprint = Shapely union of the member spaces' XY-projected footprints (space mesh → 2D, `geometry_projection`-style); floor area `F` = footprint area.
- Room depth per opening (`depth_opening`): vertical cap (`|n_z| ≤ 0.5`) → the cap plane's world floor trace (outline exterior lifted back to 3D via the plane's offset, its extent along the in-plane horizontal axis) at 3 cast positions (5 cm, middle, 5 cm from the end along the trace); the perpendicular direction into the room is chosen by the side the adjacent space's centroid is on (the Java 2 cm inside-edge test only as fallback); each cast measures the **first** room-footprint interval it passes through (the length of the cast ∩ footprint interval nearest the origin); depth = max over the 3 casts (no hit → 100 m, Java fallback). Tilted/horizontal cap → same per-edge casting over ALL edges of the cap's XY outline (outward side via each polygon ring's orientation), depth = max.

Room check (`_roomcheck.py`, faithful to `defineLightEntryAreaRatio` + `LightEntryObject.calculateLightEntryAreaAndRatio`):
- Levels = distinct ladder levels of the room's openings. Per level, each opening contributes its best positive entry at or below that level; contributors are sorted by (contributing level ascending, area descending) and accumulated greedily until the running sum reaches the threshold — which is the highest contributing level in the prefix so far (mirrors the Java's per-addition `updateLightEntryAreaRatio`). The accumulated prefix is the room's **used set**; a used opening's used level is the level of the entry it contributed with.
- Pass ⟺ some level's walk reaches its threshold (equivalent to the Java sorted-prefix accumulation; with no overhang and no room depth anywhere this reduces to `Σ A_o / F ≥ required_ratio`).
- A failed check reports the **closest attempt** (the level with the largest ratio-to-level distance) with the full walk at that level as the used set.

Planar clear view check (`_planar.py`, per OIB 3.9.1.1 "at a specific height"; mirrors the Java `planarClearViewCheck`, restructured):
- Per used opening, at its used level: a 1 cm thin horizontal sight band is sliced from the opening's exposed (reduced) light entry area at the sight height (floor elevation + `planar_clear_view_height`); the band is extruded horizontally outward (along the cap normal's horizontal projection) by `planar_clear_view_distance`; the opening passes when no bound obstacle intersects that sight slab with volume. The slab is cached as `planar_prism_key` for passed and obstructed openings.
- Floor elevation (`FloorResolver`): `IfcCovering` candidates with `PredefinedType == "FLOORING"` related to the space via the covering's inverse `ProvidesBoundaries` (IfcRelSpaceBoundary) or contained in the space's storey; a covering matches when its footprint lies within 2 cm of the opening's window outline (XY bounding rectangle for vertical caps) and its top z lies within [space bottom − 5 cm, space top]; the floor elevation is the highest matching covering top, falling back to the space's bottom elevation. Cached per slug and per space.
- Statuses (in precedence order): `unsuitable` (horizontal cap, |n_z| ≥ 0.999 — light domes cannot provide a horizontal sight band) → `obstructed` (defensive: zero exposed area at the used level) → `wrong_elevation` (sight height not straddled by the exposed geometry's z extent, or an empty band — the Java's deviation: it counts these as passed because it finds no obstructions) → the obstruction test's `passed`/`obstructed`.
- Room outcome (`room_outcome`): after round 0 (the plain greedy check), while fewer than `planar_min_passed_windows` used openings have status `passed`, the unused opening with the smallest own level (its smallest level with positive area) joins, the ratio check is **redone** with that opening forced into the used set, and the planar statuses are re-evaluated. Statuses are sticky (each opening evaluated at most once, at its first used level); rounds whose redone ratio check cannot pass are discarded (a forced redone check can never rescue a ratio-failed room). Reported values (level, exposed area, ratio, used set, room depth) are the final round's; failed rooms report the closest attempt. Escalation ends when the requirement holds or no candidates remain.
- `room_depth` = the largest depth among the room's used openings (the deepest cast into the room footprint), falling back to the largest depth among the room's contributions when no used set exists (floor area not determinable).

Overhang obstacles: a dedicated, optional `overhang_obstacles` input alone raises the ladder. Only elements of the **same building as the space** (resolved from the opening's host element; unresolvable counts as same) raise the ladder. A same-building overhang element bound also to `obstacles` is demoted to overhang-only — it is removed from the light-obstruction set (casts no shadow, does not block the planar sight band). A different-building overhang element raises no ladder but still obstructs light (and the planar band) when bound to `obstacles`.

### Result (`LightExposureResult`)

| Field | Type | Description |
|---|---|---|
| `summary_space_count` / `summary_passed_count` / `summary_failed_count` | `int` | Spaces checked / passed / failed (failed = ratio or planar check failed). |
| `summary_planar_passed_count` / `summary_planar_failed_count` | `int` | Rooms that passed / failed the planar clear view check (0/0 while disabled; missing-floor rooms count as failed). |
| `passed_space_express_ids` / `failed_space_express_ids` | `list[str]` | Qualified member space refs of passed/failed rooms. |
| `elements` | `list[LightExposureSpace]` | Per-room harmonized check results. `LightExposureSpace` extends `HarmonizedElement` (`bcf_output.harmonized`) with `floor_area`, `exposed_area`, `ratio`, `required_ratio` (the level the pass/fail was decided at), `space_names` (member space `Name`s, reference string as fallback), `room_depth` (the maximum depth among the used openings, see `_summary.deciding_depth`), `planar_passed_windows` / `planar_required_windows` (sight-band passed vs. required openings, `None` while the planar check is disabled). The base fields stay required so the list binds to `bcf_output.elements`. |
| `openings` | `list[LightExposureOpening]` | Per-opening data: `express_id`, `host_express_id`, `geometry_key`, `adjacent_space_ref`, `surface_area` (cap), `exposed_area` (best level), `best_angle`, `overhang_distance`, `required_ratio` (ladder level of the best angle), `room_depth`, `levels` (light entry area per required-ratio level, ascending; one entry per distinct overhang level), `used_for_check` (true when the opening is in the final escalation round's used set), `clear_prism`/`light_prism` (`LightExposurePrism`: direction elevation in degrees + extrusion length), `planar_clear_view` (status at the used level: `passed`/`obstructed`/`wrong_elevation`/`unsuitable`, or `None` when disabled, unused or errored), `planar_prism_key` (sight-slab export key), `planar_slab_length`/`planar_slab_height` (the slab's extrusion length and band height above the floor; set when a slab was cached). Always carries the export-geometry cache keys: `clear_prism_key`, `light_prism_key`, `exposed_geometry_key` (see below). |
| `errors` | `list[LightExposureError]` | Per-opening/space/obstacle failures (see edge cases). |

Per-room check entries (`HarmonizedCheckResult`): `key="light_exposure_ratio"` (`check_parameter="light exposure area ratio"`, `expected_value` = required ratio e.g. `12.5%`, `actual_value` = measured ratio, `unit="%"`, `passed`) and, while enabled, `key="planar_clear_view"` (`check_parameter="planar clear view windows"`, `expected_value`/`actual_value` = required/passed window counts, `passed`). Missing-floor rooms get `missing=True` entries for both checks.

### Export geometry (for the IFC generator)

The node **always** caches, per opening, the prisms and the reduced area meshes so a downstream `light_exposure_ifc_generator` can write them into an IFC model (keys `gen:<object_id>`):

- `clear_prism_key` — the straight clear-view prism (a closed solid; volume = cap area × `clear_view_distance`). Never `None` for a valid opening.
- `light_prism_key` — the light-incidence prism at the **best** sweep angle (`best_angle`); a closed solid.
- `exposed_geometry_key` — the exposed (reduced) light entry area face set at the best angle (open, zero-thickness; area ≈ `exposed_area`). `None` when the opening is fully shadowed (`exposed_area == 0`).
- `planar_prism_key` — the sight slab (the planar clear view band extruded by `planar_clear_view_distance`) for openings the planar check evaluated as `passed`/`obstructed`; `None` for the other statuses, unused openings and when the check is disabled. Cached together with `planar_slab_length`/`planar_slab_height`.

Caching is best-effort: it is wrapped so a failure never affects the exposure check (it becomes a per-opening soft error entry). The geometry itself is built in `_exposure.py`/`_export_geometry.py`; the meshes are cached with ids `light_exposure_<express_id>_<index>_{clear_prism,light_prism,exposed}` (the index disambiguates shared openings whose element emits one cap per adjacent space, so the same `express_id` repeats) and `light_exposure_<express_id>_<space_ref>_planar_prism` (the slab key is disambiguated by the adjacent space instead — the room-escalation driver has no global opening index).

### Summary helpers (`_summary.py`)

- `elevation(direction)` — elevation in degrees of a unit prism direction above the global XY plane (≈90° for a light dome's cap-normal direction; `vertical_angle`-elevation for every other light-incidence direction; 0° for a vertical window's clear-view prism).
- `space_name(context, reference)` — the referenced space's `Name`, falling back to the raw reference string (defensive; unresolvable/malformed refs return unchanged).
- `deciding_depth(used, contributions)` — the room's `room_depth`: the maximum depth among the used openings; without a used set (floor area not determinable) the largest depth among the contributions wins.
- `Contribution` — per-opening room-check record: `reference`, `exposure`, `depth`, `best_level` plus the planar fields `plane` (cap plane), `obstacles` (nearby watertight obstacles), `window_xy` (cap XY footprint for floor-elevation matching), `space_ref` (adjacent space). Defaults let summary-only uses (deciding-depth tests) build bare records.

### Workflow usage

`File Input` → `Ifc Element Filter` (walls/slabs/roofs) → `opening_surface` (`output_type="caps"`, `space_surface="opposite"`, spaces bound via a second `Ifc Element Filter` on `IFCSPACE`) → `openings` → **light_exposure** ← `obstacles` ← `Ifc Element Filter` (all potentially obstructing elements incl. columns) ← `overhang_obstacles` ← `Ifc Element Filter` (only the projecting elements that raise the overhang ladder; optional). Optional: `elements` → `bcf_output`; or `openings` + `elements` → `light_exposure_ifc_generator` (exports the prisms, reduced areas, sight slabs, ZDB-style data and per-room groups as an IFC model).

## Decisions (all confirmed by user)

1. From-scratch node; mimics `.scratch/LightExposureRule` logic except opening-surface detection (covered by `opening_surface`).
2. Name: `light_exposure`. Categories: `geometry, validation`.
3. Full core check: clear view + angled light incidence + per-space ratio.
4. Obstacles: explicit binding only (no whole-model fallback, like `collision`).
5. Check level: per-space pass/fail only; per-opening numbers reported as plain data.
6. Floor area: computed from space geometry (XY footprint), not IFC quantities.
7. Overhang ladder: included, optional (`overhang_bonus_enabled`); bound 1 raises straight to ratio 2 (defaults confirmed).
8. Room-depth increase: included, optional (`room_depth_increase_enabled`; limit 5 m, +1% per started meter).
9. Overhang ladder sources: a dedicated, optional `overhang_obstacles` input raises the ladder; `obstacles` is purely light-obstruction + planar. Same-building gating was re-added (user decision, Dec 2026): an `overhang_obstacles` element raises the ladder only when it is in the same building as the space (resolved from the opening's host; unresolvable = same), evaluated per space. A same-building element bound to both lists is **exclusive**: it is demoted to overhang-only (removed from the light-obstruction set), so it casts no shadow and does not block the planar band.
10. Space grouping: merge interconnected spaces into rooms (volume intersection or element-less shared space boundary).
11. Defaults: Java-rule numerics (75 m incidence, 45° vertical, ±30° sweep at 1° steps, 2 m clear view); standard ratio 12% and overhang extra 2% per user decision (Dec 2026).
12. Out of scope v1: wintergarden handling, Excel/flat grouping, window-type differentiation (window/skylight/light-dome classes), CSV/JSON export of the Java rule. (Angle differentiation later implemented **geometrically** — horizontal caps get the cap-normal direction, all other caps the fixed `vertical_angle`-to-XY elevation — per user decision against PredefinedType-based classification, Dec 2026. Planar clear view later implemented per the Dec 2026 plan: enabled by default, 1.2 m sight height, 6.0 m sight distance, 1 required window.)
13. Planar check restructured (user decision, Dec 2026): the greedy room check produces an explicit **used set**; the planar check escalates through unused openings (smallest own level first, ratio check redone with the candidate forced, failed rounds discarded, statuses sticky per opening) instead of the Java's single-shot evaluation. The band is computed as an exact 2D strip in the cap plane's (u, v) frame, not the Java's 100 m plate boolean; the obstruction test follows the node's conventions (AABB pre-filter, manifold boolean, `VOLUME_TOLERANCE`, soft errors). All bound obstacles count for the planar test; Java deviations: empty band after the z-gate → `wrong_elevation` (Java: passed), zero-exposure → `obstructed`, 0.002 m³ threshold → `VOLUME_TOLERANCE`.

## Edge cases

| Case | Behavior |
|---|---|
| Opening entry carries `error` or no `geometry_key` (from `opening_surface`) | Per-opening error entry; opening excluded from the room accumulation; room check proceeds with remaining openings. |
| Opening entry with `adjacent_space_ref = None` (space selection inactive) | Hard `ValueError` — the node requires openings from a space-selected `opening_surface` run (configuration error, like `collision`'s required inputs). |
| Space mesh missing from cache / footprint area ≤ 0 | Room marked failed with a `missing=True` check ("floor area not determinable"); listed in `errors`. |
| Space has no usable openings | Space does not appear in the result (nothing to check). |
| Obstacle non-watertight (repair fails) or boolean failure | Error entry; obstacle skipped for that computation (documented behavior). |
| Intersection volume ≤ epsilon (touching surfaces, e.g. own host wall) | Ignored (sliver threshold, like the Java rule's volume threshold). |
| Horizontal cap (light dome) | Light direction = cap normal (perpendicular to the opening surface), no horizontal sweep; room depth via outline casting. |
| Tilted cap (skylight) | Light directions at `vertical_angle` elevation above the global XY plane like vertical windows — not cap elevation + `vertical_angle` (the pre-fix bug: 25°-pitch caps got 77.5° instead of 45°). |
| Interior opening (cap faces another interior space) | Prism obstructed by the opposite room's enclosure → exposed area ~0; no special handling. |
| Multi-model inputs | Openings/obstacles may come from different slugs; grouping keys carry the slug; obstacles resolve against their own model. |
| Horizontal cap (light dome) — planar | `unsuitable`: cannot provide a horizontal sight band; never passes, never counts toward `planar_min_passed_windows`. |
| Sight height not straddled by the exposed geometry (roof window fully above the band, sill too high) | `wrong_elevation`; counts as not passed for the planar requirement. |
| Zero exposed area at the used level | `obstructed` (defensive; the Java reports wrong-elevation semantics here). |
| Room without computable floor area | Both checks report `missing=True`/failed; the planar check counts the room as failed; the room's openings get no planar status. |
| Planar escalation exhausts candidates | Room keeps its closest-attempt values; openings evaluated along the way keep their (sticky) statuses. |
| `angle_step` ≤ 0 or `horizontal_angle` < 0 or distances ≤ 0 or ratios outside (0, 1] or bounds/ratios inconsistent (bound1 > bound2, ratio2 < required_ratio etc.) | Settings validation `ValueError` at node start. Overhang/room-depth/planar checks only run/validate while the respective toggle is enabled (`planar_min_passed_windows` ≥ 1, `planar_clear_view_distance` > 0, `planar_clear_view_height` ≥ 0). |

## Web component

`LightExposure.vue`: settings panel grouped in sections — Clear View (distance), Light Incidence (distance, vertical angle, horizontal sweep, step), Required Ratio (standard ratio plus two toggleable sub-containers: Overhang bonus with checkbox + overhang fields, Room depth increase with checkbox + room-depth fields; unchecked groups stay visible but greyed out) and Planar Clear View (checkbox + sight height, sight distance, required windows; greyed out while off, the window count is an integer field) — numeric inputs bound to `node.data.settings`, defaults initialized once (`if (!node.value.data.settings) { ... }`); pre-existing nodes get the planar settings backfilled with `??=`. Results show checked/passed/failed badges plus planar passed/failed badges (only when the planar check ran) and each room row its sight windows (`passed/required`). i18n keys `node.lightExposure.*` in both locales. Registered as `light_exposure: 'LightExposure'` in `nodes.ts` (alphabetical position).

## Verification

- Runner: `uv sync` then `uv run pytest` (`tests/test_light_exposure.py`: synthetic-mesh unit tests for the ladder, projection/area math, room merging, room check (greedy/forced/escalation), planar check (band/slab/floor resolver/statuses), edge cases + integration test running `opening_surface` → `light_exposure` on `tests/testdata/models/specific/Testmodell-LightExposureSmall.ifc`), `uv run ruff check`, `uv run pyright`. Source Python files ≤ 400-500 lines; test files exempt.
- Web: `npm run generate:schema`, `npm run lint`, `npm run typecheck`, `npm run test:unit`.

## Implementation notes (as built)

Deviations/clarifications discovered while implementing (all verified against the Java source and the real test model):

- **No pydantic numeric constraints** anywhere in the repo — settings use plain `Field(default, title, description)`; ranges are validated with explicit `ValueError`s at node start (distances/step > 0; `0 ≤ vertical_angle ≤ 90`; `0 ≤ horizontal_angle ≤ 85` — 85 because the oblique projection degenerates as the light direction approaches the cap plane; ratios ∈ (0, 1]; `bound1 ≤ bound2`; `required_ratio ≤ ratio2`; extras/limit ≥ 0; `planar_clear_view_distance > 0`; `planar_clear_view_height ≥ 0`; `planar_min_passed_windows ≥ 1`). Overhang, room-depth and planar groups are only validated while their toggles are enabled.
- **Cap plane frame**: `CapPlane` carries its own (u, v) basis with u × v = outward normal; the outline is the union of the face triangles projected to absolute (p·u, p·v) coordinates. `to_3d` lifts (u, v) back via the plane's **offset** (`origin·n`), not the origin point (the origin would double-count the in-plane part). `cap_xy_outline` projects on the world X/Y axes (NOT a rotated in-plane basis) so cap outlines share the frame with the room footprints they are cast against.
- **Horizontal/vertical dispatch**: horizontal cap ⟺ `|n_z| ≥ 0.999` (single direction along the cap normal — perpendicular to the opening surface — no sweep); vertical ⟺ `|n_z| ≤ 0.5` (trace method); between → outline-edge method. Light directions for every non-horizontal cap sit at exactly `vertical_angle` elevation above the global XY plane (mirrors the Java rule's `defineMeshAxis`: horizontal projection of the facade normal + vertical component), anchored on the normal's horizontal azimuth and rotated about +Z per sweep angle — bit-identical to the old tilt construction for vertical caps.
- **Grazing guard**: `|dot(direction, normal)| ≤ 1e-9` (e.g. `vertical_angle=90` on a vertical cap) → area 0 at that angle.
- **Hairline filter** (`_exposure.polygons_from_geometry`): standalone polygons below `1e-6 m²` (1 mm²) are dropped. Intersection leftovers at shadow boundaries can be disconnected hairlines of near-zero width (real model: a 2.9e-07 m², ~1 µm wide fragment next to opening 1442's exposed area) that would otherwise be extruded into a degenerate extra sight-slab solid and exported as an extra proxy face set. Connected thin notches are ring parts of one polygon and unaffected; the geometry's own `.area` keeps the fragment, so reported areas and check results are unchanged.
- **Overhang** uses the Java reference's plant-view footprint-union method, not the previous single-face distance. `xy_footprint(mesh)` projects each face triangle to the world XY plane and `unary_union`s them (dropping degenerate/collinear triangles via `_FOOTPRINT_COORD_TOLERANCE = 1e-6`) — a **triangle union, never a convex hull**, so a concave slab keeps its notch and does not over-estimate the reach (`Decke-002`: 185.16 m² union vs 198.77 m² hull). The read-out then takes the largest overlap polygon between the element footprint and the prism footprint and reports the max facade-plane vertex distance (measured along the cap-plane normal). Horizontal light domes (`|n_z| ≥ HORIZONTAL_NORMAL_Z = 0.999`) skip the overhang ladder entirely (`overhang = 0`), since a vertical light input has no horizontal reach to shade.
- **Room merging is best effort** (in `util.spaces.merge_rooms`): a failed boolean/repair simply does not merge (silent, documented). Open-boundary pairing: an `IfcVirtualElement` boundary pairs the spaces bound to that exact virtual element; an element-less `IfcRelSpaceBoundary` pairs by plane key (sign-normalized normal rounded to 3 decimals + plane offset rounded to 2 decimals) AND boundary world origins within 1.0 m AND elevation overlap. A boundary to a real building element (a wall, slab, window) is closed and never merges. The merge seeds from the openings' spaces and BFS-expands through open boundaries (elevation-overlap gated) so windowless connectors join; same slug only.
- **Building resolution** walks `IfcRelContainedInSpatialStructure` (`ContainedInStructure` → `RelatingStructure`) then `IfcRelAggregates`/decomposition (`Decomposes` → `RelatingObject`) up to `IfcBuilding.GlobalId`; all model access is defensive (`try/except`) so cache-only tests with dummy models work.
- **Space centroid** = the space mesh's surface centroid (`mesh.centroid`), documented as such.
- **Best angle** = the sweep angle whose level achieved the strictly greatest exposed area (first/straightest angle wins ties); reported rounded to 2 decimals.
- **Planar sight band**: over the cap plane z is linear in (u, v), so the two height planes cut it in two parallel lines; the band is the exposed geometry ∩ the strip between them (`_planar.sight_band`). The band is extruded along the cap normal's horizontal projection (`sight_slab`, like `sweep_prism`); the obstruction test mirrors `_prism_shadow`'s conventions. The band is sliced from the **exposed** geometry — obstructions the exposure check already removed (e.g. a column strip in front of the cap) cannot obstruct the sight band either (matches the Java: the band is the exposed mesh ∩ height plate).
- **Floor elevation**: `IfcCovering` `PredefinedType == "FLOORING"` candidates come via the covering's inverse `ProvidesBoundaries` (not the space's `BoundedBy`) ∪ `ContainedInStructure` in the space's storey (`Decomposes`); a candidate matches when its footprint is within 2 cm of the opening's `window_outline` (XY bounding rectangle for vertical caps — their XY outline is a line) and its top z is within [space bottom − 5 cm, space top]; floor = max matched top, else the space bottom. Per-slug and per-space caches in `FloorResolver`.
- **Escalation math**: a forced redone check can never rescue a ratio-failed room — forcing more openings only raises the threshold (verified against the Java accumulation); failed rounds are therefore discarded without retrying the ratio check. Statuses are sticky per opening (evaluated once at its first used level) so a later round cannot "un-evaluate" an opening.
- Files stay under the 500-line cap: `light_exposure.py` ≈ 500, `_cap_plane.py` ≈ 195, `_exposure.py` ≈ 346, `_rooms.py` ≈ 496, `_models.py` ≈ 353, `_settings.py` ≈ 189, `_planar.py` ≈ 448, `_roomcheck.py` ≈ 215, `_ladder.py` ≈ 86, `_export_geometry.py` ≈ 47, `_summary.py` ≈ 134.

## Open questions

- None open. (Resolved during clarification; see Decisions.)

