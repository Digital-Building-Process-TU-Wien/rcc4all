---
title: Filter Elements by Adjacent Spaces
description: Filter IFC elements (e.g. walls) by the properties of the spaces they are adjacent to, discovering the adjacent spaces through IfcRelSpaceBoundary relationships.
categories: IFC, Filter
---

The `filter_elements_by_adjacent_spaces` node takes a list of IFC elements
(typically `IfcWall`) and keeps only those for which the properties of their
*adjacent spaces* satisfy a configured strategy. The adjacent spaces are
**not** provided by the user — they are discovered through the model's
`IfcRelSpaceBoundary` relationships.

For every input element the node reads the space-boundary relationships where
the element is the `RelatedBuildingElement` and collects the `RelatingSpace`.
Only `IfcSpace` entities count as adjacent spaces — an `IfcExternalSpatialElement`
(e.g. outdoor air) on an exterior boundary is skipped and reported in `warnings`.
The element's adjacent spaces are then
evaluated together with a `strategy` and optional filter rows (property
conditions). A wall is a positive match when the strategy evaluates to `True`
over its adjacent spaces; `mode` then decides whether to keep positive matches
(`include`) or keep the rest (`exclude`, among elements that have at least one
adjacent space).

## Use case example

- Given all walls of a model, keep only the walls that bound spaces of a
  particular unit (same `UnitId` across all adjacent spaces).
- Keep walls that separate two different room types (distinct values).
- Exclude corridors: keep walls where **no** adjacent space is a corridor.

## Combining several strategies (chaining)

An element is always evaluated against a single `strategy`. To apply several
strategies at once (e.g. "every adjacent space is a balcony" **and** "no
adjacent space is a corridor"), simply chain multiple
`filter_elements_by_adjacent_spaces` nodes: connect an `express_ids` output to
the `express_ids` input of the next node. An element is kept only when it
satisfies **every** chained strategy — the chain forms the intersection (AND) of
the individual strategies:

```
[ifc_element_filter] → [Strategy A] → [Strategy B] → [Strategy C] → …
```

Benefits: no extra logic is needed, every intermediate node shows which
elements satisfied which strategy (useful for tracing), and the chain stays
readable because each node holds a single strategy.

**Important:** the chain is an **intersection**. As soon as you need a **union**
("keep an element if it satisfies *any* strategy"), chaining is no longer
sufficient — the node design would need to be extended.

## Settings

| Setting | Type | Default | Description |
|---------|------|---------|-------------|
| Strategy | enum | `no_keyword_used` | How the adjacent spaces are evaluated into a match (see below). |
| Mode | enum | `include` | `include` keeps elements for which the strategy matches; `exclude` keeps elements for which it does not. |
| Filter rows | `list` | `[]` | Property conditions evaluated on the adjacent spaces (see below). |

### Strategy

Each strategy evaluates the element's adjacent spaces differently and needs a
different number of filter rows:

| Strategy | Meaning | Row rule |
|----------|---------|------------|
| `no_keyword_used` | Element has at least one adjacent space; with filter rows, at least one space satisfies all rows. | any |
| `all_elements_must_comply` | Element has at least one adjacent space **and** every adjacent space satisfies all filter rows. | ≥ 1 row |
| `no_element_may_comply` | Element has at least one adjacent space **and** no adjacent space satisfies the filter rows ("except …"). | ≥ 1 row |
| `same_property_values_for_all_elements` | Element has at least one adjacent space and all adjacent spaces share the same (non-empty) value for every filter row. | ≥ 1 row, *no value*, only `==` |
| `different_property_values_for_any_element` | Element has at least one adjacent space and, per filter row, at least one space differs in value (or, with a value, at least one equals **and** at least one differs). | ≥ 1 row, value optional, only `==` |
| `different_elements_for_each_property_value` | Every filter row can be matched to a **distinct** adjacent space (system of distinct representatives / bipartite matching). | ≥ 2 rows, each *property* row with a value (predefined-type rows need none) |

Any element with **no** adjacent space (via `IfcRelSpaceBoundary`) is warned
automatically and **dropped** from the result – regardless of `mode` and
`strategy`. The strategy and mode only apply once an element has at least one
adjacent space. Use the `warnings` output to detect the vacuous case.

### Filter row

A filter row is a condition on the adjacent spaces (always `IFCSPACE`). A row
is either a **predefined type row** or a **property row** — never both: when
`predefined_type` is set, the remaining fields must stay empty (the operator
stays `==`). Use one row per condition. Free-text fields and the property values
read from the model are trimmed before evaluation; all comparisons are
case-insensitive. A property row reads its
value from a direct IFC attribute **or** a PropertySet property
(`property_set` + `property_name`), attribute first when no `property_set` is
given:

| Field | Type | Description |
|-------|------|-------------|
| `predefined_type` | `str` | `IFCSPACE` `PredefinedType` value for a predefined type row. Only adjacent spaces whose `PredefinedType` equals this value (case-insensitive) satisfy the row. Cannot be combined with the property fields below. |
| `property_set` | `str` | Optional IFC PropertySet name (e.g. `Pset_SpaceFireSafety`) for a property row. Empty tries a direct attribute first, then searches every PropertySet. |
| `property_name` | `str` | Name of the property or direct IFC attribute (e.g. `FireRisk`, `UnitId`, `PredefinedType`, `Name`). Required for a property row; at least one of `predefined_type` and `property_name` is required per row. |
| `operator` | enum | `==`, `!=`, `<`, `>`, `<=`, `>=`, `contains`, `starts_with`, `ends_with`. Only `==` is allowed for the two equality strategies (`same_property_values_for_all_elements`, `different_property_values_for_any_element`). |
| `value` | `str` | Expected value to compare against. Required for every property row of `different_elements_for_each_property_value` (predefined-type rows there need no value); optional for `different_property_values_for_any_element`; **forbidden** for `same_property_values_for_all_elements`. In `no_keyword_used`, `all_elements_must_comply`, and `no_element_may_comply` an empty value is a **presence check**: with `==` the space must have the property (a non-empty value, since values are trimmed), with `!=` it must not; every other operator requires a value. |

An empty `value` is interpreted per strategy: a presence check ("the space has
/ does not have the property", only with `==` and `!=`) in `no_keyword_used`,
`all_elements_must_comply`, and `no_element_may_comply`; "at least two
distinct values" in `different_property_values_for_any_element`; forbidden or
required in the remaining strategies. For the presence check, a property whose
value is empty after trimming is treated as absent.

## Inputs

- **Express IDs** (required): a list of fully qualified element references
  (`<slug>:expr:<id>`). Typically bound to the output of an `ifc_element_filter`.
  An unbound required input fails validation; an empty bound list returns an
  empty result.

## Outputs

The result is a filter list plus a structured per-element breakdown. The
executor wraps every node result in an envelope `{ label, type, result }`,
where the `result` object carries only the fields below:

- `express_ids`: qualified references of the filtered elements (those kept by
  the mode).
- `guids`: qualified GUID references (`<slug>:guid:<GlobalId>`) for the same
  elements, aligned with `express_ids`. Elements without a `GlobalId` are kept
  in both lists; their `guids` entry is left empty and a per-element warning is
  added.
- `warnings`: non-fatal diagnostics: one entry per dropped element (its
  qualified reference; see *Strategy* for why such elements are dropped), a
  per-element message when a kept element has no `GlobalId`, a per-element
  message when an adjacent space lacks a value that
  `different_property_values_for_any_element` compares (missing values are not
  counted as distinct), and model-level messages when a model has no
  `IfcRelSpaceBoundary` relationships or contains skipped
  `IfcExternalSpatialElement` boundaries.
- `elements`: ordered list of
  - `express_id` (qualified reference), `class_name` (IFC class or `unknown`)
  - `adjacent_spaces`: ordered, de-duplicated list of
    - `space_reference` (qualified reference of the space)
    - `space_name` (the space's `Name`, or empty)
    - `properties`: evaluated property values keyed by `Pset.Property` (or bare
      `Property`) for the configured filter rows; for rows that use
      `predefined_type`, the reserved key `__PredefinedType__` additionally
      holds the space's upper-cased `PredefinedType`

The node only resolves `IfcRelSpaceBoundary` relationships — it does not read or
tessellate any geometry, so it is cheap to run.
