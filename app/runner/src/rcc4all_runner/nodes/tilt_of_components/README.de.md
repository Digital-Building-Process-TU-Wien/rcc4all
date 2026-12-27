---
title: Neigung von Bauteilen
description: Misst die Neigung von Bauteilen relativ zur Horizontalebene und kennzeichnet Bauteile außerhalb der konfigurierten Winkel- oder Gefällegrenzen.
categories: geometry
---

Misst den Neigungswinkel (relativ zur Horizontalen) von IFC-Bauteilen und prüft jedes Bauteil gegen den konfigurierten Grenzwert. Die Ergebnisse können direkt mit **BCF-Ausgabe** oder nachgelagert mit **Prüfung der Rohr-Flussrichtung** verbunden werden.

## Einstellungen

- **Element-Kategorie**:
  - **2D-Elemente** — misst die beiden größten ebenen Flächen (Wände, Decken, Dächer).
  - **1D-Elemente** — misst die Längsachse länglicher Bauteile (Stützen, Träger, Rohre, Leitungen).
  - **Rohrformstücke** — vollzieht den Rohrverlauf zwischen Stutzen nach (Bögen, T-Stücke, Kreuze, Reduzierungen) und prüft sowohl Gefälle als auch inneren Durchhang.
- **Vergleichsmethode**: Wählen Sie, wann ein Bauteil als fehlgeschlagen gekennzeichnet wird (**Maximalwinkel**, **Mindestwinkel**, **Innerhalb des Intervalls**, **Außerhalb des Intervalls** oder **Exakter Wert**), zusammen mit den zugehörigen Grenzwerten in **Grad (°)** oder **Gefälle in Prozent (%)** sowie **Toleranz (°)**.
- **Horizontaler Trennungswinkel (°)** (*nur 2D*): Maximale Abweichung des Horizontalwinkels (x,y-Ebene) zwischen benachbarten Teilflächen, damit sie zu einer Fläche zusammengefasst werden — erforderlich für gekrümmte Flächen (mindestens `1°`).
- **Durchhangtoleranz (m)** (*nur Rohrformstücke*): Maximale Tiefe einer lokalen Senke entlang eines nachvollzogenen Formstückverlaufs, bevor sie gekennzeichnet wird — auch wenn das Gesamtgefälle ausreicht.

## Eingänge & Ausgaben

- **Elemente** (erforderlich): Bauteile aus **Ifc Element Filter**.
- **Elemente** (Ausgabe): Prüfergebnisse für **BCF-Ausgabe**, plus **Bestandene Elemente**, **Fehlgeschlagene Elemente** und Zusammenfassungszähler.
