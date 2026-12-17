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
from rcc4all_runner.nodes.bcf_output.harmonized import HarmonizedCheckResult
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
    boolean_property,
    label_property,
    length_property,
    ratio_property,
    result_storey,
)


def _find_check(space: LightExposureSpace, key: str) -> HarmonizedCheckResult | None:
    """The room's check entry with ``key``, or None."""
    for check in space.checks:
        if check.key == key:
            return check
    return None


def _value(space: LightExposureSpace, key: str):
    """The room's check ``actual_value`` for ``key`` (typed), or None."""
    check = _find_check(space, key)
    return check.actual_value if check is not None else None


def _number(space: LightExposureSpace, key: str) -> float | None:
    """The room's numeric check value for ``key``, or None."""
    value = _value(space, key)
    return value if isinstance(value, (int, float)) else None


def _expected_number(space: LightExposureSpace, key: str) -> float | None:
    """The room's numeric check ``expected_value`` for ``key``, or None."""
    check = _find_check(space, key)
    value = check.expected_value if check is not None else None
    return value if isinstance(value, (int, float)) else None


def _split_names(value: object) -> list[str]:
    """Split a ``"; "``-joined space-name/value string back into a list."""
    if isinstance(value, str) and value:
        return value.split("; ")
    return []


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
                is_wintergarden=bool(_value(space, "is_wintergarden")),
                member_count=len(members),
                light_entry_to_floor_ratio=(
                    _number(space, "light_exposure_ratio")
                    if _checkable(space)
                    else None
                ),
                required_light_entry_to_floor_ratio=(
                    _expected_number(space, "light_exposure_ratio")
                    if _checkable(space)
                    else None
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
            boolean_property(
                new_model,
                "IsWintergarden",
                "True when this room is really used as a wintergarden (a "
                "habitable room used a connecting light entry area in front of "
                "it)",
                bool(_value(space, "is_wintergarden")),
            ),
            ratio_property(
                new_model,
                "LightEntryToFloorRatio",
                "Actual ratio between the room's combined light entry area and "
                "its floor area",
                _number(space, "light_exposure_ratio") if checkable else None,
            ),
            ratio_property(
                new_model,
                "RequiredLightEntryToFloorRatio",
                "Required ratio between light entry area and floor area of this room",
                _expected_number(space, "light_exposure_ratio") if checkable else None,
            ),
            label_property(
                new_model,
                "SpaceNames",
                "Names of the spaces combined in this room",
                _names_label(space),
            ),
            area_property(
                new_model,
                "RoomArea",
                "Floor area of the room",
                _number(space, "floor_area") if checkable else None,
            ),
            area_property(
                new_model,
                "TotalLightEntryArea",
                "Combined light entry area counted for the check",
                _number(space, "exposed_area") if checkable else None,
            ),
            length_property(
                new_model,
                "RelevantRoomDepth",
                "Maximum room depth among the openings the check used",
                _number(space, "room_depth"),
            ),
        ],
    )


def _names_label(space: LightExposureSpace) -> str | None:
    """The joined space-name string for the IFC label property, or None."""
    value = _value(space, "space_names")
    return value if isinstance(value, str) and value else None


def _checkable(space: LightExposureSpace) -> bool:
    """True when the room's check ran (its floor area is determinable)."""
    area = _number(space, "floor_area")
    return area is not None and area > 0.0


def _group_name(space: LightExposureSpace) -> str:
    """The group's name: the first member space's name or reference."""
    names = _split_names(_value(space, "space_names"))
    if names:
        return names[0]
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
