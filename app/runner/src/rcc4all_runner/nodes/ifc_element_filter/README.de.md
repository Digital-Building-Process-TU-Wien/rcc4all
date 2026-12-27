---
title: Ifc Element Filter
description: Filtert IFC-Entitäten mit tabellenbasierten Einschließen- und Ausschließen-Regeln.
categories: IFC, Filter, Advanced
---

Wählt IFC-Elemente aus einem Modell aus (oder grenzt eine bestehende Auswahl weiter ein) mithilfe einer Tabelle aus **Einschließen**- und **Ausschließen**-Regeln. Alle aktiven **Einschließen**-Zeilen werden kombiniert (ODER), anschließend werden **Ausschließen**-Zeilen abgezogen.

## Einstellungen

Fügen Sie Filterzeilen hinzu (oder nutzen Sie **CSV importieren** / **CSV exportieren**):

- **Modus**: **Einschließen** fügt Treffer hinzu, **Ausschließen** entfernt Treffer, **Deaktiviert** ignoriert die Zeile.
- **Entität**: IFC-Klasse (z. B. `IFCWALL`, `IFCDOOR`, `IFCSPACE`).
- **Def.-Typ** (optional): IFC-`PredefinedType` (manuelle Einträge prüfen den benutzerdefinierten `ObjectType`).
- **Pset** / **Eigenschaft** / **Op** / **Wert** (optional): Filtern nach direkten IFC-Attributen (`Attributes`) oder PropertySet-Werten.

## Eingänge & Ausgaben

- **Modell** (optional): Verbinden Sie eine **Datei-Eingabe**, um ein sekundäres IFC-Modell zu durchsuchen (Standard: Hauptmodell).
- **Elemente** (optional): Grenzt eine vorgelagerte Elementliste ein, statt das gesamte Modell zu durchsuchen.
- **Elemente** / **GUIDs** (Ausgabe): Passende Elemente, direkt verbindbar mit allen nachgelagerten Nodes.
