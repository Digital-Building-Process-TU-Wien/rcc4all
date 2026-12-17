---
title: Collision Detection
description: Detect clashes between two geometry lists — supporting 3D volumes, 2D footprints, and mixed pairs.
categories: geometry,collision
---

Tests every geometry in **List A** against every geometry in **List B** and reports colliding pairs. Both lists may come from different IFC models or from generated geometries (such as projected footprints or 3D cubes).

## How to use

1. Connect **List A** and **List B** to upstream element or geometry outputs (both are required).
2. Choose a **Mode**:
   - **Boolean (report collisions only)** — reports which pairs collide.
   - **Intersection mesh (store overlap geometry)** — additionally stores each overlap geometry so downstream nodes (such as **Measurement**) can measure overlap volume or area.

## Notes

- **3D × 3D** pairs are checked volumetrically; face-only contact does not count as a collision.
- **2D × 2D** pairs (e.g. projected footprints) are checked on their shared plane; edge- or point-only contact does not count as a collision.
- **3D × 2D** pairs slice the 3D element on the footprint's plane and check the resulting overlap.
- Self-pairs and parent/child IFC decomposition pairs within the same model are skipped automatically.
