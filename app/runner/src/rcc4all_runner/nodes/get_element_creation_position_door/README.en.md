---
title: Get Element Creation Position Door
description: Extract footprint points (P1–P7) and orientation from IFC door openings for placing downstream 3D geometry.
categories: IFC, Geometry
---

Finds the bottom-elevation footprint of each door opening (P1–P7) and outputs the chosen insertion point and rotation, ready to connect to **Generate 3D Cube** (e.g. for wheelchair turning-circle or clearance checks).

## Settings

- **Choose point**: Pick one of the seven footprint points shown in the **Footprint Overview** diagram — corners (**P1–P4**), front/back midpoints (**P5–P6**), or center (**P7**).
- **Space selection** (optional):
  - Connect **Spaces** to orient the footprint relative to an adjacent space.
  - Choose **Footprint side**: **Facing the space** (default) or **Opposite the space** (**P7** always stays at the centroid).

## Inputs & Outputs

- **Elements** (required): Doors (or host elements) from **Ifc Element Filter**.
- **Spaces** (optional): Adjacent spaces from **Ifc Element Filter**.
- **Elements** (output): Position and rotation per door, ready to connect to **Generate 3D Cube** (**Base elements**).
