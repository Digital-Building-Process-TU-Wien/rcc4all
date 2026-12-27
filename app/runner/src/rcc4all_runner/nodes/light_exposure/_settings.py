"""Pydantic settings model for the light_exposure node (its parameters).

The settings define the check's numeric parameters: the clear-view and
light-incidence distances and angles, the required-ratio ladder (overhang
and room-depth raises) and the planar clear view band (sight height,
extrusion distance, minimum passed windows). Split out of ``_models.py``
(500-line cap); ``_models`` re-exports the class, so import sites are
unaffected.
"""

from __future__ import annotations

from typing import Any

from pydantic import Field, model_validator

from rcc4all_runner.nodes.base import NodeModel


class LightExposureSettings(NodeModel):
    clear_view_distance: float = Field(
        default=2.0,
        title="Required distance of clear view",
        description=(
            "The whole light entry area must provide a clear view for this "
            "distance; a space (volume) in front of the light entry area is "
            "checked for obstacles (OIB 3.9.1.1 clear view)."
        ),
    )
    light_incidence_distance: float = Field(
        default=75.0,
        title="Light incidence distance",
        description=(
            "Extrusion length in metres of the angled light-incidence prisms "
            "(OIB 3.9.1.2 free light incidence)."
        ),
    )
    vertical_angle: float = Field(
        default=45.0,
        title="Required vertical angle",
        description=(
            "Required vertical angle alpha for the free light incidence, in "
            "degrees — this defines one required angle (OIB 3.9.1.2: 45 to "
            "the horizontal, independent of the cap's tilt; 0 = horizontal, "
            "90 = vertical). Horizontal caps ignore it — their light "
            "direction is perpendicular to the opening surface."
        ),
    )
    horizontal_angle: float = Field(
        default=30.0,
        title="Allowed horizontal rotation",
        description=(
            "Allowed horizontal rotation β of the free light incidence to "
            "each side of the cap normal, in degrees — this defines a range "
            "of possible angles. Capped below 90: the projection along the "
            "light direction degenerates at 90."
        ),
    )
    angle_step: float = Field(
        default=1.0,
        title="Angle step",
        description=(
            "Step in degrees of the horizontal sweep; angles are evaluated from "
            "0 outward to both sides (order of ascending absolute angle)."
        ),
    )
    required_ratio: float = Field(
        default=0.12,
        title="Light entry area ratio for windows/doors with unobstructed light incidence",
        description=(
            "Light entry area ratio for windows/doors with unobstructed light "
            "incidence; the base ratio of the required-ratio ladder, relative "
            "to the room's floor area."
        ),
    )
    overhang_bonus_enabled: bool = Field(
        default=True,
        title="Increase light entry area ratio for obstructed light incidence",
        description=(
            "Light entry area ratio for windows/doors with obstructed light "
            "incidence due to an overhang; the overhang bounds represent the "
            "distance from the facade."
        ),
    )
    overhang_bound1: float = Field(
        default=1.5,
        title="Max overhang 1",
        description=(
            "Overhang distance in metres up to which the light entry area "
            "ratio for unobstructed light incidence applies; above it the "
            "required light entry area ratio applies."
        ),
    )
    overhang_bound2: float = Field(
        default=3.0,
        title="Max overhang 2",
        description=(
            "Overhang distance in metres above which the required light entry "
            "area ratio is raised by 'Additional ratio' per started 'Per "
            "distance'."
        ),
    )
    overhang_ratio2: float = Field(
        default=0.15,
        title="Required light entry area ratio",
        description=(
            "Required light entry area ratio for an overhang beyond max "
            "overhang 1; raised per started step beyond max overhang 2."
        ),
    )
    overhang_extra_distance: float = Field(
        default=1.0,
        title="Per distance",
        description="Interval above the max overhang for increasing the required value.",
    )
    overhang_extra_ratio: float = Field(
        default=0.02,
        title="Additional ratio",
        description="Ratio added per started step of overhang beyond max overhang 2.",
    )
    room_depth_increase_enabled: bool = Field(
        default=True,
        title="Increase light entry area ratio above max room depth",
        description=(
            "Increase the light entry area ratio for rooms deeper than the "
            "max room depth."
        ),
    )
    room_depth_limit: float = Field(
        default=5.0,
        title="Max room depth",
        description=(
            "Room depth in metres above which the light entry area ratio increases."
        ),
    )
    room_depth_interval: float = Field(
        default=1.0,
        title="Per distance",
        description=(
            "Step length in metres of room depth beyond the max room depth; "
            "every started interval adds 'Additional light entry area ratio'."
        ),
    )
    room_depth_extra_ratio: float = Field(
        default=0.01,
        title="Additional light entry area ratio",
        description="Ratio added per started interval of room depth.",
    )
    planar_clear_view_enabled: bool = Field(
        default=True,
        title="Planar clear view",
        description=(
            "Check the planar clear view (OIB 3.9.1.1 at a specific height): "
            "the room passes when enough openings provide an unobstructed "
            "sight band at the sight height."
        ),
    )
    planar_clear_view_height: float = Field(
        default=1.2,
        title="Planar clear view height",
        description=(
            "Height in metres above the floor elevation at which the sight band is sliced."
        ),
    )
    planar_clear_view_distance: float = Field(
        default=6.0,
        title="Planar clear view distance",
        description=(
            "Horizontal extrusion length in metres of the sight band away from the opening."
        ),
    )
    planar_min_passed_windows: int = Field(
        default=1,
        title="Planar clear view minimum windows",
        description=(
            "Number of openings per room that must provide an unobstructed sight band."
        ),
    )
    room_shape_coefficient_enabled: bool = Field(
        default=False,
        title="Use room shape coefficient",
        description=(
            "Require a room shape coefficient: in rooms with an irregular shape the "
            "depth in front of the light entry objects can differ from the actual "
            "room depth, so the room is flagged for manual verification when the "
            "coefficient falls below the threshold."
        ),
    )
    room_shape_coefficient: float = Field(
        default=0.7,
        title="Room shape coefficient (a/c)",
        description=(
            "Minimum accepted room shape coefficient a/c — the calculated room "
            "depth divided by the maximum distance between two vertices of the "
            "room footprint (holes removed). The value can vary from 0 to 1; when "
            "a equals b the value is 0.707 (square room). Below it a manual "
            "verification of the room depth is required."
        ),
    )

    @model_validator(mode="before")
    @classmethod
    def _strip_legacy_overhang_ratio1(cls, data: Any) -> Any:
        """Drop the removed 'overhang_ratio1' from pre-existing workflows."""
        if isinstance(data, dict):
            data.pop("overhang_ratio1", None)
        return data


__all__ = ["LightExposureSettings"]
