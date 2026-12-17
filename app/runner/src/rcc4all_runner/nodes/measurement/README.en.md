---
title: Measurement
description: Compute geometric measurements (volume, surface area, component height, minimum distance, or distance to reference) for IFC elements or generated geometries.
categories: Measurement
---

Computes geometric measurements per element or element pair and outputs the measured values (in metres, m², or m³) for downstream nodes such as **Comparison**.

## Settings

- **Measurement Type**:
  - **Volume** — 3D volume of each element (m³). Requires closed (watertight) geometry.
  - **Surface Area** — total surface area of each element (m²).
  - **Component Height** — extent along the configured **Direction** vector (default: **Z Axis (Height)**).
  - **Minimum Distance Between Elements** — minimal surface-to-surface distance between pairs. Connect **List A** alone to measure all pairs within it, or connect both **List A** and **List B** to measure every pair between the two lists.
  - **Distance to Reference** — minimal distance from each element to a **Point** or **Plane** defined by **Reference Point** (and **Plane Normal** for planes).

## Inputs & Outputs

- **List A**: Elements or geometries to measure (also accepts overlap geometries from **Collision Detection**).
- **List B**: Second list for **Minimum Distance Between Elements** (ignored in all other modes).
- **Measurements**: Measured value (or error) per element or pair, ready to connect to **Comparison**.
