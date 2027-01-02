---
title: LOI-Check
description: Check IFC property values against expected target values using table-based rules.
categories: IFC
---

Evaluates each input element against the property rules in the comparison table and produces results ready for **BCF Output**.

## Settings

Add one rule per row in the table (or use **Import CSV** / **Export CSV**):

- **Component** (optional): Limit the rule to an IFC class (e.g. `IFCWALL`). Leaving **Any Element** on any row tests all input elements.
- **Pset** (optional): PropertySet name; leave as **Any PSET** to search all property sets.
- **Property** (required): Property name to check.
- **Condition**: String (`equals`, `not equals`, `contains`, `one of`), numeric (`<`, `≤`, `>`, `≥`, `between`, `outside`), boolean (`is true`, `is false`), or presence (`is filled`, `is empty`, `is present`).
- **Target value**: Expected value (use a dot for decimals, e.g. `0.25`). For **between** / **outside**, set **Min**, **Max**, and inclusivity.

## Inputs & Outputs

- **Elements** (required): Elements to check from **Ifc Element Filter**.
- **Elements** (output): Structured check results ready for **BCF Output**, alongside **Passed elements**, **Failed elements**, and summary counts.
