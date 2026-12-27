---
title: Opening Surface
description: Extracts opening geometry (watertight volume, cap surfaces, or cut surfaces) for every opening in the input host elements.
categories: geometry
---

Retrieves the opening geometry for every opening in the connected **Host elements** (such as walls, slabs, or roofs) and stores it for downstream geometric checks or IFC export.

## Settings

- **Output type**:
  - **Volume (envelope)** (default) — watertight closed solid filling the opening void.
  - **Cap surfaces** — open face set of the opening's cap faces on the host surfaces.
  - **Cut surfaces** — open face set of the reveal / cut faces around the opening.
- **Space selection** (only available for **Cap surfaces**):
  - Connect **Spaces** to select only the cap per opening that matches an adjacent space.
  - Choose **Cap face**: **Facing the space** (default) or **Opposite the space**.

## Inputs & Outputs

- **Host elements** (required): Host elements from an upstream **Ifc Element Filter**.
- **Spaces** (optional): Spaces used to pick a specific cap side when **Output type** is **Cap surfaces**.
- **Geometry keys** / **Openings**: Feed **Geometry keys** into **Measurement** or **Collision Detection**, or feed **Openings** into **Light Exposure** or **Opening Surface IFC Generator**.
