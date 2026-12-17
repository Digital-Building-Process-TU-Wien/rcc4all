---
title: Geometrieprojektion
description: Projiziert Geometrien auf eine Ebene durch den Weltursprung und speichert jeden flachen Grundriss für nachgelagerte Prüfungen.
categories: Geometry
---

Projiziert jede Eingangsgeometrie auf eine Ebene durch den Weltursprung und speichert den flachen 2D-Grundriss als generierte Geometrie. Verwenden Sie diesen Node vor **Kollisionserkennung** (für 2D-Grundriss-Überlappungen) oder **Messung** (**Oberfläche**), um projizierte Flächen zu berechnen.

## Einstellungen

- **Projektionsnormale**: Normalenvektor der Projektionsebene. Nutzen Sie die Vorlagen (**XY-Ebene (Z)** für Grundrisse in Draufsicht, **YZ-Ebene (X)**, **XZ-Ebene (Y)**) oder geben Sie eigene X-, Y-, Z-Werte ein.

## Eingänge & Ausgaben

- **Geometrien** (erforderlich): Zu projizierende Elemente oder Geometrien.
- **Projizierte Geometrien**: Erzeugte flache Grundrisse, direkt verbindbar mit **Kollisionserkennung** oder **Messung**.
- **Fehler**: Geometrien, die nicht projiziert werden konnten.
