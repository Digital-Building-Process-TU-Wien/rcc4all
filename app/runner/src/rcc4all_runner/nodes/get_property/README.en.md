---
title: Get Property
description: Read property values from IFC entities for downstream processing.
categories: IFC
---

Reads selected IFC property values from the connected **Elements** and groups them according to the chosen **Output mode**.

## Settings

- **Selections table** (supports **Import CSV** / **Export CSV**):
  - **Entity** (optional): Restrict to a specific IFC class, or leave as **Any Element**.
  - **Pset** (optional): Restrict to a PropertySet, or leave as **Any PSET** to search all property sets.
  - **Property** (required): Name of the property to read.
- **Output mode**:
  - **Per explicit element** — one entry per individual element.
  - **Per element class** — distinct values and counts grouped by IFC class.
  - **Without element class distinction** — distinct values and counts aggregated across all input elements.

## Inputs & Outputs

- **Elements** (required): Input elements from **Ifc Element Filter**.
- **Elements** / **Classes** / **Properties**: Populated according to the selected **Output mode**.
