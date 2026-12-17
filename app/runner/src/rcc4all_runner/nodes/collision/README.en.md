---
title: Collision Detection
description: Clash detection between two geometry lists — automatic per-pair resolution between volumetric (solid) checks, coplanar 2D footprint overlap, and plane slicing.
categories: geometry,collision
---

The `collision` node detects clashes between two lists of cached geometries. References are **fully qualified geometry cache keys**: `<slug>:expr:<id>` for IFC elements, `gen:<object_id>` for generated geometry, or `inter:<id>` for helper/intersection geometry. IFC references resolve against the model named inside them, while `gen:` and `inter:` keys are read directly from the shared geometry cache. The two lists may therefore come from different IFC files. Every element of list A is tested against every element of list B (cartesian product).

Each pair is resolved automatically by the pipeline its geometry calls for: flat footprints can only ever be decided in 2D, volumes by boolean intersection (see the resolution table below).

## Pipelines

- **Solid pipeline** — volumetric clash detection, three stages per pair:
  1. **AABB prefilter** — skip pairs with non-overlapping bounding boxes.
  2. **Boolean intersection** — repair both meshes to watertight, compute the intersection. A pair collides when the intersection has positive volume.
  3. **FCL fallback** — when repair or boolean fails, use FCL triangle-based collision detection on the raw meshes. FCL-decided collisions are reported but cannot produce operation meshes.
- **Planar pipeline** — coplanar 2D overlap, e.g. between `geometry_projection` footprints:
  1. **AABB prefilter** — a scale-aware 3D bounding-box test, tolerant by the pair's combined diagonal.
  2. **Coplanarity classification** — see the plane-relation table below.
  3. **Shapely polygon intersection** — each unique mesh's unioned 2D footprint polygon is computed once, in its own plane frame; a pair re-expresses one side's polygon in the other's frame and intersects. Positive-area overlap = collision; point-only or edge-only contact = no collision.
- **Slice pipeline** — a volumetric x planar pair, e.g. a 3D element against a projected footprint:
  1. **AABB prefilter** — a scale-aware 3D bounding-box test, tolerant by the pair's combined diagonal.
  2. **Watertight repair + plane slice** — the volumetric mesh is repaired to watertight and sliced on the planar side's plane, producing the filled cross-section polygon where the solid penetrates the plane. Repairs are cached per mesh, cross-sections per (mesh, plane), so many footprints on one plane share one cached cross-section (the volumetric mesh is sliced once in each normal direction so tangency from either side is captured).
  3. **Shapely intersection** — the cross-section polygon is intersected with the planar side's footprint polygon in that plane. Positive-area overlap = collision; in `intersection_mesh` mode the stored mesh is exactly where the element penetrates the plane. When repair or slicing fails, the pair mirrors the solid pipeline's layered fallback and FCL decides on the raw meshes (collision reported, no operation mesh).

### Automatic per-pair resolution

Each pair is resolved after per-side deduplication, the self/ancestor skip, and the AABB prefilter:

| Pair | Pipeline |
|---|---|
| planar x planar, coplanar | 2D footprint intersection |
| volumetric x planar | slice the volumetric mesh on the planar side's plane |
| volumetric x volumetric | solid pipeline |
| planar x planar, non-parallel planes | per-pair `not coplanar` error |
| degenerate mesh involved (empty, line-like, zero-area footprint) | skipped silently |

Classification is per unique mesh, once per run: a mesh is planar when every vertex lies within `1e-9 x` its bbox diagonal of the best-fit plane (a max per-vertex distance, so the result does not grow with vertex count); otherwise it is volumetric.

### Slice semantics

| Situation | Result |
|---|---|
| Element crosses the plane within the footprint | collision; in `intersection_mesh` mode the stored mesh is exactly where the element penetrates the surface |
| Element entirely on one side of the plane | no collision |
| Element resting exactly on the plane, or its far face flush with the plane (tangency) | collision with the full face cross-section, regardless of which side the material sits on — the cross-section is sliced in both normal directions, matching FCL's touching-triangles behaviour, though a strict boolean intersection would be zero-volume |
| Volumetric element fully containing a footprint region | collision — plane-region occupancy; differs from FCL's surface-contact-only semantics |
| Edge-only or point-only contact | no collision |

**Guidance**: for footprint x footprint checks, project **both** sides (e.g. with `geometry_projection`); mixing 3D elements with projected footprints is the volumetric x planar case the slice pipeline handles. Note the tangency consequence: an element resting on the projection plane — or sitting directly beneath it, e.g. a slab under a z=0 projection plane — "collides" with a footprint on that plane, so do not bind a projection's output against the very elements it was projected from (the self-pair exclusion only applies within one side, as before — the same applies to FCL's touching behaviour in the solid pipeline).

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

## Plane relations & coplanarity constants

Plane-relation semantics in the planar pipeline (after the AABB prefilter):

| Plane relation | Result |
|---|---|
| Coplanar | 2D polygon intersection; positive-area overlap = collision, point/edge-only contact = no collision |
| Parallel, distinct planes (e.g. footprints at different storeys) | non-colliding, no error — the scale-aware AABB prefilter lets overlapping footprints through, so the plane-relation check itself decides (see the coplanarity constants); it is only ever non-colliding |
| Non-parallel planes | per-pair `not coplanar` error |

Coplanarity constants (pinned by boundary tests):

- Planes are parallel iff their normal angle ≤ 1e-6 rad (`|dot| ≥ 1 − 5e-13`).
- Parallel planes are coplanar iff additionally the separation `|n_a · (o_b − o_a)|` (the distance between the two plane points along the shared normal) ≤ `max(1e-9 m, 1e-9 × pair-bbox diagonal)`. This is translation-invariant: it does not depend on the world origin, so georeferenced models with large coordinates are classified correctly.
- A mesh is planar iff every vertex lies within `1e-9 ×` its bbox diagonal of the best-fit plane (max per-vertex distance; vertex-count invariant). Empty, point-like, line-like, and zero-area-footprint meshes are degenerate: never colliding, skipped silently without an error.

## Mode

The `mode` setting selects whether the node only reports collisions or additionally stores a boolean operation result for each colliding pair. **Collision detection is always intersection-based and unchanged by the mode**: the chosen operation is computed only after a pair is confirmed colliding (a contained pair is still a collision even when its `difference_a_mesh` result is empty). Only overlapping pairs produce stored results — disjoint pairs stay absent, including in `union_mesh` mode. Mesh modes therefore do roughly twice the boolean work per pair (one intersection for detection plus the chosen operation).

**A and B** are always the pair's side order: A is the key from `list_a`, B is the key from `list_b`. This holds across all three pipelines; reversed pairs (`X→Y` and `Y→X`) are distinct and produce mirrored difference results.

| Mode | Operation | Stored geometry |
|---|---|---|
| `boolean` (default) | report collisions only | none (`operation_meshes` is empty) |
| `intersection_mesh` | A ∩ B | intersection / overlap (unchanged) |
| `difference_a_mesh` | A \ B | element A minus the overlap |
| `difference_b_mesh` | B \ A | element B minus the overlap |
| `non_overlapping_mesh` | (A \ B) ∪ (B \ A) | both elements outside the overlap (symmetric difference) |
| `union_mesh` | A ∪ B | combined geometry |

### Per-pipeline operation semantics

- **Solid pipeline**: trimesh manifold booleans on the repaired watertight meshes, gated on positive volume. `difference_a_mesh` is `difference([A, B])`, `difference_b_mesh` is `difference([B, A])`, `union_mesh` is `union([A, B])`. `non_overlapping_mesh` is the union of the two differences; when one difference is empty (a contained pair) the other is used as-is, and only geometrically identical meshes yield an empty result. When repair or intersection fails, the existing FCL fallback still decides the collision and stores `null`.
- **Planar pipeline**: Shapely booleans on the 2D footprint polygons in A's frame (`intersection`, `difference`, `symmetric_difference`, `union`), lifted back with A's planar frame and gated on positive area. Holes and disconnected islands are preserved.
- **Slice pipeline**: the same 2D Shapely booleans on the shared plane, applied in pair order — whichever side is A supplies the first operand (the volumetric mesh's cross-section or the planar footprint; both expressed in the planar frame), the other side the second — then lifted onto the planar frame, gated on positive area. **Slice differences are therefore 2D operations on the shared plane**, not 3D differences. Reversing the pair reverses the difference, matching the solid and planar pipelines.

A pair whose operation produces an empty result (e.g. `difference_a_mesh` when A is fully contained in B, or `non_overlapping_mesh` for identical meshes), fails, or cannot be triangulated/lifted is still listed in `collisions` and gets a `null` value in `operation_meshes`; no entry is added to `errors` for that.

## Result

`CollisionResult` contains three fields:

- `collisions: dict[key_a, list[key_b]]` — colliding pairs, grouped by side-A key.
- `errors: list[{key_a, key_b, error}]` — pairs that could not be decided (see the error taxonomy below).
- `operation_meshes: dict[pair_key, cache_key | null]` — only in a mesh mode. Maps `"{key_a}__{key_b}"` to the cache key under which the chosen operation's result was stored (`inter:<op>_{key_a}_{key_b}`). `null` when the pair collides but no storable result exists (FCL-decided, empty operation result, failed boolean, or failed triangulation/lift). Empty in `boolean` mode.

Non-colliding pairs are absent from the result.

**Migration**: the former `intersection_meshes` output was renamed to `operation_meshes` (clean break, no alias). The `intersection_mesh` mode value and its `inter:intersection_...` cache keys are unchanged, so existing mode settings keep working — only bindings to the old output field need updating.

## Operation-mesh keys

In every mesh mode, every pipeline stores each colliding pair's result under the same deterministic key:

```
inter:<op>_{key_a}_{key_b}
```

where `<op>` is the operation without the `_mesh` suffix: `intersection`, `difference_a`, `difference_b`, `non_overlapping`, or `union` — e.g. `inter:difference_a_main:expr:1_main:expr:2`. `inter:intersection_...` is byte-for-byte unchanged from earlier versions. The unified namespace means the key does not record which pipeline produced the mesh. If a deterministic base key is already occupied (per-side deduplication rules out duplicate pairs within one call, but an earlier node may have produced the same key), the next free `__1`, `__2`, … suffix is allocated instead of failing; existing entries are never silently reused. The `__n` suffix is stripped when the key is re-expanded, so the members stay resolvable; stripping is scoped to the recognized `inter:<op>_` prefixes only. Suffixes are run-local, order- and cache-dependent handles.

Stored keys are `inter:` keys and can be passed to geometry consumers such as the measurement node. Reversed pairs each get their own key. FCL-decided collisions, empty operation results, and failed triangulations appear with a `null` value; no mesh is stored.

**Overlap area**: feed the planar/slice `intersection_mesh` output from `operation_meshes` into the `measurement` node with `measurement_type: surface_area` to get each overlap's area in m².

## Error taxonomy

| Error | Scope | Meaning |
|---|---|---|
| `non-watertight` / `boolean failed: ...` | per-pair | solid pipeline: repair or boolean intersection failed and FCL could not decide |
| `not coplanar` | per-pair | AABB-overlapping planar pair on non-parallel planes |
| `planar intersection failed: ...` | per-pair | a Shapely polygon intersection raised (planar/slice pipeline) |
| `slice failed: ...` | per-pair | a volumetric mesh could not be sliced on a planar partner's plane and FCL could not decide either |

Slice repair/slicing failures do **not** error on their own — the pair falls back to FCL first; the error appears only when FCL is unavailable or fails too. An operation result that is empty or fails in a mesh mode never adds an `errors` entry: the pair stays in `collisions` with a `null` entry in `operation_meshes`.

## Notes

- Non-watertight meshes are repaired best-effort (vertex welding, hole filling, pymeshfix). When repair or boolean fails, FCL (Flexible Collision Library) provides triangle-based collision detection on raw triangle soups. Pairs reach `errors` only when both the boolean and FCL fail (requires `python-fcl`).
- Face-touching pairs produce zero-volume intersections and count as non-colliding (solid); edge/point-touching footprints produce zero-area overlap and count as non-colliding (planar/slice). A volume touching a plane tangentially is the documented exception: tangency counts as a collision from either side (see the slice semantics table).
- **Planar ancestor-exclusion limitation**: ancestor exclusion only understands `<slug>:expr:<id>` keys. Derived geometry (`gen:`/`inter:` keys, e.g. projected footprints) of a parent element and of its decomposition parts therefore do collide, even though the underlying IFC elements themselves would be excluded. A lineage registry is planned to restore this.
