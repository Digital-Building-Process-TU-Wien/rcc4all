from __future__ import annotations

import math
from typing import Any, Literal

import numpy as np
import trimesh
from pydantic import Field

from rcc4all_runner.nodes.base import ExecutionContext, NodeModel, node
from rcc4all_runner.nodes.opening_surface._caps import (
    _cap_depth,  # pyright: ignore[reportPrivateUsage]
    _cap_extents,  # pyright: ignore[reportPrivateUsage]
    _cap_groups,  # pyright: ignore[reportPrivateUsage]
    _cap_info,  # pyright: ignore[reportPrivateUsage]
)
from rcc4all_runner.nodes.opening_surface._host_surface import (
    _reveal_host_mesh,  # pyright: ignore[reportPrivateUsage]
)
from rcc4all_runner.nodes.opening_surface._loft import (
    _loft_open_ring,  # pyright: ignore[reportPrivateUsage]
)
from rcc4all_runner.nodes.opening_surface._numeric import (
    _face_normals,  # pyright: ignore[reportPrivateUsage]
    _iter_openings,  # pyright: ignore[reportPrivateUsage]
    _resolve_entity,  # pyright: ignore[reportPrivateUsage]
)
from rcc4all_runner.nodes.opening_surface._tube import (
    _close_tube_rings,  # pyright: ignore[reportPrivateUsage]
    _cut_surface_tube,  # pyright: ignore[reportPrivateUsage]
    _select_cut_faces,  # pyright: ignore[reportPrivateUsage]
)
from rcc4all_runner.util.geometry import (
    _is_watertight,  # pyright: ignore[reportPrivateUsage]
    _safe_volume,  # pyright: ignore[reportPrivateUsage]
    cache_mesh,
    resolve_mesh,
)
from rcc4all_runner.util.references import expr_key, iter_resolved_elements

# A cut-surface tube that closes into a shell enclosing (near-)zero volume is a
# degenerate "pillow" from a host that exposes only two opposite cut surfaces
# (the tube collapses to a zero-thickness band). It is not a real through-bore,
# so it must not be kept as closed_cut_surface; the opening falls through to the
# lofted-caps path, which uses the two true cap faces. Genuine closed tubes on
# the real-world model measure 0.35 m^3 and up; only the degenerate pillow is
# ~1e-16 m^3.
_MIN_CLOSED_TUBE_VOLUME = 1e-6

# A closing cap of a closed ring is a true cap only when it is parallel to the
# opening's pierce direction (the cap normal): it seals the bore where the host
# surface is. A closing face perpendicular to it — the horizontal ledge of a
# stepped lintel or threshold — reaches into the host and is reveal geometry
# that belongs to the ring. On the real-world model the true caps measure
# |dot| >= 0.99 against the cap normal and the reveal ledges 0.0, so a
# 30-degree threshold separates them with ample margin (the faceted caps of a
# curved host stay within ~8 degrees of the pierce direction).
_CAP_SPLIT_COS = math.cos(math.radians(30.0))


class OpeningSurface(NodeModel):
    express_id: str = Field(
        title="Express ID",
        description="The qualified opening reference (`<slug>:expr:<id>`).",
    )
    guid: str = Field(
        default="",
        title="GUID",
        description="GlobalId of the opening element, empty when missing.",
    )
    host_express_id: str = Field(
        title="Host express ID",
        description="Qualified reference of the host element the opening voids.",
    )
    geometry_key: str | None = Field(
        default=None,
        title="Geometry key",
        description=(
            "Geometry-cache key (`gen:`) of the retrieved opening geometry, or "
            "None when it could not be retrieved."
        ),
    )
    result_type: Literal["envelope", "caps", "ring"] = Field(
        default="envelope",
        title="Result type",
        description=(
            "Which opening geometry this entry carries: 'envelope' (the closed "
            "solid, the default), 'caps' (the opening's cap faces on the host "
            "surface planes, an open face set), or 'ring' (the cut-surface tube / "
            "reveal faces that bound the bore, an open face set)."
        ),
    )
    method: str | None = Field(
        default=None,
        title="Method",
        description=(
            "How the emitted geometry was derived. 'closed_cut_surface' (a "
            "through-bore whose cut-surface tube closed watertight) and "
            "'lofted_caps' (the two cap faces were lofted/connected, possibly with "
            "a synthesized second cap) are the 'envelope' methods. 'caps_closed' "
            "(path-a: the generated closing caps in the host surface planes), "
            "'caps_only' (the cap faces — for a lofted envelope exactly the pair "
            "it was built from, otherwise the identified faces), 'ring_surfaces' "
            "(path-a: the open cut-surface tube with its reveal ledges), and "
            "'ring_lofted' (path-b: the newly generated connector faces between "
            "the caps). In every non-degenerate case 'caps' + 'ring' carry "
            "exactly the faces of the 'envelope'."
        ),
    )
    watertight: bool = Field(
        default=False,
        title="Watertight",
        description=(
            "Whether the emitted geometry is a closed, winding-consistent, "
            "positive-volume solid."
        ),
    )
    area: float | None = Field(
        default=None,
        title="Area",
        description=(
            "Opening area in the plane of the host surface (the larger cap face), "
            "or None when it could not be retrieved."
        ),
    )
    width: float | None = Field(
        default=None,
        title="Width",
        description=(
            "Horizontal extent of the opening in the host plane, or None when it "
            "could not be retrieved."
        ),
    )
    height: float | None = Field(
        default=None,
        title="Height",
        description=(
            "Vertical extent of the opening in the host plane, or None when it "
            "could not be retrieved."
        ),
    )
    depth: float | None = Field(
        default=None,
        title="Depth",
        description=(
            "Distance between the two cap faces along the host surface normal. "
            "None when only one cap face exists or it could not be retrieved."
        ),
    )
    error: str | None = Field(
        default=None,
        title="Error",
        description="Error reason when the opening closed surface could not be "
        "retrieved.",
    )


class OpeningSurfaceResult(NodeModel):
    opening_count: int = Field(
        title="Opening count",
        description="Number of openings found on the input elements.",
    )
    surface_count: int = Field(
        title="Surface count",
        description=(
            "Number of openings whose closed-surface geometry was retrieved into "
            "the geometry cache."
        ),
    )
    geometry_keys: list[str] = Field(
        default=[],
        title="Geometry keys",
        description=(
            "Geometry-cache keys (`gen:`) of the retrieved opening closed "
            "surfaces, in opening order. Bind to geometry consumers such as "
            "measurement or collision."
        ),
    )
    openings: list[OpeningSurface] = Field(
        default=[],
        title="Openings",
        description="Flat list of openings with their retrieved closed-surface data.",
    )


class OpeningSurfaceSettings(NodeModel):
    output_type: Literal["envelope", "caps", "ring"] = Field(
        default="envelope",
        title="Output type",
        description=(
            "Which opening geometry to return as the result: 'envelope' (the "
            "watertight closed solid, the default), 'caps' (the opening's cap "
            "faces on the host surface planes, an open face set), or 'ring' (the "
            "cut-surface tube / reveal faces that bound the bore, an open face "
            "set)."
        ),
    )


class OpeningSurfaceInputs(NodeModel):
    express_ids: list[str] = Field(
        title="Express IDs",
        description=(
            "Qualified element references (`<slug>:expr:<id>`) of host building "
            "elements (e.g. walls, slabs, roofs) whose openings are retrieved. "
            "Bind ifc_element_filter output here."
        ),
    )


@node()
async def opening_surface(
    settings: OpeningSurfaceSettings,
    inputs: OpeningSurfaceInputs,
    context: ExecutionContext,
) -> OpeningSurfaceResult:
    openings: list[OpeningSurface] = []
    seen: set[str] = set()

    for element, model in iter_resolved_elements(
        inputs.express_ids, context, node="opening_surface"
    ):
        host = _resolve_entity(model, element.express_id)
        if host is None:
            continue

        for opening_entity in _iter_openings(host):
            opening_ref = expr_key(element.slug, opening_entity.id())
            if opening_ref in seen:
                continue
            seen.add(opening_ref)
            openings.append(
                _opening_surface(
                    context,
                    slug=element.slug,
                    host_ref=element.reference,
                    opening_ref=opening_ref,
                    opening_entity=opening_entity,
                    output_type=settings.output_type,
                )
            )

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
    *,
    slug: str,
    host_ref: str,
    opening_ref: str,
    opening_entity: Any,
    output_type: Literal["envelope", "caps", "ring"] = "envelope",
) -> OpeningSurface:
    """The opening geometry of one opening.

    ``output_type`` selects which piece is returned and cached. The opening is
    classified first (``_resolve_opening``) so the envelope, caps and ring are all
    path-consistent:

    - **path a** (a closed through-bore: the cut-surface tube closes watertight
      with a real volume): ``envelope`` = the closed solid; ``caps`` = the
      generated closing caps in the host surface planes (``caps_closed``), an
      open face set — closing faces normal to the host (reveal ledges) go to
      the ring; ``ring`` = the envelope's own tube / reveal faces plus those
      ledges (``ring_surfaces``).
    - **path b** (an open ring / lofted opening: the tube does not close but the
      cap faces loft into a watertight volume): ``envelope`` = the lofted
      solid; ``caps`` = the cap pair exactly as the envelope was built from
      it — the identified faces kept verbatim, or the re-fanned / synthesised
      pair the loft generated (``caps_only``); ``ring`` = the newly generated
      connector faces between the caps (``ring_lofted``).
    - **path c** (degenerate: neither a closed ring nor a loft): ``caps`` = the
      identified cap faces (``caps_only``); ``envelope`` and ``ring`` are errors.

    In every non-degenerate case the ``caps`` and ``ring`` outputs together
    carry exactly the faces of the ``envelope``.
    """
    guid = str(getattr(opening_entity, "GlobalId", "") or "")
    try:
        cutter = resolve_mesh(context, opening_ref)
    except ValueError:
        return _failed(opening_ref, guid, host_ref, "no cached geometry")
    if len(cutter.faces) == 0:
        return _failed(opening_ref, guid, host_ref, "empty opening mesh")

    host_mesh = _reveal_host_mesh(context, host_ref)
    cap_info = _cap_info(context, host_ref, cutter)
    resolved = _resolve_opening(context, host_ref, host_mesh, cutter, cap_info)

    if output_type == "caps":
        caps = resolved["caps"]
        if caps is None:
            caps = _caps_mesh(cap_info)
        method = "caps_closed" if resolved["path"] == "a" else "caps_only"
        if caps is None:
            if cap_info is None:
                return _failed(
                    opening_ref,
                    guid,
                    host_ref,
                    "no planar surfaces",
                    result_type="caps",
                )
            return _failed(
                opening_ref, guid, host_ref, "no cap faces", result_type="caps"
            )
        return _emit_opening(
            context,
            slug,
            opening_ref,
            guid,
            host_ref,
            opening_entity,
            mesh=caps,
            method=method,
            result_type="caps",
            cap_info=cap_info,
        )

    if output_type == "ring":
        if resolved["path"] == "c":
            return _failed(
                opening_ref, guid, host_ref, "no lofted ring", result_type="ring"
            )
        ring = resolved["ring"]
        if ring is None or len(ring.faces) == 0:
            return _failed(
                opening_ref, guid, host_ref, "no ring surfaces", result_type="ring"
            )
        method = "ring_surfaces" if resolved["path"] == "a" else "ring_lofted"
        return _emit_opening(
            context,
            slug,
            opening_ref,
            guid,
            host_ref,
            opening_entity,
            mesh=ring,
            method=method,
            result_type="ring",
            cap_info=cap_info,
        )

    # envelope (default) — computed from the classification.
    if resolved["path"] == "c":
        return _failed(opening_ref, guid, host_ref, "no closed surface")
    return _emit_opening(
        context,
        slug,
        opening_ref,
        guid,
        host_ref,
        opening_entity,
        mesh=resolved["volume"],
        method=resolved["method"],
        result_type="envelope",
        cap_info=cap_info,
    )


def _split_closing_caps(
    caps: trimesh.Trimesh | None,
    cap_info: tuple[np.ndarray, np.ndarray, list[list[int]], np.ndarray, float | None]
    | None,
) -> tuple[trimesh.Trimesh | None, trimesh.Trimesh | None]:
    """Split path-a closing caps into the true caps and the reveal ledges.

    The cap normal of ``cap_info`` is the direction the opening pierces the
    host. A closing face parallel to it seals the bore at the host surface — a
    true cap. A closing face perpendicular to it (the ledge of a stepped lintel
    or threshold) is normal to the host and reaches into it: reveal geometry
    that belongs to the ring. Returns ``(caps, reveal)``; either side is
    ``None`` when nothing fits it. Without a usable cap normal the caps are
    returned unsplit.
    """
    if caps is None or cap_info is None:
        return caps, None
    cap_normal = np.asarray(cap_info[3], dtype=np.float64)
    length = float(np.linalg.norm(cap_normal))
    if length <= 1e-10:
        return caps, None
    cap_normal = cap_normal / length
    vertices = np.asarray(caps.vertices, dtype=np.float64)
    faces = np.asarray(caps.faces, dtype=np.int64)
    if len(faces) == 0:
        return caps, None
    parallel = np.abs(_face_normals(vertices, faces) @ cap_normal) >= _CAP_SPLIT_COS
    if bool(parallel.all()):
        return caps, None
    split_caps = (
        trimesh.Trimesh(vertices=vertices, faces=faces[parallel], process=False)
        if bool(parallel.any())
        else None
    )
    reveal = (
        trimesh.Trimesh(vertices=vertices, faces=faces[~parallel], process=False)
        if bool((~parallel).any())
        else None
    )
    return split_caps, reveal


def _merge_ring_parts(
    ring: trimesh.Trimesh | None, reveal: trimesh.Trimesh
) -> trimesh.Trimesh:
    """The ring with the split-off reveal faces appended."""
    if ring is None:
        return reveal
    return trimesh.util.concatenate([ring, reveal])


def _resolve_opening(
    context: ExecutionContext,
    host_ref: str,
    host_mesh: trimesh.Trimesh | None,
    cutter: trimesh.Trimesh,
    cap_info: tuple[np.ndarray, np.ndarray, list[list[int]], np.ndarray, float | None]
    | None,
) -> dict[str, Any]:
    """Classify the opening and derive the envelope volume plus the sub-meshes.

    Returns a dict with ``path`` in {"a", "b", "c"}:

    - ``volume``: the watertight closed solid (``None`` when degenerate, path c).
    - ``method``: the envelope derivation method (``closed_cut_surface`` /
      ``lofted_caps``).
    - ``caps``: path a — the generated closing caps parallel to the pierce
      direction (the faces that seal the bore at the host surface); closing
      faces perpendicular to it (reveal ledges) are merged into ``ring``.
      Path b — the cap pair the envelope was built from (``report["caps"]`` of
      the loft: the identified faces kept verbatim, or the re-fanned /
      synthesised pair); ``None`` when no pair was recorded (the caller emits
      the identified caps).
    - ``ring``: path a — the envelope's tube portion (its own faces, before
      the closing caps) plus any split-off reveal ledges; path b — the lofted
      connector faces. In both paths ``caps`` + ``ring`` carry exactly the
      faces of ``volume``.
    """
    tube_report: dict[str, trimesh.Trimesh] = {}
    tube = (
        _cut_surface_tube(context, host_ref, host_mesh, cutter, report=tube_report)
        if host_mesh is not None
        else None
    )

    volume: trimesh.Trimesh | None = None
    method: str | None = None
    path = "c"
    caps: trimesh.Trimesh | None = None
    ring: trimesh.Trimesh | None = None

    if (
        host_mesh is not None
        and tube is not None
        and _is_watertight(tube)
        and _safe_volume(tube) > _MIN_CLOSED_TUBE_VOLUME
    ):
        # Path a: the cut-surface tube closes into a real bore.
        path = "a"
        method = "closed_cut_surface"
        reclose_report: dict[str, trimesh.Trimesh] = {}
        reclosed = _close_tube_rings(
            context,
            host_ref,
            host_mesh,
            cutter,
            cap_info,
            report=reclose_report,
        )
        volume = reclosed if reclosed is not None else tube
        # Both ring and caps come from the report of the builder that actually
        # closed the envelope, so their faces are exactly the envelope's own.
        envelope_report = (
            reclose_report if reclosed is not None else tube_report
        )
        closing_caps = envelope_report.get("caps")
        caps, reveal = _split_closing_caps(closing_caps, cap_info)
        ring = envelope_report.get("tube")
        if ring is None:
            ring = tube_report.get("open_tube") or _select_cut_faces(host_mesh, cutter)
        if reveal is not None:
            ring = _merge_ring_parts(ring, reveal)

    if volume is None and cap_info is not None:
        # Path b attempt: loft the two cap faces into a watertight volume.
        vertices, faces, cap_groups, cap_normal, depth = cap_info
        loft_report: dict[str, trimesh.Trimesh] = {}
        volume = _loft_open_ring(
            vertices,
            faces,
            cap_groups,
            cap_normal,
            depth,
            tube,
            cutter,
            host_mesh,
            report=loft_report,
        )
        if volume is not None:
            path = "b"
            method = "lofted_caps"
            ring = loft_report.get("ring")
            # The loft records the cap pair the envelope was built from (the
            # identified faces kept verbatim, or the re-fanned / synthesised
            # pair), so caps + ring carry exactly the envelope's faces. With no
            # recorded pair the caller falls back to the identified caps.
            caps = loft_report.get("caps")

    if volume is None:
        # Path c: degenerate — neither a closed ring nor a loft.
        path = "c"
        method = None
        ring = None

    return {
        "path": path,
        "volume": volume,
        "method": method,
        "caps": caps,
        "ring": ring,
    }


def _caps_mesh(
    cap_info: tuple[np.ndarray, np.ndarray, list[list[int]], np.ndarray, float | None]
    | None,
) -> trimesh.Trimesh | None:
    """The cap-face mesh ``(vertices, faces[cap_indices])`` of ``cap_info``, or None.

    Subsets the cutter's ``(n, 3)`` face array by the cap indices, not a flat
    list of face ids: passing a 1-D array to trimesh stores a degenerate
    ``faces`` that crashes downstream.
    """
    if cap_info is None:
        return None
    vertices, faces, caps = cap_info[0], cap_info[1], cap_info[2]
    cap_face_indices = [index for group in caps for index in group]
    if not cap_face_indices:
        return None
    return trimesh.Trimesh(
        vertices=vertices,
        faces=np.asarray(faces[cap_face_indices], int),
        process=False,
    )


def _emit_opening(
    context: ExecutionContext,
    slug: str,
    opening_ref: str,
    guid: str,
    host_ref: str,
    opening_entity: Any,
    *,
    mesh: trimesh.Trimesh,
    method: str | None,
    result_type: Literal["envelope", "caps", "ring"],
    cap_info: tuple[np.ndarray, np.ndarray, list[list[int]], np.ndarray, float | None]
    | None,
) -> OpeningSurface:
    """Cache ``mesh`` and build the ``OpeningSurface`` result entry for one opening."""
    area, width, height, depth = _dims(cap_info, mesh)
    geometry_key = cache_mesh(
        context,
        mesh,
        object_id=f"opening_surface_{slug}_{opening_entity.id()}",
    )
    return OpeningSurface(
        express_id=opening_ref,
        guid=guid,
        host_express_id=host_ref,
        geometry_key=geometry_key,
        result_type=result_type,
        method=method,
        watertight=_is_watertight(mesh),
        area=area,
        width=width,
        height=height,
        depth=depth,
    )


def _failed(
    opening_ref: str,
    guid: str,
    host_ref: str,
    reason: str,
    *,
    result_type: Literal["envelope", "caps", "ring"] = "envelope",
) -> OpeningSurface:
    return OpeningSurface(
        express_id=opening_ref,
        guid=guid,
        host_express_id=host_ref,
        result_type=result_type,
        error=reason,
    )


def _dims(
    cap_info: tuple[np.ndarray, np.ndarray, list[list[int]], np.ndarray, float | None]
    | None,
    volume: trimesh.Trimesh,
) -> tuple[float | None, float | None, float | None, float | None]:
    """``(area, width, height, depth)`` from the cap analysis, or from the volume."""
    if cap_info is None:
        vertices = np.asarray(volume.vertices, dtype=np.float64)
        faces = np.asarray(volume.faces, dtype=np.int64)
        normals = _face_normals(vertices, faces)
        caps = _cap_groups(vertices, faces, normals)
        if not caps:
            return None, None, None, None
        cap_normal = normals[caps[0][0]]
        depth = _cap_depth(vertices, faces, cap_normal, caps)
        return (*_cap_extents(vertices, faces, caps, cap_normal), depth)
    vertices, faces, caps, cap_normal, depth = cap_info
    area, width, height = _cap_extents(vertices, faces, caps, cap_normal)
    return area, width, height, depth
