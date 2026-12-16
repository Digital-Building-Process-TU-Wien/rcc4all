"""Pydantic models for the light_exposure node (its data contract).

The node's parameter model lives in ``_settings.py`` (split off at the
500-line cap) and is re-exported here, so import sites are unaffected.
"""

from __future__ import annotations

from pydantic import Field

from rcc4all_runner.nodes.base import NodeModel
from rcc4all_runner.nodes.bcf_output.harmonized import HarmonizedElement
from rcc4all_runner.nodes.light_exposure._settings import LightExposureSettings
from rcc4all_runner.nodes.opening_surface.opening_surface import OpeningSurface


class LightExposureInputs(NodeModel):
    openings: list[OpeningSurface] = Field(
        title="Openings",
        description=(
            "Opening surfaces from opening_surface (bind its 'openings' output "
            "here). Run opening_surface with output_type 'caps' and bound "
            "spaces so each entry carries its cap geometry_key and the matched "
            "adjacent space; recommended space_surface 'opposite' so caps face "
            "away from the space."
        ),
    )
    obstacles: list[str] = Field(
        title="Obstacles",
        description=(
            "Qualified element references (`<slug>:expr:<id>`) of potentially "
            "obstructing elements (walls, slabs, roofs, columns, "
            "neighbouring buildings). Bind ifc_element_filter output here. "
            "Explicit binding only — no whole-model fallback."
        ),
    )
    overhang_obstacles: list[str] = Field(
        default_factory=list,
        title="Overhang obstacles",
        description=(
            "Qualified element references (`<slug>:expr:<id>`) of the "
            "obstructing elements that raise the required ratio via the "
            "overhang ladder (e.g. projecting balconies, slabs, roofs). Bind "
            "ifc_element_filter output here. Explicit binding only. Only "
            "elements of the same building as the opening's space (unresolvable "
            "counts as same) raise the ladder, and a same-building element is "
            "taken out of the light-obstruction set entirely (it counts only as "
            "overhang, never as a light obstruction)."
        ),
    )
    wintergarden_spaces: list[str] | None = Field(
        default=None,
        title="Wintergarden spaces",
        description=(
            "Qualified space references (`<slug>:expr:<id>`) of the spaces that "
            "count as wintergardens (glazed anterooms). Bind ifc_element_filter "
            "output (spaces) here, e.g. a Name filter for winter gardens. A "
            "space (or the room merging it with its neighbours) flagged here is "
            "checked deferred against the combined footprint of itself plus the "
            "rooms that use a 'connecting' opening — an opening that links an "
            "inner room to the garden — or, when no room used such a connecting "
            "opening to it, standalone with only its own floor area and standard "
            "glazing. The connecting opening is credited to the inner room with "
            "its full cap area at the standard ratio plus the room-depth extra "
            "measured into that room. Every reference must also be bound to "
            "opening_surface's spaces (`space_express_ids`) — a garden missing "
            "from that set fails the node hard (`ValueError`, Java's "
            "RE.ErrorWintergardens precheck) instead of silently running "
            "without it. Unbound (None) disables the feature entirely — "
            "behaviour is identical to a run without it."
        ),
    )


class LightExposureError(NodeModel):
    reference: str = Field(
        title="Reference",
        description="Qualified reference of the opening, space or obstacle the error concerns.",
    )
    error: str = Field(
        title="Error",
        description="Error reason.",
    )


class LightExposureLevel(NodeModel):
    required_ratio: float = Field(
        title="Required ratio",
        description=(
            "One required-ratio level of the opening (overhang ladder plus the "
            "opening's room-depth extra)."
        ),
    )
    area: float = Field(
        title="Light entry area",
        description="The opening's best light entry area in m² at this required-ratio level.",
    )


class LightExposurePrism(NodeModel):
    vertical_angle: float | None = Field(
        default=None,
        title="Vertical angle",
        description=(
            "Elevation in degrees of the prism's extrusion direction above the "
            "global XY plane (0 for the clear-view prism of a vertical window, "
            "about 90 for a light dome), or None when unknown."
        ),
    )
    length: float | None = Field(
        default=None,
        title="Length",
        description="Extrusion length in metres of the prism, or None when unknown.",
    )


class LightExposureOpening(NodeModel):
    express_id: str = Field(
        title="Express ID",
        description="Qualified reference of the opening (`<slug>:expr:<id>`).",
    )
    host_express_id: str = Field(
        default="",
        title="Host express ID",
        description="Qualified reference of the host element the opening voids.",
    )
    geometry_key: str | None = Field(
        default=None,
        title="Geometry key",
        description="Geometry-cache key (`gen:`) of the opening's cap surface.",
    )
    adjacent_space_ref: str | None = Field(
        default=None,
        title="Adjacent space",
        description="Qualified reference of the space the cap was selected against.",
    )
    surface_area: float | None = Field(
        default=None,
        title="Surface area",
        description="Cap surface area in m², or None when unavailable.",
    )
    exposed_area: float | None = Field(
        default=None,
        title="Exposed area",
        description=(
            "Light-exposed cap area in m² at the reported required-ratio level — "
            "the best level for an unused opening, the level its room's check "
            "credited for a used one — or None when it could not be computed."
        ),
    )
    best_angle: float | None = Field(
        default=None,
        title="Best angle",
        description=(
            "Horizontal sweep angle in degrees of the reported exposure: the "
            "best level for an unused opening, the used level for a used one "
            "(0 = straight on)."
        ),
    )
    overhang_distance: float | None = Field(
        default=None,
        title="Overhang distance",
        description=(
            "Largest obstruction distance in metres in the cap plane at the "
            "reported required-ratio level, or 0 when nothing obstructs."
        ),
    )
    required_ratio: float | None = Field(
        default=None,
        title="Required ratio",
        description=(
            "Required-ratio level the reported exposure was measured at: the "
            "best level for an unused opening, the level its room's check "
            "credited for a used one."
        ),
    )
    room_depth: float | None = Field(
        default=None,
        title="Room depth",
        description=(
            "Room depth in metres measured in front of this light entry area, or "
            "None when it could not be determined."
        ),
    )
    levels: list[LightExposureLevel] = Field(
        default=[],
        title="Levels",
        description=(
            "Light entry area per required-ratio level, ascending: one entry "
            "per distinct level (one when no or one overhang applies, several "
            "when several overhang distances apply)."
        ),
    )
    used_for_check: bool = Field(
        default=False,
        title="Used for check",
        description=(
            "True when this opening is part of its room's final used set — the "
            "openings accumulated until the required ratio was reached (plus "
            "planar-escalation additions)."
        ),
    )
    connecting: bool = Field(
        default=False,
        title="Connecting opening",
        description=(
            "True when this opening links a normal room to a wintergarden, or "
            "links two wintergardens. A normal↔garden link is credited to the "
            "inner room with its full cap area at a single required-ratio level "
            "(the standard ratio plus the room-depth extra), no obstruction "
            "analysis and no prisms; the garden-side entry is excluded from the "
            "garden room's usable contributions. A garden↔garden link is fully "
            "obstructed in both directions: neither side is a light entry area. "
            "Every side of a connecting opening is flagged True."
        ),
    )
    paired_garden_ref: str | None = Field(
        default=None,
        title="Paired garden",
        description=(
            "Qualified reference of the wintergarden this connecting opening "
            "links to, set on the inner room's side only. None on the garden-side "
            "entry of a normal↔garden link, on both sides of a garden↔garden link "
            "(neither is a light entry area), and on standard openings."
        ),
    )
    clear_prism: LightExposurePrism | None = Field(
        default=None,
        title="Clear view prism data",
        description=(
            "The clear-view prism's direction elevation and extrusion length, "
            "or None when unknown."
        ),
    )
    light_prism: LightExposurePrism | None = Field(
        default=None,
        title="Light incidence prism data",
        description=(
            "The light-incidence prism's direction elevation and extrusion "
            "length, or None when unknown."
        ),
    )
    clear_prism_key: str | None = Field(
        default=None,
        title="Clear view prism geometry key",
        description=(
            "Geometry-cache key (`gen:`) of the straight clear-view prism, or "
            "None when it could not be generated."
        ),
    )
    light_prism_key: str | None = Field(
        default=None,
        title="Light incidence prism geometry key",
        description=(
            "Geometry-cache key (`gen:`) of the light-incidence prism at the "
            "reported sweep angle, or None when it could not be generated."
        ),
    )
    exposed_geometry_key: str | None = Field(
        default=None,
        title="Exposed area geometry key",
        description=(
            "Geometry-cache key (`gen:`) of the exposed (reduced) light entry "
            "area face set at the reported required-ratio level, or None when "
            "nothing is exposed."
        ),
    )
    planar_clear_view: str | None = Field(
        default=None,
        title="Planar clear view",
        description=(
            "Planar clear view status at the used level: 'passed', "
            "'obstructed', 'wrong_elevation' (nothing exposed at the sight "
            "height), 'unsuitable' (horizontal caps), or None when disabled, "
            "unused or errored."
        ),
    )
    planar_prism_key: str | None = Field(
        default=None,
        title="Planar clear view prism geometry key",
        description=(
            "Geometry-cache key (`gen:`) of the sight-band prism at the used level."
        ),
    )
    planar_slab_length: float | None = Field(
        default=None,
        title="Planar sight slab length",
        description=(
            "Horizontal extrusion length in metres of the sight slab, or None "
            "when the opening has no sight slab."
        ),
    )
    planar_slab_height: float | None = Field(
        default=None,
        title="Planar sight slab height",
        description=(
            "Height of the sight band above the floor elevation in metres, or "
            "None when the opening has no sight slab."
        ),
    )


class LightExposureSpace(HarmonizedElement):
    """Per-room harmonized light-exposure check result.

    This is the BCF ground-truth shape: the shared ``HarmonizedElement`` base
    (``express_ids``, ``class_name``, ``failed``, ``checks``) and nothing else.
    Every per-room value (ratio, required ratio, floor area, exposed area, room
    depth, shape coefficient, space names, wintergarden flag, connected-space
    refs) is carried as a ``HarmonizedCheckResult`` entry in ``checks``, so the
    ``bcf_output`` and ``light_exposure_ifc_generator`` nodes read the same
    aligned, non-duplicated output.
    """


class LightExposureResult(NodeModel):
    summary_space_count: int = Field(
        title="Space count",
        description="Number of spaces (rooms) checked.",
    )
    summary_passed_count: int = Field(
        title="Passed count",
        description="Number of rooms that passed the light exposure check.",
    )
    summary_failed_count: int = Field(
        title="Failed count",
        description="Number of rooms that failed the light exposure check.",
    )
    summary_planar_passed_count: int = Field(
        default=0,
        title="Planar clear view passed count",
        description="Number of rooms that passed the planar clear view check.",
    )
    summary_planar_failed_count: int = Field(
        default=0,
        title="Planar clear view failed count",
        description=(
            "Rooms that failed the planar clear view check (including missing ones)."
        ),
    )
    passed_space_express_ids: list[str] = Field(
        default=[],
        title="Passed space express IDs",
        description="Qualified references of the member spaces of passed rooms.",
    )
    failed_space_express_ids: list[str] = Field(
        default=[],
        title="Failed space express IDs",
        description="Qualified references of the member spaces of failed rooms.",
    )
    elements: list[LightExposureSpace] = Field(
        default=[],
        title="Elements",
        description=(
            "Per-room harmonized check results (key 'light_exposure_ratio'); "
            "bindable to bcf_output elements."
        ),
    )
    openings: list[LightExposureOpening] = Field(
        default=[],
        title="Openings",
        description="Per-opening exposure data (plain reporting, not checks).",
    )
    errors: list[LightExposureError] = Field(
        default=[],
        title="Errors",
        description="Per-opening/space/obstacle failures; affected entries are skipped.",
    )


__all__ = [
    "LightExposureError",
    "LightExposureInputs",
    "LightExposureLevel",
    "LightExposureOpening",
    "LightExposurePrism",
    "LightExposureResult",
    "LightExposureSettings",
    "LightExposureSpace",
]
