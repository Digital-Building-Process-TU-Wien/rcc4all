---
title: Comparison
description: Compare measured numeric values against a target value or range and produce check results for BCF Output.
categories: validation
---

Compares numeric values (typically from **Measurement**) against a target value or range and outputs structured check results that feed directly into **BCF Output**.

## Settings

- **Condition**: Single-value (`=`, `≠`, `<`, `≤`, `>`, `≥`) or range (**between**, **outside**).
- **Target value** / **Range**: Expected number or **Min** / **Max** bounds with **Incl. min** / **Incl. max** toggles.
- **Absolute tolerance**: Optional tolerance applied around the target or range boundaries.

## Inputs & Outputs

- **Values** (required): Connect **Measurements** from **Measurement**.
- **Check parameter** (required): Connect **Type** from **Measurement** so each check result has a parameter name.
- **Unit** (optional): Connect **Unit** from **Measurement** so **BCF Output** templates display units alongside values.
- **Elements** (output): Check results ready for **BCF Output**, plus **Passed elements**, **Failed elements**, and summary counts.
