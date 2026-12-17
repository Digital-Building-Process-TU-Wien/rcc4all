---
title: Eigenschaft abrufen
description: Liest Eigenschaftswerte aus IFC-Elementen für die Weiterverarbeitung.
categories: IFC
---

Liest ausgewählte IFC-Eigenschaftswerte der verbundenen **Elemente** aus und gruppiert sie entsprechend dem gewählten **Ausgabemodus**.

## Einstellungen

- **Auswahltabelle** (unterstützt **CSV importieren** / **CSV exportieren**):
  - **Entität** (optional): Auf eine bestimmte IFC-Klasse einschränken oder auf **Beliebiges Element** belassen.
  - **Pset** (optional): Auf ein PropertySet einschränken oder auf **Beliebige PSET** belassen, um alle PropertySets zu durchsuchen.
  - **Eigenschaft** (erforderlich): Name der auszulesenden Eigenschaft.
- **Ausgabemodus**:
  - **Pro explizitem Element** — ein Eintrag pro individuellem Element.
  - **Pro Elementklasse** — eindeutige Werte und Häufigkeiten gruppiert nach IFC-Klasse.
  - **Ohne Elementklassen-Unterscheidung** — eindeutige Werte und Häufigkeiten über alle Eingabeelemente zusammengefasst.

## Eingänge & Ausgaben

- **Elemente** (erforderlich): Eingabeelemente aus **Ifc Element Filter**.
- **Elemente** / **Klassen** / **Eigenschaften**: Werden entsprechend dem gewählten **Ausgabemodus** befüllt.
