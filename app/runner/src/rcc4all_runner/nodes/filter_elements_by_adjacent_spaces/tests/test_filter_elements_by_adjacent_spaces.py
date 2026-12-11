from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, cast

import ifcopenshell
import pytest

from conftest import main_ref as _ref
from rcc4all_runner.nodes.base import ExecutionContext
from rcc4all_runner.nodes.filter_elements_by_adjacent_spaces.filter_elements_by_adjacent_spaces import (
    FilterElementsByAdjacentSpacesInputs,
    FilterElementsByAdjacentSpacesResult,
    FilterElementsByAdjacentSpacesSettings,
    SpacePropertyFilter,
    filter_elements_by_adjacent_spaces,
)
from rcc4all_runner.util.references import split_expr_key

# parents[5] is app/runner (this file lives in
# src/rcc4all_runner/nodes/<node>/tests).
TEST_DATA_DIR = (
    Path(__file__).resolve().parents[5] / "tests" / "testdata" / "models" / "buildings"
)


class _FakeEntity:
    def __init__(
        self,
        express_id: int,
        is_a: str,
        *,
        name: str | None = None,
        global_id: str | None = None,
    ) -> None:
        self._id = express_id
        self._is_a = is_a
        self.Name = name
        self.GlobalId = global_id
        self.psets: dict[str, dict[str, Any]] = {}

    def id(self) -> int:
        return self._id

    def is_a(self) -> str:
        return self._is_a


class _FakeBoundary:
    """Minimal stand-in for an ``IfcRelSpaceBoundary`` relationship."""

    def __init__(
        self,
        element: _FakeEntity | None,
        space: _FakeEntity | None,
    ) -> None:
        self.RelatedBuildingElement = element
        self.RelatingSpace = space


class _FakeModel:
    def __init__(
        self, entities: list[_FakeEntity], boundaries: list[_FakeBoundary]
    ) -> None:
        self._entities = {entity.id(): entity for entity in entities}
        self._boundaries = boundaries

    def by_id(self, express_id: int) -> _FakeEntity:
        entity = self._entities.get(express_id)
        if entity is None:
            raise RuntimeError(f"No entity for {express_id}")
        return entity

    def by_type(self, entity_type: str) -> list[Any]:
        if entity_type == "IfcRelSpaceBoundary":
            return list(self._boundaries)
        return [e for e in self._entities.values() if e.is_a() == entity_type]


class _BrokenModel(_FakeModel):
    """Model whose boundary query fails, like a corrupt file."""

    def by_type(self, entity_type: str) -> list[Any]:
        raise RuntimeError("boom")


def _fake_get_psets(entity: Any) -> dict[str, dict[str, Any]]:
    """Read the fake entities' ``psets`` attribute in place of ifcopenshell's."""
    return getattr(entity, "psets", {})


def _patch_get_psets(monkeypatch: pytest.MonkeyPatch) -> None:
    """Patch get_psets so pset-based filter tests can inject values."""
    monkeypatch.setattr("ifcopenshell.util.element.get_psets", _fake_get_psets)


def _wall(express_id: int, global_id: str | None = "w") -> _FakeEntity:
    return _FakeEntity(
        express_id, "IFCWALL", name=f"Wall {express_id}", global_id=global_id
    )


def _space(express_id: int, name: str | None = None, **attributes: Any) -> _FakeEntity:
    space = _FakeEntity(
        express_id,
        "IFCSPACE",
        name=name or f"Space {express_id}",
        global_id=f"g{express_id}",
    )
    for key, value in attributes.items():
        setattr(space, key, value)
    return space


def _context(model: Any) -> ExecutionContext:
    return ExecutionContext(ifc_model=model, node_outputs={})


def _run(
    settings: FilterElementsByAdjacentSpacesSettings,
    inputs: FilterElementsByAdjacentSpacesInputs,
    context: ExecutionContext,
) -> FilterElementsByAdjacentSpacesResult:
    return asyncio.run(filter_elements_by_adjacent_spaces(settings, inputs, context))


# --- existence / boundary behaviour -----------------------------------------


def test_include_keeps_wall_with_adjacent_space() -> None:
    wall = _wall(1, global_id="w1")
    space = _space(2, name="Room A")
    model = _FakeModel([wall, space], [_FakeBoundary(wall, space)])
    context = _context(model)

    result = _run(
        FilterElementsByAdjacentSpacesSettings(),
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1)]),
        context,
    )

    assert result.express_ids == [_ref(1)]
    assert result.guids == ["main:guid:w1"]
    assert len(result.elements) == 1
    element = result.elements[0]
    assert element.class_name == "IFCWALL"
    assert len(element.adjacent_spaces) == 1
    adjacent = element.adjacent_spaces[0]
    assert adjacent.space_reference == _ref(2)
    assert adjacent.space_name == "Room A"
    assert result.warnings == []


def test_include_drops_wall_without_space() -> None:
    wall = _wall(1)
    model = _FakeModel([wall], [])
    context = _context(model)

    result = _run(
        FilterElementsByAdjacentSpacesSettings(),
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1)]),
        context,
    )

    assert result.express_ids == []
    assert result.guids == []
    assert result.elements == []
    # The model has no space boundaries at all -> the filter is vacuous.
    assert any("IfcRelSpaceBoundary" in warning for warning in result.warnings)


def test_no_space_wall_dropped_and_warned_regardless_of_mode() -> None:
    """A wall with no adjacent space is dropped and warned in both modes.

    The no-space gate is independent of mode/strategy, so include and exclude
    yield the same result for such a wall.
    """
    include = FilterElementsByAdjacentSpacesSettings(mode="include")
    exclude = FilterElementsByAdjacentSpacesSettings(mode="exclude")
    no_space_wall = _wall(1)
    bounded_wall = _wall(3, global_id="w3")
    space = _space(2)
    model = _FakeModel(
        [no_space_wall, space, bounded_wall],
        [_FakeBoundary(bounded_wall, space)],
    )
    inputs = FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1), _ref(3)])

    for settings in (include, exclude):
        result = _run(settings, inputs, _context(model))
        # the wall with no adjacent space is dropped in both modes
        assert _ref(1) not in result.express_ids
        # and it is warned per element (the warning is the element reference)
        assert _ref(1) in result.warnings


def test_multiple_adjacent_spaces_and_dedup() -> None:
    wall = _wall(1)
    space_a = _space(2)
    space_b = _space(3)
    model = _FakeModel(
        [wall, space_a, space_b],
        [
            _FakeBoundary(wall, space_a),
            _FakeBoundary(wall, space_a),
            _FakeBoundary(wall, space_b),
        ],
    )
    context = _context(model)

    result = _run(
        FilterElementsByAdjacentSpacesSettings(),
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1)]),
        context,
    )

    element = result.elements[0]
    refs = [adjacent.space_reference for adjacent in element.adjacent_spaces]
    assert refs == [_ref(2), _ref(3)]


def test_multi_model_slugs_resolve_independently() -> None:
    wall_a = _wall(1, global_id="wa")
    space_a = _space(2)
    model_a = _FakeModel([wall_a, space_a], [_FakeBoundary(wall_a, space_a)])

    wall_b = _wall(3, global_id="wb")
    space_b = _space(4)
    model_b = _FakeModel([wall_b, space_b], [_FakeBoundary(wall_b, space_b)])

    context = ExecutionContext(
        models=cast(Any, {"main": model_a, "second": model_b}), node_outputs={}
    )

    result = _run(
        FilterElementsByAdjacentSpacesSettings(),
        FilterElementsByAdjacentSpacesInputs(
            express_ids=["main:expr:1", "second:expr:3"]
        ),
        context,
    )

    assert result.express_ids == ["main:expr:1", "second:expr:3"]
    spaces_by_element = {
        element.express_id: [s.space_reference for s in element.adjacent_spaces]
        for element in result.elements
    }
    assert spaces_by_element["main:expr:1"] == ["main:expr:2"]
    assert spaces_by_element["second:expr:3"] == ["second:expr:4"]


def test_empty_input_returns_empty_result() -> None:
    context = _context(_FakeModel([], []))
    result = _run(
        FilterElementsByAdjacentSpacesSettings(),
        FilterElementsByAdjacentSpacesInputs(express_ids=[]),
        context,
    )
    assert result.express_ids == []
    assert result.guids == []
    assert result.elements == []


def test_missing_entity_dropped_in_include_mode() -> None:
    wall = _wall(1)
    space = _space(2)
    model = _FakeModel([wall, space], [_FakeBoundary(wall, space)])
    context = _context(model)

    result = _run(
        FilterElementsByAdjacentSpacesSettings(),
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1), _ref(999)]),
        context,
    )

    assert result.express_ids == [_ref(1)]
    assert len(result.elements) == 1


def test_element_without_global_id_kept_with_empty_guid_and_warning() -> None:
    """A matched element without a GlobalId stays in the result lists.

    Only its aligned guid entry is left empty, and a warning names the element.
    """
    wall = _wall(1, global_id=None)
    space = _space(2)
    model = _FakeModel([wall, space], [_FakeBoundary(wall, space)])
    context = _context(model)

    result = _run(
        FilterElementsByAdjacentSpacesSettings(),
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1)]),
        context,
    )

    assert result.express_ids == [_ref(1)]
    assert result.guids == [""]
    assert len(result.elements) == 1
    assert any("no GlobalId" in warning for warning in result.warnings)


# --- no_keyword_used (fire-risk "any") --------------------------------------


def test_no_keyword_used_any_filter_keeps_wall_touching_risk_room() -> None:
    settings = FilterElementsByAdjacentSpacesSettings(
        strategy="no_keyword_used",
        filters=[SpacePropertyFilter(property_name="FireRisk", value="HIGH")],
    )
    wall = _wall(1)
    risky = _space(2, FireRisk="HIGH")
    safe = _space(3, FireRisk="LOW")
    model = _FakeModel(
        [wall, risky, safe], [_FakeBoundary(wall, risky), _FakeBoundary(wall, safe)]
    )
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1)]),
        _context(model),
    )
    assert result.express_ids == [_ref(1)]


def test_no_keyword_used_any_filter_drops_wall_without_matching_room() -> None:
    settings = FilterElementsByAdjacentSpacesSettings(
        strategy="no_keyword_used",
        filters=[SpacePropertyFilter(property_name="FireRisk", value="HIGH")],
    )
    wall = _wall(1)
    safe = _space(2, FireRisk="LOW")
    model = _FakeModel([wall, safe], [_FakeBoundary(wall, safe)])
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1)]),
        _context(model),
    )
    assert result.express_ids == []


# --- all_elements_must_comply ------------------------------------------------


def test_all_only_balconies() -> None:
    settings = FilterElementsByAdjacentSpacesSettings(
        strategy="all_elements_must_comply",
        filters=[SpacePropertyFilter(property_name="PredefinedType", value="BALCONY")],
    )
    good = _wall(1)
    office = _space(2, PredefinedType="OFFICE")
    balcony_a = _space(3, PredefinedType="BALCONY")
    balcony_b = _space(4, PredefinedType="BALCONY")
    mixed = _wall(5)
    balcony_c = _space(6, PredefinedType="BALCONY")
    room = _space(7, PredefinedType="OFFICE")

    model = _FakeModel(
        [good, office, balcony_a, balcony_b, mixed, balcony_c, room],
        [
            _FakeBoundary(good, balcony_a),
            _FakeBoundary(good, balcony_b),
            _FakeBoundary(mixed, balcony_c),
            _FakeBoundary(mixed, room),
        ],
    )
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1), _ref(5)]),
        _context(model),
    )
    assert result.express_ids == [_ref(1)]


def test_all_empty_space_set_is_no_match() -> None:
    settings = FilterElementsByAdjacentSpacesSettings(
        strategy="all_elements_must_comply",
        filters=[SpacePropertyFilter(property_name="PredefinedType", value="BALCONY")],
    )
    wall = _wall(1)
    model = _FakeModel([wall], [])
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1)]),
        _context(model),
    )
    assert result.express_ids == []
    # Two warnings: model-level (no boundaries) + the dropped element's
    # reference.
    assert len(result.warnings) == 2
    assert _ref(1) in result.warnings


# --- no_element_may_comply ("except necessary corridors") -------------------


def test_no_element_may_comply_removes_corridor_walls() -> None:
    settings = FilterElementsByAdjacentSpacesSettings(
        strategy="no_element_may_comply",
        filters=[SpacePropertyFilter(property_name="RoomType", value="Corridor")],
    )
    corridor_wall = _wall(1)
    corridor = _space(2, RoomType="Corridor")
    office_wall = _wall(3)
    office = _space(4, RoomType="Office")
    model = _FakeModel(
        [corridor_wall, corridor, office_wall, office],
        [_FakeBoundary(corridor_wall, corridor), _FakeBoundary(office_wall, office)],
    )
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1), _ref(3)]),
        _context(model),
    )
    assert result.express_ids == [_ref(3)]


def test_no_element_may_comply_no_space_wall_is_dropped() -> None:
    settings = FilterElementsByAdjacentSpacesSettings(
        strategy="no_element_may_comply",
        filters=[SpacePropertyFilter(property_name="RoomType", value="Corridor")],
    )
    wall = _wall(1)
    model = _FakeModel([wall], [])
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1)]),
        _context(model),
    )
    assert result.express_ids == []
    assert _ref(1) in result.warnings


# --- same_property_values_for_all_elements ----------------------------------


def test_same_property_values_keeps_wall_within_one_unit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_get_psets(monkeypatch)
    settings = FilterElementsByAdjacentSpacesSettings(
        strategy="same_property_values_for_all_elements",
        filters=[
            SpacePropertyFilter(property_set="Pset_SpaceCommon", property_name="UnitId")
        ],
    )
    same_wall = _wall(1)
    unit_a_space_1 = _space(2)
    unit_a_space_2 = _space(3)
    unit_a_space_1.psets = {"Pset_SpaceCommon": {"UnitId": "A"}}
    unit_a_space_2.psets = {"Pset_SpaceCommon": {"UnitId": "A"}}
    model = _FakeModel(
        [same_wall, unit_a_space_1, unit_a_space_2],
        [
            _FakeBoundary(same_wall, unit_a_space_1),
            _FakeBoundary(same_wall, unit_a_space_2),
        ],
    )
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1)]),
        _context(model),
    )
    assert result.express_ids == [_ref(1)]


def test_same_property_values_keeps_only_walls_with_one_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_get_psets(monkeypatch)
    settings = FilterElementsByAdjacentSpacesSettings(
        strategy="same_property_values_for_all_elements",
        filters=[
            SpacePropertyFilter(property_set="Pset_SpaceCommon", property_name="UnitId")
        ],
    )
    cross_wall = _wall(1)
    space_a = _space(2)
    space_b = _space(3)
    space_a.psets = {"Pset_SpaceCommon": {"UnitId": "A"}}
    space_b.psets = {"Pset_SpaceCommon": {"UnitId": "B"}}
    model = _FakeModel(
        [cross_wall, space_a, space_b],
        [_FakeBoundary(cross_wall, space_a), _FakeBoundary(cross_wall, space_b)],
    )
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1)]),
        _context(model),
    )
    assert result.express_ids == []


def test_same_values_missing_value_is_no_match(monkeypatch: pytest.MonkeyPatch) -> None:
    """A space without the property does not count as "all values equal"."""
    _patch_get_psets(monkeypatch)
    settings = FilterElementsByAdjacentSpacesSettings(
        strategy="same_property_values_for_all_elements",
        filters=[
            SpacePropertyFilter(property_set="Pset_SpaceCommon", property_name="UnitId")
        ],
    )
    wall = _wall(1)
    with_unit = _space(2)
    without = _space(3)
    with_unit.psets = {"Pset_SpaceCommon": {"UnitId": "A"}}
    # without has no UnitId at all -> the empty value fails the check.
    model = _FakeModel(
        [wall, with_unit, without],
        [_FakeBoundary(wall, with_unit), _FakeBoundary(wall, without)],
    )
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1)]),
        _context(model),
    )
    assert result.express_ids == []


def test_same_values_comparison_is_case_insensitive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """'A' and 'a' are the same value, consistent with the '==' operator."""
    _patch_get_psets(monkeypatch)
    settings = FilterElementsByAdjacentSpacesSettings(
        strategy="same_property_values_for_all_elements",
        filters=[
            SpacePropertyFilter(property_set="Pset_SpaceCommon", property_name="UnitId")
        ],
    )
    wall = _wall(1)
    space_a = _space(2)
    space_b = _space(3)
    space_a.psets = {"Pset_SpaceCommon": {"UnitId": "A"}}
    space_b.psets = {"Pset_SpaceCommon": {"UnitId": "a"}}
    model = _FakeModel(
        [wall, space_a, space_b],
        [_FakeBoundary(wall, space_a), _FakeBoundary(wall, space_b)],
    )
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1)]),
        _context(model),
    )
    assert result.express_ids == [_ref(1)]


# --- different_property_values_for_any_element ------------------------------


def test_different_values_distinct_units(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_get_psets(monkeypatch)
    settings = FilterElementsByAdjacentSpacesSettings(
        strategy="different_property_values_for_any_element",
        filters=[
            SpacePropertyFilter(property_set="Pset_SpaceCommon", property_name="UnitId")
        ],
    )
    separator = _wall(1)
    space_a = _space(2)
    space_b = _space(3)
    space_a.psets = {"Pset_SpaceCommon": {"UnitId": "A"}}
    space_b.psets = {"Pset_SpaceCommon": {"UnitId": "B"}}
    same_wall = _wall(4)
    space_c = _space(5)
    space_d = _space(6)
    space_c.psets = {"Pset_SpaceCommon": {"UnitId": "A"}}
    space_d.psets = {"Pset_SpaceCommon": {"UnitId": "A"}}
    model = _FakeModel(
        [separator, space_a, space_b, same_wall, space_c, space_d],
        [
            _FakeBoundary(separator, space_a),
            _FakeBoundary(separator, space_b),
            _FakeBoundary(same_wall, space_c),
            _FakeBoundary(same_wall, space_d),
        ],
    )
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1), _ref(4)]),
        _context(model),
    )
    assert result.express_ids == [_ref(1)]


def test_different_values_with_specified_value() -> None:
    settings = FilterElementsByAdjacentSpacesSettings(
        strategy="different_property_values_for_any_element",
        filters=[SpacePropertyFilter(property_name="RoomType", value="Staircase")],
    )
    satisfied = _wall(1)
    staircase = _space(2, RoomType="Staircase")
    flat = _space(3, RoomType="Flat")
    both_staircase = _wall(4)
    staircase_2 = _space(5, RoomType="Staircase")
    staircase_3 = _space(6, RoomType="Staircase")
    model = _FakeModel(
        [satisfied, staircase, flat, both_staircase, staircase_2, staircase_3],
        [
            _FakeBoundary(satisfied, staircase),
            _FakeBoundary(satisfied, flat),
            _FakeBoundary(both_staircase, staircase_2),
            _FakeBoundary(both_staircase, staircase_3),
        ],
    )
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1), _ref(4)]),
        _context(model),
    )
    assert result.express_ids == [_ref(1)]


def test_different_values_without_value_requires_two_distinct(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Without a filter value, the match needs two distinct values."""
    _patch_get_psets(monkeypatch)
    settings = FilterElementsByAdjacentSpacesSettings(
        strategy="different_property_values_for_any_element",
        filters=[
            SpacePropertyFilter(property_set="Pset_SpaceCommon", property_name="UnitId")
        ],
    )
    wall_a = _wall(1)
    space_a = _space(2)
    space_b = _space(3)
    space_a.psets = {"Pset_SpaceCommon": {"UnitId": "A"}}
    space_b.psets = {"Pset_SpaceCommon": {"UnitId": "B"}}
    wall_b = _wall(4)
    space_c = _space(5)
    space_d = _space(6)
    space_c.psets = {"Pset_SpaceCommon": {"UnitId": "A"}}
    space_d.psets = {"Pset_SpaceCommon": {"UnitId": "A"}}
    model = _FakeModel(
        [wall_a, space_a, space_b, wall_b, space_c, space_d],
        [
            _FakeBoundary(wall_a, space_a),
            _FakeBoundary(wall_a, space_b),
            _FakeBoundary(wall_b, space_c),
            _FakeBoundary(wall_b, space_d),
        ],
    )
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1), _ref(4)]),
        _context(model),
    )
    # wall_a touches A/B (distinct -> kept), wall_b only A/A (dropped).
    assert result.express_ids == [_ref(1)]


def test_different_values_without_value_case_insensitive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """'A' vs 'a' is not a difference, so the wall is dropped."""
    _patch_get_psets(monkeypatch)
    settings = FilterElementsByAdjacentSpacesSettings(
        strategy="different_property_values_for_any_element",
        filters=[
            SpacePropertyFilter(property_set="Pset_SpaceCommon", property_name="UnitId")
        ],
    )
    wall = _wall(1)
    space_a = _space(2)
    space_b = _space(3)
    space_a.psets = {"Pset_SpaceCommon": {"UnitId": "A"}}
    space_b.psets = {"Pset_SpaceCommon": {"UnitId": "a"}}
    model = _FakeModel(
        [wall, space_a, space_b],
        [_FakeBoundary(wall, space_a), _FakeBoundary(wall, space_b)],
    )
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1)]),
        _context(model),
    )
    assert result.express_ids == []


def test_different_values_with_specified_value_is_case_insensitive() -> None:
    """Expected value 'staircase' matches a space with 'Staircase'."""
    settings = FilterElementsByAdjacentSpacesSettings(
        strategy="different_property_values_for_any_element",
        filters=[SpacePropertyFilter(property_name="RoomType", value="staircase")],
    )
    wall = _wall(1)
    staircase = _space(2, RoomType="Staircase")
    flat = _space(3, RoomType="Flat")
    model = _FakeModel(
        [wall, staircase, flat],
        [_FakeBoundary(wall, staircase), _FakeBoundary(wall, flat)],
    )
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1)]),
        _context(model),
    )
    assert result.express_ids == [_ref(1)]


# --- different_elements_for_each_property_value -----------------------------


def test_different_elements_per_filter_between_staircase_and_flat() -> None:
    settings = FilterElementsByAdjacentSpacesSettings(
        strategy="different_elements_for_each_property_value",
        filters=[
            SpacePropertyFilter(property_name="RoomType", value="Staircase"),
            SpacePropertyFilter(property_name="RoomType", value="Flat"),
        ],
    )
    partition = _wall(1)
    staircase = _space(2, RoomType="Staircase")
    flat = _space(3, RoomType="Flat")
    single = _wall(4)
    only_room = _space(5, RoomType="Staircase")
    model = _FakeModel(
        [partition, staircase, flat, single, only_room],
        [
            _FakeBoundary(partition, staircase),
            _FakeBoundary(partition, flat),
            _FakeBoundary(single, only_room),
        ],
    )
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1), _ref(4)]),
        _context(model),
    )
    assert result.express_ids == [_ref(1)]


def test_different_elements_per_filter_needs_distinct_spaces() -> None:
    settings = FilterElementsByAdjacentSpacesSettings(
        strategy="different_elements_for_each_property_value",
        filters=[
            SpacePropertyFilter(property_name="RoomType", value="Staircase"),
            SpacePropertyFilter(property_name="RoomType", value="Flat"),
        ],
    )
    both_staircase = _wall(1)
    staircase_2 = _space(2, RoomType="Staircase")
    staircase_3 = _space(3, RoomType="Staircase")
    model = _FakeModel(
        [both_staircase, staircase_2, staircase_3],
        [
            _FakeBoundary(both_staircase, staircase_2),
            _FakeBoundary(both_staircase, staircase_3),
        ],
    )
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1)]),
        _context(model),
    )
    assert result.express_ids == []


def test_different_elements_per_filter_requires_backtracking(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Greedy assignment fails here; only reassignment finds a valid pairing.

    Filter 1 (UnitId=A) matches both spaces, filter 2 (HasExit=yes) only the
    first. Greedy would give space 1 to filter 1 and starve filter 2; the
    matching has to move filter 1 onto space 2.
    """
    _patch_get_psets(monkeypatch)
    settings = FilterElementsByAdjacentSpacesSettings(
        strategy="different_elements_for_each_property_value",
        filters=[
            SpacePropertyFilter(property_name="UnitId", value="A"),
            SpacePropertyFilter(property_name="HasExit", value="yes"),
        ],
    )
    wall = _wall(1)
    both = _space(2, UnitId="A", HasExit="yes")
    only_a = _space(3, UnitId="A")
    model = _FakeModel(
        [wall, both, only_a],
        [_FakeBoundary(wall, both), _FakeBoundary(wall, only_a)],
    )
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1)]),
        _context(model),
    )
    assert result.express_ids == [_ref(1)]


def test_different_elements_per_filter_no_reallocation_possible(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Both filters compete for the same single matching space -> no match."""
    _patch_get_psets(monkeypatch)
    settings = FilterElementsByAdjacentSpacesSettings(
        strategy="different_elements_for_each_property_value",
        filters=[
            SpacePropertyFilter(property_name="UnitId", value="A"),
            SpacePropertyFilter(property_name="HasExit", value="yes"),
        ],
    )
    wall = _wall(1)
    both = _space(2, UnitId="A", HasExit="yes")
    other = _space(3, UnitId="B")
    model = _FakeModel(
        [wall, both, other],
        [_FakeBoundary(wall, both), _FakeBoundary(wall, other)],
    )
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1)]),
        _context(model),
    )
    assert result.express_ids == []


# --- filter validation -------------------------------------------------------


def test_same_value_forbidden() -> None:
    with pytest.raises(ValueError):
        FilterElementsByAdjacentSpacesSettings(
            strategy="same_property_values_for_all_elements",
            filters=[SpacePropertyFilter(property_name="UnitId", value="A")],
        )


def test_same_requires_filter() -> None:
    with pytest.raises(ValueError):
        FilterElementsByAdjacentSpacesSettings(
            strategy="same_property_values_for_all_elements"
        )


def test_different_elements_requires_two_filters() -> None:
    with pytest.raises(ValueError):
        FilterElementsByAdjacentSpacesSettings(
            strategy="different_elements_for_each_property_value",
            filters=[SpacePropertyFilter(property_name="RoomType", value="Flat")],
        )


def test_different_elements_requires_values() -> None:
    with pytest.raises(ValueError):
        FilterElementsByAdjacentSpacesSettings(
            strategy="different_elements_for_each_property_value",
            filters=[
                SpacePropertyFilter(property_name="RoomType"),
                SpacePropertyFilter(property_name="RoomType", value="Flat"),
            ],
        )


def test_same_values_forbids_non_equality_operator() -> None:
    with pytest.raises(ValueError, match="only the '==' operator"):
        FilterElementsByAdjacentSpacesSettings(
            strategy="same_property_values_for_all_elements",
            filters=[
                SpacePropertyFilter(
                    property_name="UnitId", operator=cast(Any, "contains")
                )
            ],
        )


def test_different_values_forbids_non_equality_operator() -> None:
    with pytest.raises(ValueError, match="only the '==' operator"):
        FilterElementsByAdjacentSpacesSettings(
            strategy="different_property_values_for_any_element",
            filters=[
                SpacePropertyFilter(
                    property_name="UnitId", operator=cast(Any, "contains"), value="A"
                )
            ],
        )


def test_all_requires_filter() -> None:
    with pytest.raises(ValueError):
        FilterElementsByAdjacentSpacesSettings(strategy="all_elements_must_comply")


def test_filter_requires_predefined_type_or_property_name() -> None:
    with pytest.raises(ValueError):
        SpacePropertyFilter()


def test_filter_with_only_predefined_type_is_valid() -> None:
    filter = SpacePropertyFilter(predefined_type="INTERNAL")
    assert filter.property_name == ""


# --- predefined_type gate ---------------------------------------------------


def test_predefined_type_only_filter_keeps_matching_space() -> None:
    settings = FilterElementsByAdjacentSpacesSettings(
        strategy="no_keyword_used",
        filters=[SpacePropertyFilter(predefined_type="INTERNAL")],
    )
    wall = _wall(1)
    internal = _space(2, PredefinedType="INTERNAL")
    external = _space(3, PredefinedType="EXTERNAL")
    model = _FakeModel(
        [wall, internal, external],
        [_FakeBoundary(wall, internal), _FakeBoundary(wall, external)],
    )
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1)]),
        _context(model),
    )
    assert result.express_ids == [_ref(1)]


def test_predefined_type_only_filter_drops_when_no_space_matches() -> None:
    settings = FilterElementsByAdjacentSpacesSettings(
        strategy="no_keyword_used",
        filters=[SpacePropertyFilter(predefined_type="PARKING")],
    )
    wall = _wall(1)
    internal = _space(2, PredefinedType="INTERNAL")
    model = _FakeModel([wall, internal], [_FakeBoundary(wall, internal)])
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1)]),
        _context(model),
    )
    assert result.express_ids == []


def test_predefined_type_gate_is_case_insensitive() -> None:
    settings = FilterElementsByAdjacentSpacesSettings(
        strategy="no_keyword_used",
        filters=[SpacePropertyFilter(predefined_type="internal")],
    )
    wall = _wall(1)
    internal = _space(2, PredefinedType="INTERNAL")
    model = _FakeModel([wall, internal], [_FakeBoundary(wall, internal)])
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1)]),
        _context(model),
    )
    assert result.express_ids == [_ref(1)]


def test_predefined_type_combined_with_property() -> None:
    settings = FilterElementsByAdjacentSpacesSettings(
        strategy="all_elements_must_comply",
        filters=[
            SpacePropertyFilter(
                predefined_type="INTERNAL", property_name="RoomType", value="Office"
            )
        ],
    )
    good_wall = _wall(1)
    office_internal = _space(2, PredefinedType="INTERNAL", RoomType="Office")
    # Right type but wrong room type -> gate passes, property fails.
    corridor_internal = _space(3, PredefinedType="INTERNAL", RoomType="Corridor")
    # Right room type but wrong predefined type -> gate fails.
    office_external = _space(4, PredefinedType="EXTERNAL", RoomType="Office")

    mixed_wall = _wall(5)
    model = _FakeModel(
        [good_wall, office_internal, corridor_internal, office_external, mixed_wall],
        [
            _FakeBoundary(good_wall, office_internal),
            _FakeBoundary(mixed_wall, corridor_internal),
            _FakeBoundary(mixed_wall, office_external),
        ],
    )
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1), _ref(5)]),
        _context(model),
    )
    # Only the wall whose single adjacent space satisfies both gate and property.
    assert result.express_ids == [_ref(1)]


def test_bare_predefined_type_property_keeps_original_case() -> None:
    """A row reading the bare 'PredefinedType' attribute must not be clobbered
    by the predefined-type gate value (stored under a reserved key)."""
    settings = FilterElementsByAdjacentSpacesSettings(
        strategy="no_keyword_used",
        filters=[
            SpacePropertyFilter(property_name="PredefinedType", value="internal"),
            SpacePropertyFilter(predefined_type="INTERNAL"),
        ],
    )
    wall = _wall(1)
    internal = _space(2, PredefinedType="Internal")
    model = _FakeModel([wall, internal], [_FakeBoundary(wall, internal)])
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1)]),
        _context(model),
    )
    assert result.express_ids == [_ref(1)]
    adjacent = result.elements[0].adjacent_spaces[0]
    assert adjacent.properties["PredefinedType"] == "Internal"
    assert adjacent.properties["__PredefinedType__"] == "INTERNAL"


# --- operators ---------------------------------------------------------------


_OPERATOR_CASES: list[tuple[str, Any, Any, str, str, set[str]]] = [
    # string comparisons (case-insensitive); each wall touches one space,
    # so the kept walls say exactly which space matched.
    ("RoomType", "Office", "lab", "==", "office", {"a"}),  # a matches
    ("RoomType", "Office", "lab", "==", "OFFICE", {"a"}),  # expected lowercased
    ("RoomType", "Office", "lab", "==", "kitchen", set()),  # no match
    ("RoomType", "Office", "lab", "!=", "office", {"b"}),  # inverted: b matches
    ("RoomType", "Office", "lab", "contains", "FIC", {"a"}),
    ("RoomType", "Office", "lab", "starts_with", "off", {"a"}),
    ("RoomType", "Office", "lab", "ends_with", "ice", {"a"}),
    # numeric comparisons
    ("FireRating", 1.0, 3.0, "<", "2", {"a"}),  # only 1.0 < 2
    ("FireRating", 1.0, 3.0, ">", "1.5", {"b"}),  # only 3.0
    ("FireRating", 1.0, 3.0, "<=", "1", {"a"}),  # 1.0 <= 1
    ("FireRating", 1.0, 3.0, ">=", "1", {"a", "b"}),  # both
    ("FireRating", 1.0, 3.0, "<", "0", set()),  # none
    # number-like strings still compare numerically
    ("FireRating", "1.0", "3.0", "<", "2.5", {"a"}),
]


@pytest.mark.parametrize(
    ("property_name", "value_a", "value_b", "operator", "value", "expected"),
    _OPERATOR_CASES,
)
def test_operators(
    property_name: str,
    value_a: Any,
    value_b: Any,
    operator: str,
    value: str,
    expected: set[str],
) -> None:
    settings = FilterElementsByAdjacentSpacesSettings(
        strategy="no_keyword_used",
        filters=[
            SpacePropertyFilter(
                property_name=property_name, operator=cast(Any, operator), value=value
            )
        ],
    )
    wall_a = _wall(1, global_id="wa")
    wall_b = _wall(2, global_id="wb")
    space_a = _space(3, **{property_name: value_a})
    space_b = _space(4, **{property_name: value_b})
    model = _FakeModel(
        [wall_a, wall_b, space_a, space_b],
        [_FakeBoundary(wall_a, space_a), _FakeBoundary(wall_b, space_b)],
    )
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1), _ref(2)]),
        _context(model),
    )
    kept = set(result.guids)
    assert kept == {f"main:guid:w{x}" for x in expected}


@pytest.mark.parametrize("operator", ["<", ">", "<=", ">="])
def test_numeric_operator_with_non_numeric_value_never_matches(
    operator: str,
) -> None:
    """A non-numeric operand makes every numeric comparison False."""
    settings = FilterElementsByAdjacentSpacesSettings(
        strategy="no_keyword_used",
        filters=[
            SpacePropertyFilter(
                property_name="RoomType", operator=cast(Any, operator), value="2"
            )
        ],
    )
    wall = _wall(1)
    office = _space(2, RoomType="Office")
    model = _FakeModel([wall, office], [_FakeBoundary(wall, office)])
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1)]),
        _context(model),
    )
    assert result.express_ids == []


# --- output traceability ----------------------------------------------------


def test_properties_in_output(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_get_psets(monkeypatch)
    settings = FilterElementsByAdjacentSpacesSettings(
        strategy="no_keyword_used",
        filters=[
            SpacePropertyFilter(
                property_set="Pset_SpaceCommon", property_name="UnitId", value="A"
            )
        ],
    )
    wall = _wall(1)
    space = _space(2)
    space.psets = {"Pset_SpaceCommon": {"UnitId": "A"}}
    model = _FakeModel([wall, space], [_FakeBoundary(wall, space)])
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1)]),
        _context(model),
    )
    assert result.express_ids == [_ref(1)]
    adjacent = result.elements[0].adjacent_spaces[0]
    assert adjacent.properties == {"Pset_SpaceCommon.UnitId": "A"}


def test_space_properties_evaluated_once_per_space(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """get_psets runs once per space, not once per boundary relationship."""
    calls = {"count": 0}

    def _counting_get_psets(entity: Any) -> dict[str, dict[str, Any]]:
        calls["count"] += 1
        return _fake_get_psets(entity)

    monkeypatch.setattr("ifcopenshell.util.element.get_psets", _counting_get_psets)
    settings = FilterElementsByAdjacentSpacesSettings(
        strategy="no_keyword_used",
        filters=[
            SpacePropertyFilter(property_set="Pset_SpaceCommon", property_name="UnitId")
        ],
    )
    wall_a = _wall(1)
    wall_b = _wall(3)
    space = _space(2)
    space.psets = {"Pset_SpaceCommon": {"UnitId": "A"}}
    model = _FakeModel(
        [wall_a, wall_b, space],
        [
            _FakeBoundary(wall_a, space),
            _FakeBoundary(wall_a, space),  # duplicate boundary for the same pair
            _FakeBoundary(wall_b, space),
        ],
    )
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1), _ref(3)]),
        _context(model),
    )
    assert calls["count"] == 1
    for element in result.elements:
        assert len(element.adjacent_spaces) == 1


# --- warnings ---------------------------------------------------------------


def test_warning_when_model_has_no_boundaries() -> None:
    wall = _wall(1)
    model = _FakeModel([wall, _space(2)], [])
    result = _run(
        FilterElementsByAdjacentSpacesSettings(),
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1)]),
        _context(model),
    )
    assert result.express_ids == []
    assert any(
        "main" in warning and "IfcRelSpaceBoundary" in warning
        for warning in result.warnings
    )


def test_mode_exclude_inverts_strategy() -> None:
    settings = FilterElementsByAdjacentSpacesSettings(
        mode="exclude",
        filters=[SpacePropertyFilter(property_name="RoomType", value="Corridor")],
    )
    corridor_wall = _wall(1)
    office_wall = _wall(3, global_id="w3")
    corridor = _space(2, RoomType="Corridor")
    office = _space(4, RoomType="Office")
    model = _FakeModel(
        [corridor_wall, corridor, office, office_wall],
        [
            _FakeBoundary(corridor_wall, corridor),
            _FakeBoundary(office_wall, office),
        ],
    )
    result = _run(
        settings,
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1), _ref(3)]),
        _context(model),
    )
    # exclude keeps walls that do NOT match the strategy: the corridor wall
    # matches (dropped), the office wall does not (kept).
    assert result.express_ids == [_ref(3)]
    assert result.warnings == []


# --- error resilience --------------------------------------------------------


def test_unreadable_boundary_query_warns_and_empties_result() -> None:
    """A model whose by_type fails warns and yields an empty result."""
    wall = _wall(1)
    space = _space(2)
    model = _BrokenModel([wall, space], [_FakeBoundary(wall, space)])
    result = _run(
        FilterElementsByAdjacentSpacesSettings(),
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1)]),
        _context(model),
    )
    assert result.express_ids == []
    assert result.elements == []
    assert any(
        "could not resolve IfcRelSpaceBoundary relationships" in warning
        for warning in result.warnings
    )


def test_boundary_with_none_element_or_space_is_skipped() -> None:
    """Boundaries without an element or a space are ignored, not fatal."""
    wall = _wall(1)
    space = _space(2)
    no_element = _FakeBoundary(None, space)
    no_space = _FakeBoundary(wall, None)
    model = _FakeModel([wall, space], [no_element, no_space])
    result = _run(
        FilterElementsByAdjacentSpacesSettings(),
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1)]),
        _context(model),
    )
    # The dangling boundaries give the wall no adjacent space, so the gate
    # drops it with the usual per-element warning (the element reference).
    assert result.express_ids == []
    assert _ref(1) in result.warnings


def test_missing_entity_kept_as_unknown_with_empty_guid() -> None:
    """An entity that cannot be loaded is class 'unknown' and guid-less.

    The wall has an adjacent space, so it passes the filter; without a GlobalId
    its aligned guid entry stays empty and a warning is added.
    """
    wall = _wall(1)
    space = _space(2)
    model = _FakeModel([space], [_FakeBoundary(wall, space)])
    result = _run(
        FilterElementsByAdjacentSpacesSettings(),
        FilterElementsByAdjacentSpacesInputs(express_ids=[_ref(1)]),
        _context(model),
    )
    assert result.express_ids == [_ref(1)]
    assert result.guids == [""]
    element = result.elements[0]
    assert element.class_name == "unknown"
    assert any("no GlobalId" in warning for warning in result.warnings)


# --- real model integration -------------------------------------------------


@pytest.fixture
def real_model() -> ifcopenshell.file:
    ifc_path = TEST_DATA_DIR / "CustomTestModel-EscapeRouteAnalysis-ZDB-v3.ifc"
    return ifcopenshell.open(str(ifc_path))


def test_real_model_keeps_exactly_the_bound_walls(
    real_model: ifcopenshell.file,
) -> None:
    """Cross-check the node against an independent IfcRelSpaceBoundary query."""
    context = ExecutionContext(ifc_model=real_model, node_outputs={})

    expected: set[int] = set()
    for rel in real_model.by_type("IfcRelSpaceBoundary"):
        element = rel.RelatedBuildingElement
        if element is None or not element.is_a("IfcWall"):
            continue
        expected.add(element.id())

    all_walls = [wall.id() for wall in real_model.by_type("IfcWall")]
    result = _run(
        FilterElementsByAdjacentSpacesSettings(),
        FilterElementsByAdjacentSpacesInputs(
            express_ids=[_ref(expr) for expr in all_walls]
        ),
        context,
    )

    result_ids: set[int] = set()
    for ref in result.express_ids:
        parsed = split_expr_key(ref)
        assert parsed is not None
        result_ids.add(parsed[1])
    assert result_ids == expected
    for element in result.elements:
        assert element.adjacent_spaces
    assert len(result.guids) == len(result.express_ids)
    # The no-space gate warns (and drops) every wall without a discovered
    # adjacent space, so there is exactly one warning per dropped wall.
    dropped_count = len(all_walls) - len(expected)
    assert len(result.warnings) == dropped_count
