---
title: Pipe Port Flow Check
description: Checks whether pipe outlets lie strictly above or below their inlets according to the required flow direction.
categories: geometry
---

Validates the flow direction of pipe segments and fittings by comparing the elevations of their outlet (`SOURCE`) and inlet (`SINK`) ports. Pair it downstream of **Tilt of Components** to verify both slope magnitude and flow direction.

## Settings

- **Required flow direction**:
  - **Rising (outlet above inlet)** (default) — passes only when every outlet lies strictly above every inlet.
  - **Falling (outlet below inlet)** — passes only when every outlet lies strictly below every inlet.

Horizontal pairs (equal elevation) fail in both directions. Elements without usable inlet/outlet ports are flagged as failed.

## Inputs & Outputs

- **Elements** (required): Elements from **Tilt of Components** (**Passed elements**) or **Ifc Element Filter**.
- **Elements** (output): Check results ready for **BCF Output**, plus **Passed elements**, **Failed elements**, and summary counts.
