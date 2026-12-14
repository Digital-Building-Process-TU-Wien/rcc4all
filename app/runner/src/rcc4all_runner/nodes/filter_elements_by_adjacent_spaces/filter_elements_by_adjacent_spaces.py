from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal

from pydantic import Field, field_validator, model_validator

from rcc4all_runner.nodes.base import ExecutionContext, NodeModel, node
from rcc4all_runner.util.ifc_properties import build_property_key, get_property_value
from rcc4all_runner.util.references import (
    ElementRef,
    expr_key,
    guid_key,
    iter_resolved_elements,
)

Mode = Literal["include", "exclude"]
FilterOperator = Literal[
    "==", "!=", "<", ">", "<=", ">=", "contains", "starts_with", "ends_with"
]
MatchStrategy = Literal[
    "no_keyword_used",
    "all_elements_must_comply",
    "no_element_may_comply",
    "same_property_values_for_all_elements",
    "different_property_values_for_any_element",
    "different_elements_for_each_property_value",
]

# Reserved properties-dict key holding the space's upper-cased PredefinedType.
# Kept out of the regular 'Pset.Property' namespace so a filter row reading a
# bare 'PredefinedType' property cannot collide with the gate value.
_PREDEFINED_TYPE_KEY = "__PredefinedType__"


class SpacePropertyFilter(NodeModel):
    predefined_type: str = Field(
        default="",
        title="Predefined type",
        description=(
            "Optional IFCSPACE PredefinedType value. Empty means any predefined type. "
            "When set, only adjacent spaces whose PredefinedType equals this value "
            "(case-insensitive) satisfy the row."
        ),
    )
    property_set: str = Field(
        default="",
        title="Property set",
        description=(
            "Optional IFC PropertySet name (e.g. Pset_SpaceFireSafety). Empty means "
            "a direct IFC attribute is tried first, then every PropertySet is searched."
        ),
    )
    property_name: str = Field(
        default="",
        title="Property name",
        description=(
            "Name of the property or direct IFC attribute to read on the space "
            "(e.g. FireRisk, UnitId, PredefinedType, Name). Empty means no value "
            "comparison; at least one of 'predefined_type' and 'property_name' is "
            "required."
        ),
    )
    operator: FilterOperator = Field(
        default="==",
        title="Operator",
        description=(
            "Comparison operator used for value comparisons. Only '==' is allowed "
            "for the 'same_property_values_for_all_elements' and "
            "'different_property_values_for_any_element' strategies, which compare "
            "values for equality."
        ),
    )
    value: str = Field(
        default="",
        title="Value",
        description=(
            "Expected value to compare against. Required for property rows of "
            "'different_elements_for_each_property_value' (predefined-type rows "
            "need no value); optional for "
            "'different_property_values_for_any_element'; unused (forbidden) for "
            "'same_property_values_for_all_elements'. In 'no_keyword_used', "
            "'all_elements_must_comply', and 'no_element_may_comply' an empty "
            "value is a presence check: with '==' the space must have the "
            "property (a non-empty value, since values are trimmed), with '!=' "
            "it must not; every other operator requires a value."
        ),
    )

    @field_validator("predefined_type", "property_set", "property_name", "value")
    @classmethod
    def _strip_fields(cls, value: str) -> str:
        # Normalize the free-text fields once so downstream lookups, property
        # keys, and comparisons (and the XOR / value-required checks) all see
        # clean values. The operator is a controlled literal and is not stripped.
        return value.strip()

    @model_validator(mode="after")
    def _validate_filter(self) -> SpacePropertyFilter:
        # Fields are already normalized by _strip_fields; plain truthiness is
        # enough to tell a configured field from an empty one.
        has_type = bool(self.predefined_type)
        has_property = bool(self.property_name)
        if has_type and (
            has_property or self.property_set or self.value or self.operator != "=="
        ):
            raise ValueError(
                "A filter row is either a predefined_type row or a property row; "
                "'predefined_type' cannot be combined with 'property_set', "
                "'property_name', 'operator', or 'value'. Use one row per condition."
            )
        if not has_type and not has_property:
            raise ValueError(
                "A filter needs at least one of 'predefined_type' or 'property_name'."
            )
        return self


def _reject_empty_value_for_unsupported_operators(
    filters: list[SpacePropertyFilter],
) -> None:
    """Reject an empty 'value' unless it can act as a presence check.

    In the per-space strategies an empty value means "the space has the
    property" ('==') or "the space does not have it" ('!='); every other
    operator compares against a value and would silently never match (or
    always match) without one. Fields are already normalized by
    ``_strip_fields``, so plain truthiness is enough.
    """
    for filter in filters:
        if (
            filter.property_name
            and not filter.value
            and filter.operator not in ("==", "!=")
        ):
            raise ValueError(
                "An empty 'value' is only allowed with the '==' (the space has "
                "the property) or '!=' (the space does not have it) operator."
            )


class FilterElementsByAdjacentSpacesSettings(NodeModel):
    strategy: MatchStrategy = Field(
        default="no_keyword_used",
        title="Strategy",
        description=(
            "How the adjacent spaces of an element are evaluated into a match: "
            "'no_keyword_used' (element has at least one adjacent space; with filter "
            "rows, at least one space satisfies all rows), 'all_elements_must_comply' "
            "(every adjacent space satisfies all filter rows), 'no_element_may_comply' "
            "(no adjacent space satisfies the filter rows), "
            "'same_property_values_for_all_elements' (all adjacent spaces share the "
            "same value), 'different_property_values_for_any_element' (at least one "
            "value differs), or 'different_elements_for_each_property_value' "
            "(each filter row matches a distinct space). All value comparisons are "
            "case-insensitive."
        ),
    )
    mode: Mode = Field(
        default="include",
        title="Mode",
        description=(
            "'include' keeps elements for which the strategy evaluates to a match; "
            "'exclude' keeps elements for which it does not. Only applies to "
            "elements with at least one adjacent space; elements without any "
            "adjacent space are warned and dropped regardless of the mode."
        ),
    )
    filters: list[SpacePropertyFilter] = Field(
        default=[],
        title="Filter rows",
        description="Property conditions evaluated on the adjacent spaces.",
    )

    @model_validator(mode="after")
    def _validate_filters(self) -> FilterElementsByAdjacentSpacesSettings:
        filters = self.filters
        if self.strategy == "same_property_values_for_all_elements":
            if not filters:
                raise ValueError(
                    "'same_property_values_for_all_elements' requires at least one filter row."
                )
            for filter in filters:
                if filter.value:
                    raise ValueError(
                        "'same_property_values_for_all_elements' compares values for "
                        "equality and does not accept a row 'value'."
                    )
                if filter.operator != "==":
                    raise ValueError(
                        "'same_property_values_for_all_elements' compares values "
                        "for equality; only the '==' operator is allowed."
                    )
        elif self.strategy == "different_property_values_for_any_element":
            if not filters:
                raise ValueError(
                    "'different_property_values_for_any_element' requires at least one filter row."
                )
            for filter in filters:
                if filter.operator != "==":
                    raise ValueError(
                        "'different_property_values_for_any_element' compares values "
                        "for equality; only the '==' operator is allowed."
                    )
        elif self.strategy == "different_elements_for_each_property_value":
            if len(filters) < 2:
                raise ValueError(
                    "'different_elements_for_each_property_value' requires at least two "
                    "filter rows, each property row with a value."
                )
            for filter in filters:
                if not filter.predefined_type and not filter.value:
                    raise ValueError(
                        "'different_elements_for_each_property_value' requires a value "
                        "for every property row."
                    )
        elif self.strategy in ("all_elements_must_comply", "no_element_may_comply"):
            if not filters:
                raise ValueError(f"'{self.strategy}' requires at least one filter row.")
            _reject_empty_value_for_unsupported_operators(filters)
        elif self.strategy == "no_keyword_used":
            _reject_empty_value_for_unsupported_operators(filters)
        return self


class FilterElementsByAdjacentSpacesInputs(NodeModel):
    express_ids: list[str] = Field(
        title="Express IDs",
        description=(
            "Qualified element references (`<slug>:expr:<id>`) of the elements to filter "
            "(typically IfcWall). Bind an ifc_element_filter output here."
        ),
    )


class AdjacentSpace(NodeModel):
    space_reference: str = Field(
        title="Space reference",
        description="Qualified reference (`<slug>:expr:<id>`) of the adjacent space.",
    )
    space_name: str = Field(
        default="",
        title="Space name",
        description="Name of the adjacent space, or empty when unnamed.",
    )
    properties: dict[str, str] = Field(
        default={},
        title="Properties",
        description=(
            "Evaluated property values keyed by 'Pset.Property' (or bare 'Property'), "
            "for the filter rows configured in settings. When a row uses "
            "'predefined_type', the reserved key '__PredefinedType__' additionally "
            "holds the space's upper-cased PredefinedType."
        ),
    )


class FilteredElement(NodeModel):
    express_id: str = Field(
        title="Express ID",
        description="Qualified element reference (`<slug>:expr:<id>`).",
    )
    class_name: str = Field(
        title="Class name",
        description="IFC entity class (e.g. IFCWALL) or 'unknown'.",
    )
    adjacent_spaces: list[AdjacentSpace] = Field(
        default=[],
        title="Adjacent spaces",
        description="Ordered, de-duplicated list of spaces the element is adjacent to.",
    )


class FilterElementsByAdjacentSpacesResult(NodeModel):
    express_ids: list[str] = Field(
        default=[],
        title="Express IDs",
        description="Qualified references of the filtered elements.",
    )
    guids: list[str] = Field(
        default=[],
        title="GUIDs",
        description=(
            "Qualified GUID references (`<slug>:guid:<GlobalId>`) aligned with "
            "express_ids. Empty string for elements without a GlobalId."
        ),
    )
    elements: list[FilteredElement] = Field(
        default=[],
        title="Elements",
        description="Filtered elements with their discovered adjacent spaces.",
    )
    warnings: list[str] = Field(
        default=[],
        title="Warnings",
        description=(
            "Non-fatal diagnostics. Includes a per-element warning when an element "
            "has no adjacent space via IfcRelSpaceBoundary (such elements are dropped "
            "from the result regardless of mode/strategy), a per-element warning when "
            "a kept element has no GlobalId (its aligned guid entry is left empty), "
            "a model-level warning when a model has no IfcRelSpaceBoundary "
            "relationships at all, and a per-model warning when "
            "IfcExternalSpatialElement space boundaries are skipped (only IFCSPACE "
            "entities are used as adjacent spaces)."
        ),
    )


def _as_string(value: object | None) -> str:
    """Return a trimmed string for a value, or '' for None / missing values."""
    return "" if value is None else str(value).strip()


def _stringify(value: Any) -> str:
    """Convert a property value to a comparison/output string ('' for missing).

    Surrounding whitespace is trimmed so padded PropertySet values compare
    (and are reported) cleanly, mirroring the filter-field normalization.
    """
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value).lower()
    return str(value).strip()


def _to_number(value: Any) -> float | None:
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def _compare(actual: Any, operator: str, expected: str) -> bool:
    actual_string = _stringify(actual)
    if operator in {"<", ">", "<=", ">="}:
        actual_number = _to_number(actual)
        expected_number = _to_number(expected)
        if actual_number is None or expected_number is None:
            return False
        if operator == "<":
            return actual_number < expected_number
        if operator == ">":
            return actual_number > expected_number
        if operator == "<=":
            return actual_number <= expected_number
        return actual_number >= expected_number

    actual_lower = actual_string.lower()
    expected_lower = expected.lower()
    if operator == "==":
        return actual_lower == expected_lower
    if operator == "!=":
        return actual_lower != expected_lower
    if operator == "contains":
        return expected_lower in actual_lower
    if operator == "starts_with":
        return actual_lower.startswith(expected_lower)
    if operator == "ends_with":
        return actual_lower.endswith(expected_lower)
    raise ValueError(f"Unsupported filter operator '{operator}'.")


def _read_value(
    entity: Any,
    load_psets: Callable[[], dict[str, dict[str, Any]]],
    property_set: str,
    property_name: str,
) -> Any:
    """Read a value: a direct IFC attribute first, then a (lazy) PropertySet lookup.

    An existing-but-``None`` direct attribute (a common unset IFC attribute such
    as ``ObjectType``) does not short-circuit: the value falls through to the
    PropertySet search, matching the documented "attribute first, then every
    PropertySet" behaviour.
    """
    if not property_set:
        direct = getattr(entity, property_name, None)
        if direct is not None:
            return direct
    return get_property_value(entity, load_psets(), property_set, property_name)


def _property_key(filter: SpacePropertyFilter) -> str:
    return build_property_key(filter.property_set, filter.property_name)


def _space_properties(
    space: Any,
    filters: list[SpacePropertyFilter],
) -> dict[str, str]:
    if not filters:
        return {}
    psets: dict[str, dict[str, Any]] | None = None

    def _load_psets() -> dict[str, dict[str, Any]]:
        nonlocal psets
        if psets is None:
            from ifcopenshell.util.element import get_psets

            psets = get_psets(space)
        return psets

    props: dict[str, str] = {}
    for filter in filters:
        if filter.property_name:
            value = _read_value(
                space, _load_psets, filter.property_set, filter.property_name
            )
            props[_property_key(filter)] = _stringify(value)
        if filter.predefined_type:
            # Store the space's PredefinedType under a reserved key so the gate
            # and any predefined-type-only filter read through the same entry
            # without colliding with a bare 'PredefinedType' property.
            props[_PREDEFINED_TYPE_KEY] = _as_string(
                getattr(space, "PredefinedType", None)
            ).upper()
    return props


def _is_ifc_space(space: Any) -> bool:
    """True when ``space`` is an IFCSPACE (not an IfcExternalSpatialElement)."""
    return bool(space.is_a("IfcSpace"))


def _build_adjacency_map(
    model: Any,
    slug: str,
    settings: FilterElementsByAdjacentSpacesSettings,
) -> tuple[dict[int, list[AdjacentSpace]], list[str]]:
    """Build ``element_id -> [adjacent spaces]`` from ``IfcRelSpaceBoundary``.

    Returns ``(map, warnings)``. Only IFCSPACE entities count as adjacent
    spaces; IfcExternalSpatialElement boundaries (e.g. outdoor air) are skipped
    and reported. A space usually appears in several boundaries, so its name
    and property values are evaluated once per space and the ``AdjacentSpace``
    object is shared across elements.
    """
    try:
        relationships = model.by_type("IfcRelSpaceBoundary")
    except (AttributeError, RuntimeError, TypeError):
        return {}, [
            f"model '{slug}' could not resolve IfcRelSpaceBoundary "
            "relationships; the filter result is empty."
        ]
    if not relationships:
        return {}, [
            f"model '{slug}' contains no IfcRelSpaceBoundary "
            "relationships; the filter result is empty."
        ]

    adjacency: dict[int, list[AdjacentSpace]] = {}
    filters = settings.filters
    space_cache: dict[int, AdjacentSpace] = {}
    skipped_external = 0
    for rel in relationships:
        try:
            element = rel.RelatedBuildingElement
            space = rel.RelatingSpace
            if element is None or space is None:
                continue
            if not _is_ifc_space(space):
                # IfcRelSpaceBoundary.RelatingSpace may also be an
                # IfcExternalSpatialElement (outdoor air, ground); only IFCSPACE
                # entities are treated as adjacent spaces.
                skipped_external += 1
                continue

            space_id = space.id()
            entry = space_cache.get(space_id)
            if entry is None:
                entry = AdjacentSpace(
                    space_reference=expr_key(slug, space_id),
                    space_name=_as_string(getattr(space, "Name", None)),
                    properties=_space_properties(space, filters),
                )
                space_cache[space_id] = entry
            existing = adjacency.setdefault(element.id(), [])
            if not any(
                adj.space_reference == entry.space_reference for adj in existing
            ):
                existing.append(entry)
        except (AttributeError, RuntimeError, TypeError):
            continue

    model_warnings: list[str] = []
    if skipped_external:
        model_warnings.append(
            f"model '{slug}': {skipped_external} external spatial element(s) "
            "skipped; only IFCSPACE boundaries are used as adjacent spaces."
        )
    return adjacency, model_warnings


def _value(space: AdjacentSpace, filter: SpacePropertyFilter) -> str:
    # Only called for property rows (property_name is non-empty); predefined
    # type rows are evaluated directly against the reserved type key.
    return space.properties.get(_property_key(filter), "")


def _satisfies(space: AdjacentSpace, filter: SpacePropertyFilter) -> bool:
    # The filter is a conjunction over the adjacent space: an optional
    # PredefinedType gate (case-insensitive equality) followed by the property
    # comparison when a property_name is configured.
    if filter.predefined_type:
        actual = space.properties.get(_PREDEFINED_TYPE_KEY, "")
        expected = filter.predefined_type.upper()
        if actual.upper() != expected:
            return False
    if not filter.property_name:
        return True
    if not filter.value:
        # An empty value is a presence check: '==' keeps spaces that have the
        # property (any value), '!=' keeps spaces that do not. The settings
        # validator rejects every other operator with an empty value, so the
        # comparison below is only reached with a real value.
        has_property = bool(_value(space, filter))
        return has_property if filter.operator == "==" else not has_property
    return _compare(_value(space, filter), filter.operator, filter.value)


def _satisfies_all(space: AdjacentSpace, filters: list[SpacePropertyFilter]) -> bool:
    return all(_satisfies(space, filter) for filter in filters)


def _same_values(
    spaces: list[AdjacentSpace],
    filters: list[SpacePropertyFilter],
) -> bool:
    for filter in filters:
        if filter.predefined_type:
            # Type row: every adjacent space must carry the configured type.
            # A space without a PredefinedType yields "" and thus fails, so
            # missing data never counts as a match.
            expected = filter.predefined_type.lower()
            if any(
                space.properties.get(_PREDEFINED_TYPE_KEY, "").lower() != expected
                for space in spaces
            ):
                return False
        else:
            # Case-insensitive, consistent with the '==' operator semantics.
            values = {_value(space, filter).lower() for space in spaces}
            if len(values) != 1 or next(iter(values)) == "":
                return False
    return True


def _different_values(
    spaces: list[AdjacentSpace],
    filters: list[SpacePropertyFilter],
) -> tuple[bool, list[str]]:
    diagnostics: list[str] = []
    for filter in filters:
        if filter.predefined_type:
            # Type row: mixed types required — at least one space with the
            # configured type and at least one with a different (present) type.
            # A space without a PredefinedType is reported, not silently dropped.
            expected = filter.predefined_type.lower()
            types = [
                space.properties.get(_PREDEFINED_TYPE_KEY, "").lower()
                for space in spaces
            ]
            missing_types = [
                f"'{space.space_reference}'"
                for space, type_value in zip(spaces, types, strict=True)
                if not type_value
            ]
            if missing_types:
                diagnostics.append(
                    f"no PredefinedType in adjacent space(s) "
                    f"{', '.join(missing_types)}; missing types are not "
                    "counted as distinct"
                )
            present = [t for t in types if t]
            if not (expected in present and any(t != expected for t in present)):
                return False, diagnostics
        else:
            # Case-insensitive, consistent with the '==' operator semantics.
            values = [_value(space, filter).lower() for space in spaces]
            missing = [
                f"'{space.space_reference}'"
                for space, value in zip(spaces, values, strict=True)
                if not value
            ]
            if missing:
                diagnostics.append(
                    f"no value for '{_property_key(filter)}' in adjacent space(s) "
                    f"{', '.join(missing)}; missing values are not counted "
                    "as distinct"
                )
            present = [v for v in values if v]
            expected = filter.value.lower()
            if expected:
                if not (expected in present and any(v != expected for v in present)):
                    return False, diagnostics
            elif len(set(present)) < 2:
                return False, diagnostics
    return True, diagnostics


def _different_elements_per_filter(
    spaces: list[AdjacentSpace],
    filters: list[SpacePropertyFilter],
) -> bool:
    """True when each filter can be assigned to a distinct matching space.

    Solved as a system of distinct representatives (bipartite matching). Every
    filter must match a space, and no space may satisfy two different filters.
    """
    assigned: dict[int, int] = {}

    def _try_assign(filter_index: int, visited: set[int]) -> bool:
        for space_index in range(len(spaces)):
            if space_index in visited:
                continue
            if not _satisfies(spaces[space_index], filters[filter_index]):
                continue
            visited.add(space_index)
            if space_index not in assigned or _try_assign(
                assigned[space_index], visited
            ):
                assigned[space_index] = filter_index
                return True
        return False

    return all(_try_assign(filter_index, set()) for filter_index in range(len(filters)))


def _keyword_matches(
    spaces: list[AdjacentSpace],
    settings: FilterElementsByAdjacentSpacesSettings,
) -> tuple[bool, list[str]]:
    """Evaluate the configured strategy over a wall's adjacent spaces.

    The caller guarantees a non-empty ``spaces`` list: a wall with no adjacent
    space is handled by the gate in ``filter_elements_by_adjacent_spaces``
    (warned and dropped) before this function is reached.

    Returns ``(match, diagnostics)``. ``diagnostics`` holds per-element
    warnings about data-quality issues (e.g. an adjacent space missing a
    requested property value).
    """
    filters = settings.filters
    if settings.strategy == "no_keyword_used":
        if not filters:
            return True, []
        return any(_satisfies_all(space, filters) for space in spaces), []
    if settings.strategy == "all_elements_must_comply":
        return all(_satisfies_all(space, filters) for space in spaces), []
    if settings.strategy == "no_element_may_comply":
        return not any(_satisfies_all(space, filters) for space in spaces), []
    if settings.strategy == "same_property_values_for_all_elements":
        return _same_values(spaces, filters), []
    if settings.strategy == "different_property_values_for_any_element":
        return _different_values(spaces, filters)
    if settings.strategy == "different_elements_for_each_property_value":
        return _different_elements_per_filter(spaces, filters), []
    return False, []


@node()
async def filter_elements_by_adjacent_spaces(
    settings: FilterElementsByAdjacentSpacesSettings,
    inputs: FilterElementsByAdjacentSpacesInputs,
    context: ExecutionContext,
) -> FilterElementsByAdjacentSpacesResult:
    if not inputs.express_ids:
        return FilterElementsByAdjacentSpacesResult()

    adjacency_maps: dict[str, dict[int, list[AdjacentSpace]]] = {}
    warnings: list[str] = []

    def adjacency_for(slug: str) -> dict[int, list[AdjacentSpace]]:
        if slug not in adjacency_maps:
            models_map, model_warnings = _build_adjacency_map(
                context.resolve_model(slug), slug, settings
            )
            adjacency_maps[slug] = models_map
            warnings.extend(model_warnings)
        return adjacency_maps[slug]

    kept: list[tuple[ElementRef, str, list[AdjacentSpace], Any]] = []
    seen: set[tuple[str, int]] = set()
    for element, model in iter_resolved_elements(
        inputs.express_ids, context, node="filter_elements_by_adjacent_spaces"
    ):
        # De-duplicate the input list so a reference listed twice is not
        # processed twice (which would duplicate output entries and warnings).
        if (element.slug, element.express_id) in seen:
            continue
        seen.add((element.slug, element.express_id))

        try:
            entity = model.by_id(element.express_id)
        except RuntimeError:
            class_name = "unknown"
            entity = None
        else:
            class_name = entity.is_a().upper()

        spaces = adjacency_for(element.slug).get(element.express_id, [])
        # Gate (independent of mode/strategy): a wall with no discovered
        # adjacent space is never a candidate. It is warned and dropped.
        if not spaces:
            # The reason (no adjacent space via IfcRelSpaceBoundary) is
            # documented in the node docs; the warning only names the element.
            warnings.append(element.reference)
            continue
        strategy_match, diagnostics = _keyword_matches(spaces, settings)
        matches = strategy_match if settings.mode == "include" else not strategy_match
        for message in diagnostics:
            warnings.append(f"element '{element.reference}': {message}")
        if matches:
            kept.append((element, class_name, spaces, entity))

    express_ids: list[str] = []
    guids: list[str] = []
    elements: list[FilteredElement] = []

    for element, class_name, spaces, entity in kept:
        guid = (
            _as_string(getattr(entity, "GlobalId", None)) if entity is not None else ""
        )
        if not guid:
            # A matched element without a GlobalId stays in the result; only
            # its aligned guid entry is left empty and a warning is added.
            warnings.append(
                f"element '{element.reference}' has no GlobalId; its guid "
                "output is left empty."
            )
        express_ids.append(element.reference)
        guids.append(guid_key(element.slug, guid) if guid else "")
        elements.append(
            FilteredElement(
                express_id=element.reference,
                class_name=class_name,
                adjacent_spaces=spaces,
            )
        )

    return FilterElementsByAdjacentSpacesResult(
        express_ids=express_ids,
        guids=guids,
        elements=elements,
        warnings=warnings,
    )
