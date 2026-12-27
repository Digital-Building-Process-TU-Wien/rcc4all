---
title: Öffnungsflächen
description: Ermittelt pro Öffnung der Eingangs-Bauteile die Öffnungsgeometrie (Volumen, Deckelflächen oder Schnittflächen).
categories: geometry
---

Ermittelt für jede Öffnung der verbundenen **Bauteile** (z. B. Wände, Decken oder Dächer) die Öffnungsgeometrie und speichert sie für nachgelagerte Geometrieprüfungen oder den IFC-Export.

## Einstellungen

- **Ausgabetyp**:
  - **Volumen (Hülle)** (Standard) — wasserdichter geschlossener Körper, der den Öffnungsraum füllt.
  - **Deckelflächen** — offener Flächensatz der Deckelflächen an den Bauteiloberflächen.
  - **Schnittflächen** — offener Flächensatz der Laibungs-/Schnittflächen rund um die Öffnung.
- **Raumauswahl** (nur verfügbar für **Deckelflächen**):
  - Verbinden Sie **Räume**, um pro Öffnung gezielt eine Deckelfläche anhand angrenzender Räume auszuwählen.
  - Wählen Sie **Deckelfläche**: **Dem Raum zugewandt** (Standard) oder **Dem Raum abgewandt (gegenüberliegend)**.

## Eingänge & Ausgaben

- **Bauteile** (erforderlich): Bauteile aus einem vorgelagerten **Ifc Element Filter**.
- **Räume** (optional): Räume zur Auswahl der Deckelflächen-Seite bei **Deckelflächen**.
- **Geometrie-Keys** / **Öffnungen**: Verbinden Sie **Geometrie-Keys** mit **Messung** oder **Kollisionserkennung**, oder **Öffnungen** mit **Belichtung** oder **Öffnungsflächen-IFC-Generator**.
