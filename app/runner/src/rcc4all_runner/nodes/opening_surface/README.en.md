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

## How it works

For each input element, the openings (`IfcRelVoidsElement`) and their cached Body
meshes are resolved, along with the host element's mesh. Then:

The opening is classified before the output is chosen, so `envelope`, `caps`
and `ring` are all consistent with the same path:

- **Path a — closed ring (window, planar rims):** the cut surfaces close into a
  closed ring. `envelope` emits the closed, watertight solid unchanged
  (`method = "closed_cut_surface"`); `caps` emits the generated closing caps in
  the host surface planes (`caps_closed`, an open face set) — closing faces
  normal to the host (reveal ledges, e.g. a stepped lintel) go to `ring`;
  `ring` emits the envelope's own cut-surface tube / reveal faces plus those
  ledges (`ring_surfaces`).
- **Path b — open ring (door / non-planar rim / curved host):** the cut-surface
  ring stays open. The opening's cap faces are analysed from the host surface
  planes instead. When **two** caps are found, both are used; when **only one**
  cap is found, a second cap is synthesised by copying the found cap across the
  wall thickness and clipping the copy against the ring's reveal faces. The two
  caps are then **connected** (by new side faces between corresponding boundary
  points in 3D) and form a watertight volume. `envelope` emits that solid
  (`method = "lofted_caps"`); `caps` emits the cap pair exactly as the
  envelope was built from it — the identified faces kept verbatim, or the
  re-fanned / synthesised pair the loft generated (`caps_only`); `ring` emits
  the newly generated connector faces between the caps (`ring_lofted`).
- **Path c — degenerate (neither a closed ring nor a loft):** `caps` emits the
  identified cap faces unchanged (`caps_only`, `watertight = false`);
  `envelope` and `ring` report an error (no fabricated geometry is produced).

In every non-degenerate case the `caps` and `ring` outputs together carry
exactly the faces of the `envelope`.

The connection links corresponding boundary points in 3D, so it tolerates hosts
whose two dominant surfaces are not parallel (a wall or slab of linearly varying
thickness) and curved hosts.

## Use case example

- Cross-section / fire-compartment checks: extract the closed volume of a door,
  window or shaft so it can be measured and compared against the host element.
- Clash or clearance checks against the actual void an opening cuts in a wall,
  slab or roof.

## Inputs

- **Express IDs** (required): a list of fully qualified element references
  (`<slug>:expr:<id>`) of host building elements (e.g. walls, slabs, roofs).
  Typically connected to the output of an `ifc_element_filter`. Each reference
  resolves against the model named inside it, so mixed-model lists are allowed.
  An unbound required input fails validation; an empty bound list processes
  zero elements.

## Settings

- **Output type** (`output_type`): which opening geometry the node returns and
  caches:
  - `envelope` (default): the watertight closed solid.
  - `caps`: the opening's cap faces — exactly the pair the envelope was built
    from, as an open (non-watertight) face set.
  - `ring`: the cut-surface tube / reveal faces that bound the bore, plus any
    generated reveal ledges (closing faces normal to the host, e.g. a stepped
    lintel), as an open (non-watertight) face set. Together the `caps` and
    `ring` face sets carry exactly the faces of the `envelope`.

## Outputs

The result is a flat list with one entry per opening:

- `opening_count`: number of openings found on the input elements
- `surface_count`: number of openings whose geometry was retrieved into the
  geometry cache
- `geometry_keys`: the `gen:` geometry-cache keys of the retrieved opening
  geometry, in opening order
- `openings`: ordered list of
  - `express_id` (the qualified opening reference), `guid` (GlobalId of the
    opening), `host_express_id` (the qualified host reference)
  - `geometry_key`: geometry-cache key of the retrieved opening geometry
  - `result_type`: `"envelope"`, `"caps"` or `"ring"`
  - `method`: `"closed_cut_surface"` / `"lofted_caps"` (envelope),
    `"caps_closed"` / `"caps_only"` (caps), `"ring_surfaces"` / `"ring_lofted"`
    (ring)
  - `watertight`: whether the emitted geometry is a closed, winding-consistent,
    positive-volume solid
  - `area` / `width` / `height`: opening extent in the plane of the host surface
    (the larger cap face)
  - `depth`: distance between the two cap faces along the host surface normal
  - `error`: reason when the geometry could not be retrieved

## Generated geometry

Each retrieved opening geometry is cached as generated geometry under
`gen:opening_surface_<slug>_<express_id>`. The cached mesh is a watertight solid
when `watertight` is true; a `caps_only` entry is the cap geometry unchanged, and
`caps` / `ring` results are open face sets. The keys are user-referencable `gen:`
keys, so they can be bound to geometry consumers such as measurement or
collision. Note that non-watertight (`caps` / `ring`) results will not measure a
positive volume.

## Notes and limitations

- Only openings with a cached Body mesh are processed; openings without
  tessellated geometry are reported with an error entry instead.
- Each opening appears once, even when its host element is passed multiple
  times. References that resolve to no entity contribute no openings.
- Curved hosts are analysed with surface-region logic; a round wall that exposes
  only one cap gets its opposing cap synthesised.
- Openings are only collected from the input elements themselves, not from parts
  of decomposed elements.
