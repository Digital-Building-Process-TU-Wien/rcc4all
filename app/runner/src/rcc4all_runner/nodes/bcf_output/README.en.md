---
title: BCF Output
description: Turn checking-node results into a BCF 3.0 issue file with element viewpoints.
categories: Output
---

Creates a **BCF 3.0** issue file from an upstream checking node (**LOI-Check**, **Tilt of Components**, **Pipe Port Flow Check**, **Light Exposure**, or **Comparison**). Each element becomes one topic merging its checks, with viewpoints highlighting the affected element(s).

## How to use

1. Connect **Elements** to the **Elements** output of a checking node (such as **LOI-Check**, **Tilt of Components**, **Pipe Port Flow Check**, **Light Exposure**, or **Comparison**).
2. Set **Output filename** (default `check-results.bcf`; supports `{timestamp}`) and **Included elements** (**Failed**, **Passed**, or **All**).
3. Choose **Output Mode**:
   - **Auto** (recommended) — fills in clear, condition-aware titles and descriptions automatically.
   - **Manual** — customize **Title template** and **Description template** using placeholders.

## Common Placeholders

- Element: `{id}`, `{guid}`, `{name}`, `{class_name}` (and `{name_a}` / `{name_b}` for pair-based checks)
- Check: `{check_parameter}`, `{actual}`, `{expected}`, `{unit}`, `{condition_symbol}`, `{expected_min}`, `{expected_max}`
- Auto-mode helpers: `{expectation}`, `{actual_display}`, `{failure_reason}`
