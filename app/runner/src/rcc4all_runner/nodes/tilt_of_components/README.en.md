---
title: Tilt of Components
description: Measure the tilt of building components relative to the horizontal plane and flag components outside configured angle limits.
categories: geometry
---

Measures the tilt angle (in degrees, relative to horizontal) of IFC building components and checks each component against the configured threshold. Results can be connected directly to **BCF Output**.

## Settings

- **Element category**:
  - **2D** — measures the two largest flat faces (walls, slabs, roofs).
  - **1D** — measures the longitudinal axis (columns, beams).
- **Comparison method**: Choose the condition that flags a component as failed (**Greater than lower limit**, **Less than upper limit**, **Inside interval**, or **Outside interval**), along with the corresponding limit(s) and **Tolerance (°)**.
- **Horizontal separation angle (°)**: Maximum horizontal (x,y-plane) angle deviation between adjacent triangle facets to be merged into one surface — needed for curved surfaces (must be at least `1°`).

## Inputs & Outputs

- **Elements** (required): Building components from **Ifc Element Filter**.
- **Elements** (output): Check results ready for **BCF Output**, plus **Passed elements**, **Failed elements**, and summary counts.
