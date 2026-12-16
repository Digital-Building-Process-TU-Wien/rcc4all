"""Wintergarden (glazed anteroom) handling for the light_exposure node.

A wintergarden is a space (or a room of merged spaces) the user flags through
the ``wintergarden_spaces`` input. It receives daylight only indirectly: an
opening between a normal room and the garden is a *connecting* opening. The
``opening_surface`` node emits one entry per side of a physical opening, both
sharing the same ``express_id`` and each carrying its own ``adjacent_space_ref``;
when one side is a wintergarden space and the other is not, every side of the
opening is connecting. A window **between two wintergardens** is also connecting
but fully obstructed in both directions: neither side is a light entry area, so
neither is usable for a garden's check and nothing is exported for it.

A connecting opening is credited to the inner room at one required-ratio level:
the standard (unobstructed) ratio plus the room-depth extra measured into that
room, with the full cap area and no slant/overhang analysis or prisms. The
garden-side entry is never usable for the garden room itself. The inner room is
first checked without the connecting opening (standard only); when that ratio
check fails it is re-checked with the connecting opening, and the room counts as
*connected* to the garden exactly when a connecting opening ends up in its used
set.

The garden rooms are checked deferred, after all normal rooms, using only the
garden's standard glazing — see ``_elements.build_elements``. A garden with a
connected room is checked against the combined footprint of the garden plus its
connected rooms, and its required ratio is raised by the combined depth that
comes from the connecting opening linking the two rooms, as the deepest pairwise
sum of the inner-room-side cast depth and the garden-side cast depth — a
deliberate deviation from the Java reference, which reports but does not raise on
that combined depth (documented in ``light_exposure.md``). Connecting openings
are used *last* in the inner room's greedy walk, so the garden is only combined
when the habitable room actually falls back on a connecting window; a garden no
room fell back on is still checked, but standalone with only its own floor area,
its own standard glazing and its own deciding depth.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import cast

from shapely.geometry.base import BaseGeometry

from rcc4all_runner.nodes.light_exposure._exposure import (
    AngleExposure,
    CapPlane,
    OpeningExposure,
)
from rcc4all_runner.nodes.light_exposure._ladder import level_for, room_depth_extra
from rcc4all_runner.nodes.light_exposure._models import (
    LightExposureOpening,
    LightExposureSettings,
)
from rcc4all_runner.nodes.light_exposure._roomcheck import (
    RoomOutcome,
    check_room,
    room_outcome,
)
from rcc4all_runner.nodes.light_exposure._rooms import Room
from rcc4all_runner.nodes.light_exposure._summary import Contribution
from rcc4all_runner.nodes.opening_surface.opening_surface import OpeningSurface
from rcc4all_runner.util.references import split_expr_key

_NODE = "light_exposure"


# --- input parsing and classification ------------------------------------------


def parse_wintergarden_spaces(refs: Sequence[str] | None) -> frozenset[str]:
    """Parse the wintergarden space input into a set of space references.

    ``None`` (the default) means the feature is entirely inactive and yields the
    empty set — behaviour identical to a run without the input. A bound list
    parses each reference; a malformed one (not ``<slug>:expr:<id>``) raises a
    node-scoped ``ValueError``.
    """
    if refs is None:
        return frozenset()
    parsed: set[str] = set()
    for ref in refs:
        if split_expr_key(ref) is None:
            raise ValueError(
                f"{_NODE} requires IFC space references ('<slug>:expr:<id>') "
                f"for wintergarden_spaces, got '{ref}'."
            )
        parsed.add(ref)
    return frozenset(parsed)


@dataclass(frozen=True)
class WintergardenTag:
    """The wintergarden classification of one opening entry."""

    connecting: bool
    # The garden space the opening links to; set on the inner-room side of a
    # normal↔garden link only. None on the garden side, on a garden↔garden link
    # and on standard openings.
    paired_garden_ref: str | None = None


def classify_openings(
    usable: Sequence[OpeningSurface],
    wintergarden_refs: frozenset[str],
) -> dict[tuple[str, str], WintergardenTag]:
    """Pair opening entries by ``express_id`` and flag connecting openings.

    Both side-entries of one physical opening share ``express_id``. A group with
    at least one garden-side and one non-garden-side entry is a connecting
    opening (every side connecting, credited to the inner room). A group with
    two or more garden sides and no normal side is a window between
    wintergardens — connecting but fully obstructed in both directions (every
    side carries ``connecting=True, paired_garden_ref=None``, so neither is a
    light entry area). Normal↔normal, a single garden side (the garden's
    exterior glazing), and broken pairs (a single surviving side, or sides
    dropped by the usable filter) stay standard.
    """
    groups: dict[str, list[OpeningSurface]] = {}
    for opening in usable:
        groups.setdefault(opening.express_id, []).append(opening)
    tags: dict[tuple[str, str], WintergardenTag] = {}
    for express_id, entries in groups.items():
        garden = [e for e in entries if e.adjacent_space_ref in wintergarden_refs]
        normal = [e for e in entries if e.adjacent_space_ref not in wintergarden_refs]
        if garden and normal:
            # The single garden member the opening links to; on the normal side
            # the opening is credited to its room (``paired_garden_ref`` points
            # back to the garden for the combined pass).
            garden_ref = garden[0].adjacent_space_ref
            for entry in normal:
                tags[(express_id, cast(str, entry.adjacent_space_ref))] = (
                    WintergardenTag(
                        connecting=True, paired_garden_ref=garden_ref
                    )
                )
            for entry in garden:
                tags[(express_id, cast(str, entry.adjacent_space_ref))] = (
                    WintergardenTag(connecting=True)
                )
        elif len(garden) >= 2:
            # A window between two wintergardens: a fully obstructed glazing
            # link in both directions. Neither side is a light entry area (its
            # incidence is blocked), so every side carries the not-a-light-entry
            # tag (``connecting=True``, ``paired_garden_ref=None``) and is never
            # usable for either garden's check.
            for entry in entries:
                tags[(express_id, cast(str, entry.adjacent_space_ref))] = (
                    WintergardenTag(connecting=True)
                )
        else:
            # Standard: normal↔normal, a garden's exterior glazing (a single
            # garden side with no second adjacent space) and broken/one-sided
            # pairs all keep the ordinary obstruction analysis.
            for entry in entries:
                tags[(express_id, cast(str, entry.adjacent_space_ref))] = (
                    WintergardenTag(connecting=False)
                )
    return tags


def is_wintergarden(
    room: Room, wintergarden_refs: frozenset[str]
) -> bool:
    """True when any of the room's member spaces is flagged as a wintergarden."""
    return any(ref in wintergarden_refs for ref in room.references)


def unmatched_wintergarden_refs(
    wintergarden_refs: frozenset[str],
    openings: Sequence[OpeningSurface],
) -> list[str]:
    """Bound wintergarden refs that are not an opening's adjacent space.

    A wintergarden must be among the spaces bound to ``opening_surface`` (the
    ``space_express_ids``), which the node sees as the ``adjacent_space_ref``
    of its input openings. A garden missing from that set can have no
    connecting opening and no deferred combined check, so the caller fails hard
    (Java's RE.ErrorWintergardens precheck style) instead of silently running
    without it.
    """
    adjacent = {
        opening.adjacent_space_ref
        for opening in openings
        if opening.adjacent_space_ref is not None
    }
    return sorted(ref for ref in wintergarden_refs if ref not in adjacent)


# --- connecting credit and combined geometry -----------------------------------


def connecting_exposure(
    settings: LightExposureSettings, plane: CapPlane, depth: float
) -> OpeningExposure:
    """The full-cap exposure a connecting opening is credited with.

    The single level is the standard (unobstructed) ratio plus the room-depth
    extra measured into the inner room; the exposed area is the whole cap and the
    sweep angle is 0 (straight on). No obstruction analysis, no prisms.
    """
    level = level_for(settings, 0.0, depth)
    return OpeningExposure(
        clear_area=plane.area,
        levels={
            level: AngleExposure(0.0, plane.area, 0.0, visible=plane.outline)
        },
        errors=[],
        clear_prism=None,
    )


def combined_footprint(rooms: Sequence[Room]) -> BaseGeometry | None:
    """The union of the rooms' footprints (best effort), or None.

    Mirrors the Java rule's best-effort ``MArea.add``: a room without a usable
    footprint is skipped, so the combined footprint can come up short; a run with
    no usable footprint yields ``None``.
    """
    from shapely.ops import unary_union as _union

    footprints = [
        room.footprint
        for room in rooms
        if room.footprint is not None and not room.footprint.is_empty
    ]
    if not footprints:
        return None
    unioned = footprints[0] if len(footprints) == 1 else _union(footprints)
    if unioned.is_empty:
        return None
    return unioned


def combined_floor_area(rooms: Sequence[Room]) -> float:
    """The area of the union of the rooms' footprints (best effort).

    Mirrors the Java rule's best-effort ``MArea.add``: a room without a usable
    footprint is skipped, so the combined area can come up short; a run with no
    usable footprint yields ``0.0``.
    """
    footprint = combined_footprint(rooms)
    return 0.0 if footprint is None else float(footprint.area)


def combined_depth_from_connections(
    garden_refs: frozenset[str],
    tags: dict[tuple[str, str], WintergardenTag],
    openings_by_ref: dict[tuple[str, str], LightExposureOpening],
    connections: Sequence[tuple[str, str, float]],
) -> float:
    """Combined depth of a wintergarden from its used connecting openings.

    Per user decision the combined depth is ``deepest connection``: the max over
    the used connecting openings that link a habitable room to this garden of
    ``(inner_side_depth + garden_side_depth)`` — ``inner_side_depth`` being the
    cast into the habitable room's footprint (the connecting contribution's own
    depth) and ``garden_side_depth`` the paired garden-side entry's cast into
    the garden footprint. Each connection is ``(opening reference, inner-space
    reference, inner-side depth)``; a connection pairing to a *different* garden
    is ignored. Returns ``0.0`` when no connection pairs to this garden.
    """
    garden_members = set(garden_refs)
    depths: list[float] = []
    for reference, space_ref, inner_depth in connections:
        tag = tags.get((reference, space_ref))
        paired_garden = tag.paired_garden_ref if tag is not None else None
        if paired_garden not in garden_members:
            continue
        garden_side = openings_by_ref.get((reference, paired_garden))
        if garden_side is None or garden_side.room_depth is None:
            continue
        depths.append(inner_depth + garden_side.room_depth)
    return max(depths) if depths else 0.0


def relevel_for_depth(
    contribution: Contribution,
    settings: LightExposureSettings,
    combined_depth: float,
) -> Contribution:
    """A copy of ``contribution`` whose levels use ``combined_depth``.

    Every level ``L`` of the contribution's exposure was
    ``overhang_ladder + room_depth_extra(own_depth)``; the combined garden pass
    re-bases the depth extra onto the combined depth. The shift is uniform per
    level because the overhang ladder part is unchanged.
    """
    delta = room_depth_extra(settings, combined_depth) - room_depth_extra(
        settings, contribution.depth
    )
    if abs(delta) <= 1e-12:
        return contribution
    exposure = contribution.exposure
    releveled = OpeningExposure(
        clear_area=exposure.clear_area,
        levels={level + delta: entry for level, entry in exposure.levels.items()},
        errors=exposure.errors,
        clear_prism=exposure.clear_prism,
    )
    return replace(
        contribution, exposure=releveled, best_level=contribution.best_level + delta
    )


# --- two-attempt inner-room check ---------------------------------------------


def check_with_connecting(
    standard: Sequence[Contribution],
    all_contribs: Sequence[Contribution],
    floor_area: float,
    planar_required: int,
    evaluate_standard: Callable[[int, float], str] | None,
    evaluate_all: Callable[[int, float], str] | None,
) -> tuple[RoomOutcome, bool, Sequence[Contribution]]:
    """The two-attempt room check (Java's ``calculateLightEntryAreaRatioOfRoom``).

    Attempt 0 uses only the standard (non-connecting) contributions. When its
    ratio check passes nothing further runs and the room is not connected.
    Otherwise attempt 1 re-runs with the connecting contributions, which can
    rescue the ratio; the room is connected exactly when a connecting
    contribution is in its final used set (even if the room still fails).
    """
    connecting_indices = {
        index
        for index, contribution in enumerate(all_contribs)
        if contribution.connecting
    }
    base_passed = check_room(standard, floor_area).passed
    if base_passed or not connecting_indices:
        return (
            room_outcome(standard, floor_area, planar_required, evaluate_standard),
            False,
            standard,
        )
    outcome = room_outcome(
        all_contribs,
        floor_area,
        planar_required,
        evaluate_all,
        escalation_exclude=frozenset(connecting_indices),
    )
    used_connecting = any(
        all_contribs[used.index].connecting for used in outcome.check.used
    )
    return outcome, used_connecting, all_contribs


__all__ = [
    "WintergardenTag",
    "check_with_connecting",
    "classify_openings",
    "combined_depth_from_connections",
    "combined_floor_area",
    "connecting_exposure",
    "is_wintergarden",
    "parse_wintergarden_spaces",
    "relevel_for_depth",
    "unmatched_wintergarden_refs",
]
