---
title: Ermittle Einfügepunkt Tür
description: Ermittelt Fußpunktpunkte (P1–P7) und Ausrichtung von IFC-Türöffnungen zur Platzierung nachgelagerter 3D-Geometrien.
categories: IFC, Geometrie
---

Ermittelt die Grundfläche auf Bodenhöhe für jede Türöffnung (P1–P7) und gibt den gewählten Einfügepunkt samt Rotation aus — direkt verbindbar mit **3D-Würfel erzeugen** (z. B. für Bewegungsflächen- oder Kollisionsprüfungen).

## Einstellungen

- **Punkt wählen**: Wählen Sie einen der sieben Punkte aus der **Fußpunkt-Übersicht** — Ecken (**P1–P4**), Mittelpunkte (**P5–P6**) oder Zentrum (**P7**).
- **Raumauswahl** (optional):
  - Verbinden Sie **Räume**, um die Grundfläche relativ zu einem angrenzenden Raum auszurichten.
  - Wählen Sie **Grundflächenseite**: **Dem Raum zugewandt** (Standard) oder **Dem Raum abgewandt (gegenüberliegend)** (**P7** bleibt stets der Mittelpunkt).

## Eingänge & Ausgaben

- **Elemente** (erforderlich): Türen (oder Bauteile) aus **Ifc Element Filter**.
- **Räume** (optional): Angrenzende Räume aus **Ifc Element Filter**.
- **Elemente** (Ausgabe): Position und Rotation pro Tür, verbindbar mit **3D-Würfel erzeugen** (**Basiselemente**).
