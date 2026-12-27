---
title: Prüfung der Rohr-Flussrichtung
description: Prüft, ob Rohr-Ausläufe entsprechend der erforderlichen Flussrichtung strikt über oder unter ihren Einläufen liegen.
categories: geometry
---

Prüft die Flussrichtung von Rohrstrecken und Formstücken durch Vergleich der Höhen ihrer Auslauf- (`SOURCE`) und Einlauf-Anschlussstellen (`SINK`). Kombinieren Sie den Node nachgelagert zu **Neigung von Bauteilen**, um sowohl Gefällegröße als auch Fließrichtung zu prüfen.

## Einstellungen

- **Erforderliche Flussrichtung**:
  - **Steigend (Auslauf über Einlauf)** (Standard) — besteht nur, wenn jeder Auslauf strikt über jedem Einlauf liegt.
  - **Fallend (Auslauf unter Einlauf)** — besteht nur, wenn jeder Auslauf strikt unter jedem Einlauf liegt.

Waagerechte Paare (gleiche Höhe) bestehen in beiden Richtungen nicht. Elemente ohne nutzbare Einlauf-/Auslauf-Anschlussstellen werden als fehlgeschlagen gekennzeichnet.

## Eingänge & Ausgaben

- **Elemente** (erforderlich): Elemente aus **Neigung von Bauteilen** (**Bestandene Elemente**) oder **Ifc Element Filter**.
- **Elemente** (Ausgabe): Prüfergebnisse für **BCF-Ausgabe**, plus **Bestandene Elemente**, **Fehlgeschlagene Elemente** und Zusammenfassungszähler.
