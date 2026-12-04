"""Pydantic models for the opening_surface node (its data contract)."""

from __future__ import annotations

from typing import Literal, TypeAlias

from pydantic import Field

from rcc4all_runner.nodes.base import NodeModel

# The opening geometry a result entry (or the settings) can select.
OutputType: TypeAlias = Literal["envelope", "caps", "ring"]
# Which cap space selection returns: the one facing the matched space, or the
# opposite one.
SpaceSurface: TypeAlias = Literal["facing_space", "opposite"]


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
    result_type: OutputType = Field(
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
    selected_surface: Literal["front", "back"] | None = Field(
        default=None,
        title="Selected surface",
        description=(
            "Which cap was emitted with space selection active: 'front' (the cap "
            "facing this entry's matched adjacent space) or 'back' (the opposite "
            "cap). Spaces on both sides of the host yield one entry per side, "
            "each marked against its own matched space. None when space "
            "selection is inactive or nothing was emitted."
        ),
    )
    adjacent_space_ref: str | None = Field(
        default=None,
        title="Adjacent space",
        description=(
            "Qualified reference (`<slug>:expr:<id>`) of the matched adjacent "
            "space that selected the emitted cap. None when space selection is "
            "inactive or matched no space."
        ),
    )


class OpeningSurfaceResult(NodeModel):
    opening_count: int = Field(
        title="Opening count",
        description=(
            "Number of result entries, one per opening — spaces on both sides "
            "of the host yield two entries, one per side."
        ),
    )
    surface_count: int = Field(
        title="Surface count",
        description=(
            "Number of opening surfaces retrieved into the geometry cache (one "
            "per emitted entry)."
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
    output_type: OutputType = Field(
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
    space_surface: SpaceSurface = Field(
        default="facing_space",
        title="Space surface",
        description=(
            "Which cap is returned when space express IDs are bound: the cap "
            "facing the matched adjacent space ('facing_space', the default) or "
            "the opposite cap ('opposite'). Inert without bound spaces; space "
            "selection requires output type 'caps'."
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
    space_express_ids: list[str] | None = Field(
        default=None,
        title="Space express IDs",
        description=(
            "Qualified space references (`<slug>:expr:<id>`) that select which cap "
            "is returned: the cap facing the matched adjacent space (or the "
            "opposite one, per the space surface setting). Bind ifc_element_filter "
            "output (spaces) here. A bound input activates the selection — even "
            "bound empty, in which case no space can match and every opening is "
            "skipped (empty result); an unbound input (None) keeps both caps. "
            "Openings whose host no given space bounds are skipped; spaces on "
            "both sides of the host yield one entry per side, each carrying the "
            "cap selected against its own matched space."
        ),
    )
