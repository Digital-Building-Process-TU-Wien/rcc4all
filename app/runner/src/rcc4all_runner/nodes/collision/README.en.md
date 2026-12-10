---
title: Collision Detection
description: Clash detection between two geometry lists — volumetric (solid domain) or coplanar 2D footprint overlap (planar domain).
categories: geometry,collision
---

The `collision` node detects clashes between two lists of cached geometries. References are **fully qualified geometry cache keys**: `<slug>:expr:<id>` for IFC elements, `gen:<object_id>` for generated geometry, or `inter:<id>` for helper/intersection geometry. IFC references resolve against the model named inside them, while `gen:` and `inter:` keys are read directly from the shared geometry cache. The two lists may therefore come from different IFC files. Every element of list A is tested against every element of list B (cartesian product). The `collision_domain` setting selects one of two pipelines:

- **Solid** (default) — volumetric clash detection, three stages per pair:
  1. **AABB prefilter** — skip pairs with non-overlapping bounding boxes.
  2. **Boolean intersection** — repair both meshes to watertight, compute the intersection. A pair collides when the intersection has positive volume.
  3. **FCL fallback** — when repair or boolean fails, use FCL triangle-based collision detection on the raw meshes. FCL-decided collisions are reported but cannot produce intersection meshes.
- **Planar** — coplanar 2D overlap, e.g. between `geometry_projection` footprints:
  1. **AABB prefilter** — the same unchanged 3D bounding-box test.
  2. **Coplanarity classification** — see the plane-relation table below.
  3. **Shapely polygon intersection** — each unique mesh's unioned 2D footprint polygon is computed once, in its own plane frame; a pair re-expresses one side's polygon in the other's frame and intersects. Positive-area overlap = collision; point-only or edge-only contact = no collision. No watertight repair and no FCL fallback happen in the planar domain.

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

| | `solid` | `planar` |
|---|---|---|
| Target | volumetric clashes between solids | coplanar 2D overlap (e.g. projected footprints) |
| Collision when | boolean intersection has positive volume | polygon overlap has positive area |
| Repair | watertight repair (vertex welding, hole filling, pymeshfix) | none |
| Fallback | FCL triangle collision on raw meshes | none |
| Flat (non-watertight) geometry | decided by FCL, no intersection mesh possible | the primary use case |
| Genuinely 3D geometry | normal input | fail-fast error naming the key |

Planar plane-relation semantics (after the AABB prefilter):

| Plane relation | Result |
|---|---|
| Coplanar | 2D polygon intersection; positive-area overlap = collision, point/edge-only contact = no collision |
| Parallel, distinct planes (e.g. footprints at different storeys) | non-colliding, no error — they never pass the 3D AABB prefilter |
| Non-parallel planes | per-pair `not coplanar` error |

Coplanarity constants (pinned by boundary tests):

- Planes are parallel iff their normal angle ≤ 1e-6 rad (`|dot| ≥ 1 − 5e-13`).
- Parallel planes are coplanar iff additionally `|d_a − d_b| ≤ max(1e-9 m, 1e-9 × pair-bbox diagonal)`.
- A mesh is planar iff its vertices lie within `1e-9 ×` its bbox diagonal of the best-fit plane (SVD). Empty, point-like, line-like, and zero-area-footprint meshes are degenerate: planar-but-never-colliding, skipped silently without an error.

## Mode

- **`boolean`** (default): reports which pairs collide, no intersection geometry stored.
- **`intersection_mesh`**: additionally stores each colliding pair's intersection mesh in the geometry cache under a deterministic key.

`mode` and `collision_domain` are independent: e.g. `planar` + `intersection_mesh` stores the actual 2D overlap polygons, with holes and disconnected islands preserved.

## Result

`CollisionResult` contains three fields:

- `collisions: dict[key_a, list[key_b]]` — colliding pairs, grouped by side-A key.
- `errors: list[{key_a, key_b, error}]` — pairs that could not be decided (see the error taxonomy below).
- `intersection_meshes: dict[pair_key, cache_key | null]` — only in `intersection_mesh` mode. Maps `"{key_a}__{key_b}"` to the cache key under which the intersection mesh was stored. `null` for collisions decided without a storable mesh (FCL-decided in the solid domain, or a failed planar triangulation). Empty in `boolean` mode.

Non-colliding pairs are absent from the result.

## Intersection-mesh keys

In `intersection_mesh` mode, each colliding pair with a computable mesh is cached under a deterministic, domain-specific key:

```
solid:  inter:intersection_{key_a}_{key_b}
planar: inter:planar_intersection_{key_a}_{key_b}
```

The separate planar namespace means a solid run and a planar run over the same pair in one workflow never fight over one key. If a deterministic base key is already occupied (per-side deduplication rules out duplicate pairs within one call, but an earlier node may have produced the same key), the next free `_1`, `_2`, … suffix is allocated instead of failing; existing entries are never silently reused. Suffixes are run-local, order- and cache-dependent handles.

Both key kinds are `inter:` keys and can be passed to geometry consumers such as the measurement node. Reversed pairs each get their own key. FCL-decided collisions (solid domain) and failed planar triangulations appear with a `null` value; no mesh is stored.

**Overlap area**: feed the planar `intersection_meshes` output into the `measurement` node with `measurement_type: surface_area` to get each overlap's area in m².

## Error taxonomy

| Error | Domain | Scope | Meaning |
|---|---|---|---|
| `non-watertight` / `boolean failed: ...` | solid | per-pair | repair or boolean intersection failed and FCL could not decide |
| `not planar` | planar | fail-fast, whole run | an input mesh is genuinely 3D — project it first (e.g. via `geometry_projection`) |
| `not coplanar` | planar | per-pair | AABB-overlapping pair on non-parallel planes |
| `planar intersection failed: ...` | planar | per-pair | the Shapely polygon intersection raised |

## Notes

- Non-watertight meshes are repaired best-effort (vertex welding, hole filling, pymeshfix). When repair or boolean fails, FCL (Flexible Collision Library) provides triangle-based collision detection on raw triangle soups. Pairs reach `errors` only when both boolean and FCL fail (requires `python-fcl`).
- Face-touching pairs produce zero-volume intersections and count as non-colliding (solid); edge/point-touching footprints produce zero-area overlap and count as non-colliding (planar).
- **Planar ancestor-exclusion limitation**: ancestor exclusion only understands `<slug>:expr:<id>` keys. Derived geometry (`gen:`/`inter:` keys, e.g. projected footprints) of a parent element and of its decomposition parts therefore do collide, even though solid mode excludes the underlying IFC elements. A lineage registry is planned to restore this.
