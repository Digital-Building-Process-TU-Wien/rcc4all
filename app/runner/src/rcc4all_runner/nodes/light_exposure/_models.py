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
            "obstructing elements (walls, slabs, roofs, columns, balconies, "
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
            "Light-exposed cap area in m² at the best required-ratio level, or "
            "None when it could not be computed."
        ),
    )
    best_angle: float | None = Field(
        default=None,
        title="Best angle",
        description=(
            "Horizontal sweep angle in degrees whose level achieved the best "
            "exposed area (0 = straight on)."
        ),
    )
    overhang_distance: float | None = Field(
        default=None,
        title="Overhang distance",
        description=(
            "Largest obstruction distance in metres in the cap plane at the "
            "best angle, or 0 when nothing obstructs."
        ),
    )
    required_ratio: float | None = Field(
        default=None,
        title="Required ratio",
        description="Required-ratio level the reported exposure was measured at.",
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
            "best sweep angle, or None when it could not be generated."
        ),
    )
    exposed_geometry_key: str | None = Field(
        default=None,
        title="Exposed area geometry key",
        description=(
            "Geometry-cache key (`gen:`) of the exposed (reduced) light entry "
            "area face set at the best angle, or None when nothing is exposed."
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
    floor_area: float | None = Field(
        default=None,
        title="Floor area",
        description="Room floor area in m² from the space footprint, or None when not determinable.",
    )
    exposed_area: float = Field(
        default=0.0,
        title="Exposed area",
        description="Sum of the room's opening areas counted towards the check, in m².",
    )
    ratio: float = Field(
        default=0.0,
        title="Ratio",
        description="Exposed area divided by floor area.",
    )
    required_ratio: float = Field(
        default=0.0,
        title="Required ratio",
        description="The required-ratio level the room's pass/fail was decided at.",
    )
    space_names: list[str] = Field(
        default=[],
        title="Space names",
        description=(
            "Names of the room's member spaces (the space's reference string "
            "when its name is missing)."
        ),
    )
    room_depth: float | None = Field(
        default=None,
        title="Room depth",
        description=(
            "Room depth in metres of the opening whose required ratio decided "
            "the room's check, or None when not determinable."
        ),
    )
    planar_passed_windows: int | None = Field(
        default=None,
        title="Planar clear view passed windows",
        description=(
            "Openings with an unobstructed sight band, or None when the check did not run."
        ),
    )
    planar_required_windows: int | None = Field(
        default=None,
        title="Planar clear view required windows",
        description=(
            "Required openings with an unobstructed sight band, or None when not run."
        ),
    )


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
