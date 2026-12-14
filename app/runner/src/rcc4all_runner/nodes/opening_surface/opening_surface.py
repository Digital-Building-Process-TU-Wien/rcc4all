from __future__ import annotations

from typing import Any

import numpy as np

from rcc4all_runner.nodes.base import ExecutionContext, node
from rcc4all_runner.nodes.opening_surface._caps import _cap_info
from rcc4all_runner.nodes.opening_surface._caps_output import _caps_output
from rcc4all_runner.nodes.opening_surface._classify import _resolve_opening
from rcc4all_runner.nodes.opening_surface._emit import (
    _emit_opening,
    _failed,
    _OpeningRefs,
)
from rcc4all_runner.nodes.opening_surface._host_surface import (
    _curved_host_reaches,
    _host_mesh,
    _reveal_host_mesh,
)
from rcc4all_runner.nodes.opening_surface._models import (
    OpeningSurface,
    OpeningSurfaceInputs,
    OpeningSurfaceResult,
    OpeningSurfaceSettings,
    OutputType,
    SpaceSurface,
)
from rcc4all_runner.nodes.opening_surface._numeric import (
    _iter_openings,
    _resolve_entity,
)
from rcc4all_runner.util.geometry import resolve_mesh
from rcc4all_runner.util.references import expr_key, iter_resolved_elements
from rcc4all_runner.util.spaces import (
    bound_space_ids_by_slug,
    build_space_boundary_map,
)

__all__ = [
    "OpeningSurface",
    "OpeningSurfaceInputs",
    "OpeningSurfaceResult",
    "OpeningSurfaceSettings",
    "opening_surface",
]


def _opening_boundaries(
    boundary_map: dict[int, list[tuple[Any, np.ndarray]]],
    opening_entity: Any,
    host: Any,
) -> list[tuple[Any, np.ndarray]]:
    """The adjacent-space boundaries of one opening (window/door first).

    The model records opening ``IfcRelSpaceBoundary`` entries against the filled
    window/door product (``IfcRelFillsElement``), not the host wall, so a wall
    spanning several rooms must not over-assign an opening to rooms the
    window/door itself does not bound (e.g. a door in a long interior wall).
    Prefer the filled product's boundaries, then the opening void's own, then
    the host wall's as the fallback.
    """
    for fills in getattr(opening_entity, "HasFillings", ()) or ():
        product = getattr(fills, "RelatedBuildingElement", None)
        if product is None:
            continue
        product_bounds = boundary_map.get(product.id())
        if product_bounds:
            return product_bounds
    return boundary_map.get(opening_entity.id()) or boundary_map.get(host.id(), [])


@node()
async def opening_surface(
    settings: OpeningSurfaceSettings,
    inputs: OpeningSurfaceInputs,
    context: ExecutionContext,
) -> OpeningSurfaceResult:
    openings: list[OpeningSurface] = []
    seen: set[str] = set()
    # Space selection is active when the space input is bound (not None). A
    # bound-empty list keeps it active: no space can match, so every opening is
    # skipped and the result is empty.
    space_refs = inputs.space_express_ids
    selection_active = space_refs is not None
    space_ids_by_slug = (
        bound_space_ids_by_slug(space_refs, node="opening_surface")
        if space_refs is not None
        else {}
    )
    boundary_maps: dict[str, dict[int, list[tuple[Any, np.ndarray]]]] = {}

    for element, model in iter_resolved_elements(
        inputs.express_ids, context, node="opening_surface"
    ):
        host = _resolve_entity(model, element.express_id)
        if host is None:
            continue

        space_ids: set[int] | None = None
        if selection_active:
            space_ids = space_ids_by_slug.get(element.slug, set())
        if space_ids is not None and element.slug not in boundary_maps:
            boundary_maps[element.slug] = build_space_boundary_map(model)

        for opening_entity in _iter_openings(host):
            opening_ref = expr_key(element.slug, opening_entity.id())
            if opening_ref in seen:
                continue
            seen.add(opening_ref)
            refs = _OpeningRefs(
                slug=element.slug,
                opening_ref=opening_ref,
                guid=str(getattr(opening_entity, "GlobalId", "") or ""),
                host_ref=element.reference,
                entity=opening_entity,
            )
            boundaries = (
                _opening_boundaries(boundary_maps[element.slug], opening_entity, host)
                if space_ids is not None
                else []
            )
            entries = _opening_surface(
                context,
                refs,
                output_type=settings.output_type,
                space_ids=space_ids,
                space_surface=settings.space_surface,
                boundaries=boundaries,
            )
            openings.extend(entries)

    geometry_keys = [
        opening.geometry_key for opening in openings if opening.geometry_key
    ]
    return OpeningSurfaceResult(
        opening_count=len(openings),
        surface_count=len(geometry_keys),
        geometry_keys=geometry_keys,
        openings=openings,
    )


def _opening_surface(
    context: ExecutionContext,
    refs: _OpeningRefs,
    *,
    output_type: OutputType,
    space_ids: set[int] | None = None,
    space_surface: SpaceSurface = "facing_space",
    boundaries: list[tuple[Any, np.ndarray]] | None = None,
) -> list[OpeningSurface]:
    """The opening geometry of one opening; an empty list skips it.

    ``output_type`` selects which piece is returned and cached. The opening is
    classified first (``_resolve_opening``) so the envelope, caps and ring are
    all path-consistent:

    - **path a** (a closed through-bore): ``envelope`` = the closed solid;
      ``caps`` = the generated closing caps in the host surface planes
      (``caps_closed``), an open face set; ``ring`` = the envelope's own tube /
      reveal faces plus the split-off ledges (``ring_surfaces``).
    - **path b** (an open ring / lofted opening): ``envelope`` = the lofted
      solid; ``caps`` = the cap pair exactly as the envelope was built from it
      (``caps_only``); ``ring`` = the newly generated connector faces
      (``ring_lofted``).
    - **path c** (degenerate): ``caps`` = the identified cap faces
      (``caps_only``); ``envelope`` and ``ring`` are errors.

    In every non-degenerate case the ``caps`` and ``ring`` outputs together
    carry exactly the faces of the ``envelope``.

    With ``space_ids`` bound (space selection active) the caps output carries
    only the selected cap: the one facing the matched adjacent space, or the
    opposite one per ``space_surface``. The adjacent space comes from the
    opening's boundaries (the filled window/door first, then the opening void,
    then the host wall); an opening whose boundaries match no given space is
    skipped (empty list), and spaces on both sides yield one entry per side,
    each carrying the cap selected against its own matched space. Space
    selection with another output type is a configuration error.
    """
    if space_ids is not None and output_type != "caps":
        return [
            _failed(
                refs,
                "space selection requires output type 'caps'",
                result_type=output_type,
            )
        ]
    try:
        cutter = resolve_mesh(context, refs.opening_ref)
    except ValueError:
        return [_failed(refs, "no cached geometry")]
    if len(cutter.faces) == 0:
        return [_failed(refs, "empty opening mesh")]

    cap_info = _cap_info(context, refs.host_ref, cutter)
    # A flat host's cached mesh classifies exactly like the cgal
    # re-tessellation, so the cached mesh is classified first and the expensive
    # re-tessellation is reserved for the case it exists for: a curved host
    # whose degraded bore reveal keeps the cached mesh from closing the tube.
    host_mesh = _host_mesh(context, refs.host_ref)
    resolved = _resolve_opening(context, refs.host_ref, host_mesh, cutter, cap_info)
    if resolved.path != "a" and (
        host_mesh is None or _curved_host_reaches(host_mesh, cutter)
    ):
        revealed = _reveal_host_mesh(context, refs.host_ref)
        if revealed is not None and revealed is not host_mesh:
            resolved = _resolve_opening(
                context, refs.host_ref, revealed, cutter, cap_info
            )

    if output_type == "caps":
        return _caps_output(
            context,
            refs,
            resolved,
            cap_info,
            space_ids,
            space_surface,
            boundaries or [],
        )

    if output_type == "ring":
        if resolved.path == "c":
            return [_failed(refs, "no lofted ring", result_type="ring")]
        ring = resolved.ring
        if ring is None or len(ring.faces) == 0:
            return [_failed(refs, "no ring surfaces", result_type="ring")]
        method = "ring_surfaces" if resolved.path == "a" else "ring_lofted"
        return [
            _emit_opening(
                context,
                refs,
                mesh=ring,
                method=method,
                result_type="ring",
                cap_info=cap_info,
            )
        ]

    # envelope (default) — computed from the classification.
    if resolved.volume is None:
        return [_failed(refs, "no closed surface")]
    return [
        _emit_opening(
            context,
            refs,
            mesh=resolved.volume,
            method=resolved.method,
            result_type="envelope",
            cap_info=cap_info,
        )
    ]
