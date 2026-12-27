---
title: Kollisionserkennung
description: Erkennt Kollisionen zwischen zwei Geometrielisten — für 3D-Volumen, 2D-Grundrisse und gemischte Paare.
categories: Geometrie,Kollision
---

Testet jede Geometrie aus **Liste A** gegen jede Geometrie aus **Liste B** und meldet kollidierende Paare. Beide Listen dürfen aus unterschiedlichen IFC-Modellen oder aus generierten Geometrien (z. B. projizierten Grundrissen oder 3D-Würfeln) stammen.

## Verwendung

1. Verbinden Sie **Liste A** und **Liste B** mit vorgelagerten Element- oder Geometrie-Ausgaben (beide sind Pflichteingänge).
2. Wählen Sie einen **Modus**:
   - **Boolean (nur Kollisionen melden)** — meldet, welche Paare kollidieren.
   - **Überlappungsgeometrie speichern** — speichert zusätzlich jede Schnittgeometrie, damit nachgelagerte Nodes (z. B. **Messung**) Volumen oder Fläche der Überlappung berechnen können.

## Hinweise

- **3D × 3D**-Paare werden volumetrisch geprüft; reine Flächenberührung zählt nicht als Kollision.
- **2D × 2D**-Paare (z. B. projizierte Grundrisse) werden auf ihrer gemeinsamen Ebene geprüft; reine Kanten- oder Punktberührung zählt nicht als Kollision.
- **3D × 2D**-Paare schneiden das 3D-Element auf der Grundrissebene und prüfen die entstehende Überlappung.
- Selbstpaare sowie Eltern-/Kind-Beziehungen innerhalb desselben IFC-Modells werden automatisch übersprungen.
