---
title: Öffnungsflächen-IFC-Generator
description: Erstellt ein eigenständiges IFC4X3-Modell aus Öffnungsflächen in der räumlichen Struktur des Quellmodells.
categories: geometry
---

Exportiert die von **Öffnungsflächen** erzeugten Öffnungsgeometrien in eine eigenständige **IFC4X3**-Datei und übernimmt dabei Projekt-, Grundstücks-, Gebäude- und Geschossstruktur des Quellmodells zur Prüfung in jedem IFC-Viewer.

## Einstellungen

- **Ausgabedateiname**: Dateiname der erzeugten IFC-Datei (Standard `opening_surface_model.ifc`), gespeichert im Ausgabeordner des Workflows.

## Eingänge & Ausgaben

- **Öffnungen** (erforderlich): Verbinden Sie **Öffnungen** aus **Öffnungsflächen**.
- **Ausgabepfad** / **Elementanzahl** / **Geschossanzahl**: Zusammenfassung der erzeugten IFC-Datei.
