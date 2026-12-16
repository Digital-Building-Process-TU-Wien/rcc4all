"""Pydantic models for the light_exposure_ifc_generator node (its data contract)."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from rcc4all_runner.nodes.base import NodeModel
from rcc4all_runner.nodes.light_exposure._models import (
    LightExposureOpening,
    LightExposureSpace,
)

PartTag = Literal["clear_prism", "light_prism", "exposed_area", "planar_slab"]


class LightExposureIfcGeneratorSettings(NodeModel):
    output_filename: str = Field(
        default="light_exposure_model.ifc",
        title="Output filename",
        description=(
            "Name of the generated IFC file. Written into the workflow output "
            "directory (the folder containing the workflow file)."
        ),
    )


class LightExposureIfcGeneratorInputs(NodeModel):
    openings: list[LightExposureOpening] = Field(
        title="Openings",
        description=(
            "Per-opening light exposure results of the light_exposure node. "
            "Bind its 'openings' output here (each entry carries the cached "
            "prism, exposed-area and sight-slab geometry keys)."
        ),
    )
    spaces: list[LightExposureSpace] = Field(
        title="Spaces",
        description=(
            "Per-room check results of the light_exposure node. Bind its "
            "'elements' output here; one IfcGroup per room relates that room's "
            "light entry areas and prisms."
        ),
    )


class LightExposureIfcElementResult(NodeModel):
    opening_ref: str = Field(
        title="Opening reference",
        description="Qualified reference of the source opening (`<slug>:expr:<id>`).",
    )
    part: PartTag = Field(
        title="Part",
        description=(
            "Which light-exposure geometry this element carries: 'clear_prism' "
            "or 'light_prism' (both written as an IfcSpatialZone), "
            "'exposed_area' (an IfcBuildingElementProxy) or 'planar_slab' "
            "(the used opening's sight slab, an IfcSpatialZone)."
        ),
    )
    element_guid: str = Field(
        title="Element GUID",
        description="GlobalId of the generated IFC element.",
    )
    face_count: int = Field(
        default=0,
        title="Face count",
        description="Number of polygonal faces written for this part.",
    )
    angle: float | None = Field(
        default=None,
        title="Angle",
        description="The sweep angle in degrees for a light-incidence prism, else None.",
    )
    area: float | None = Field(
        default=None,
        title="Area",
        description=(
            "Light entry area in m² written as an IfcQuantityArea for the "
            "reduced area part, else None for the prism parts."
        ),
    )
    host_ref: str | None = Field(
        default=None,
        title="Host reference",
        description="Qualified reference of the host element the opening voids.",
    )
    storey_ref: str | None = Field(
        default=None,
        title="Storey reference",
        description=(
            "Qualified reference of the source building storey replicated in "
            "the result and containing the element, or None when the host is "
            "not inside a storey or its storey was not replicated."
        ),
    )
    error: str | None = Field(
        default=None,
        title="Error",
        description="Error reason when the element could not be generated.",
    )


class LightExposureIfcGroupResult(NodeModel):
    group_guid: str = Field(
        title="Group GUID",
        description="GlobalId of the generated IfcGroup.",
    )
    name: str = Field(
        title="Name",
        description="Name of the IfcGroup (the room's first space name).",
    )
    space_refs: list[str] = Field(
        default=[],
        title="Space references",
        description="Qualified references of the room's member spaces.",
    )
    is_wintergarden: bool = Field(
        default=False,
        title="Wintergarden",
        description=(
            "True when this room is really used as a wintergarden: a habitable "
            "room fell back on a connecting opening (a used light entry area) in "
            "front of it. A garden flagged in wintergarden_spaces but that no "
            "room connected to stays False."
        ),
    )
    member_count: int = Field(
        default=0,
        title="Member count",
        description=(
            "Number of light entry areas, prisms and sight slabs related to the group."
        ),
    )
    light_entry_to_floor_ratio: float | None = Field(
        default=None,
        title="Light entry to floor ratio",
        description=(
            "The room's combined actual light entry to floor area ratio, or "
            "None when the floor area is not determinable."
        ),
    )
    required_light_entry_to_floor_ratio: float | None = Field(
        default=None,
        title="Required light entry to floor ratio",
        description=(
            "The required ratio the room's check was decided at, or None when "
            "the floor area is not determinable."
        ),
    )
    storey_ref: str | None = Field(
        default=None,
        title="Storey reference",
        description=(
            "Qualified reference of the source building storey the group is "
            "referenced in, or None when not determinable."
        ),
    )
    error: str | None = Field(
        default=None,
        title="Error",
        description="Error reason when the group could not be generated.",
    )


class LightExposureIfcGeneratorResult(NodeModel):
    output_path: str = Field(
        title="Output path",
        description="Absolute path of the generated IFC file.",
    )
    element_count: int = Field(
        title="Element count",
        description="Number of generated light-exposure elements.",
    )
    group_count: int = Field(
        default=0,
        title="Group count",
        description="Number of generated per-room IfcGroups.",
    )
    storey_count: int = Field(
        title="Storey count",
        description="Number of building storeys replicated from the source model.",
    )
    elements: list[LightExposureIfcElementResult] = Field(
        default=[],
        title="Elements",
        description="Ordered list of generated elements with their spatial relation.",
    )
    groups: list[LightExposureIfcGroupResult] = Field(
        default=[],
        title="Groups",
        description="Per-room groups with their combined check values.",
    )


__all__ = [
    "LightExposureIfcElementResult",
    "LightExposureIfcGeneratorInputs",
    "LightExposureIfcGeneratorResult",
    "LightExposureIfcGeneratorSettings",
    "LightExposureIfcGroupResult",
    "PartTag",
]
