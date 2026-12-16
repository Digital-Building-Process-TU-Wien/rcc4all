"""Result-summary helpers for the light_exposure node.

The per-opening export facts (prism direction elevations), the room space-name
resolution, the extended per-opening contribution record and the deciding room
depth live here so the main module stays within the per-file line cap.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import numpy as np
from shapely.geometry.base import BaseGeometry

from rcc4all_runner.nodes.base import ExecutionContext
from rcc4all_runner.nodes.bcf_output.harmonized import HarmonizedCheckResult
from rcc4all_runner.nodes.light_exposure._exposure import (
    CapPlane,
    Obstacle,
    OpeningExposure,
)
from rcc4all_runner.nodes.light_exposure._rooms import max_distance_inside_area
from rcc4all_runner.nodes.light_exposure._settings import LightExposureSettings
from rcc4all_runner.util.references import split_expr_key

if TYPE_CHECKING:
    import numpy.typing as npt


@dataclass(frozen=True)
class Contribution:
    """One opening's contribution to its room check.

    The planar fields (plane, obstacles, cap outline, space reference) carry
    everything the planar clear view check needs; they default so summary-only
    uses (deciding depth tests) can build bare records.
    """

    reference: str  # qualified express id of the opening
    exposure: OpeningExposure
    depth: float  # room depth in front of the opening, in metres
    best_level: float  # required-ratio level of the opening's best angle
    plane: CapPlane | None = None
    obstacles: tuple[Obstacle, ...] = ()
    window_xy: BaseGeometry | None = None  # cap XY footprint (world)
    space_ref: str = ""  # qualified reference of the adjacent space
    connecting: bool = False  # links an inner room to a wintergarden


def elevation(direction: npt.NDArray[np.float64]) -> float:
    """Elevation of a unit direction above the global XY plane, in degrees."""
    z = max(-1.0, min(1.0, float(direction[2])))
    return round(float(np.degrees(np.arcsin(z))), 2)


def space_name(context: ExecutionContext, reference: str) -> str:
    """The referenced space's Name, or the reference itself when unresolvable."""
    parsed = split_expr_key(reference)
    if parsed is None:
        return reference
    try:
        entity = context.resolve_model(parsed[0]).by_id(parsed[1])
    except Exception:
        return reference
    name = getattr(entity, "Name", None)
    return str(name) if name else reference


def deciding_depth(
    used: Sequence[Contribution], contributions: Sequence[Contribution]
) -> float | None:
    """Room depth of the greedily kept used openings (their maximum).

    Every opening the check keeps (``used``) is genuinely part of the room's
    light-measuring set, so the room depth is the largest depth among them —
    the deepest cast into the room footprint. Without a used set (floor area
    not determinable) the largest depth among the contributions wins.
    """
    if used:
        return max(entry.depth for entry in used)
    if not contributions:
        return None
    return max(entry.depth for entry in contributions)


SHAPE_CHECK_KEY = "room_shape_coefficient"
SHAPE_CHECK_PARAMETER = "room shape coefficient"


def _missing(key: str, parameter: str, unit: str = "") -> HarmonizedCheckResult:
    return HarmonizedCheckResult(
        key=key, check_parameter=parameter, unit=unit, missing=True, passed=False
    )


@dataclass
class _ShapeData:
    """One room's room shape coefficient (a/c) result."""

    check: HarmonizedCheckResult
    coefficient: float | None  # numeric a/c; None while disabled or missing
    max_distance: float | None  # the c value; None while disabled or unusable
    passed: bool | None  # None while disabled or missing

    @property
    def failed(self) -> bool:
        return self.coefficient is not None and not self.check.passed


def _shape_data(
    settings: LightExposureSettings,
    depth: float | None,
    footprint: BaseGeometry | None,
) -> _ShapeData:
    """The a/c room shape coefficient result, or the disabled/missing empty.

    The coefficient is the room depth (``a``) over the maximum vertex-to-vertex
    distance of the footprint (``c``). When either cannot be measured the check is
    reported missing (the room already fails on the ratio). The Java rule's
    ``DEPTH_MISS`` (100 m) fallback cast yields a coefficient of at least 1, so an
    immeasurable cast passes rather than falsely flagging an irregular shape.
    """
    if not settings.room_shape_coefficient_enabled:
        return _ShapeData(
            _missing(SHAPE_CHECK_KEY, SHAPE_CHECK_PARAMETER), None, None, None
        )
    max_distance = max_distance_inside_area(footprint)
    if depth is None or max_distance <= 0.0:
        return _ShapeData(
            _missing(SHAPE_CHECK_KEY, SHAPE_CHECK_PARAMETER), None, None, None
        )
    coefficient = depth / max_distance
    check = HarmonizedCheckResult(
        key=SHAPE_CHECK_KEY,
        check_parameter=SHAPE_CHECK_PARAMETER,
        expected_value=settings.room_shape_coefficient,
        actual_value=coefficient,
        passed=coefficient >= settings.room_shape_coefficient,
    )
    return _ShapeData(check, coefficient, max_distance, check.passed)


def building_ids(
    context: ExecutionContext, references: Sequence[str]
) -> dict[str, str | None]:
    """Map qualified references to their IfcBuilding GlobalId.

    None when the reference is not an element reference or its building
    cannot be resolved (the caller treats unresolvable as same building).
    """
    result: dict[str, str | None] = {}
    for reference in references:
        parsed = split_expr_key(reference)
        result[reference] = (
            _building_id(context, parsed[0], parsed[1]) if parsed is not None else None
        )
    return result


def _building_id(context: ExecutionContext, slug: str, express_id: int) -> str | None:
    """Walk up the spatial structure (containment, then decomposition) to a building."""
    try:
        model = context.resolve_model(slug)
        element = model.by_id(express_id)
    except Exception:
        return None
    node: Any = None
    for rel in getattr(element, "ContainedInStructure", ()) or ():
        node = getattr(rel, "RelatingStructure", None)
        if node is not None:
            break
    if node is None:
        node = element
    try:
        while node is not None and not node.is_a("IfcBuilding"):
            decomposes = getattr(node, "Decomposes", ()) or ()
            if not decomposes:
                return None
            node = getattr(decomposes[0], "RelatingObject", None)
        global_id = getattr(node, "GlobalId", None) if node is not None else None
        return str(global_id) if global_id else None
    except Exception:
        return None


__all__ = [
    "SHAPE_CHECK_KEY",
    "SHAPE_CHECK_PARAMETER",
    "Contribution",
    "building_ids",
    "deciding_depth",
    "elevation",
    "space_name",
]
