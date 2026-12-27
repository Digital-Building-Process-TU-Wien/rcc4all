---
title: Belichtung IFC-Generator
description: Exportiert die berechnete Tageslichtgeometrie (Sichtprismen, Lichtprismen, belichtete Öffnungsflächen und Sichtbänder) als eigenständiges IFC4X3-Modell mit Raumgruppen.
categories: geometry
---

Erzeugt ein eigenständiges IFC4X3-Modell mit der von **Belichtung** berechneten Tageslichtgeometrie — Sichtprismen, schräge Lichtprismen, reduzierte belichtete Öffnungsflächen und planare Sichtbänder — eingeordnet in die Geschossstruktur des Quellmodells und pro Raum mit Belichtungskennwerten gruppiert.

## Einstellungen

- **Ausgabedateiname**: Zieldateiname der erzeugten IFC-Datei (Standard `light_exposure_model.ifc`).

## Eingänge & Ausgaben

- **Öffnungen** (erforderlich): Mit der Ausgabe **Öffnungen** von **Belichtung** verbinden.
- **Räume** (erforderlich): Mit der Ausgabe **Elemente** von **Belichtung** verbinden.
- **Ausgabepfad**: Pfad der erzeugten IFC4X3-Datei sowie **Elementanzahl**, **Gruppenanzahl** und **Geschossanzahl**.
