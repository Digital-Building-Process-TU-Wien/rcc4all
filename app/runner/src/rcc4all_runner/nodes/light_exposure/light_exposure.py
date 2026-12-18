"""Light exposure check (OIB-RL-3 style Tageslicht) on opening surfaces.

Consumes the ``opening_surface`` node's cap outputs: for each opening the
cap's light-exposed area is the cap outline minus the projected shadows of
the bound obstacles under the straight clear view and the swept angled light
incidence; per space (rooms of merged spaces) the used openings' exposed
areas are accumulated greedily until the required-ratio level is reached.
The required ratio rises with the overhang distance in front of the opening
(the bound overhang obstacles only) and the room's depth. Optionally a planar
clear view check (OIB 3.9.1.1 at a specific height) runs per room: sight
bands sliced from the used openings' exposed areas are extruded outward and
tested for obstructions, escalating to unused openings while the room falls
short of the required number of unobstructed windows.

A trade ``wintergarden_spaces`` input flags glazed anterooms: an opening
between an inner room and a garden is a connecting opening credited to the
inner room with its full cap area (standard ratio + room-depth extra), and
the garden is checked deferred against the combined footprint of itself plus
the rooms that used such an opening (see ``_wintergarden``). Only the inner
room's side is a light entry area — the garden-side entry carries no exposure
and no geometry, and is excluded from every check. A window between two
wintergardens is fully obstructed in both directions: neither side is a light
entry area, so neither is usable and nothing is exported for it.
"""

from __future__ import annotations

from typing import cast

import numpy as np
import trimesh

from rcc4all_runner.nodes.base import ExecutionContext, node
from rcc4all_runner.nodes.light_exposure._elements import BuildContext, build_elements
from rcc4all_runner.nodes.light_exposure._export_geometry import exposed_mesh
from rcc4all_runner.nodes.light_exposure._exposure import (
    ExposureError,
    Obstacle,
    cap_plane,
    direction_for_angle,
    opening_exposure,
    prism_for_angle,
)
from rcc4all_runner.nodes.light_exposure._models import (
    LightExposureError,
    LightExposureInputs,
    LightExposureLevel,
    LightExposureOpening,
    LightExposurePrism,
    LightExposureResult,
    LightExposureSettings,
)
from rcc4all_runner.nodes.light_exposure._planar import FloorResolver, window_outline
from rcc4all_runner.nodes.light_exposure._rooms import (
    Room,
    SpaceEntry,
    merge_rooms,
    room_depth,
)
from rcc4all_runner.nodes.light_exposure._summary import (
    Contribution,
    building_ids,
    elevation,
)
from rcc4all_runner.nodes.light_exposure._wintergarden import (
    classify_openings,
    connecting_exposure,
    parse_wintergarden_spaces,
    unmatched_wintergarden_refs,
)
from rcc4all_runner.util.geometry import (
    cache_mesh,
    ensure_watertight,
    resolve_mesh,
    resolve_side,
)


def _validate_settings(settings: LightExposureSettings) -> None:
    """Raise ValueError for out-of-range or inconsistent settings."""
    positive = [
        settings.clear_view_distance,
        settings.light_incidence_distance,
        settings.angle_step,
    ]
    if settings.overhang_bonus_enabled:
        positive.append(settings.overhang_extra_distance)
    if settings.room_depth_increase_enabled:
        positive.append(settings.room_depth_interval)
    if any(value <= 0.0 for value in positive):
        raise ValueError("Distances, the angle step and intervals must be positive.")
    non_negative = [
        settings.vertical_angle,
        settings.horizontal_angle,
    ]
    if settings.overhang_bonus_enabled:
        non_negative.extend(
            (
                settings.overhang_bound1,
                settings.overhang_bound2,
                settings.overhang_extra_ratio,
            )
        )
    if settings.room_depth_increase_enabled:
        non_negative.extend(
            (settings.room_depth_limit, settings.room_depth_extra_ratio)
        )
    if any(value < 0.0 for value in non_negative):
        raise ValueError("Angles, bounds and extra ratios must not be negative.")
    if settings.vertical_angle > 90.0:
        raise ValueError("vertical_angle must be at most 90 degrees.")
    if settings.horizontal_angle > 85.0:
        raise ValueError("horizontal_angle must be at most 85 degrees.")
    ratio_names = ["required_ratio"]
    if settings.overhang_bonus_enabled:
        ratio_names.append("overhang_ratio2")
    for name in ratio_names:
        value = getattr(settings, name)
        if not 0.0 < value <= 1.0:
            raise ValueError(f"{name} must be within (0, 1].")
    if settings.overhang_bonus_enabled:
        if settings.overhang_bound1 > settings.overhang_bound2:
            raise ValueError("overhang_bound1 must not exceed overhang_bound2.")
        if settings.required_ratio > settings.overhang_ratio2:
            raise ValueError(
                "Ratios must not decrease: required_ratio <= overhang_ratio2."
            )
    if settings.planar_clear_view_enabled:
        if settings.planar_clear_view_distance <= 0.0:
            raise ValueError("planar_clear_view_distance must be positive.")
        if settings.planar_clear_view_height < 0.0:
            raise ValueError("planar_clear_view_height must not be negative.")
        if settings.planar_min_passed_windows < 1:
            raise ValueError("planar_min_passed_windows must be at least 1.")
    if settings.room_shape_coefficient_enabled and not (
        0.0 <= settings.room_shape_coefficient <= 1.0
    ):
        raise ValueError("room_shape_coefficient must be within [0, 1].")


def _cache_geometry(
    context: ExecutionContext, mesh: trimesh.Trimesh | None, object_id: str
) -> str | None:
    """Cache a best-effort export mesh; returns its cache key or ``None``.

    Export geometry (clear-view prism, best-angle light prism, exposed area) is
    cached so downstream ``*_ifc_generator`` nodes can resolve it. Failures are
    soft (None) so they never affect the exposure check itself.
    """
    if mesh is None:
        return None
    return cache_mesh(context, mesh, object_id=object_id)


@node()
async def light_exposure(
    settings: LightExposureSettings,
    inputs: LightExposureInputs,
    context: ExecutionContext,
) -> LightExposureResult:
    """Check the light exposure of opening surfaces per space."""
    _validate_settings(settings)

    # The overhang filter is mandatory while the overhang bonus is enabled: the
    # ladder can only rise from the bound overhang obstacles, so an enabled
    # bonus with no overhang filter is a configuration error (like the other
    # required inputs), not a silent no-op.
    if settings.overhang_bonus_enabled and not inputs.overhang_obstacles:
        raise ValueError(
            "light_exposure requires overhang_obstacles to be bound when "
            "overhang_bonus_enabled is enabled."
        )

    wintergarden_refs = parse_wintergarden_spaces(inputs.wintergarden_spaces)

    errors: list[LightExposureError] = []
    seen_errors: set[tuple[str, str]] = set()

    def add_error(reference: str, error: str) -> None:
        if (reference, error) not in seen_errors:
            seen_errors.add((reference, error))
            errors.append(LightExposureError(reference=reference, error=error))

    for opening in inputs.openings:
        # A failure entry (an opening_surface error, e.g. a cap failure or an
        # opening with no adjacent space boundary) carries no adjacent space;
        # it is surfaced via add_error below, not a hard configuration error.
        if opening.error is None and opening.adjacent_space_ref is None:
            raise ValueError(
                "light_exposure requires openings from an opening_surface run with "
                "bound spaces: an entry has no adjacent_space_ref."
            )

    unmatched = unmatched_wintergarden_refs(wintergarden_refs, inputs.openings)
    if unmatched:
        # A wintergarden space bound here must also be bound to the
        # opening_surface node's spaces (Java's RE.ErrorWintergardens precheck),
        # else it has no connecting opening and the feature silently does
        # nothing — a hard failure is clearer than inert and misleading results.
        raise ValueError(
            "light_exposure requires every wintergarden_spaces entry to be "
            "bound to opening_surface's spaces (space_express_ids), but "
            f"{len(unmatched)} are not an opening's adjacent space: {unmatched}."
        )

    if not inputs.openings:
        return LightExposureResult(
            summary_space_count=0, summary_passed_count=0, summary_failed_count=0
        )

    usable = [
        opening
        for opening in inputs.openings
        if opening.error is None and opening.geometry_key is not None
    ]
    for opening in inputs.openings:
        if opening.error is not None or opening.geometry_key is None:
            add_error(
                opening.express_id,
                opening.error or "no opening surface geometry",
            )

    # Obstacles: explicit binding only; strict resolution, watertight repair.
    obstacle_refs = resolve_side(context, refs=inputs.obstacles)
    obstacle_solids: list[tuple[str, trimesh.Trimesh]] = []
    for reference in obstacle_refs:
        solid, error = ensure_watertight(resolve_mesh(context, reference))
        if solid is None:
            add_error(reference, error or "non-watertight obstacle")
            continue
        obstacle_solids.append((reference, solid))
    # Overhang obstacles: a dedicated set eligible to raise the overhang ladder.
    # Only same-building elements count (per space, below); a same-building
    # overhang element is removed from the light-obstruction set — see
    # `nearby_obstacles` and `Obstacle`.
    overhang_refs = resolve_side(context, refs=inputs.overhang_obstacles)
    overhang_solids: list[tuple[str, trimesh.Trimesh]] = []
    for reference in overhang_refs:
        solid, error = ensure_watertight(resolve_mesh(context, reference))
        if solid is None:
            add_error(reference, error or "non-watertight overhang obstacle")
            continue
        overhang_solids.append((reference, solid))
    overhang_ref_set = {reference for reference, _ in overhang_solids}
    building_by_ref = building_ids(
        context,
        [*overhang_refs, *(opening.host_express_id for opening in usable)],
    )

    def same_building(host_ref: str, obstacle_ref: str) -> bool:
        """True unless both buildings resolve and differ (unresolvable = same)."""
        host_building = building_by_ref.get(host_ref)
        obstacle_building = building_by_ref.get(obstacle_ref)
        return (
            host_building is None
            or obstacle_building is None
            or host_building == obstacle_building
        )

    # Rooms: merge the openings' spaces; then per opening the cap plane, the
    # room depth and the exposure levels.
    space_refs = [
        reference
        for opening in usable
        if (reference := opening.adjacent_space_ref) is not None
    ]
    rooms = merge_rooms(context, space_refs)
    spaces: dict[str, SpaceEntry] = {
        space.reference: space for room in rooms for space in room.spaces
    }
    room_by_ref: dict[str, Room] = {
        reference: room for room in rooms for reference in room.references
    }

    def nearby_obstacles(cap: trimesh.Trimesh, host_ref: str) -> list[Obstacle]:
        """Watertight obstacles within reach of the cap, with light/overhang roles.

        A same-building overhang element is removed from the light-obstruction
        set and counts only as overhang (never both); a different-building
        overhang element stays a light obstructor when it is also bound to
        ``obstacles``.
        """
        reach = max(
            settings.clear_view_distance,
            settings.light_incidence_distance,
            settings.planar_clear_view_distance
            if settings.planar_clear_view_enabled
            else 0.0,
        )
        lower = cap.bounds[0] - reach
        upper = cap.bounds[1] + reach

        def within(solid: trimesh.Trimesh) -> bool:
            return bool(
                np.all(solid.bounds[1] >= lower) and np.all(solid.bounds[0] <= upper)
            )

        def is_overhang(reference: str) -> bool:
            return reference in overhang_ref_set and same_building(host_ref, reference)

        nearby: dict[str, Obstacle] = {}
        # Light obstructors: everything in `obstacles` *except* a same-building
        # overhang element, which is demoted to overhang only below.
        for reference, solid in obstacle_solids:
            if within(solid) and not is_overhang(reference):
                nearby[reference] = Obstacle(
                    reference=reference,
                    mesh=solid,
                    obstructs_light=True,
                )
        # Overhang-only: same-building elements raise the ladder, cast no shadow.
        for reference, solid in overhang_solids:
            if is_overhang(reference) and within(solid):
                nearby[reference] = Obstacle(
                    reference=reference,
                    mesh=solid,
                    obstructs_light=False,
                    counts_as_overhang=True,
                )
        return list(nearby.values())

    tags = classify_openings(usable, wintergarden_refs)

    openings_result: list[LightExposureOpening] = []
    contributions: dict[str, list[Contribution]] = {}
    for index, opening in enumerate(usable):
        space_ref = cast(str, opening.adjacent_space_ref)  # validated above
        geometry_key = cast(str, opening.geometry_key)  # filtered above
        try:
            cap = resolve_mesh(context, geometry_key)
        except ValueError:
            add_error(opening.express_id, "cap geometry not found in the cache")
            continue
        entry = spaces.get(space_ref)
        centroid = entry.centroid if entry is not None else None
        try:
            plane = cap_plane(cap, centroid, opening.selected_surface)
        except ExposureError as exc:
            add_error(opening.express_id, str(exc))
            continue
        room = room_by_ref.get(space_ref)
        if room is None:
            add_error(opening.express_id, "adjacent space not part of a room")
            continue
        depth = room_depth(plane, cap, room, centroid)
        tag = tags.get((opening.express_id, space_ref))
        connecting = tag is not None and tag.connecting
        paired_garden_ref = (
            tag.paired_garden_ref if tag is not None and connecting else None
        )
        if connecting and paired_garden_ref is None:
            # Not a light entry area: the garden-side entry of a normal↔garden
            # connecting opening, or either side of a window between two
            # wintergardens (both fully obstructed in both directions). It stays
            # in the inventory but carries no exposure and no geometry, and is
            # never part of any check (each check filters to its standard or
            # inner-room-side contributions).
            openings_result.append(
                LightExposureOpening(
                    express_id=opening.express_id,
                    host_express_id=opening.host_express_id,
                    geometry_key=geometry_key,
                    adjacent_space_ref=space_ref,
                    surface_area=plane.area,
                    exposed_area=None,
                    best_angle=None,
                    overhang_distance=None,
                    required_ratio=None,
                    room_depth=depth,
                    levels=[],
                    connecting=True,
                    paired_garden_ref=None,
                    clear_prism=None,
                    light_prism=None,
                    clear_prism_key=None,
                    light_prism_key=None,
                    exposed_geometry_key=None,
                )
            )
            continue
        if connecting:
            exposure = connecting_exposure(settings, plane, depth)
            obstacles: list[Obstacle] = []
        else:
            obstacles = nearby_obstacles(cap, opening.host_express_id)
            exposure = opening_exposure(
                settings,
                plane,
                obstacles,
                depth,
                (float(cap.bounds[0][2]), float(cap.bounds[1][2])),
            )
        for reference, error in exposure.errors:
            add_error(reference, error)
        best_level, best = min(
            exposure.levels.items(), key=lambda item: (-item[1].visible_area, item[0])
        )
        contributions.setdefault(space_ref, []).append(
            Contribution(
                reference=opening.express_id,
                exposure=exposure,
                depth=depth,
                best_level=best_level,
                plane=plane,
                obstacles=tuple(obstacles),
                window_xy=window_outline(cap),
                space_ref=space_ref,
                connecting=connecting,
            )
        )
        opening_express_id = opening.express_id
        clear_prism_key: str | None = None
        light_prism_key: str | None = None
        exposed_geometry_key: str | None = None
        try:
            # The index disambiguates shared openings (one cap per adjacent
            # space) whose express id alone would collide in the cache.
            if not connecting:
                clear_prism_key = _cache_geometry(
                    context,
                    exposure.clear_prism,
                    f"light_exposure_{opening_express_id}_{index}_clear_prism",
                )
                light_prism_key = _cache_geometry(
                    context,
                    prism_for_angle(plane, settings, best.angle),
                    f"light_exposure_{opening_express_id}_{index}_light_prism",
                )
            exposed_geometry_key = _cache_geometry(
                context,
                exposed_mesh(plane, best.visible),
                f"light_exposure_{opening_express_id}_{index}_exposed",
            )
        except Exception as exc:
            add_error(
                opening_express_id,
                f"light-exposure geometry export failed ({type(exc).__name__})",
            )
        clear_prism = (
            None
            if connecting
            else LightExposurePrism(
                vertical_angle=elevation(plane.normal),
                length=settings.clear_view_distance,
            )
        )
        light_prism = (
            None
            if connecting
            else LightExposurePrism(
                vertical_angle=elevation(
                    direction_for_angle(plane, settings, best.angle)
                ),
                length=settings.light_incidence_distance,
            )
        )
        openings_result.append(
            LightExposureOpening(
                express_id=opening.express_id,
                host_express_id=opening.host_express_id,
                geometry_key=geometry_key,
                adjacent_space_ref=space_ref,
                surface_area=plane.area,
                exposed_area=best.visible_area,
                best_angle=round(best.angle, 2),
                overhang_distance=best.overhang,
                required_ratio=best_level,
                room_depth=depth,
                levels=[
                    LightExposureLevel(
                        required_ratio=level, area=angle_data.visible_area
                    )
                    for level, angle_data in sorted(exposure.levels.items())
                ],
                connecting=connecting,
                paired_garden_ref=paired_garden_ref,
                clear_prism=clear_prism,
                light_prism=light_prism,
                clear_prism_key=clear_prism_key,
                light_prism_key=light_prism_key,
                exposed_geometry_key=exposed_geometry_key,
            )
        )

    # Room checks (two-attempt connecting logic, deferred combined garden pass)
    # and harmonized per-room elements: see `_elements.build_elements`.
    floor_resolver = FloorResolver(context)
    openings_by_ref = {
        (entry.express_id, cast(str, entry.adjacent_space_ref)): entry
        for entry in openings_result
    }
    output = build_elements(
        BuildContext(
            settings=settings,
            context=context,
            rooms=rooms,
            contributions=contributions,
            spaces=spaces,
            openings_by_ref=openings_by_ref,
            tags=tags,
            floor_resolver=floor_resolver,
            add_error=add_error,
            cache_geometry=_cache_geometry,
            wintergarden_refs=wintergarden_refs,
        )
    )

    return LightExposureResult(
        summary_space_count=len(output.elements),
        summary_passed_count=sum(
            1 for element in output.elements if not element.failed
        ),
        summary_failed_count=sum(1 for element in output.elements if element.failed),
        summary_planar_passed_count=output.planar_passed,
        summary_planar_failed_count=output.planar_failed,
        passed_space_express_ids=output.passed_ids,
        failed_space_express_ids=output.failed_ids,
        elements=output.elements,
        openings=openings_result,
        errors=errors,
    )


__all__ = ["light_exposure"]
