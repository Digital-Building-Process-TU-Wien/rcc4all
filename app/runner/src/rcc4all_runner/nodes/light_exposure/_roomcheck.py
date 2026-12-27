"""Room check: the greedy used-set accumulation and its planar escalation.

Mirrors the Java rule's ``defineLightEntryAreaRatio`` accumulation: at each
required-ratio level every opening contributes its best positive entry at or
below that level; contributors are accumulated in the Java rule's sort order
(contributing level ascending, then area descending) until the running sum
reaches the threshold — the highest contributing level in the prefix, which
the Java rule's ``updateLightEntryAreaRatio`` raises with every addition. The
accumulated prefix is the room's used set; each used opening's used level is
the level of the entry it contributed with.

When the planar clear view requirement is not met by the used set, the driver
escalates (user decision): the unused opening with the smallest own level
joins the used set, the ratio check is redone with that set forced, and the
planar check re-runs — one opening per round, until the requirement is met
or no candidates remain. Rounds whose redone check cannot pass are discarded.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from rcc4all_runner.nodes.light_exposure._ladder import LEVEL_EPSILON
from rcc4all_runner.nodes.light_exposure._summary import Contribution

# A ratio counts as reached at this tolerance (float level noise).
RATIO_EPSILON = 1e-9


@dataclass(frozen=True)
class UsedOpening:
    """One used opening of a room check."""

    index: int  # index into the room's contribution list
    level: float  # required-ratio level of the entry it contributed with


@dataclass(frozen=True)
class RoomCheck:
    """A room's ratio-check outcome (one escalation round's result)."""

    passed: bool
    level: float  # deciding level (pass) / closest-attempt level (fail)
    exposed_area: float
    ratio: float
    used: tuple[UsedOpening, ...] = ()


@dataclass(frozen=True)
class RoomOutcome:
    """A room's final outcome: ratio check plus planar escalation state."""

    check: RoomCheck
    planar_passed: int  # used openings with an unobstructed sight band
    planar_required: int  # 0 when the planar check is disabled
    planar_failed: bool = False


def _contributions_at(
    contributions: Sequence[Contribution], level: float
) -> list[tuple[int, float, float]]:
    """Each opening's best positive entry at or below ``level``.

    Returns (contribution index, entry level, area) with the Java rule's
    strictly-greater rule: the first (smallest) level wins area ties.
    """
    result: list[tuple[int, float, float]] = []
    for index, contribution in enumerate(contributions):
        best: tuple[float, float] | None = None
        for low, entry in contribution.exposure.levels.items():
            if low > level + LEVEL_EPSILON or entry.visible_area <= 0.0:
                continue
            if best is None or entry.visible_area > best[1]:
                best = (low, entry.visible_area)
        if best is not None:
            result.append((index, best[0], best[1]))
    return result


def check_room(
    contributions: Sequence[Contribution],
    floor_area: float,
    forced: frozenset[int] = frozenset(),
) -> RoomCheck:
    """The greedy used-set accumulation, optionally with forced openings.

    The walk must reach every forced opening before it can pass; a candidate
    level where a forced opening cannot contribute is skipped. Failed checks
    report the closest attempt (largest ratio-to-level distance) with the
    full walk at that level as the used set.
    """
    levels = sorted({level for data in contributions for level in data.exposure.levels})
    closest: RoomCheck | None = None
    for level in levels:
        entries = _contributions_at(contributions, level)
        if not all(any(entry[0] == index for entry in entries) for index in forced):
            continue  # a forced opening cannot contribute at this level
        # Java re-sorts the merged pool by (requiredRatio, -area); we add the
        # connecting flag as the primary key so a wintergarden-connecting
        # opening is used only after every standard opening at the same and
        # lower levels (deliberate stricter deviation: the garden check must
        # only run when the habitable room actually falls back on a connecting
        # window).
        ordered = sorted(
            entries,
            key=lambda entry: (
                contributions[entry[0]].connecting,
                entry[1],
                -entry[2],
            ),
        )
        prefix: list[UsedOpening] = []
        prefix_indices: set[int] = set()
        exposed = 0.0
        threshold = 0.0
        passed = False
        for index, entry_level, area in ordered:
            prefix.append(UsedOpening(index=index, level=entry_level))
            prefix_indices.add(index)
            exposed += area
            # Connecting openings are sorted last, so a lower level can follow a
            # higher standard one; the threshold must stay the prefix maximum.
            threshold = max(threshold, entry_level)
            if (
                forced <= prefix_indices
                and exposed >= threshold * floor_area - RATIO_EPSILON
            ):
                passed = True
                break
        if passed:
            return RoomCheck(
                passed=True,
                level=threshold,
                exposed_area=exposed,
                ratio=exposed / floor_area,
                used=tuple(prefix),
            )
        # Closest attempt: the level with the largest ratio-to-level distance.
        full = sum(entry[2] for entry in ordered)
        distance = full / floor_area - level
        if closest is None or distance > closest.ratio - closest.level:
            closest = RoomCheck(
                passed=False,
                level=level,
                exposed_area=full,
                ratio=full / floor_area,
                used=tuple(
                    UsedOpening(index, entry_level)
                    for index, entry_level, _area in ordered
                ),
            )
    if closest is None:
        return RoomCheck(passed=False, level=0.0, exposed_area=0.0, ratio=0.0)
    return closest


def _own_level(contributions: Sequence[Contribution], index: int) -> float | None:
    """The opening's smallest level with positive area, or None."""
    levels = [
        level
        for level, entry in contributions[index].exposure.levels.items()
        if entry.visible_area > 0.0
    ]
    return min(levels) if levels else None


def room_outcome(
    contributions: Sequence[Contribution],
    floor_area: float,
    planar_required: int,
    planar_evaluate: Callable[[int, float], str] | None,
    escalation_exclude: frozenset[int] = frozenset(),
) -> RoomOutcome:
    """Run the ratio check and escalate until the planar requirement holds.

    ``planar_evaluate(index, used_level)`` returns the opening's planar clear
    view status; each opening is evaluated at most once (statuses are sticky
    across rounds). ``planar_required <= 0`` or a missing evaluator disables
    the planar part (round 0 only). ``escalation_exclude`` are contribution
    indices that never join the escalation candidates (connect openings: they
    cannot pass the planar sight band).
    """
    check = check_room(contributions, floor_area)
    if planar_required <= 0 or planar_evaluate is None:
        return RoomOutcome(check=check, planar_passed=0, planar_required=0)

    statuses: dict[int, str] = {}

    def evaluate(check: RoomCheck) -> None:
        for used in check.used:
            if used.index not in statuses:
                statuses[used.index] = planar_evaluate(used.index, used.level)

    def passed_count() -> int:
        return sum(1 for status in statuses.values() if status == "passed")

    evaluate(check)
    excluded: set[int] = set(escalation_exclude)
    while passed_count() < planar_required:
        used_indices = {used.index for used in check.used}
        candidates = [
            index
            for index in range(len(contributions))
            if index not in used_indices
            and index not in excluded
            and _own_level(contributions, index) is not None
        ]
        if not candidates:
            break

        # The unused opening with the smallest own level joins first.
        def own_level_of(index: int) -> float:
            return _own_level(contributions, index) or 0.0

        candidate = min(candidates, key=own_level_of)
        redone = check_room(
            contributions, floor_area, forced=frozenset(used_indices | {candidate})
        )
        if not redone.passed:
            excluded.add(candidate)
            continue
        check = redone
        evaluate(check)
    passed = passed_count()
    return RoomOutcome(
        check=check,
        planar_passed=passed,
        planar_required=planar_required,
        planar_failed=passed < planar_required,
    )


__all__ = ["RoomCheck", "RoomOutcome", "UsedOpening", "check_room", "room_outcome"]
