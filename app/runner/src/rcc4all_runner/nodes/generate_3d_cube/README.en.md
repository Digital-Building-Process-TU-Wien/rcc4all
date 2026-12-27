---
title: Generate 3D Cube
description: Create a 3D cuboid geometry with configurable size, position offset, and rotation offset for clash detection.
categories: 3D operation
---

Creates a 3D box geometry and stores it so downstream nodes (such as **Collision Detection** or **Measurement**) can check clearances or overlaps.

## Settings

- **Position Offset (+X, +Y, +Z)** & **Rotation Offset (+X°, +Y°, +Z°)**: Added to any incoming position/rotation from **Base elements** (leave at `0` to use incoming values directly; rotation follows the right-hand rule).
- **Size (W, H, D)**: Positive width, height, and depth of the cuboid.
- **Object ID** (required): Unique identifier for the generated geometry within the workflow run.

## Inputs & Outputs

- **Base elements** (optional): Connect **Set 3D Position & Rotation** or **Get Element Creation Position Door** to place the cube relative to an element (uses the first entry in the list).
- **Object IDs**: Connect directly to **Collision Detection** (**List A** or **List B**) or **Measurement**.
