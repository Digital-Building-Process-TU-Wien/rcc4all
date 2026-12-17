---
title: Filter Elements by Adjacent Spaces
description: Filter IFC elements (e.g. walls) by the properties of their adjacent spaces.
categories: IFC, Filter
---

Takes a list of IFC elements (such as walls) and keeps only those whose adjacent spaces satisfy the configured **Strategy** and **Filter rows**. Adjacent spaces are discovered automatically from the IFC model's space boundaries.

## Settings

- **Strategy**: How adjacent spaces are evaluated:
  - **No keyword used** — at least one adjacent space matches all filter rows.
  - **All elements must comply** — every adjacent space matches all filter rows.
  - **No element may comply (except ...)** — no adjacent space matches the filter rows.
  - **Same property values for all elements** — all adjacent spaces share the same value for each row (leave **Value** empty).
  - **Different property values for any element** — adjacent spaces differ in value for each row.
  - **Different elements for each property value** — each filter row matches a distinct adjacent space (requires at least two rows).
- **Mode**: **Include** keeps matching elements; **Exclude** keeps non-matching elements (among elements that have at least one adjacent space).
- **Filter rows**: Property or attribute conditions evaluated on the adjacent spaces.

## Notes

- Elements with no adjacent space are skipped and reported in **Warnings**.
- To combine multiple strategies (AND logic), chain multiple **Filter Elements by Adjacent Spaces** nodes by connecting **Elements** → **Elements**.
