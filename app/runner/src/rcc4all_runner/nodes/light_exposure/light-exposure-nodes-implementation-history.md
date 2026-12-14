# Light exposure nodes — implementation history, approaches & failure reasons

Purpose: a consolidated history of the approaches tried to implement the
`light_exposure` node, with the ideas (user vs assistant) and the reasons each
approach was chosen, changed, or abandoned. It mirrors the style of
`opening-nodes-implementation-history.md` so the two stories read consistently.

**Maintenance rule:** keep this file up to date whenever behavior in the node
changes — a new decision, a bug fix with its root cause, a rejected alternative,
or an added test. Append a dated entry; do not rewrite history after the fact.

---

## Node 1: `light_exposure`

**Goal:** an OIB-RL-3-style daylight (Tageslicht) check on the opening surfaces
produced by `opening_surface`. Per opening, the light-exposed area is the cap
outline minus the projected shadows of the bound obstacles under the straight
clear view and the swept angled light incidence; per room (merged spaces) the
sum of the best exposures at or below a required-ratio level is checked against
the room's floor area. The required ratio rises with the overhang distance in
front of the opening (same-building obstacles only) and the room's depth.

Opening/facade surface detection is **not** reimplemented — `opening_surface`
provides it (`output_type="caps"`, bound spaces, `space_surface="opposite"`).

### Scope & setup decisions (all user-confirmed, from the node's initial spec)

The node was written **from scratch**, mimicking the Java reference rule in
`.scratch/LightExposureRule/*.java` (a Solibri rule), except for opening-surface
detection, which `opening_surface` already supplies. The rest of the shape was
fixed up front:

- Name `light_exposure`, categories `geometry, validation`.
- **Full core check**: clear view + angled light incidence + per-space ratio
  (not a reduced "clear view only" variant).
- **Obstacles bound explicitly only** (no whole-model fallback, like `collision`)
  — an input `obstacles: list[str]` of geometry-cache element references, bound
  from `ifc_element_filter`.
- **Check level per space (pass/fail) only**; per-opening numbers are reported
  as plain data, not as harmonized checks.
- **Floor area** computed from the space geometry (XY footprint union), not from
  IFC quantities.
- **Overhang ladder** included (4 stages + a per-started-step extra).
- **Room-depth increase** included (limit 5 m, +1% per started metre).
- **Same-building restriction** for the ladder: only `IfcBuilding`-matching
  obstacles raise it; an unresolvable building on either side is treated as the
  same building (strict).
- **Space grouping**: merge interconnected spaces into rooms (volume
  intersection or an element-less shared `IfcRelSpaceBoundary`).
- **Defaults** follow the Java-rule numerics: 75 m light incidence, 45° vertical,
  ±30° sweep at 1° steps, 5 m clear view, 10% base ratio.
- **Out of scope for v1**: wintergarden handling, Excel/flat grouping, planar
  clear view, and window-type differentiation.

### Geometric angle dispatch — the one decision that flipped (PredefinedType → geometry)

**Initially** the plan was to differentiate window types (window / skylight /
light-dome classes) via the IFC `PredefinedType`, so each class would get its
own light-incidence construction. **Rejected** by user decision (against
PredefinedType-based classification) and replaced by a purely **geometric**
dispatch, which is what ships:

- A **horizontal cap** (`|normal.z| ≥ 0.999`, a light dome) gets a single light
  direction along its own cap normal — light perpendicular to the opening
  surface, no horizontal sweep.
- **Every other cap** (vertical windows, tilted skylights) gets directions at
  `vertical_angle` elevation **above the global XY plane**, anchored on the cap
  normal's horizontal projection and rotated about +Z per sweep angle.

### Regressions & fixes (dated entries)

#### 2026-12 — skylight (tilted-cap) angle bugfix

**Root cause.** The first build derived a tilted cap's light directions from the
cap's *own* tilt: `cap elevation + vertical_angle`. On a 25°-pitch roof (cap
normal at 65° from horizontal) a 45° light became 77.5°, grossly violating
OIB 3.9.1.2 (45° to the horizontal). The bug is pinned by
`test_light_directions_tilted_cap_stays_at_vertical_angle_elevation`.

**Fix.** Anchor the light direction on the cap normal's horizontal azimuth and
add `vertical_angle` elevation above the global XY plane, **independent of the
cap's tilt**. For vertical caps this is bit-identical to the old tilt
construction; for tilted caps it is now exactly 45° (or the configured angle).

**Outcome.** Tilted skylights are lit the way OIB specifies; the geometric
dispatch (horizontal = perpendicular, otherwise fixed elevation) replaces the
rejected class-based differentiation.

#### 2026-12 — columns missing from the documented obstacle binding

**Root cause.** Two field reports on the real test model: (1) opening 1871
(Fenster-005, Wand-012) showed a full 2.25 m² light entry area although
Stütze-005 (0.30 × 0.30 m, 4 m tall) stands 0.95 m in front of its middle;
(2) opening 1432 (Fenster-004, Wand-017) seemed to subtract only the tilted
light prism although Wand-015 blocks its left strip in the clear view. The
exposure math was correct in both cases (verified end-to-end incl. the IFC
export: with the column bound, 1871 splits to 1.80 m²; with walls bound,
1432 keeps the wall strip at 1.3694 m²). The defect was that every
documented/tested obstacle binding — the workflow examples, the integration
test, `.scratch/manual_light_exposure.py` — bound walls/slabs/roofs **only**,
so `IfcColumn` elements never obstructed.

**Fix.** Include `IfcColumn` in the obstacle binding everywhere: the manual
pipeline script, the integration-test fixture, and every description of the
`obstacles` input (schema, READMEs en/de, i18n hints) now list walls, slabs,
roofs, columns, balconies and neighbouring buildings. A new regression test
pins both reported cases: 1871 → 1.80 m² (column split) and 1432 → 1.3694 m²
(clear-view strip always subtracted; the best tilted angle +30° adds only the
~0.01 m² canopy-slab sliver).

**Outcome.** Room 2258 reference values shift (exposed 9.97 → 9.52 m², ratio
17.68% → 16.88%, still passing against 13%); room 1160 is unchanged.

### Implementation notes (as built — verified against the Java source & test model)

These are the details that survived, with the reasoning that shaped them:

- **Cap-plane frame.** `CapPlane` carries its own right-handed `(u, v)` basis
  with `u × v = outward normal`. The normal is the **area-weighted dominant face
  normal**, bucketed by rounded direction (a cap may carry sliver / mixed-winding
  faces), sign decided **winding-independently** by the side the adjacent space
  centroid is on — normal points away from the space. Only when the centroid lies
  on the cap plane (degenerate) does `selected_surface` decide: `"front"`
  extrudes *against* the dominant winding, `"back"` *along* it. The outline is the
  union of every face triangle projected to absolute `(p·u, p·v)` coordinates.
  `to_3d` lifts via the plane's **offset** (`origin·n`), not the origin point —
  the origin would double-count the in-plane part.
- **Shadows via oblique projection.** A cap-outline prism is extruded along the
  direction; each obstacle overlapping its AABB is intersected (manifold boolean,
  volume > epsilon). The intersection triangles are projected back onto the cap
  plane along the extrusion direction, unioned, and subtracted. This is
  winding-agnostic and preserves holes/disconnected regions.
- **Clear ∩ light.** Per sweep angle the exposed area is
  `clear_visible ∩ light_visible`; the sweep order is ascending absolute angle
  (`0, -s, +s, -2s, +2s, …`), and the **best angle** is the one whose
  required-ratio level achieved the strictly greatest exposed area (first /
  straightest angle wins ties), reported rounded to 2 decimals.
- **Grazing guard.** `|dot(direction, normal)| ≤ 1e-9` (e.g. `vertical_angle=90`
  on a vertical cap) → area 0 at that angle.
- **Overhang along the normal.** Overhang is the max distance of the
  prism∩obstacle intersection vertices from the cap plane **along the cap
  normal**, not a literal "horizontal distance in the cap plane" — for vertical
  caps the two coincide; for the swept/tilted case the normal distance is the
  geometrically meaningful one. Same-building obstacles raise the ladder; all
  obstacles still obstruct light.
- **Ladder math.** `required_ratio_from_overhang` mirrors the Java
  `calculateRequiredRatioFromOverhang` and `room_depth_extra` mirrors
  `calculateExtraRequiredRatioFromInside`. Rounding is **half-up, 2 decimals**
  (Java `Precision.round(value, 2)`; `0.125 → 0.13`, whereas Python's built-in
  banker's rounding gives `0.12`). Beyond bound 2 the count is **per started
  step** (`ceil(exceeded / extra)`), and the room-depth extra uses the Java
  `floor(depth - limit + 0.9999)` binning (untouched / unrounded). Levels are the
  sums `overhang_ladder + depth_extra`.
- **Room merging is best effort.** Two spaces of one model merge (union-find over
  the openings' spaces only) when their meshes' volumes intersect by more than
  `1e-6 m³` (AABB pre-filter + elevation overlap) **or** they share an
  element-less `IfcRelSpaceBoundary` (plane key = sign-normalized normal rounded
  to 3 decimals + plane offset rounded to 2; boundary world origins within
  `1.0 m`; elevation overlap; same slug). A failed boolean/repair simply does not
  merge — silent, documented.
- **Room-depth casting.** A **vertical cap** (`|n_z| ≤ 0.5`) casts from its floor
  trace (the cap outline's world extent along the wall) at three positions
  (5 cm, middle, 5 cm from the end) toward the perpendicular side the space
  centroid is on (Java's 2 cm inside-edge test only as fallback); each cast
  measures the **first** room-footprint interval it passes through, and the depth
  is the max. A **tilted/horizontal** cap casts outward from **every** edge of its
  XY outline (outward side via each polygon ring's orientation). No hit → `100 m`
  (Java fallback). Rooms without a usable footprint contribute 0 depth (they fail
  the check anyway).
- **Settings validation, repo convention.** The repo uses no pydantic numeric
  constraints anywhere; settings are plain `Field(default, title, description)`
  and ranges are enforced with explicit `ValueError`s at node start. Notably
  `horizontal_angle ≤ 85°` because the oblique projection degenerates as the
  light direction approaches the cap plane.
- **Export geometry is best-effort.** The clear-view prism, the best-angle light
  prism and the exposed-area face set are always cached (so a downstream
  `light_exposure_ifc_generator` can write them), but the whole cache step is
  wrapped; a failure becomes a per-opening soft error and never affects the
  check.
- **File-length cap.** Source modules stay under the 500-line cap, split into
  private `_*.py` helpers: `light_exposure.py` ≈ 457, `_exposure.py` ≈ 490,
  `_rooms.py` ≈ 492, `_models.py` ≈ 307, `_ladder.py` ≈ 80,
  `_export_geometry.py` ≈ 47 (test files are exempt).

### Validation

Runner: `uv sync`, then `uv run pytest` (`tests/test_light_exposure.py`:
synthetic-mesh unit tests for the ladder, sweep/direction math, cap-plane
orientation, projection/area math, room merging, depth casting, pass rule and
edge cases, **plus** an integration test running
`opening_surface → light_exposure` on
`tests/testdata/models/specific/Testmodell-LightExposureSmall.ifc`), `uv run
ruff check`, `uv run pyright`. Web: `npm run generate:schema`, `npm run lint`,
`npm run typecheck`.

---

## 2026-12-07 — Planar clear view check + greedy room check restructure

**Goal:** implement the Java rule's `planarClearViewCheck` (OIB 3.9.1.1 "at a
specific height") — a room passes when enough of its used openings provide an
unobstructed horizontal sight band at the sight height — restructured onto the
node's own room-check architecture.

**User-confirmed shape:**
- Enabled by default (`planar_clear_view_enabled`); pydantic defaults backfill
  saved nodes, the web component backfills with `??=`. Settings: sight height
  1.2 m, sight distance 6.0 m, required windows 1; validated only while enabled.
- Room check restructured around an explicit **used set** (the greedy prefix),
  with planar **escalation**: while the room falls short of the required passed
  windows, the unused opening with the smallest own level joins, the ratio
  check is redone with that opening forced, and failed rounds are discarded (a
  forced redone can never rescue a ratio-failed room — verified against the
  Java accumulation). Statuses are sticky per opening; reported values are the
  final round's.
- Obstruction test per node conventions (AABB pre-filter, manifold boolean,
  `VOLUME_TOLERANCE`, soft errors + skip-on-failure); the band is an exact 2D
  Shapely strip in the cap plane's (u, v) frame (NOT the Java's 100 m plate
  boolean). All bound obstacles count; `nearby_obstacles` reach includes the
  sight distance while enabled.
- Floor elevation from `IfcCovering` (`PredefinedType == "FLOORING"`) related
  via the covering's inverse `ProvidesBoundaries` ∪ contained in the space's
  storey, matched to the opening's window outline within 2 cm (XY bounding
  rectangle for vertical caps), top z within [space bottom − 5 cm, space top];
  floor = max matched top, fallback = space bottom (`FloorResolver`, cached
  per slug/space).
- Java deviations (verified in source): empty band after the z-gate → our
  `wrong_elevation` (Java: passed, no obstructions found); gate-failing windows
  silently skipped in Java (same count effect as `wrong_elevation`); zero
  exposed area → `obstructed`; 0.002 m³ threshold → `VOLUME_TOLERANCE`.
- Rooms without computable floor area: both checks `missing`, planar counts the
  room as failed; openings get no planar status. `room_depth` = max depth among
  the used openings.

**As built:** `_roomcheck.py` (`check_room` greedy + forced, `room_outcome`
escalation), `_planar.py` (`sight_band`/`sight_slab`/`obstructed`/`planar_check`,
`FloorResolver`, `opening_evaluator` factory — moved out of the entry module to
stay under the line cap), `Contribution` extended with the planar fields
(`plane`, `obstacles`, `window_xy`, `space_ref`), `_summary.deciding_depth`
re-signed to `(used, contributions)`, `counted_at_level` replaced by the used
set. Second `HarmonizedCheckResult` (`planar_clear_view`) per room;
`summary_planar_passed_count`/`summary_planar_failed_count`. Files under the
cap: `light_exposure.py` ≈ 466, `_models.py` ≈ 479, `_exposure.py` ≈ 432,
`_rooms.py` ≈ 436, `_planar.py` ≈ 388, `_roomcheck.py` ≈ 181.

**Real-model regression found & fixed during the work:** the five
real-model reference tests drifted — root cause was NOT the planar code: the
old references predated the default change of `clear_view_distance` from 5.0 m
to 2.0 m (Wand-015 sits 2.06 m in front of opening 1432 — inside a 5 m clear
view, beyond 2 m). With the current 2 m default, 2069 keeps its full cap area
(nothing within 2 m) and 1432 loses only the canopy sliver (Decke-004);
Wand-015 still blocks both windows' 6 m planar sight bands — visible only to
the planar check now. References updated to verified values (both rooms pass
both checks; room 1160 escalates through all seven openings to its only
clear-band window 1442, deciding at 0.17; room 2258 decides at 0.15 with
1871's band threading around the column Stütze-005 because the band is sliced
from the exposed geometry, which already excludes the column's strip).
Downstream `light_exposure_ifc_generator` counts updated (15 exposed areas
instead of 14 — 2069 is no longer fully shadowed).

**Validation:** runner `uv run pytest` (754 passed), `uv run ruff check`,
`uv run pyright`; web `npm run generate:schema`, `npm run check`,
`npm run test:unit` (18 passed).

---

## 2026-12-08 — Sight-slab export in `light_exposure_ifc_generator`

**Goal:** export the used light-entry areas' planar sight slabs into the
generated IFC model, colored yellow when they provide the clear view, with the
slab's measures and facts in the shared ZDB sets.

**User-confirmed shape:**
- Slab parts only for **used** openings that have a slab (`used_for_check` and
  `planar_prism_key` set — exactly the planar `passed`/`obstructed` ones; sticky
  statuses of openings dropped in later escalation rounds are NOT exported).
  Slabs are `IfcSpatialZone` (`PredefinedType` `LIGHTING`, `ObjectType`
  `PlanarClearViewSlab`) like the prisms.
- `ZDB_LightEntryQuantities`: `Length` (`IfcQuantityLength`, the slab's
  horizontal extrusion length = `planar_clear_view_distance`).
  `ZDB_LightEntryData`: `HeightAboveFloor` (`IfcLengthMeasure` **property**, per
  user decision against a second quantity — mirrors `RoomDepth`) and
  `ProvidesClearView` (`IfcBoolean`, spelled "Provides", true when
  `planar_clear_view == "passed"`).
- Yellow styling via a **new** style `UsedPlanarClearViewSlab` (RGB 1,1,0), per
  user decision against reusing `UsedLightEntryArea`, so each yellow group is
  identifiable per element type. Applied to `passed` slabs only; obstructed
  slabs keep the default look.

**As built:** `LightExposureOpening` carries `planar_slab_length` /
`planar_slab_height` (set next to the slab cache in `_planar.opening_evaluator`
— the generator never sees the settings, so the facts travel on the opening).
`_models.py` hit the 500-line cap while gaining the two fields, so
`LightExposureSettings` moved to a new `_settings.py` (re-exported from
`_models`, import sites unchanged) per the documented split convention.
Generator: `PartTag` gains `planar_slab`; `_generate_parts` appends the slab
part conditionally; `_write_proxy` writes slabs as spatial zones and routes them
to the new `attach_sight_slab_data`; the room groups relate slabs automatically
(members are the per-opening entity dicts). Real-model references: 51 elements /
52 parts (4 slabs: 1442 + 1432 in room 1160, 1871 + 2069 in room 2258; 2 yellow),
36 zones, 36 length quantities.

**Validation:** runner `uv run pytest` (757 passed), `uv run ruff check`,
`uv run pyright` (0 errors); `ruff format` applied to the touched node files
(pre-existing format drift in `util/ifc_export.py` and
`opening_surface_ifc_generator.py` left alone — outside node scope); web
`npm run generate:schema`, `npm run check`, `npm run test:unit` (18 passed).

---

## 2026-12-08 — Hairline fragment filter in `polygons_from_geometry`

**Goal:** window `3BxEm2uh…` (Fenster-004, opening 1442) exported **two**
sight-slab solids although only one small light-entry area remained: next to
the real band a degenerate, ~1 µm wide sliver solid.

**Root cause (investigation, model unchanged):** the exposed geometry
`visible` (= `clear_visible ∩ light_visible`, `_exposure.opening_exposure`) is
a `MultiPolygon` whose second component is an intersection leftover at a shadow
boundary (area 2.9e-07 m², zero width in v). Shapely keeps it as a real
polygon, and `polygons_from_geometry` filtered only `area > 0`, so the sliver
was extruded into its own degenerate slab body — and also reached the
`ExposedArea` export proxy (2 face sets instead of 1).

**Fix (user decision — 1e-6 m² tolerance at the central choke point):**
`polygons_from_geometry` drops standalone polygons below
`_POLYGON_AREA_TOLERANCE = 1e-6` m² (1 mm²). It is the single funnel for
`sweep_prism`, `sight_slab`, `exposed_mesh` and the room helpers, so both
export paths are covered by one filter. Real standalone polygons are ≫ 1 mm²;
connected thin notches are ring parts and unaffected. The geometry's own
`.area` measures keep the fragment (2.9e-07 ≪ any threshold) — reported areas
and check results are unchanged; only the polygon lists are filtered. The
rejected alternative, `.buffer(0)` on the intersection, was local to one call
site and left the sliver in the reported geometry.

**Lesson from the first test version:** `body_count == 1` is the wrong
invariant for slabs — Stütze-005 legitimately splits 1871's band into two
0.006 m² pieces (both real solids). The regression asserts every slab
**component** exceeds 1e-6 m³ and 1442's slab specifically has exactly one
body.

**Side effect:** the docstring + constant pushed `_exposure.py` past the
500-line cap, so the cap-plane frame (`CapPlane`, `ExposureError`,
`dominant_normal`, `cap_plane`, `cap_xy_outline` + their constants) split into
`_cap_plane.py`, re-exported from `_exposure` per the `_settings.py`
convention. `_CROSS_TOLERANCE` became the public `CROSS_TOLERANCE`
(pyright's `reportPrivateUsage` rejects cross-module private imports).

**Validation:** `uv run pytest` (758 passed — new unit test for the filter,
extended real-model regression on slabs and exposed meshes); `uv run ruff
check`, `uv run pyright` (0 errors); 1442's exported `ExposedArea` proxy is
one face set, its `PlanarClearViewSlab` one solid.

---

## 2026-12-08 — Export-key collision on shared openings (merged test model)

**Goal:** run the `.scratch` manual executor on
`Testmodell-WindowClassificationForExposureRuleBuildingsMerged.ifc` too (it
was hardcoded to the small model).

**Discovery:** the merged model has 5 opening elements (17790, 17850, 17909,
27557, 92633) **shared between two spaces** — `opening_surface` emits one cap
per adjacent space, so the same `express_id` appears twice in the openings
input. The export-geometry cache keys (`light_exposure_<express_id>_{clear
_prism,light_prism,exposed}`) collided on the second cap: `cache_mesh` raised
"key already exists" → 5 soft errors ("light-exposure geometry export failed
(ValueError)") and the generator failed those openings' prism parts. The
**check results were correct** throughout (rooms use areas, not geometry
keys). The planar slab key (`…_planar_prism`) has the same latent pattern but
did not collide on this model (only one cap per shared opening is ever `used`).

**Fix (user decision):** disambiguate the export keys per opening *instance* —
`light_exposure_<express_id>_<index>_{clear_prism,light_prism,exposed}` (loop
index in `light_exposure.py`) and `light_exposure_<express_id>_<space_ref>
_planar_prism` (adjacent space in `_planar.opening_evaluator` — the room
escalation driver has no global opening index, but an opening's caps are
always in different spaces). Internal-only: the generator reads the keys from
the result and never reconstructs them. The keys for single-space openings
change name too; no test asserted the strings.

**Manual executor:** `manual_light_exposure.py` loops over both models with a
per-model heading, fresh context, and its own generator output filename
(`light_exposure_<model stem>.ifc` — the fixed `light_exposure_model.ifc` made
the second model overwrite the first); a per-model try/except keeps the loop
going; exit code 1 when any room of any model fails. The merged model has 8
rooms of which 4 genuinely fail the ratio — exit 1 is intended.

**Validation:** `uv run pytest` (759 passed — new unit test
`test_node_shared_opening_caps_get_distinct_export_keys`), `uv run ruff
check`, `uv run pyright` (0 errors). Manual run: merged model now 0 exposure
soft errors (was 5) and 129 written / 7 errored parts (was 114 / 22 — all 7
remaining are genuinely fully-shadowed openings with no `ExposedArea` mesh);
small model unchanged (51 written / 1 errored — its fully-shadowed opening
2041).

---

## 2026-12-11 — Reference case: iterative planar escalation on W04.01

**Case.** While verifying the window-classification test model
(`Testmodell-WindowClassificationForExposureRule.ifc`), the room
`A.1.1.W04.01` (`main:expr:4132`, floor area 48.53 m²) is the clearest worked
example of the iterative planar clear-view escalation. Its final used set has
**four** openings although the ratio alone is satisfied earlier — confirmed
correct by the user, documented here as the reference case; no behavior change.

The four used openings (caps facing the space) and their statuses:

- `7498` — 4.68 m² at 0.12 — `wrong_elevation`
- `7595` — 2.82 m² at 0.13 — `wrong_elevation`
- `7787` — 1.08 m² at 0.13 — `wrong_elevation`
- `7400` — 2.25 m² at 0.14 — `passed`

**Why the count exceeds the ratio's minimum.** Round 0 (plain greedy, no
planar) passes at level 0.13 with `{7498, 7595}` — 7.50 m² reaches
`0.13 × 48.53 = 6.31 m²`. The planar requirement (`planar_min_passed_windows`
= 1) is unmet: both are `wrong_elevation`. Round 1 adds the unused opening
with the smallest own level, `7787` (0.13); it too is `wrong_elevation`.
Round 2 adds `7400` (0.14) — the only opening that provides a passed sight
band. The re-greedy on that forced set must walk up to level 0.14, which
re-includes `7787` (its 0.13 level sorts before 7400's 0.14 in the
level-ascending / area-descending order), so the final used set is
`{7498, 7595, 7787, 7400}` — 10.83 m², ratio `0.223 ≥ 0.14`, deciding level
0.14, one passed window (`7400`).

**Why this is intended.** Each escalation round re-derives the greedy on the
forced set rather than starting from the ratio-passing prefix, so every
contributing opening at or below the forced opening's level stays in the set.
The extra `wrong_elevation` opening (`7787`) is therefore not a defect but a
necessary consequence of walking the ordered contributors up to the forced
`passed` opening. The room passes both the ratio and the planar check
(`failed=False`, `planar_passed_windows=1/1`).

**Validation.** Documentation / verification entry only — `uv run pytest`
count unchanged; the room's `elements` result reports `ratio` 0.223 at deciding
`required_ratio` 0.14 with `planar_passed_windows=1/1`.

---

## Cross-cutting ideas / attribution

**User's driving requirements** (the contract that shaped the node):
- From-scratch mimic of the Java rule minus opening-surface detection; reuse the
  `OpeningSurface` model via its public re-export (same path
  `opening_surface_ifc_generator` uses).
- `gen:` export geometry keys for the prisms + exposed areas; explicit obstacle
  binding only (no whole-model fallback).
- Per-space pass/fail only; per-opening numbers as plain data.
- Geometric angle dispatch (horizontal = perpendicular light, others = fixed
  `vertical_angle` elevation), **not** PredefinedType classification.
- Same-building restriction (unresolvable = same, strict); overhang + room-depth
  ladders with Java-rule defaults; floor area from geometry; merge rooms.
- Provided the reference implementation (``.scratch/LightExposureRule/*.java`),
  the ground-truth test model, and the field/OIB rules that validated each
  hypothesis.

**Assistant/prior-agent ideas** (the algorithms): the cap-plane frame with the
area-weighted dominant normal and winding-independent orientation, the oblique
cross-section projection for shadows, prism extrusion + manifold booleans, the
grazing guard, the ladder math mirroring Java's half-up rounding and started-step
binning, union-find room merging with element-less boundary pairing, the
floor-trace and outline-edge room-depth casting, the best-angle/level map, and
most of the test harness.

**Recurring theme:** the geometry decisions (cap-plane orientation, oblique
shadow projection, angle iteration) and the mirror-of-Java numerics (rounding,
bins, thresholds) are where the subtle bugs lived, not the node's intake or the
per-space aggregation.

---

## Open / unresolved items

- **None open.** (Resolved during clarification; see the Decisions section of
  the node's `light_exposure.md`.)
