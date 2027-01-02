---
title: LOI-Check
description: Prüft IFC-Eigenschaftswerte anhand tabellenbasierter Regeln gegen erwartete Zielwerte.
categories: IFC
---

Prüft jedes Eingabeelement gegen die Eigenschaftsregeln in der Tabelle und erzeugt Ergebnisse, die direkt an **BCF-Ausgabe** weitergegeben werden können.

## Einstellungen

Fügen Sie pro Zeile eine Regel hinzu (oder nutzen Sie **CSV importieren** / **CSV exportieren**):

- **Komponente** (optional): Begrenzt die Regel auf eine IFC-Klasse (z. B. `IFCWALL`). Ist mindestens eine Zeile auf **Beliebiges Element** gesetzt, werden alle Eingabeelemente geprüft.
- **Pset** (optional): Name des PropertySets; **Beliebige PSET** durchsucht alle PropertySets.
- **Eigenschaft** (erforderlich): Name der zu prüfenden Eigenschaft.
- **Bedingung**: Text (**gleich**, **ungleich**, **enthält**, **einer von**), numerisch (**<**, **≤**, **>**, **≥**, **zwischen**, **außerhalb**), boolesch (**ist wahr**, **ist falsch**) oder Vorhandensein (**ist gefüllt**, **ist leer**, **ist vorhanden**).
- **Zielwert**: Erwarteter Wert (Dezimalzahlen mit Punkt, z. B. `0.25`). Bei **zwischen** / **außerhalb** legen Sie **Min**, **Max** und Inklusivität fest.

## Eingänge & Ausgaben

- **Elemente** (erforderlich): Zu prüfende Elemente aus **Ifc Element Filter**.
- **Elemente** (Ausgabe): Strukturierte Prüfergebnisse für **BCF-Ausgabe**, zusätzlich **Bestandene Elemente**, **Fehlgeschlagene Elemente** und Zusammenfassungszähler.
