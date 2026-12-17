---
title: Neigung von Bauteilen
description: Misst die Neigung von Bauteilen relativ zur Horizontalebene und kennzeichnet Bauteile außerhalb der konfigurierten Winkelgrenzen.
categories: geometry
---

Misst den Neigungswinkel (in Grad, relativ zur Horizontalen) von IFC-Bauteilen und prüft jedes Bauteil gegen den konfigurierten Grenzwert. Die Ergebnisse können direkt mit **BCF-Ausgabe** verbunden werden.

## Einstellungen

- **Elementkategorie**:
  - **2D** — misst die beiden größten ebenen Flächen (Wände, Decken, Dächer).
  - **1D** — misst die Längsachse (Stützen, Träger).
- **Vergleichsmethode**: Wählen Sie, wann ein Bauteil als fehlgeschlagen gekennzeichnet wird (**Größer als Untergrenze**, **Kleiner als Obergrenze**, **Innerhalb des Intervalls** oder **Außerhalb des Intervalls**), sowie die zugehörigen Grenzwerte und **Toleranz (°)**.
- **Horizontal-Trennwinkel (°)**: Maximale Abweichung des Horizontalwinkels (x,y-Ebene) zwischen benachbarten Teilflächen, damit sie zu einer Fläche zusammengefasst werden — erforderlich für gekrümmte Flächen (mindestens `1°`).

## Eingänge & Ausgaben

- **Elemente** (erforderlich): Bauteile aus **Ifc Element Filter**.
- **Elemente** (Ausgabe): Prüfergebnisse für **BCF-Ausgabe**, plus **Bestandene Elemente**, **Fehlgeschlagene Elemente** und Zusammenfassungszähler.
