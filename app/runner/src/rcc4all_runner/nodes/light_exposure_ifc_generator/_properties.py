"""ZDB_LightEntryData / ZDB_LightEntryQuantities writers for the export parts.

Every generated element carries its light-exposure facts in the property set
``ZDB_LightEntryData`` and its measures in the quantity set
``ZDB_LightEntryQuantities`` (mirroring the ZDB LightEntryModel reference):

- the light entry area (reduced area proxy): the remaining and the original
  area as quantities, the overhang distance, room depth, the resulting
  required ratio and the light entry area per required ratio as properties,
- the prisms (clear view and light incidence): the direction angles as
  properties and the extrusion length as a quantity,
- the sight slab (the used opening's planar clear view band): the extrusion
  length as a quantity, the height above floor and whether it provides an
  unobstructed planar clear view as properties.
"""

from __future__ import annotations

from typing import Any

from rcc4all_runner.nodes.light_exposure._models import (
    LightExposureOpening,
    LightExposurePrism,
)
from rcc4all_runner.util.ifc_export import (
    area_quantity,
    attach_properties,
    attach_quantities,
    boolean_property,
    length_property,
    length_quantity,
    ratio_property,
    real_property,
)

PROPERTY_SET = "ZDB_LightEntryData"
QUANTITY_SET = "ZDB_LightEntryQuantities"


def attach_area_data(
    new_model: Any, element: Any, opening: LightExposureOpening
) -> None:
    """Attach the ZDB property and quantity sets of a light entry area element."""
    attach_quantities(
        new_model,
        element,
        QUANTITY_SET,
        [
            area_quantity(new_model, "LightEntryArea", opening.exposed_area),
            area_quantity(new_model, "OriginalArea", opening.surface_area),
        ],
    )
    attach_properties(
        new_model,
        element,
        PROPERTY_SET,
        [
            length_property(
                new_model,
                "OverhangDistance",
                "Largest overhang distance of the surroundings of this light "
                "entry area",
                opening.overhang_distance,
            ),
            length_property(
                new_model,
                "RoomDepth",
                "Room depth in front of this light entry area",
                opening.room_depth,
            ),
            boolean_property(
                new_model,
                "UsedForCheck",
                "True when this light entry area's exposed area counted "
                "towards its room's check",
                opening.used_for_check,
            ),
            ratio_property(
                new_model,
                "LightEntryToFloorRatio",
                "Required ratio between light entry area and floor area if "
                "this window is used according to the surroundings outside "
                "the building and the room depth",
                opening.required_ratio,
            ),
            _level_table(new_model, opening),
        ],
    )


def attach_prism_data(
    new_model: Any,
    element: Any,
    prism: LightExposurePrism | None,
    horizontal_angle: float | None,
) -> None:
    """Attach the ZDB property and quantity sets of one prism element."""
    if prism is None:
        return
    attach_quantities(
        new_model,
        element,
        QUANTITY_SET,
        [length_quantity(new_model, "Length", prism.length)],
    )
    attach_properties(
        new_model,
        element,
        PROPERTY_SET,
        [
            real_property(
                new_model,
                "VerticalAngle",
                "Vertical angle of the prism direction in degrees",
                prism.vertical_angle,
            ),
            real_property(
                new_model,
                "HorizontalAngle",
                "Horizontal sweep angle of the prism direction in degrees",
                horizontal_angle,
            ),
        ],
    )


def attach_sight_slab_data(
    new_model: Any, element: Any, opening: LightExposureOpening
) -> None:
    """Attach the ZDB property and quantity sets of a sight slab element."""
    attach_quantities(
        new_model,
        element,
        QUANTITY_SET,
        [length_quantity(new_model, "Length", opening.planar_slab_length)],
    )
    attach_properties(
        new_model,
        element,
        PROPERTY_SET,
        [
            length_property(
                new_model,
                "HeightAboveFloor",
                "Height of this sight slab's band above the floor elevation",
                opening.planar_slab_height,
            ),
            boolean_property(
                new_model,
                "ProvidesClearView",
                "True when this sight slab's opening provides an unobstructed "
                "planar clear view",
                opening.planar_clear_view == "passed",
            ),
        ],
    )


def _level_table(new_model: Any, opening: LightExposureOpening) -> Any | None:
    """The light entry area per required ratio as an IfcPropertyTableValue.

    Every value in the dictionary is rounded to at most 4 decimals.
    """
    levels = opening.levels
    if not levels:
        return None
    defining = [
        new_model.createIfcPositiveRatioMeasure(round(level.required_ratio, 4))
        for level in levels
    ]
    defined = [new_model.createIfcAreaMeasure(round(level.area, 4)) for level in levels]
    return new_model.createIfcPropertyTableValue(
        "LightEntryAreaPerRequiredRatio",
        "Light entry area of this light entry area at each required ratio "
        "(defining values) according to the overhang",
        defining,
        defined,
        None,
        None,
    )


__all__ = [
    "PROPERTY_SET",
    "QUANTITY_SET",
    "attach_area_data",
    "attach_prism_data",
    "attach_sight_slab_data",
]
