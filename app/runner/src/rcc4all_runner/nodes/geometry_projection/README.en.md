---
title: Geometry Projection
description: Project geometries onto a plane through the world origin and store each flat footprint for downstream checks.
categories: Geometry
---

Projects each input geometry onto a plane through the world origin and stores the flat 2D footprint as generated geometry. Use this before **Collision Detection** (for 2D footprint overlap checks) or **Measurement** (**Surface Area**) to compute projected area.

## Settings

- **Projection Normal**: Normal vector of the projection plane. Use the presets (**XY Plane (Z)** for top-down footprints, **YZ Plane (X)**, **XZ Plane (Y)**) or enter custom X, Y, Z coordinates.

## Inputs & Outputs

- **Geometries** (required): Elements or geometries to project.
- **Projected geometries**: Resulting flat footprints, ready to connect to **Collision Detection** or **Measurement**.
- **Errors**: Any geometries that could not be projected.
