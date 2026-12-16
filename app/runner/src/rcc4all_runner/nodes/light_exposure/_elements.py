"""Per-room check and harmonized element assembly for the light_exposure node.

Normal rooms are checked with the two-attempt connecting logic
(:func:`_wintergarden.check_with_connecting`); wintergardens — rooms flagged
through ``wintergarden_spaces`` — are checked deferred, after all normal rooms.
A garden with a connected room (one that fell back on a connecting opening to
it) is checked against the combined footprint of the garden plus those rooms,
using only the garden's standard glazing re-based onto the deepest connecting
depth. A garden with no connected room is still checked, but standalone with
only its own floor area, its own standard glazing and its own deciding depth.
The harmonized ``LightExposureSpace`` elements are built here so the main module
and the wintergarden helper stay within the per-file line cap.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

import trimesh

from rcc4all_runner.nodes.base import ExecutionContext
from rcc4all_runner.nodes.bcf_output.harmonized import HarmonizedCheckResult
from rcc4all_runner.nodes.light_exposure._exposure import (
    direction_for_angle,
    prism_for_angle,
)
from rcc4all_runner.nodes.light_exposure._export_geometry import exposed_mesh
from rcc4all_runner.nodes.light_exposure._ladder import LEVEL_EPSILON
from rcc4all_runner.nodes.light_exposure._models import (
    LightExposureOpening,
    LightExposurePrism,
    LightExposureSettings,
    LightExposureSpace,
)
from rcc4all_runner.nodes.light_exposure._planar import FloorResolver, opening_evaluator
from rcc4all_runner.nodes.light_exposure._roomcheck import (
    RoomOutcome,
    UsedOpening,
    room_outcome,
)
from rcc4all_runner.nodes.light_exposure._rooms import Room, SpaceEntry
from rcc4all_runner.nodes.light_exposure._summary import (
    SHAPE_CHECK_KEY,
    SHAPE_CHECK_PARAMETER,
    Contribution,
    _missing,
    _shape_data,
    deciding_depth,
    elevation,
    space_name,
)
from rcc4all_runner.nodes.light_exposure._wintergarden import (
    WintergardenTag,
    check_with_connecting,
    combined_depth_from_connections,
    combined_floor_area,
    combined_footprint,
    is_wintergarden,
    relevel_for_depth,
)

CHECK_KEY = "light_exposure_ratio"
CHECK_PARAMETER = "light exposure area ratio"
PLANAR_CHECK_KEY = "planar_clear_view"
PLANAR_CHECK_PARAMETER = "planar clear view windows"
# Per-room value entries carried in the harmonized ``checks`` list. These are
# informational (never a failing check) and carry the room's quantity data so
# the ``light_exposure_ifc_generator`` can read it from the same aligned shape
# the ``bcf_output`` node consumes — no separate flat fields on the element.
FLOOR_AREA_KEY = "floor_area"
EXPOSED_AREA_KEY = "exposed_area"
ROOM_DEPTH_KEY = "room_depth"
MAX_ROOM_DISTANCE_KEY = "max_room_distance"
SPACE_NAMES_KEY = "space_names"
IS_WINTERGARDEN_KEY = "is_wintergarden"
CONNECTED_SPACE_REFS_KEY = "connected_space_refs"
_NAME_SEPARATOR = "; "


@dataclass
class BuildContext:
    """Everything the room-check / element-assembly phase needs."""

    settings: LightExposureSettings
    context: ExecutionContext
    rooms: list[Room]
    contributions: dict[str, list[Contribution]]
    spaces: dict[str, SpaceEntry]
    openings_by_ref: dict[tuple[str, str], LightExposureOpening]
    tags: dict[tuple[str, str], WintergardenTag]
    floor_resolver: FloorResolver
    add_error: Callable[[str, str], None]
    cache_geometry: Callable[
        [ExecutionContext, trimesh.Trimesh | None, str], str | None
    ]
    wintergarden_refs: frozenset[str]


@dataclass
class ElementOutput:
    """The per-room result pieces assembled by :func:`build_elements`."""

    elements: list[LightExposureSpace]
    passed_ids: list[str]
    failed_ids: list[str]
    planar_passed: int
    planar_failed: int


@dataclass
class RoomRecord:
    """A processed non-garden room, for the garden combined pass."""

    room: Room
    connected_garden_refs: frozenset[str]
    # The room's used connecting contributions (inner-room side of a
    # normal↔garden link) — the source of each connection's combined depth.
    used_connecting: tuple[Contribution, ...]


def _join_names(names: Sequence[str]) -> str:
    """Join a room's names/references into one check value (``"; "``-separated)."""
    return _NAME_SEPARATOR.join(names)


def _value_check(
    key: str,
    parameter: str,
    value: str | float | int | bool | None,
    unit: str = "",
) -> HarmonizedCheckResult:
    """One informational per-room value entry (never a failing check)."""
    return HarmonizedCheckResult(
        key=key,
        check_parameter=parameter,
        actual_value=value,
        unit=unit,
        missing=value is None,
        passed=True,
    )


def _room_checks(
    ratio_check: HarmonizedCheckResult,
    planar: HarmonizedCheckResult | None,
    shape: HarmonizedCheckResult | None,
    *,
    floor_area: float | None,
    exposed_area: float | None,
    room_depth: float | None,
    max_room_distance: float | None,
    space_names: Sequence[str],
    is_wintergarden: bool | None = None,
    connected_space_refs: Sequence[str] = (),
) -> list[HarmonizedCheckResult]:
    """The full harmonized checks list of one room.

    The ratio / planar / shape checks carry the pass/fail outcome; the value
    entries carry the room's quantities (informational, ``passed=True``) so the
    IFC generator can read them from the same aligned, ground-truth shape.
    """
    checks: list[HarmonizedCheckResult] = [ratio_check]
    if planar is not None:
        checks.append(planar)
    if shape is not None:
        checks.append(shape)
    checks.append(_value_check(FLOOR_AREA_KEY, "room floor area", floor_area, "m²"))
    checks.append(
        _value_check(EXPOSED_AREA_KEY, "light exposed area", exposed_area, "m²")
    )
    checks.append(_value_check(ROOM_DEPTH_KEY, "deciding room depth", room_depth, "m"))
    checks.append(
        _value_check(
            MAX_ROOM_DISTANCE_KEY,
            "max room distance (a/c c value)",
            max_room_distance,
            "m",
        )
    )
    checks.append(
        _value_check(SPACE_NAMES_KEY, "space names", _join_names(space_names))
    )
    if is_wintergarden is not None:
        checks.append(
            _value_check(IS_WINTERGARDEN_KEY, "wintergarden", is_wintergarden)
        )
    checks.append(
        _value_check(
            CONNECTED_SPACE_REFS_KEY,
            "connected spaces",
            _join_names(connected_space_refs),
        )
    )
    return checks


def _invalid_room(
    room: Room,
    names: Sequence[str],
    settings: LightExposureSettings,
    floor_area: float,
    room_depth: float | None,
    is_wintergarden: bool = False,
) -> LightExposureSpace:
    """A failed element for a room that cannot be properly checked."""
    return LightExposureSpace(
        express_ids=list(room.references),
        class_name="IFCSPACE",
        failed=True,
        checks=_room_checks(
            _missing(CHECK_KEY, CHECK_PARAMETER, "%"),
            _missing(PLANAR_CHECK_KEY, PLANAR_CHECK_PARAMETER)
            if settings.planar_clear_view_enabled
            else None,
            _missing(SHAPE_CHECK_KEY, SHAPE_CHECK_PARAMETER)
            if settings.room_shape_coefficient_enabled
            else None,
            floor_area=floor_area,
            exposed_area=None,
            room_depth=room_depth,
            max_room_distance=None,
            space_names=names,
            is_wintergarden=is_wintergarden,
        ),
    )


def _planar_check(
    outcome: RoomOutcome,
    planar_enabled: bool,
) -> HarmonizedCheckResult | None:
    """The planar check result for one room, or None when disabled."""
    if not planar_enabled:
        return None
    return HarmonizedCheckResult(
        key=PLANAR_CHECK_KEY,
        check_parameter=PLANAR_CHECK_PARAMETER,
        expected_value=outcome.planar_required,
        actual_value=outcome.planar_passed,
        passed=not outcome.planar_failed,
    )


def _mark_used(
    used_entries: Sequence[Contribution],
    openings_by_ref: dict[tuple[str, str], LightExposureOpening],
) -> None:
    """Flag the used openings on their result entries (for reporting)."""
    for contribution in used_entries:
        entry = openings_by_ref.get((contribution.reference, contribution.space_ref))
        if entry is not None:
            entry.used_for_check = True


def _reauthor_used_exposure(
    opening: LightExposureOpening,
    contribution: Contribution,
    used_level: float,
    build: BuildContext,
) -> None:
    """Re-author a used opening's reported exposure at the level its room used.

    Openings are authored (reported scalars and their export meshes) at the best
    required-ratio level, but the sight slab is sliced from the level the room's
    check credited. A used opening whose room credited a lower level reported an
    ExposedArea and light prism from a *different* (best) exposure configuration
    than the slab; re-author the reported values and re-cache the exposed area
    and light-incidence prism at the used level so the exported objects all agree
    (user decision: a used opening exports its *used* exposure, which is exactly
    the polygon its sight slab is sliced from). Connects carry no prisms, and
    unused openings keep the best level untouched.
    """
    if contribution.connecting:
        return
    entry = contribution.exposure.levels.get(used_level)
    if entry is None:
        return
    opening.exposed_area = entry.visible_area
    opening.best_angle = round(entry.angle, 2)
    opening.overhang_distance = entry.overhang
    opening.required_ratio = used_level
    if abs(used_level - contribution.best_level) <= LEVEL_EPSILON:
        # The opening is already authored at the level its room used.
        return
    plane = contribution.plane
    if plane is None:
        return
    try:
        opening.exposed_geometry_key = build.cache_geometry(
            build.context,
            exposed_mesh(plane, entry.visible),
            f"light_exposure_{contribution.reference}_"
            f"{contribution.space_ref}_used_exposed",
        )
        opening.light_prism_key = build.cache_geometry(
            build.context,
            prism_for_angle(plane, build.settings, entry.angle),
            f"light_exposure_{contribution.reference}_"
            f"{contribution.space_ref}_used_light_prism",
        )
        opening.light_prism = LightExposurePrism(
            vertical_angle=elevation(
                direction_for_angle(plane, build.settings, entry.angle)
            ),
            length=build.settings.light_incidence_distance,
        )
    except Exception as exc:
        build.add_error(
            contribution.reference,
            f"used-level exposure export failed ({type(exc).__name__})",
        )


def _reauthor_used(
    used_contribs: Sequence[Contribution],
    used: Sequence[UsedOpening],
    build: BuildContext,
) -> None:
    """Re-author every used opening's reported exposure at its used level."""
    for used_opening in used:
        contribution = used_contribs[used_opening.index]
        opening = build.openings_by_ref.get(
            (contribution.reference, contribution.space_ref)
        )
        if opening is not None:
            _reauthor_used_exposure(
                opening, contribution, used_opening.level, build
            )


def build_elements(build: BuildContext) -> ElementOutput:
    """The per-room check and element assembly, normal rooms then gardens.

    Normal rooms are checked with the two-attempt connecting logic; gardens are
    checked deferred. A garden with a connected room is checked against the
    combined footprint of itself plus the rooms that used a connecting opening
    to it. A garden with no connected room is checked standalone with only its
    own quantities (floor area, standard glazing, deciding depth).
    """
    settings = build.settings
    elements: list[LightExposureSpace] = []
    passed_ids: list[str] = []
    failed_ids: list[str] = []
    planar_passed = 0
    planar_failed = 0
    records: list[RoomRecord] = []
    planar_required = (
        settings.planar_min_passed_windows if settings.planar_clear_view_enabled else 0
    )

    for room in build.rooms:
        if is_wintergarden(room, build.wintergarden_refs):
            continue  # deferred garden pass below
        room_entries = [
            contribution
            for reference in room.references
            for contribution in build.contributions.get(reference, [])
        ]
        if not room_entries:
            continue
        names = [space_name(build.context, reference) for reference in room.references]
        for space in room.spaces:
            if space.footprint is None:
                build.add_error(space.reference, "space footprint not determinable")

        if not room.complete or room.floor_area <= 0.0:
            if settings.planar_clear_view_enabled:
                planar_failed += 1
            elements.append(
                _invalid_room(
                    room,
                    names,
                    settings,
                    room.floor_area,
                    deciding_depth([], room_entries),
                )
            )
            failed_ids.extend(room.references)
            continue

        standard = [c for c in room_entries if not c.connecting]
        evaluate_standard = (
            opening_evaluator(
                settings,
                build.context,
                build.floor_resolver,
                build.spaces,
                build.openings_by_ref,
                standard,
                build.add_error,
                build.cache_geometry,
            )
            if settings.planar_clear_view_enabled
            else None
        )
        evaluate_all = (
            opening_evaluator(
                settings,
                build.context,
                build.floor_resolver,
                build.spaces,
                build.openings_by_ref,
                room_entries,
                build.add_error,
                build.cache_geometry,
            )
            if settings.planar_clear_view_enabled
            else None
        )
        outcome, _connected, used_contribs = check_with_connecting(
            standard,
            room_entries,
            room.floor_area,
            planar_required,
            evaluate_standard,
            evaluate_all,
        )
        check = outcome.check
        used_entries = [used_contribs[used.index] for used in check.used]
        _mark_used(used_entries, build.openings_by_ref)
        _reauthor_used(used_contribs, check.used, build)
        connected_garden_refs = frozenset(
            build.tags[(contribution.reference, contribution.space_ref)].paired_garden_ref
            for contribution in used_entries
            if contribution.connecting
        )
        connected_garden_refs = frozenset(
            ref for ref in connected_garden_refs if ref is not None
        )
        planar = _planar_check(outcome, settings.planar_clear_view_enabled)
        if settings.planar_clear_view_enabled:
            if outcome.planar_failed:
                planar_failed += 1
            else:
                planar_passed += 1
        depth = deciding_depth(used_entries, room_entries)
        room_failed = not check.passed or outcome.planar_failed
        shape = _shape_data(settings, depth, room.footprint)
        room_failed = room_failed or shape.failed
        elements.append(
            LightExposureSpace(
                express_ids=list(room.references),
                class_name="IFCSPACE",
                failed=room_failed,
                checks=_room_checks(
                    HarmonizedCheckResult(
                        key=CHECK_KEY,
                        check_parameter=CHECK_PARAMETER,
                        expected_value=check.level,
                        actual_value=check.ratio,
                        unit="%",
                        passed=check.passed,
                    ),
                    planar,
                    shape.check if settings.room_shape_coefficient_enabled else None,
                    floor_area=room.floor_area,
                    exposed_area=check.exposed_area,
                    room_depth=depth,
                    max_room_distance=shape.max_distance,
                    space_names=names,
                    is_wintergarden=False,
                ),
            )
        )
        (passed_ids if not room_failed else failed_ids).extend(room.references)
        records.append(
            RoomRecord(
                room=room,
                connected_garden_refs=connected_garden_refs,
                used_connecting=tuple(
                    contribution
                    for contribution in used_entries
                    if contribution.connecting
                ),
            )
        )

    # Deferred garden pass — combined when at least one habitable room used a
    # connecting opening to the garden, standalone otherwise.
    for garden in build.rooms:
        if not is_wintergarden(garden, build.wintergarden_refs):
            continue
        garden_members = set(garden.references)
        connected = [
            record
            for record in records
            if record.connected_garden_refs & garden_members
        ]
        # The garden is really used as a wintergarden only when a habitable room
        # fell back on a connecting opening in front of it (a used light entry
        # area of another room); a standalone garden is not.
        is_wintergarden_in_use = bool(connected)
        garden_entries = [
            contribution
            for reference in garden.references
            for contribution in build.contributions.get(reference, [])
        ]
        # Only the garden's own standard glazing counts toward its check:
        # connecting entries (a normal↔garden link's garden side, or either
        # side of a garden↔garden link) produce no contribution here.
        standard = [c for c in garden_entries if not c.connecting]
        names = [space_name(build.context, reference) for reference in garden.references]
        for space in garden.spaces:
            if space.footprint is None:
                build.add_error(space.reference, "space footprint not determinable")

        if connected:
            # Combined check: the garden plus every room that used a connecting
            # opening, over the garden's standard glazing re-based onto the
            # deepest connecting depth.
            floor_area = combined_floor_area(
                [garden, *(record.room for record in connected)]
            )
            if floor_area <= 0.0:
                if settings.planar_clear_view_enabled:
                    planar_failed += 1
                elements.append(
                    _invalid_room(
                        garden,
                        names,
                        settings,
                        0.0,
                        None,
                        is_wintergarden=is_wintergarden_in_use,
                    )
                )
                failed_ids.extend(garden.references)
                continue

            combined_depth = combined_depth_from_connections(
                frozenset(garden.references),
                build.tags,
                build.openings_by_ref,
                [
                    (contribution.reference, contribution.space_ref, contribution.depth)
                    for record in connected
                    for contribution in record.used_connecting
                ],
            )
            contributions = [
                relevel_for_depth(c, settings, combined_depth) for c in standard
            ]
            connected_space_refs = [
                space.reference
                for record in connected
                for space in record.room.spaces
            ]
            shape_geometry = combined_footprint(
                [garden, *(record.room for record in connected)]
            )
        else:
            # Standalone check: when no habitable room fell back on a connecting
            # window to the garden it is still checked, but with only its own
            # quantities — its own floor area, its own standard glazing (no
            # re-base onto a combined depth) and its own deciding depth.
            if not garden.complete or garden.floor_area <= 0.0:
                if settings.planar_clear_view_enabled:
                    planar_failed += 1
                elements.append(
                    _invalid_room(
                        garden,
                        names,
                        settings,
                        garden.floor_area,
                        deciding_depth([], standard),
                        is_wintergarden=is_wintergarden_in_use,
                    )
                )
                failed_ids.extend(garden.references)
                continue
            floor_area = garden.floor_area
            contributions = standard
            combined_depth = None
            connected_space_refs = []
            shape_geometry = garden.footprint

        evaluate = (
            opening_evaluator(
                settings,
                build.context,
                build.floor_resolver,
                build.spaces,
                build.openings_by_ref,
                contributions,
                build.add_error,
                build.cache_geometry,
            )
            if settings.planar_clear_view_enabled
            else None
        )
        outcome = room_outcome(
            contributions,
            floor_area,
            planar_required,
            evaluate,
        )
        check = outcome.check
        used_entries = [contributions[used.index] for used in check.used]
        _mark_used(used_entries, build.openings_by_ref)
        _reauthor_used(contributions, check.used, build)
        planar = _planar_check(outcome, settings.planar_clear_view_enabled)
        if settings.planar_clear_view_enabled:
            if outcome.planar_failed:
                planar_failed += 1
            else:
                planar_passed += 1
        room_depth = (
            combined_depth
            if combined_depth is not None
            else deciding_depth(used_entries, standard)
        )
        room_failed = not check.passed or outcome.planar_failed
        shape = _shape_data(settings, room_depth, shape_geometry)
        room_failed = room_failed or shape.failed
        elements.append(
            LightExposureSpace(
                express_ids=list(garden.references),
                class_name="IFCSPACE",
                failed=room_failed,
                checks=_room_checks(
                    HarmonizedCheckResult(
                        key=CHECK_KEY,
                        check_parameter=CHECK_PARAMETER,
                        expected_value=check.level,
                        actual_value=check.ratio,
                        unit="%",
                        passed=check.passed,
                    ),
                    planar,
                    shape.check if settings.room_shape_coefficient_enabled else None,
                    floor_area=floor_area,
                    exposed_area=check.exposed_area,
                    room_depth=room_depth,
                    max_room_distance=shape.max_distance,
                    space_names=names,
                    is_wintergarden=is_wintergarden_in_use,
                    connected_space_refs=connected_space_refs,
                ),
            )
        )
        (passed_ids if not room_failed else failed_ids).extend(garden.references)

    return ElementOutput(
        elements=elements,
        passed_ids=passed_ids,
        failed_ids=failed_ids,
        planar_passed=planar_passed,
        planar_failed=planar_failed,
    )


__all__ = ["BuildContext", "ElementOutput", "build_elements"]
