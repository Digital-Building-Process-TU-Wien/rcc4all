---
title: Light Exposure
description: OIB-RL-3 daylight exposure check comparing each room's unobstructed opening area against its floor area, including overhang, room depth, and planar clear view checks.
categories: geometry,validation
---

Checks daylight exposure (OIB-RL-3) for rooms based on opening cap surfaces from **Opening Surface**. For each opening, shadows from **Obstacles** are subtracted under clear view and angled light incidence, and each room's exposed opening area is compared against the required ratio of its floor area.

## How to use

1. Run **Opening Surface** with **Output type** set to **Cap surfaces**, **Spaces** connected, and **Cap face** set to **Opposite the space**, then connect its **Openings** output here.
2. Connect **Obstacles** to an **Ifc Element Filter** selecting potentially obstructing building elements (walls, slabs, columns, balconies, neighboring buildings).
3. Optionally enable and configure **Overhang bonus** (with **Overhang obstacles** connected), **Room depth**, **Planar clear view**, **Room shape coefficient**, or connect **Wintergarden spaces** for glazed anterooms.

## Outputs

- **Elements**: Per-room check results ready for **BCF Output** or **Light Exposure IFC Generator** (**Spaces** input).
- **Openings**: Per-opening exposure details and helper geometry for **Light Exposure IFC Generator**.
- **Passed spaces** / **Failed spaces** and summary counts.
