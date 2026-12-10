"""Per-room IfcGroup export: one group per room of the light exposure check.

Each group relates all light entry areas, prisms and sight slabs generated
for the room's openings (``IfcRelAssignsToGroup``) and is referenced in the
room's storey (``IfcRelReferencedInSpatialStructure``). Its
``ZDB_LightEntryData`` property set carries the combined check values: the
actual and the required light entry to floor area ratio, the combined space
names, the room area, the total light entry area and the relevant room
depth. Rooms whose floor area is not determinable keep the group but lose
the ratio and area properties.
"""

from __future__ import annotations

from typing import Any

import ifcopenshell
import ifcopenshell.guid

from rcc4all_runner.nodes.base import ExecutionContext
from rcc4all_runner.nodes.light_exposure._models import (
    LightExposureOpening,
    LightExposureSpace,
)
from rcc4all_runner.nodes.light_exposure_ifc_generator._models import (
    LightExposureIfcGroupResult,
    PartTag,
)
from rcc4all_runner.nodes.light_exposure_ifc_generator._properties import PROPERTY_SET
from rcc4all_runner.util.ifc_export import (
    area_property,
    attach_properties,
    label_property,
    length_property,
    ratio_property,
    result_storey,
)


def write_room_groups(
    context: ExecutionContext,
    new_model: Any,
    storey_maps: dict[str, dict[int, Any]],
    openings: list[LightExposureOpening],
    entities_by_opening: list[dict[PartTag, Any]],
    spaces: list[LightExposureSpace],
) -> list[LightExposureIfcGroupResult]:
    """One IfcGroup per room, relating its light entry areas, prisms and slabs."""
    groups: list[LightExposureIfcGroupResult] = []
    for space in spaces:
        members = [
            entity
            for opening, entities in zip(openings, entities_by_opening, strict=True)
            if opening.adjacent_space_ref in space.express_ids
            for entity in entities.values()
        ]
        if not members:
            continue
        name = _group_name(space)
        storey_ref = _first_storey_ref(context, storey_maps, openings, space)
        group = new_model.createIfcGroup(
            ifcopenshell.guid.new(), None, name, None, None
        )
        new_model.createIfcRelAssignsToGroup(
            ifcopenshell.guid.new(), None, None, None, members, None, group
        )
        if storey_ref[1] is not None:
            new_model.createIfcRelReferencedInSpatialStructure(
                ifcopenshell.guid.new(), None, None, None, [group], storey_ref[1]
            )
        _attach_group_properties(new_model, group, space)
        groups.append(
            LightExposureIfcGroupResult(
                group_guid=str(group.GlobalId),
                name=name,
                space_refs=space.express_ids,
                member_count=len(members),
                light_entry_to_floor_ratio=space.ratio if _checkable(space) else None,
                required_light_entry_to_floor_ratio=(
                    space.required_ratio if _checkable(space) else None
                ),
                storey_ref=storey_ref[0],
            )
        )
    return groups


def _attach_group_properties(
    new_model: Any, group: Any, space: LightExposureSpace
) -> None:
    """The group's ZDB_LightEntryData set with the combined check values."""
    checkable = _checkable(space)
    attach_properties(
        new_model,
        group,
        PROPERTY_SET,
        [
            ratio_property(
                new_model,
                "LightEntryToFloorRatio",
                "Actual ratio between the room's combined light entry area and "
                "its floor area",
                space.ratio if checkable else None,
            ),
            ratio_property(
                new_model,
                "RequiredLightEntryToFloorRatio",
                "Required ratio between light entry area and floor area of this room",
                space.required_ratio if checkable else None,
            ),
            label_property(
                new_model,
                "SpaceNames",
                "Names of the spaces combined in this room",
                "; ".join(space.space_names) or None,
            ),
            area_property(
                new_model,
                "RoomArea",
                "Floor area of the room",
                space.floor_area if checkable else None,
            ),
            area_property(
                new_model,
                "TotalLightEntryArea",
                "Combined light entry area counted for the check",
                space.exposed_area if checkable else None,
            ),
            length_property(
                new_model,
                "RelevantRoomDepth",
                "Room depth of the opening whose required ratio decided the check",
                space.room_depth,
            ),
        ],
    )


def _checkable(space: LightExposureSpace) -> bool:
    """True when the room's check ran (its floor area is determinable)."""
    return space.floor_area is not None and space.floor_area > 0.0


def _group_name(space: LightExposureSpace) -> str:
    """The group's name: the first member space's name or reference."""
    if space.space_names:
        return space.space_names[0]
    if space.express_ids:
        return space.express_ids[0]
    return "LightEntryRoom"


def _first_storey_ref(
    context: ExecutionContext,
    storey_maps: dict[str, dict[int, Any]],
    openings: list[LightExposureOpening],
    space: LightExposureSpace,
) -> tuple[str | None, Any | None]:
    """The storey (and its replica) of the room's first opening's host."""
    for opening in openings:
        if opening.adjacent_space_ref in space.express_ids:
            return result_storey(context, storey_maps, opening.host_express_id)
    return (None, None)


__all__ = ["write_room_groups"]
