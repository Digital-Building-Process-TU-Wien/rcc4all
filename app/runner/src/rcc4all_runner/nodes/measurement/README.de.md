---
title: Messung
description: Berechnet geometrische Messungen (Volumen, Oberfläche, Bauteilhöhe, minimaler Abstand oder Abstand zu Referenz) für IFC-Elemente oder generierte Geometrien.
categories: Messung
---

Berechnet geometrische Messungen pro Element oder Elementpaar und gibt die Messwerte (in Metern, m² oder m³) für nachgelagerte Nodes wie **Vergleich** aus.

## Einstellungen

- **Messungstyp**:
  - **Volumen** — 3D-Volumen jedes Elements (m³). Erfordert geschlossene (wasserdichte) Geometrie.
  - **Oberfläche** — gesamte Oberfläche jedes Elements (m²).
  - **Bauteilhöhe** — Ausdehnung entlang des konfigurierten Vektors **Richtung** (Standard: **Z-Achse (Höhe)**).
  - **Minimaler Abstand zwischen Elementen** — kleinster Oberflächenabstand zwischen Paaren. Verbinden Sie nur **Liste A**, um alle Paare innerhalb der Liste zu messen, oder **Liste A** und **Liste B**, um jedes Paar zwischen beiden Listen zu messen.
  - **Abstand zu Referenz** — kleinster Abstand jedes Elements zu einem **Punkt** oder einer **Ebene**, definiert über **Referenzpunkt** (und **Ebenennormale** bei Ebenen).

## Eingänge & Ausgaben

- **Liste A**: Zu messende Elemente oder Geometrien (akzeptiert auch **Schnittgeometrien** aus **Kollisionserkennung**).
- **Liste B**: Zweite Liste für **Minimaler Abstand zwischen Elementen** (in allen anderen Modi ignoriert).
- **Messungen**: Messwert (oder Fehler) pro Element oder Paar, direkt verbindbar mit **Vergleich**.
