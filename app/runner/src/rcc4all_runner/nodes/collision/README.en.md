---
title: Collision Detection
description: Clash detection between two geometry lists — automatic per-pair resolution between volumetric (solid) checks, coplanar 2D footprint overlap, and plane slicing.
categories: geometry,collision
---

The `collision` node detects clashes between two lists of cached geometries. References are **fully qualified geometry cache keys**: `<slug>:expr:<id>` for IFC elements, `gen:<object_id>` for generated geometry, or `inter:<id>` for helper/intersection geometry. IFC references resolve against the model named inside them, while `gen:` and `inter:` keys are read directly from the shared geometry cache. The two lists may therefore come from different IFC files. Every element of list A is tested against every element of list B (cartesian product).

Each pair is resolved by the pipeline that fits its two meshes. The `collision_domain` setting controls how:

- **auto** (default) — every pair runs the pipeline its geometry calls for (see the resolution table below). The domain is a property of the data: flat footprints can only ever be decided in 2D, volumes by boolean intersection.
- **solid** — every pair runs the volumetric solid pipeline, even flat geometry. Flat footprints are then FCL-decided without intersection meshes.
- **planar** — every pair is decided on planes: coplanar planar pairs by 2D footprint overlap, volumetric x planar pairs by slicing. Volumetric pairs are reported as per-pair errors (use `auto` or `solid`).

The web UI never writes `collision_domain`; `solid`/`planar` exist as hand-edit overrides for saved workflows.

## Pipelines

- **Solid pipeline** — volumetric clash detection, three stages per pair:
  1. **AABB prefilter** — skip pairs with non-overlapping bounding boxes.
  2. **Boolean intersection** — repair both meshes to watertight, compute the intersection. A pair collides when the intersection has positive volume.
  3. **FCL fallback** — when repair or boolean fails, use FCL triangle-based collision detection on the raw meshes. FCL-decided collisions are reported but cannot produce intersection meshes.
- **Planar pipeline** — coplanar 2D overlap, e.g. between `geometry_projection` footprints:
  1. **AABB prefilter** — the same unchanged 3D bounding-box test.
  2. **Coplanarity classification** — see the plane-relation table below.
  3. **Shapely polygon intersection** — each unique mesh's unioned 2D footprint polygon is computed once, in its own plane frame; a pair re-expresses one side's polygon in the other's frame and intersects. Positive-area overlap = collision; point-only or edge-only contact = no collision.
- **Slice pipeline** — a volumetric x planar pair, e.g. a 3D element against a projected footprint:
  1. **AABB prefilter** — the same unchanged 3D bounding-box test.
  2. **Watertight repair + plane slice** — the volumetric mesh is repaired to watertight and sliced on the planar side's plane, producing the filled cross-section polygon where the solid penetrates the plane. Repairs are cached per mesh, cross-sections per (mesh, plane), so many footprints on one plane cost one slice.
  3. **Shapely intersection** — the cross-section polygon is intersected with the planar side's footprint polygon in that plane. Positive-area overlap = collision; the stored intersection mesh is exactly where the element penetrates the plane. When repair or slicing fails, the pair mirrors the solid pipeline's layered fallback and FCL decides on the raw meshes (collision reported, no intersection mesh).

### Per-pair resolution (auto)

Each pair is resolved after per-side deduplication, the self/ancestor skip, and the AABB prefilter:

| Pair | Pipeline |
|---|---|
| planar x planar, coplanar | 2D footprint intersection |
| volumetric x planar | slice the volumetric mesh on the planar side's plane |
| volumetric x volumetric | solid pipeline |
| planar x planar, non-parallel planes | per-pair `not coplanar` error |
| degenerate mesh involved (empty, line-like, zero-area footprint) | skipped silently |

Classification is per unique mesh, once per run: a mesh is planar when its vertices lie within `1e-9 x` its bbox diagonal of the best-fit plane (SVD); otherwise it is volumetric.

### Slice semantics

| Situation | Result |
|---|---|
| Element crosses the plane within the footprint | collision; the stored intersection mesh is exactly where the element penetrates the surface |
| Element entirely on one side of the plane | no collision |
| Element resting exactly on the plane, or its far face flush with the plane (tangency) | collision with the full face cross-section, regardless of which side the material sits on — matches FCL's touching-triangles behaviour, though a strict boolean intersection would be zero-volume |
| Volumetric element fully containing a footprint region | collision — plane-region occupancy; differs from FCL's surface-contact-only semantics |
| Edge-only or point-only contact | no collision |

**Guidance**: for footprint x footprint checks, project **both** sides (e.g. with `geometry_projection`); mixing 3D elements with projected footprints is the volumetric x planar case the slice pipeline handles. Note the tangency consequence: an element resting on the projection plane — or sitting directly beneath it, e.g. a slab under a z=0 projection plane — "collides" with a footprint on that plane, so do not bind a projection's output against the very elements it was projected from (the self-pair exclusion only applies within one side, as before — the same applies to FCL's touching behaviour in the solid domain).

## Inputs

| Name | Type | Description |
|------|------|-------------|
| `list_a` | `list[str]` \| `dict[str, str \| null]` | First list of fully qualified geometry cache keys (required) |
| `list_b` | `list[str]` \| `dict[str, str \| null]` | Second list of fully qualified geometry cache keys (required) |

Both inputs are required and unbound inputs fail input validation. An empty list means zero geometry keys, so no pairs are tested. A malformed reference or one with no cached geometry raises an error.

**Dict input**: both inputs also accept a dict (e.g. the `projected_geometries` output from the `geometry_projection` node). The dict's non-null values (cache keys) are used, in insertion order; null values are skipped. A dict whose values are all null is treated like an empty list.

## Pairing

- **Self-pairs** are skipped. Ancestor/descendant pairs via `IfcRelAggregates`/`IfcRelNests` are also skipped (intra-model only, `<slug>:expr:<id>` keys only).
- **Per-side deduplication**: duplicate entries within one side (repeated list entries or repeated dict values) are dropped before pairing — first occurrence wins, order preserved. The tested pairs are the cartesian product of the deduplicated sides, so an ordered pair is never processed twice and a `key_b` never appears twice inside one `collisions` group.
- **Reversed pairs are distinct**: both `X→Y` and `Y→X` are emitted when both orderings occur.

## Collision domain

| | `auto` (default) | `solid` | `planar` |
|---|---|---|---|
| Target | whatever each pair's geometry calls for | volumetric clashes between solids | pairs decided on planes |
| Volumetric x volumetric | solid pipeline | solid pipeline | per-pair error (use `auto`/`solid`) |
| Volumetric x planar | slice pipeline | solid pipeline (flat side FCL-decided) | slice pipeline |
| Planar x planar, coplanar | 2D footprint intersection | solid pipeline (FCL-decided) | 2D footprint intersection |
| Flat geometry gets intersection meshes | yes | no (FCL-decided) | yes |

Planar plane-relation semantics (after the AABB prefilter):

| Plane relation | Result |
|---|---|
| Coplanar | 2D polygon intersection; positive-area overlap = collision, point/edge-only contact = no collision |
| Parallel, distinct planes (e.g. footprints at different storeys) | non-colliding, no error — they never pass the 3D AABB prefilter |
| Non-parallel planes | per-pair `not coplanar` error |

Coplanarity constants (pinned by boundary tests):

- Planes are parallel iff their normal angle ≤ 1e-6 rad (`|dot| ≥ 1 − 5e-13`).
- Parallel planes are coplanar iff additionally `|d_a − d_b| ≤ max(1e-9 m, 1e-9 × pair-bbox diagonal)`.
- A mesh is planar iff its vertices lie within `1e-9 ×` its bbox diagonal of the best-fit plane (SVD). Empty, point-like, line-like, and zero-area-footprint meshes are degenerate: never colliding, skipped silently without an error.

## Mode

- **`boolean`** (default): reports which pairs collide, no intersection geometry stored.
- **`intersection_mesh`**: additionally stores each colliding pair's intersection mesh in the geometry cache under a deterministic key.

`mode` and `collision_domain` are independent: e.g. `planar` + `intersection_mesh` stores the actual 2D overlap polygons, with holes and disconnected islands preserved; the slice pipeline stores the coplanar cross-section x footprint overlap the same way.

## Result

`CollisionResult` contains three fields:

- `collisions: dict[key_a, list[key_b]]` — colliding pairs, grouped by side-A key.
- `errors: list[{key_a, key_b, error}]` — pairs that could not be decided (see the error taxonomy below).
- `intersection_meshes: dict[pair_key, cache_key | null]` — only in `intersection_mesh` mode. Maps `"{key_a}__{key_b}"` to the cache key under which the intersection mesh was stored. `null` for collisions decided without a storable mesh (FCL-decided, or a failed triangulation). Empty in `boolean` mode.

Non-colliding pairs are absent from the result.

## Intersection-mesh keys

In `intersection_mesh` mode, every pipeline stores each colliding pair with a computable mesh under the same deterministic key:

```
inter:intersection_{key_a}_{key_b}
```

The unified namespace means the key does not record which pipeline produced the mesh. If a deterministic base key is already occupied (per-side deduplication rules out duplicate pairs within one call, but an earlier node may have produced the same key), the next free `_1`, `_2`, … suffix is allocated instead of failing; existing entries are never silently reused. Suffixes are run-local, order- and cache-dependent handles.

Stored keys are `inter:` keys and can be passed to geometry consumers such as the measurement node. Reversed pairs each get their own key. FCL-decided collisions and failed triangulations appear with a `null` value; no mesh is stored.

**Overlap area**: feed the planar/slice `intersection_meshes` output into the `measurement` node with `measurement_type: surface_area` to get each overlap's area in m².

## Error taxonomy

| Error | Scope | Meaning |
|---|---|---|
| `non-watertight` / `boolean failed: ...` | per-pair | solid pipeline: repair or boolean intersection failed and FCL could not decide |
| `not coplanar` | per-pair | AABB-overlapping planar pair on non-parallel planes (auto/planar) |
| `planar intersection failed: ...` | per-pair | a Shapely polygon intersection raised (planar/slice pipeline) |
| `slice failed: ...` | per-pair | a volumetric mesh could not be sliced on a planar partner's plane and FCL could not decide either |
| `both meshes are volumetric; ...` | per-pair | volumetric pair in the planar domain — use `collision_domain: 'auto'` or `'solid'` |

Slice repair/slicing failures do **not** error on their own — the pair falls back to FCL first; the error appears only when FCL is unavailable or fails too.

## Notes

- Non-watertight meshes are repaired best-effort (vertex welding, hole filling, pymeshfix). When repair or boolean fails, FCL (Flexible Collision Library) provides triangle-based collision detection on raw triangle soups. Pairs reach `errors` only when both the boolean and FCL fail (requires `python-fcl`).
- Face-touching pairs produce zero-volume intersections and count as non-colliding (solid); edge/point-touching footprints produce zero-area overlap and count as non-colliding (planar/slice). A volume touching a plane tangentially is the documented exception: tangency counts as a collision from either side (see the slice semantics table).
- **Planar ancestor-exclusion limitation**: ancestor exclusion only understands `<slug>:expr:<id>` keys. Derived geometry (`gen:`/`inter:` keys, e.g. projected footprints) of a parent element and of its decomposition parts therefore do collide, even though solid mode excludes the underlying IFC elements. A lineage registry is planned to restore this.
