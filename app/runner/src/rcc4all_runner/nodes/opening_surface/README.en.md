---
title: Opening Surface
description: Retrieves per opening a watertight closed surface (envelope) or, depending on the output type, its cap faces (caps) or cut-surface tube / reveal faces (ring), and caches it as generated geometry.
categories: geometry
---

The `opening_surface` node retrieves, for every opening of the input
elements, one **watertight closed surface** that fills the opening void. It
either combines the cap faces with the cut surfaces when they form a closed
ring (windows), or linearly connects the opening's cap faces when the cut
surfaces form an open ring (doors), so both end up as a closed, positive-volume
solid.

The **Output type** (`output_type`) setting selects which of the opening's
geometries is returned and cached: `envelope` (default) is the watertight
closed solid, `caps` the opening's cap faces, and `ring` the cut-surface
tube / reveal faces that bound the bore — the latter two as open
(non-watertight) face sets. The opening is classified once, so all three
outputs derive from the same path; in every non-degenerate case the `caps` and
`ring` face sets together carry exactly the faces of the `envelope`.

When Space express IDs are bound, the node returns the cap facing the matched adjacent space (or the opposite one, per the space_surface setting). Openings whose host none of the bound spaces bounds are skipped; spaces on both sides yield one entry per side.

## How it works

The opening is classified before the output is chosen; all three outputs derive
from the same path.

- **Closed ring (window, planar rims):** the cut surfaces close into a ring.
  `envelope` emits the closed watertight solid unchanged
  (`method = "closed_cut_surface"`); `caps` emits the closing caps in the host
  surface planes (`caps_closed`, an open face set), with reveal ledges (closing
  faces normal to the host, e.g. a stepped lintel) going to `ring`; `ring`
  emits the envelope's cut-surface tube plus those ledges (`ring_surfaces`).
- **Open ring (door / non-planar rim / curved host):** the cut-surface ring stays
  open; the cap faces are analysed from the host surface planes instead. When
  only one cap is found, a second is synthesised by copying it across the wall
  thickness and clipping the copy against the ring's reveal faces. The two caps
  are then connected (new side faces between corresponding boundary points in
  3D) into a watertight volume. `envelope` emits that solid
  (`method = "lofted_caps"`); `caps` emits the cap pair exactly as built
  (`caps_only`); `ring` emits the connector faces (`ring_lofted`).
- **Degenerate (neither a closed ring nor a loft):** `caps` emits the identified
  caps unchanged (`caps_only`, `watertight = false`); `envelope` and `ring`
  report an error (no fabricated geometry).

The 3D connection links corresponding boundary points, so it tolerates hosts
whose two dominant surfaces are not parallel (linearly varying thickness) and
curved hosts.

## Inputs

- **Express IDs** (required): fully qualified element references
  (`<slug>:expr:<id>`) of host elements (e.g. walls, slabs, roofs), typically the
  output of an `ifc_element_filter`. Each resolves against the model named inside
  it, so mixed-model lists are allowed. An unbound required input fails
  validation; an empty bound list processes zero elements.
- **Space express IDs** (optional): fully qualified space references
  (`<slug>:expr:<id>`) that select which cap is returned, typically the output of
  an `ifc_element_filter` filtered to `IfcSpace`. A **bound** input activates the
  selection — even when empty, in which case no space matches and every opening
  is skipped (empty result). An **unbound** input (default) disables selection
  and returns both caps; see
  [Adjacent-space selection](#adjacent-space-selection).

## Settings

- **Output type** (`output_type`): `envelope` (default), `caps`, or `ring`. With
  `caps` and the space input bound, only the selected cap is returned (both caps
  when the bound spaces lie on both sides of the host).
- **Space surface** (`space_surface`): which cap is returned when the space input
  is bound — `facing_space` (default) selects the cap facing the matched adjacent
  space, `opposite` the far side. It applies to **each side's** cap selection even
  when spaces bound the host on both sides; it is inert only when the space input
  is unbound.

## Adjacent-space selection

A **bound** **Space express IDs** input activates per-opening cap selection: the
node reads the opening's `IfcRelSpaceBoundary` records — the boundaries of the
filled window/door first (`IfcRelFillsElement`), then the opening void; the host
wall is never consulted — for the bound spaces and resolves which side they lie
on. An **unbound** input keeps both caps (no selection).

- The cap **facing the matched space** is returned (`selected_surface =
  "front"`), or the opposite one with `space_surface = "opposite"`
  (`"back"`).
- Spaces on **both sides** yield **one entry per side**, each carrying the cap
  selected against its own matched space and that space's reference.
- An opening whose filled product and opening void carry a boundary but that
  match no bound space is **skipped**; an opening with no boundary on product or
  opening void is reported with `"no adjacent space bounds this opening"`. A
  bound but **empty** space list matches no opening, so every opening is
  skipped.
- Space selection requires `output_type = "caps"`; with any other output type
  every opening reports `"space selection requires output type 'caps'"`.

The side is resolved from the boundary plane normals (rotated into world
coordinates); a boundary counts only when parallel to the cap axis.

## Outputs

A flat list with one entry per opening — spaces on both sides yield two entries:

- `opening_count`: number of result entries.
- `surface_count`: number of opening surfaces retrieved into the geometry cache
  (one per entry).
- `geometry_keys`: the `gen:` geometry-cache keys in entry order.
- `openings`: ordered list, each with `express_id` / `guid` / `host_express_id`,
  `geometry_key`, `result_type` (`"envelope"` / `"caps"` / `"ring"`), `method`,
  `watertight`, `area` / `width` / `height` (extent in the host surface plane),
  `depth`, `selected_surface` (`"front"` / `"back"`, or `null`),
  `adjacent_space_ref` (or `null`), and `error`.

## Generated geometry

Each result is cached under `gen:opening_surface_<slug>_<express_id>`; a
both-sides entry appends the matched space's express id, so each side's cap gets
its own key. Within a workflow the owning node id is appended last
(`..._<express_id>_<node_id>`) so two node instances touching the same opening
never collide in the shared cache. The cached mesh is a watertight solid when
`watertight` is true; `caps` / `ring` results are open face sets and will not
measure a positive volume.

## Notes and limitations

- Only openings with a cached Body mesh are processed; openings without
  tessellated geometry are reported with an error entry instead.
- Each opening appears once, even when its host element is passed multiple
  times; references resolving to no entity contribute no openings.
- Curved hosts are analysed with surface-region logic; a round wall exposing only
  one cap gets its opposing cap synthesised.
- Openings are collected from the input elements themselves, not from parts of
  decomposed elements.
- Adjacent-space selection reads the opening's `IfcRelSpaceBoundary` records
  (the filled window/door first, then the opening void; the host wall is never
  consulted). An opening whose boundaries match no bound space cannot resolve a
  side; with spaces bound, it is skipped. An opening with no boundary on product
  or opening void is reported as an error. Only planar boundary surfaces
  (`IfcPlane` bases) are evaluated.
