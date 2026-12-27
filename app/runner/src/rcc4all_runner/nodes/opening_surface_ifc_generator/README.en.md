---
title: Opening Surface IFC Generator
description: Builds a self-contained IFC4X3 model of opening surfaces placed into the source model's spatial structure.
categories: geometry
---

Exports the opening geometries produced by **Opening Surface** into a standalone **IFC4X3** file, keeping the source model's project, site, building, and storey hierarchy so the file can be inspected in any IFC viewer.

## Settings

- **Output filename**: Name of the exported IFC file (default `opening_surface_model.ifc`), saved in the workflow's output folder.

## Inputs & Outputs

- **Openings** (required): Connect **Openings** from **Opening Surface**.
- **Output path** / **Element count** / **Storey count**: Summary of the generated IFC file.
