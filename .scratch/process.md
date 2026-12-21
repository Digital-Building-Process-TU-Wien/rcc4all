# `opening_surface` — process overview

This document maps the run-time process of the `opening_surface` node
(`app/runner/src/rcc4all_runner/nodes/opening_surface/`) and shows the
different paths an opening can take, with the functions each path calls. Every function below is annotated with the module and line it lives in. Line numbers reference that file unless noted otherwise:

- `entry`   = `opening_surface.py` — node entry + per-opening dispatch
- `models`  = `_models.py` — the node's Pydantic contract (inputs / settings / results)
- `classify`= `_classify.py` — opening classification (paths a/b/c) and envelope derivation
- `capsout` = `_caps_output.py` — the `caps` output branch and space selection
- `emit`    = `_emit.py` — mesh → cached, dimensioned result entry
- `caps`    = `_caps.py` — opening cap-face analysis
- `host`    = `_host_surface.py` — host-surface analysis
- `planes`  = `_planes.py` — planar grouping, footprint containment, slab clipping
- `numeric` = `_numeric.py` — numeric helpers
- `tube`    = `_tube.py` — cut-surface tube selection and jogged-ring closure
- `bore`    = `_bore_closure.py` — bore closing
- `ringcaps`= `_ring_caps.py` — per-plane cap decomposition and open-ring capping
- `topo`    = `_mesh_topology.py` — mesh topology helpers
- `loft`    = `_loft.py` — ring pairing, twist detection and lofting
- `rings`   = `_rings.py` — cap-ring utilities
- `wedge`   = `_wedge.py` — degenerate-wedge handling and tube ring clipping

Shared helpers live outside this folder:

- `geom` = `app/runner/src/rcc4all_runner/util/geometry.py`
- `ref`  = `app/runner/src/rcc4all_runner/util/references.py`

Line numbers in the mermaid diagrams below mark the function's module and
position at the time they were drawn; the authoritative function → module → line
map is the index at the bottom (updated after the module split).

Each opening is classified once (`_resolve_opening`) and then resolves to
exactly one result per **Output type** (`output_type`): `envelope` (default),
`caps`, or `ring`. `result_type` records the selection; `method` is one of
`closed_cut_surface` / `lofted_caps` (envelope), `caps_closed` / `caps_only`
(caps), or `ring_surfaces` / `ring_lofted` (ring) — or the entry is a failure
(`error` set, `geometry_key = None`). The classification runs before the output
is chosen, so all three outputs derive from the same path; in every
non-degenerate case the `caps` and `ring` outputs together carry exactly the
faces of the `envelope`.

## Route map (shared preamble)

The preamble shows how an opening is classified into one of four paths, and
how the requested output type is selected afterwards. The terminal nodes
cross-link to the per-path diagrams below.

```mermaid
flowchart TD
    A["opening_surface (entry L212)"] --> B["iter_resolved_elements (ref L136)"]
    B --> C["_resolve_entity (numeric L18)"]
    C --> D["_iter_openings (numeric L26)"]
    D --> E["_opening_surface (entry L254)"]

    E --> F["resolve_mesh -> cutter (geom L121)"]
    F -- "ValueError" --> D1["_failed 'no cached geometry' (entry L291)"] --> PD["PATH d — failure (error set, no geometry_key)"]
    F --> F2{"len(cutter.faces)==0? (entry L292)"}
    F2 -- "yes" --> D2["_failed 'empty opening mesh' (entry L293)"] --> PD
    F2 -- "no" --> H["_cap_info (caps L36)"]

    H --> HM["_host_mesh (host L97): the cached tessellation"]
    HM --> RS["_resolve_opening (entry L421)"]
    RS --> I["_cut_surface_tube (tube L113)"]
    I --> J{"tube watertight (geom L206)\nAND volume > _MIN_CLOSED_TUBE_VOLUME (entry L48)?"}
    J -- "yes" --> PA["PATH a — closed_cut_surface (entry L469)"]

    J -- "no" --> RT{"host mesh is None OR\n_curved_host_reaches (host L332)?"}
    RT -- "yes" --> RV["_reveal_host_mesh (host L106): cgal re-tessellation"]
    RV -- "revealed differs from the cached mesh" --> RS
    RT -- "no" --> K{"cap_info is not None? (entry L493)"}
    RV -- "falls back to the cached mesh" --> K
    K -- "no" --> PC["PATH c — degenerate (entry L518)"]
    K -- "yes" --> L["_loft_open_ring (loft L53)"]
    L --> M{"watertight volume returned? (entry L508)"}
    M -- "yes" --> PB["PATH b — lofted_caps (entry L509)"]
    M -- "no" --> PC

    PA & PB & PC --> SEL["output-type selection (entry L299 / L329 / L353)"]
    SEL --> EM["_emit_opening (entry L556) -> cache_mesh (geom L79)"]
    SEL --> PD
```

- **PATH a — `closed_cut_surface`** → [Per-path diagram](#path-a--closed_cut_surface)
- **PATH b — `lofted_caps`** → [Per-path diagram](#path-b--lofted_caps)
- **PATH c — `caps_only`** → [Per-path diagram](#path-c--caps_only)
- **PATH d — failure** → [Per-path diagram](#path-d--failure-no-geometry_key)

Classification runs on the **cached** host mesh; only a host whose cached mesh
leaves the opening off path a — and that is either missing from the cache or
curved at the cutter (`_curved_host_reaches`) — pays for the `cgal`
re-tessellation (`_reveal_host_mesh`), after which the opening is
re-classified on the revealed mesh. A flat host's cached tessellation
classifies exactly like the re-tessellation, and a re-tessellation that falls
back to the cached mesh is not re-classified.

The host analysis that drives classification is pure reuse: the surface-plane
pairs (`_host_surface_planes`) and the curved-region analysis behind the reveal
gate and the curved-host caps (`_host_regions`) depend only on the cached host
mesh, so each is memoized weakly keyed by that mesh — the openings on one host
share one analysis instead of re-deriving it per opening, and passes that
classify the same cached meshes (the `space_surface` bound variants) reuse it
too. An entry dies with its mesh, so a rebuilt geometry cache is analysed fresh.

### Where each split happens (in `_resolve_opening`, entry L421)

- **Path a** is decided first: the cut-surface tube must be watertight *and*
  enclose real volume (the `_MIN_CLOSED_TUBE_VOLUME = 1e-6` guard at entry L48
  rejects the degenerate zero-volume "pillow"; entry L461–466). Only then
  `_close_tube_rings` (tube L182) re-closes the bore instead of keeping the
  centroid-fan closure. The report of whichever builder closed the envelope
  supplies the sub-meshes (entry L482–491): its closing caps are split by
  `_split_closing_caps` (entry L370) — faces parallel to the cap normal stay
  caps (`_CAP_SPLIT_COS`, entry L58), closing faces normal to the host (reveal
  ledges, e.g. a stepped lintel) are merged into the ring via
  `_merge_ring_parts` (entry L412); the ring itself is the builder's `tube`
  report (the envelope's own faces before the cap fans).
- **Path b** is reachable only when Path a's gate fails *and* `cap_info` is not
  `None` (entry L493) — the opening exposes analysable cap faces. `_loft_open_ring`
  (loft L53) must return a watertight solid (entry L508). The loft report
  supplies the sub-meshes (entry L511–516): `caps` is the cap pair exactly as
  the envelope was built from it (the identified faces kept verbatim, or the
  re-fanned / synthesised pair), `ring` the newly generated connector faces.
- **Path c** is the degraded fallback (entry L518): neither a closed ring nor
  a loft — only the identified cap faces can be emitted.
- **Path d** is every early-exit that returns `_failed` (entry L592): the
  shared `no cached geometry` / `empty opening mesh`, plus the per-output-type
  reasons of the selection stage below.

### Output-type selection (in `_opening_surface`, entry L254)

The classified result dict is turned into the one geometry the `output_type`
setting asks for. The `caps` and `ring` sub-meshes were derived alongside the
envelope (from the closing builder's / loft's report), so no geometry is built
twice and the open face sets tile the envelope exactly.

```mermaid
flowchart TD
    A{"output_type? (entry L299 / L329 / L353)"}
    A -- "envelope (L353)" --> B{"path c? (entry L354)"}
    B -- "yes" --> F1["_failed 'no closed surface' (entry L355)"]
    B -- "no" --> E1["mesh = resolved['volume'] (entry L363)\nmethod = closed_cut_surface / lofted_caps"]

    A -- "caps (L299)" --> C{"resolved['caps'] present? (entry L300)"}
    C -- "no -> _caps_mesh (entry L533)" --> C1{"cap faces found?"}
    C1 -- "cap_info is None" --> F2["_failed 'no planar surfaces' (entry L306)"]
    C1 -- "no cap face indices" --> F3["_failed 'no cap faces' (entry L313)"]
    C1 -- "present" --> E2["mesh = caps (entry L316)\nmethod = caps_closed (a) / caps_only (b, c)"]

    A -- "ring (L329)" --> D{"path c / ring present? (entry L330–335)"}
    D -- "path c" --> F4["_failed 'no lofted ring' (entry L331)"]
    D -- "ring empty" --> F5["_failed 'no ring surfaces' (entry L336)"]
    D -- "present" --> E3["mesh = ring (entry L340)\nmethod = ring_surfaces (a) / ring_lofted (b)"]

    E1 & E2 & E3 --> EM["_emit_opening (entry L556)"]
    EM --> D1["_dims (entry L609)"]
    D1 --> D1a["_cap_extents (caps L140)"] --> D1a1["_in_plane_axes (numeric L62)"] & D1a2["_group_area (numeric L48)"]
    D1 --> D1b["_cap_depth (caps L156)"]
    %% only when cap_info is None
    D1 --> D1c["_cap_groups (caps L73)"]
    EM --> CACHE["cache_mesh -> gen: key (geom L79)"]
```

---

## Path a — `closed_cut_surface`

A through-bore / window with planar rims. The host's cut-surface tube is built
and closed; when it closes watertight it is emitted unchanged (as `envelope`),
and the closing builder's report supplies the `caps` / `ring` sub-meshes.

```mermaid
flowchart TD
    P["_opening_surface (entry L254)"] --> M["_cut_surface_tube (tube L113)"]
    M --> N["_face_normals (numeric L36)"]
    M --> O["_planar_groups (planes L48)"]
    O --> P1["_planar_surface (planes L87)"]
    P1 --> P2["_mean_normal (planes L78)"] & P3["_in_plane_axes (numeric L62)"] & P4["_project_footprint (planes L112)"]
    M --> Q["_footprint_contained (planes L124)"]
    M --> R["_close_bore (bore L36)"]

    R --> R1["_weld_rim (topo L95)"] --> R1a["_weld_positions (topo L121)"]
    R --> R2["_prune_flaps (topo L167)"]
    R --> R2a["_collapse_rim_slivers (topo L220)"]
    R --> R3["_boundary_loops (topo L51)"]
    R --> R4["_cap_loops (bore L111)"]
    R4 --> R4a["_build_closed (bore L172)"]
    R4a --> R4b["_loop_cap_groups (ringcaps L98)"]
    R4b --> R4c["_loop_is_planar (ringcaps L38)"]
    R4b --> R4d["_host_surface_planes (host L149)"]
    R4b --> R4e["_plane_is_reveal (ringcaps L78)"]
    R4b --> R4f["_order_loop_group (ringcaps L55)"] --> R4g["_polygon_area (ringcaps L48)"]
    R4a --> R4h["_add_cap_fan (bore L252)"] & R4i["_edge_key (topo L37)"]
    %% single non-planar loop -> open ring, NOT watertight (falls to b)
    R --> R5["_close_open_ring (ringcaps L148)"]

    M --> G1{"tube watertight (geom L206)\nAND volume > _MIN_CLOSED_TUBE_VOLUME (entry L48)?"}
    G1 -- "no" --> PATHB["-> Path b"]
    G1 -- "yes" --> S["_close_tube_rings (tube L186)"]

    S --> S0["_select_cut_faces (tube L60)"]
    S --> S1["_weld_rim (topo L95)"] & S2["_prune_flaps (topo L167)"]
    S --> S2a["_collapse_rim_slivers (topo L220)"]
    S --> S3["_boundary_loops (topo L51)"]
    S --> S4["_build_ring_closed (tube L255)"]
    S4 --> S5["_ring_cap_groups (tube L307)"]
    S5 --> S5a["_ring_has_axial_edge (tube L331)"]
    S5 --> S5b["_jogged_ring_groups (tube L344)"]
    S5 --> S5c["_loop_cap_groups (ringcaps L98)"]
    S4 --> S6["_add_cap_fan (bore L252)"] & S7["_edge_key (topo L37)"]

    S --> OUT["method = 'closed_cut_surface' (entry L469)"]
    OUT --> RPT["envelope_report (entry L482–485):\nreclose_report when reclosed, else tube_report"]
    RPT --> CA["closing caps -> _split_closing_caps (entry L370)\nface normal vs cap normal >= _CAP_SPLIT_COS (entry L58)"]
    CA --> CAPS["pierce-parallel faces -> resolved['caps'] (caps_closed)"]
    CA --> REV["faces normal to the host -> reveal ledges"]
    RPT --> TU["report['tube'] (entry L487–489)"]
    TU --> MG["_merge_ring_parts (entry L412):\ntube + ledges -> resolved['ring'] (ring_surfaces)"]
    REV --> MG
    OUT --> EM["-> output-type selection"]
```

## Path b — `lofted_caps`

An open ring (door / non-planar rim / curved host). The cut-surface tube stays
open; the opening's cap faces are analysed from the host surface planes instead,
then lofted (connected by new side faces between corresponding boundary points
in 3D) into a watertight solid. `_cap_info`'s curved-host and clip branches are
expanded here because they are decisive for this path.

```mermaid
flowchart TD
    P["_opening_surface (entry L254)"] --> CI["_cap_info (caps L36)"]

    CI --> CI0["_cap_groups (caps L73)"]
    CI0 --> CI0a["_planar_groups (planes L48)"] & CI0b["_group_area (numeric L48)"]

    CI --> CI1{"curved host?"}
    CI1 -- "yes" --> CV["_curved_host_caps (host L359)"]
    CV --> CVa["_host_mesh (host L97)"]
    CV --> CVb["_host_regions (host L299):\ncurved-region analysis, memoized per host mesh"]
    CVb --> CVc["_surface_regions (host L231)"]
    CVb --> CVd["_region_is_curved (host L281)"]
    CV --> CVe["_bbox_overlap (host L292)"]
    CV --> CVf["_planar_groups (planes L48)"]
    CV --> CVg["_host_band_depth (host L436)"]

    CI1 -- "no" --> CL["_clip_parallel_caps (caps L172)"]
    CL --> CLa["_host_surface_planes (host L149)"]
    CL --> CLb["_clip_to_slab (planes L146)"]
    CLb --> CLb1["ensure_watertight (geom L219)"] & CLb2["_in_plane_axes (numeric L62)"]
    CL --> CLc["_parallel_caps (caps L101)"]
    CLc --> CLc1["_planar_groups (planes L48)"] & CLc2["_group_area (numeric L48)"]

    CI --> CI2["_cap_depth (caps L156)"]

    CI --> LO["_loft_open_ring (loft L53)"]
    LO --> SP{"front AND back caps?"}

    SP -- "two caps" --> TC["_outer_ring (loft L151)"] & TB["_outer_ring (loft L151)"]
    TC & TB --> LW["_loft_caps_watertight (loft L166)"]
    LW --> LW1["_face_normals (numeric L36)"]
    LW --> LW2["_orient_ring (rings L40)"] --> LW2a["_polygon_normal (rings L30)"]
    LW --> LE{"n != m?"}
    LE -- "yes: clean sliver, then resample" --> LC["_clean_degenerate_ring (rings L57)"]
    LC --> LP1["_loft_polygons (loft L315)"]
    LE -- "no" --> LT{"_rings_twisted (loft L277)?"}
    LT -- "yes: clean slivers" --> LC
    LC -- "cleanup recovers congruent rings" --> LP1
    LC -- "rims genuinely differ: benign mispair" --> LS["_ring_shift (rings L111)"]
    LT -- "no: align + bridge quads" --> LS

    SP -- "one cap" --> OR["_outer_ring (loft L151)"]
    OR --> W{"_is_degenerate_wedge (wedge L36)?"}
    W -- "yes: wedge" --> WF["_wall_faces_along (wedge L51)"] --> WF1["_face_normals (numeric L36)"]
    WF --> TP["_tapered_prism (wedge L95)"] --> TP1["_face_normals (numeric L36)"]
    TP -- "not watertight" --> EX["_extrude_ring (wedge L192)"]
    W -- "no: genuine open ring (door)" --> CR["_cut_ring_by_tube (wedge L242)"]
    CR --> CR1["_clip_polygon_halfspace (wedge L275)"]
    EX & CR --> LP1

    LP1 --> LP2["_resample_closed (rings L139)"]
    LP1 --> LP3["_align_rings (rings L124)"]

    LP1 --> OUT["method = 'lofted_caps' (entry L509)"]
    OUT --> RPT["loft_report (entry L511–516)"]
    RPT --> CAPS["report['caps'] -> caps_only:\nthe cap pair the envelope was built from\n(identified verbatim or re-fanned / synthesised)"]
    RPT --> RING["report['ring'] -> ring_lofted:\nthe newly generated connector faces"]
    OUT --> EM["-> output-type selection"]
```

## Path c — `caps_only`

No watertight volume can be built. Only the identified cap faces can be
emitted (`watertight = false`); no fabricated geometry is produced, so
`envelope` and `ring` report errors.

```mermaid
flowchart TD
    V["_resolve_opening (entry L518):\nneither a closed ring nor a loft"] --> SEL{"output_type? (entry L299 / L329 / L353)"}
    SEL -- "caps (L299)" --> C{"resolved['caps'] present? (entry L300)"}
    C -- "no -> _caps_mesh (entry L533)" --> C1{"cap faces found?"}
    C1 -- "cap_info is None" --> F1["_failed 'no planar surfaces' (entry L306)"]
    C1 -- "no cap face indices" --> F2["_failed 'no cap faces' (entry L313)"]
    C1 -- "present" --> CAP["mesh = identified cap faces (entry L316)\nmethod = 'caps_only' (entry L303), watertight = false"]
    SEL -- "envelope (L353)" --> F3["_failed 'no closed surface' (entry L355)"]
    SEL -- "ring (L329)" --> F4["_failed 'no lofted ring' (entry L331)"]
    CAP --> EM["-> output-type selection"]
```

## Path d — failure (no `geometry_key`)

Every early-exit that returns `_failed` (entry L592). No geometry is cached; `error`
is set and `watertight = false`.

```mermaid
flowchart TD
    C1["resolve_mesh -> cutter (geom L121)"] -- "ValueError" --> F1["_failed (entry L592): 'no cached geometry' (entry L291)"]
    C2["len(cutter.faces)==0 (entry L292)"] --> F2["_failed (entry L592): 'empty opening mesh' (entry L293)"]
    C3["caps output, cap_info is None (entry L305)"] --> F3["_failed (entry L592): 'no planar surfaces' (entry L306)"]
    C4["caps output, no cap face indices (entry L304)"] --> F4["_failed (entry L592): 'no cap faces' (entry L313)"]
    C5["envelope output, path c (entry L354)"] --> F5["_failed (entry L592): 'no closed surface' (entry L355)"]
    C6["ring output, path c (entry L330)"] --> F6["_failed (entry L592): 'no lofted ring' (entry L331)"]
    C7["ring output, ring empty (entry L335)"] --> F7["_failed (entry L592): 'no ring surfaces' (entry L336)"]

    F1 & F2 & F3 & F4 & F5 & F6 & F7 --> OUT["OpeningSurface(error=reason, result_type set, geometry_key=None, watertight=false)"]
```

---

## Full function index (file, line)

| Function | File | Line |
|---|---|---|
| `opening_surface` (async, node entry) | opening_surface.py | 46 |
| `_opening_surface` | opening_surface.py | 114 |
| `OpeningSurface` (result entry) | _models.py | 18 |
| `OpeningSurfaceResult` | _models.py | 135 |
| `OpeningSurfaceSettings` | _models.py | 166 |
| `OpeningSurfaceInputs` | _models.py | 190 |
| `_ResolvedOpening` (classification) | _classify.py | 56 |
| `_resolve_opening` | _classify.py | 127 |
| `_split_closing_caps` | _classify.py | 77 |
| `_merge_ring_parts` | _classify.py | 118 |
| `_caps_output` | _caps_output.py | 39 |
| `_caps_mesh` | _caps_output.py | 127 |
| `_caps_axis` | _caps_output.py | 147 |
| `_select_cap` | _caps_output.py | 167 |
| `_OpeningRefs` (opening identity) | _emit.py | 39 |
| `_emit_opening` | _emit.py | 49 |
| `_failed` | _emit.py | 90 |
| `_dims` | _emit.py | 105 |
| `_selected_cap_dims` | _emit.py | 125 |
| `_select_cut_faces` | _tube.py | 60 |
| `_cut_surface_tube` | _tube.py | 113 |
| `_close_tube_rings` | _tube.py | 186 |
| `_build_ring_closed` | _tube.py | 255 |
| `_ring_cap_groups` | _tube.py | 307 |
| `_ring_has_axial_edge` | _tube.py | 331 |
| `_jogged_ring_groups` | _tube.py | 344 |
| `_cap_info` | _caps.py | 47 |
| `_cap_groups` | _caps.py | 84 |
| `_parallel_caps` | _caps.py | 112 |
| `_cap_extents` | _caps.py | 151 |
| `_cap_depth` | _caps.py | 167 |
| `_clip_parallel_caps` | _caps.py | 183 |
| `_loft_open_ring` | _loft.py | 54 |
| `_outer_ring` | _loft.py | 152 |
| `_loft_caps_watertight` | _loft.py | 167 |
| `_rings_twisted` | _loft.py | 273 |
| `_loft_polygons` | _loft.py | 311 |
| `_is_degenerate_wedge` | _wedge.py | 37 |
| `_wall_faces_along` | _wedge.py | 52 |
| `_tapered_prism` | _wedge.py | 96 |
| `_extrude_ring` | _wedge.py | 189 |
| `_cut_ring_by_tube` | _wedge.py | 237 |
| `_clip_polygon_halfspace` | _wedge.py | 270 |
| `_polygon_normal` | _rings.py | 30 |
| `_orient_ring` | _rings.py | 40 |
| `_clean_degenerate_ring` | _rings.py | 57 |
| `_ring_shift` | _rings.py | 111 |
| `_align_rings` | _rings.py | 124 |
| `_resample_closed` | _rings.py | 139 |
| `_host_mesh` | _host_surface.py | 97 |
| `_reveal_host_mesh` | _host_surface.py | 106 |
| `_host_surface_planes` | _host_surface.py | 149 |
| `_compute_host_surface_planes` | _host_surface.py | 178 |
| `_surface_regions` | _host_surface.py | 231 |
| `_region_is_curved` | _host_surface.py | 281 |
| `_bbox_overlap` | _host_surface.py | 292 |
| `_host_regions` | _host_surface.py | 299 |
| `_curved_host_reaches` | _host_surface.py | 332 |
| `_curved_host_caps` | _host_surface.py | 359 |
| `_host_band_depth` | _host_surface.py | 436 |
| `_planar_groups` | _planes.py | 48 |
| `_mean_normal` | _planes.py | 78 |
| `_planar_surface` | _planes.py | 87 |
| `_project_footprint` | _planes.py | 112 |
| `_footprint_contained` | _planes.py | 124 |
| `_clip_to_slab` | _planes.py | 146 |
| `_resolve_entity` | _numeric.py | 20 |
| `_iter_openings` | _numeric.py | 28 |
| `_face_normals` | _numeric.py | 38 |
| `_group_area` | _numeric.py | 50 |
| `_in_plane_axes` | _numeric.py | 90 |
| `_close_bore` | _bore_closure.py | 40 |
| `_cap_loops` | _bore_closure.py | 115 |
| `_edge_traversal` | _bore_closure.py | 163 |
| `_build_closed` | _bore_closure.py | 176 |
| `_add_cap_fan` | _bore_closure.py | 248 |
| `_edge_key` | _mesh_topology.py | 38 |
| `_edge_use_counts` | _mesh_topology.py | 44 |
| `_boundary_loops` | _mesh_topology.py | 52 |
| `_weld_rim` | _mesh_topology.py | 96 |
| `_weld_positions` | _mesh_topology.py | 122 |
| `_prune_flaps` | _mesh_topology.py | 168 |
| `_collapse_rim_slivers` | _mesh_topology.py | 221 |
| `_loop_is_planar` | _ring_caps.py | 40 |
| `_polygon_area` | _ring_caps.py | 50 |
| `_order_loop_group` | _ring_caps.py | 57 |
| `_plane_is_reveal` | _ring_caps.py | 80 |
| `_loop_cap_groups` | _ring_caps.py | 100 |
| `_close_open_ring` | _ring_caps.py | 150 |
| `_ring_cap_chains` | _ring_caps.py | 200 |
| `_plane_runs` | _ring_caps.py | 230 |
| `_add_ring_caps` | _ring_caps.py | 260 |
| `_add_chain_fan` | _ring_caps.py | 294 |

Shared helpers referenced from `util/geometry.py`: `build_geometry_cache` (L25),
`cache_mesh` (L79), `resolve_mesh` (L121), `safe_volume` (L161),
`safe_fix_normals` (L182), `is_watertight_solid` (L206), `ensure_watertight` (L219),
`reshape_flat` (L250). From `util/references.py`: `expr_key` (L36),
`split_expr_key` (L41), `iter_resolved_elements` (L136),
`parse_element_ref` (L116), `split_reference` (L155).
