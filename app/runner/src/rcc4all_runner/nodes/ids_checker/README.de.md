---
title: IDS Checker
description: Validiert IFC-Elemente gegen eine IDS-Datei (Information Delivery Specification).
categories: validation
---

Validiert die verbundenen IFC-Elemente gegen alle Spezifikationen in der ausgewählten `.ids`-Datei und trennt bestandene und fehlgeschlagene Elemente.

## Einstellungen

- **Ausgewählte IDS-Datei** (erforderlich): Wählen Sie eine `.ids`-Datei aus dem lokalen Ordner `.dev-files`.
- **Detaillierten Report generieren**: Ergänzt Ergebnisse pro Spezifikation. Wählen Sie ein **Report-Format** (**JSON** oder **HTML**), um zusätzlich eine Report-Datei im Ausgabeordner zu speichern.

## Eingänge & Ausgaben

- **Elemente** (erforderlich): Zu validierende Elemente aus **Ifc Element Filter**.
- **Bestandene Elemente** / **Fehlgeschlagene Elemente**: Kombinierte Ergebnisse (immer vorhanden), sowie **Spezifikationsergebnisse** und **Report-Pfad** bei aktiviertem Detailreport.
