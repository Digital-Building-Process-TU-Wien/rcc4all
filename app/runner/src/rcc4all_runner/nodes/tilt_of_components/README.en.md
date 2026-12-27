---
title: Tilt of Components
description: Measure the tilt of building components relative to the horizontal plane and flag components outside configured angle or slope limits.
categories: geometry
---

Measures the tilt angle (relative to the horizontal plane) of IFC building components and checks each component against the configured threshold. Results can be connected directly to **BCF Output** or downstream to **Pipe Port Flow Check**.

## Settings

- **Element category**:
  - **2D elements** — measures the two largest flat faces (walls, slabs, roofs).
  - **1D elements** — measures the longitudinal axis of elongated elements (columns, beams, pipes, ducts).
  - **Pipe fittings** — traces pipe paths between sockets (bends, tees, crosses, reducers) and checks both slope and interior sag.
- **Comparison method**: Choose when a component is flagged as failed (**Maximum tilt**, **Minimum tilt**, **Inside interval**, **Outside interval**, or **Exact value**), along with the corresponding limit(s) in **Degrees (°)** or **Percent slope (%)**, and **Tolerance (°)**.
- **Horizontal separation angle (°)** (*2D only*): Maximum horizontal (x,y-plane) angle deviation between adjacent facets to be merged into one surface — needed for curved surfaces (must be at least `1°`).
- **Sag tolerance (m)** (*Pipe fittings only*): Maximum depth of a local dip along a traced fitting path before it is flagged, even if the overall slope passes.

## Inputs & Outputs

- **Elements** (required): Building components from **Ifc Element Filter**.
- **Elements** (output): Check results ready for **BCF Output**, plus **Passed elements**, **Failed elements**, and summary counts.
