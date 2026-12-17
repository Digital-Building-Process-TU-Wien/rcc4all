---
title: Ifc Element Filter
description: Filter IFC entities using table-based include and exclude rules.
categories: IFC, Filter, Advanced
---

Selects IFC elements from a model (or narrows an existing selection) using a table of **Include** and **Exclude** rules. All enabled **Include** rows are combined (OR), then **Exclude** rows are subtracted.

## Settings

Add filter rows (or use **Import CSV** / **Export CSV**):

- **Mode**: **Include** adds matches, **Exclude** removes matches, **Disabled** ignores the row.
- **Entity**: IFC class (e.g. `IFCWALL`, `IFCDOOR`, `IFCSPACE`).
- **Predef.** (optional): IFC `PredefinedType` (manual entries match user-defined `ObjectType`).
- **Pset** / **Property** / **Op** / **Value** (optional): Filter by direct IFC attributes (`Attributes`) or PropertySet values.

## Inputs & Outputs

- **Model** (optional): Connect a **File Input** to scan a secondary IFC model (defaults to the main model).
- **Elements** (optional): Narrow an upstream element list instead of scanning the whole model.
- **Elements** / **GUIDs** (output): Matching elements ready to connect to any downstream node.
