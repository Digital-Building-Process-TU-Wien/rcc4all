---
title: Vergleich
description: Vergleicht gemessene numerische Werte mit einem Zielwert oder Bereich und erzeugt Prüfergebnisse für die BCF-Ausgabe.
categories: validation
---

Vergleicht numerische Werte (typischerweise aus **Messung**) gegen einen Zielwert oder Bereich und erzeugt strukturierte Prüfergebnisse für die **BCF-Ausgabe**.

## Einstellungen

- **Bedingung**: Einzelwert (**=**, **≠**, **<**, **≤**, **>**, **≥**) oder Bereich (**zwischen**, **außerhalb**).
- **Zielwert** / **Bereich**: Erwarteter Wert oder **Min** / **Max**-Grenzen mit **Inkl. Min** / **Inkl. Max**.
- **Absolute Toleranz**: Optionale Toleranz rund um den Zielwert oder die Bereichsgrenzen.

## Eingänge & Ausgaben

- **Werte** (erforderlich): Verbinden Sie **Messungen** aus **Messung**.
- **Prüfparameter** (erforderlich): Verbinden Sie **Typ** aus **Messung**, damit jedes Prüfergebnis einen Parameternamen erhält.
- **Einheit** (optional): Verbinden Sie **Einheit** aus **Messung**, damit Vorlagen in **BCF-Ausgabe** Einheiten zusammen mit den Werten anzeigen.
- **Elemente** (Ausgabe): Prüfergebnisse für **BCF-Ausgabe**, plus **Bestandene Elemente**, **Fehlgeschlagene Elemente** und Zusammenfassungszähler.
