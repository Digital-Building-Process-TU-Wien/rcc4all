---
title: 3D-Würfel erzeugen
description: Erstellt eine 3D-Quader-Geometrie mit konfigurierbaren Abmessungen, Positions-Offset und Rotations-Offset für die Kollisionserkennung.
categories: 3D operation
---

Erzeugt eine 3D-Quader-Geometrie und speichert sie, damit nachgelagerte Nodes (wie **Kollisionserkennung** oder **Messung**) Abstände oder Überlappungen prüfen können.

## Einstellungen

- **Position-Offset (+X, +Y, +Z)** & **Rotations-Offset (+X°, +Y°, +Z°)**: Werden zur eingehenden Position/Rotation aus **Basiselemente** addiert (bei `0` werden die Eingangswerte direkt verwendet; Rotation folgt der Rechte-Hand-Regel).
- **Abmessungen (B, H, T)**: Positive Breite, Höhe und Tiefe des Quaders.
- **Objekt-ID** (erforderlich): Eindeutige Kennung für die erzeugte Geometrie innerhalb eines Workflow-Laufs.

## Eingänge & Ausgaben

- **Basiselemente** (optional): Verbinden Sie **3D-Position und Rotation setzen** oder **Ermittle Einfügepunkt Tür**, um den Quader relativ zu einem Element zu platzieren (verwendet den ersten Eintrag der Liste).
- **Objekt-IDs**: Direkt verbindbar mit **Kollisionserkennung** (**Liste A** oder **Liste B**) oder **Messung**.
