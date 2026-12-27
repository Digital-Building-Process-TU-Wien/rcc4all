---
title: BCF-Ausgabe
description: Wandelt Ergebnisse von Prüf-Nodes in eine BCF-3.0-Issue-Datei mit Element-Viewpoints um.
categories: Ausgabe
---

Erstellt eine **BCF-3.0**-Issue-Datei aus einem vorgelagerten Prüf-Node (**LOI-Check**, **Neigung von Bauteilen**, **Prüfung der Rohr-Flussrichtung**, **Belichtung** oder **Vergleich**). Jedes Element wird zu einem Topic, das alle zugehörigen Prüfungen bündelt, inklusive Viewpoints mit farblicher Hervorhebung der betroffenen Elemente.

## Verwendung

1. Verbinden Sie **Elemente** mit der Ausgabe **Elemente** eines Prüf-Nodes (z. B. **LOI-Check**, **Neigung von Bauteilen**, **Prüfung der Rohr-Flussrichtung**, **Belichtung** oder **Vergleich**).
2. Legen Sie **Ausgabedatei** (Standard `check-results.bcf`; unterstützt `{timestamp}`) und **Enthaltene Elemente** (**Fehlgeschlagen**, **Bestanden** oder **Alle**) fest.
3. Wählen Sie den **Ausgabemodus**:
   - **Automatisch** (empfohlen) — erzeugt automatisch passende Titel und Beschreibungen für jede Prüfbedingung.
   - **Manuell** — passen Sie **Titelvorlage** und **Beschreibungsvorlage** mit Platzhaltern an.

## Häufige Platzhalter

- Element: `{id}`, `{guid}`, `{name}`, `{class_name}` (sowie `{name_a}` / `{name_b}` bei paarweisen Prüfungen)
- Prüfung: `{check_parameter}`, `{actual}`, `{expected}`, `{unit}`, `{condition_symbol}`, `{expected_min}`, `{expected_max}`
- Automatik-Helfer: `{expectation}`, `{actual_display}`, `{failure_reason}`
