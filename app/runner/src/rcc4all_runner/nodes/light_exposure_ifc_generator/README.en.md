---
title: Light Exposure IFC Generator
description: Exports the computed daylight geometry (clear-view prisms, light-incidence prisms, exposed opening areas, and sight slabs) as a standalone IFC4X3 model grouped by room.
categories: geometry
---

Generates a standalone IFC4X3 model containing the daylight geometry calculated by **Light Exposure** — clear-view prisms, angled light-incidence prisms, reduced exposed areas, and planar sight slabs — placed in the source model's storey structure and grouped per room with light-entry properties and quantities.

## Settings

- **Output filename**: Target filename for the generated IFC file (default `light_exposure_model.ifc`).

## Inputs & Outputs

- **Openings** (required): Connect to the **Openings** output of **Light Exposure**.
- **Spaces** (required): Connect to the **Elements** output of **Light Exposure**.
- **Output path**: Path of the written IFC4X3 file, plus **Element count**, **Group count**, and **Storey count**.
