"""Required-ratio ladders: overhang stages and room-depth extra.

Mirrors the Java reference rule's ``calculateRequiredRatioFromOverhang``
(Apache Commons ``Precision.round(value, 2)`` — half-up — and step counting
with ``Precision.round(exceeded / extra, 0, 0)`` — rounding away from zero,
i.e. per *started* extra step) and ``LightEntryObject
.calculateExtraRequiredRatioFromInside`` (the ``floor(depth - limit + 0.9999)``
binning, unrounded). Levels are the sums ``overhang_ladder + depth_extra``.
Both ladders can be switched off; the standard ratio then applies alone.
"""

from __future__ import annotations

import math
from decimal import ROUND_HALF_UP, Decimal

from rcc4all_runner.nodes.light_exposure._models import LightExposureSettings

# Tolerance for comparing/collecting distinct required-ratio levels.
LEVEL_EPSILON = 1e-9

_TWO_PLACES = Decimal("0.01")


def _round_half_up_2(value: float) -> float:
    """Round to 2 decimals half-up, like the Java rule's ``Precision.round``.

    ``repr`` mirrors Java's ``Double.toString`` basis of the BigDecimal
    rounding: 0.125 rounds to 0.13 (Python's built-in rounds to 0.12).
    """
    return float(Decimal(repr(value)).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP))


def required_ratio_from_overhang(
    settings: LightExposureSettings, overhang_distance: float
) -> float:
    """Required outside ratio from the overhang distance, rounded to 2 decimals.

    Standard ratio up to bound 1; 'Overhang ratio 2' above it; beyond bound 2
    one 'overhang extra ratio' per started 'overhang extra distance' step.
    The standard ratio alone when the overhang bonus is disabled.
    """
    required_ratio = settings.required_ratio
    if settings.overhang_bonus_enabled:
        if overhang_distance > settings.overhang_bound1:
            required_ratio = settings.overhang_ratio2
        if overhang_distance > settings.overhang_bound2:
            exceeded = overhang_distance - settings.overhang_bound2
            steps = math.ceil(exceeded / settings.overhang_extra_distance)
            required_ratio = (
                settings.overhang_ratio2 + steps * settings.overhang_extra_ratio
            )
    return _round_half_up_2(required_ratio)


def room_depth_extra(settings: LightExposureSettings, room_depth: float) -> float:
    """Extra required ratio from the room depth (unrounded, like the Java rule).

    One 'room depth extra ratio' per started 'room depth interval' of depth
    beyond the limit (the Java rule's ``floor(depth - limit + 0.9999)``
    binning: any positive remainder starts the next interval). Zero when the
    room-depth increase is disabled.
    """
    if not settings.room_depth_increase_enabled:
        return 0.0
    if room_depth <= settings.room_depth_limit:
        return 0.0
    steps = math.floor(room_depth - settings.room_depth_limit + 0.9999)
    return steps / settings.room_depth_interval * settings.room_depth_extra_ratio


def level_for(
    settings: LightExposureSettings, overhang_distance: float, room_depth: float
) -> float:
    """The full required-ratio level for one opening at one sweep angle."""
    return required_ratio_from_overhang(settings, overhang_distance) + room_depth_extra(
        settings, room_depth
    )


__all__ = [
    "LEVEL_EPSILON",
    "level_for",
    "required_ratio_from_overhang",
    "room_depth_extra",
]
