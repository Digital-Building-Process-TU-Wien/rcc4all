---
title: IDS Checker
description: Validate IFC elements against an IDS (Information Delivery Specification) file.
categories: validation
---

Validates the connected IFC elements against all specifications in the selected `.ids` file and separates passing and failing elements.

## Settings

- **Selected IDS file** (required): Pick an `.ids` file from the local `.dev-files` folder.
- **Generate detailed report**: Adds per-specification results. Choose a **Report Format** (**JSON** or **HTML**) to also write a report file to the workflow output folder.

## Inputs & Outputs

- **Elements** (required): Elements to validate from **Ifc Element Filter**.
- **Passed elements** / **Failed elements**: Combined validation results (always produced), plus **Specification results** and **Report path** when detailed reporting is enabled.
