---
title: Ermittle Einfügepunkt Tür
description: Ermittelt Fußpunktpunkte (P1-P7) von IFC-Türöffnungen für die Elementerstellung.
categories: IFC, Geometrie
---

Der `get_element_creation_position_door` Node extrahiert Fußpunktpunkte aus der Grundfläche von IFC-Türöffnungen. Er verwendet das `ObjectPlacement` jeder Öffnung, um die Weltkoordinaten auf Bodenhöhe zu berechnen.

Werden **Raum-Express-IDs** gebunden, beschreiben die Punkte die Seite, die dem zugeordneten angrenzenden Raum zugewandt ist, statt der platzierungsbasierten Standardseite: P1–P6 wechseln auf die raumzugewandte Seite (oder die gegenüberliegende, gemäß der Einstellung **Raumfläche**), P7 bleibt der Centroid. Räume auf beiden Seiten ergeben einen Eintrag pro Seite.

## Die 7 Punkte

```
     Vorne
     ┌───────────┬───────────┐
    P1           P5          P2
     │           │           │
     │   ╲       │       ╱   │
     │     ╲     │     ╱     │
     │       ╲   │   ╱       │
     │         ╲ │ ╱         │
     │     P7  ● │           │  ← Zentrum (Centroid)
     │         ╱ │ ╲         │
     │       ╱   │   ╲       │
     │     ╱     │     ╲     │
     │   ╱       │       ╲   │
     │           │           │
    P4           P6          P3
     └───────────┴───────────┘
     Hinten
```

**Hinweis:** 
- P1-P4: 4 Eckpunkte (clockwise sortiert, Startpunkt: nächste Ecke zur Placement Location)
- P5: Mittelpunkt zwischen P1 und P2
- P6: Mittelpunkt zwischen P3 und P4
- P7: Centroid (geometrischer Mittelpunkt)
- P1-P6 erfordern mindestens 4 Bottom-Vertices
- Für Öffnungen mit 3 Bottom-Vertices wird nur P7 berechnet
- Bei >4 Bottom-Vertices: OBB-basierte (Oriented Bounding Box) Eckpunktbestimmung
- „Vorne" ist die Öffnungsrichtung (das lokale +Y des Placements); mit gebundenem Raum-Eingang die Seite, die dem zugeordneten angrenzenden Raum zugewandt ist (bei Räumen auf beiden Seiten ein Eintrag pro Seite)

## Einstellungen

| Name | Typ | Standard | Beschreibung |
|------|-----|----------|--------------|
| `point_index` | `1-7` | `7` | Welcher Fußpunkt zurückgegeben werden soll: 1-4 = Eckpunkte (clockwise), 5-6 = Mittelpunkte, 7 = Zentrumspunkt. P1-P6 erfordern mindestens 4 Bottom-Vertices. |
| `space_surface` | `"facing_space" \| "opposite"` | `"facing_space"` | Welche Grundflächenseite die Punkte bei gebundenem Raum-Eingang beschreiben: die dem zugeordneten angrenzenden Raum zugewandte Seite oder die gegenüberliegende. P1-P6 wechseln auf die gewählte Seite, P7 bleibt der Centroid. Ohne Wirkung bei ungebundenem Raum-Eingang. |

## Eingänge

| Name | Typ | Beschreibung |
|------|-----|-------------|
| `express_ids` | `list[str]` | Liste von IFC-Tür- (oder Wand-)Referenzen im Format `<slug>:expr:<id>` (z.B. `main:expr:18334`). Alle IDs in der Liste werden verarbeitet. |
| `space_express_ids` | `list[str] \| None` | Optionale Liste von IFC-Raumreferenzen (`<slug>:expr:<id>`), die wählen, welche Grundflächenseite die Punkte beschreiben. Hier den Ausgang eines `ifc_element_filter` (Räume) binden. Ein **gebundener** Eingang aktiviert die Auswahl — auch wenn er leer gebunden ist, dann kann kein Raum matchen und jedes Element wird übersprungen (leeres Ergebnis); ein **ungebundener** Eingang (Standard) behält die platzierungsbasierte Seite. |

## Ausgänge

| Name | Typ | Beschreibung |
|------|-----|-------------|
| `elements` | `list[ElementPositionResult]` | Liste von Element-Positionen. Ein Eintrag pro verarbeitetem Element — bei Räumen auf beiden Seiten des Bauteils einer pro Seite. |

## ElementPositionResult-Struktur

| Name | Typ | Beschreibung |
|------|-----|-------------|
| `element_type` | `str` | Der IFC-Entitätstyp (IfcDoor, IfcWall). |
| `express_id` | `str` | Die qualifizierte Referenz (`<slug>:expr:<id>`). Bei Räumen auf beiden Seiten von beiden Einträgen geteilt. |
| `point_index` | `int` | Welcher Punkt zurückgegeben wurde (1-7). P1-P6 erfordern mindestens 4 Bottom-Vertices. |
| `position` | `list[float]` | Weltkoordinaten `[x, y, z]` in Metern auf Bodenhöhe (auf 3 Dezimalstellen gerundet). |
| `rotation` | `ElementRotation \| None` | Euler-Rotationswinkel (X°, Y°, Z°) in Grad (0-360). None wenn Placement nicht verfügbar. |
| `selected_surface` | `"front" \| "back" \| None` | Welche Grundflächenseite der Punkt bei aktiver Raumauswahl beschreibt: `front` (die Seite, die dem zugeordneten angrenzenden Raum dieses Eintrags zugewandt ist) oder `back` (die gegenüberliegende). Ohne Raumauswahl `null`. |
| `adjacent_space_ref` | `str \| None` | Qualifizierte Referenz des zugeordneten angrenzenden Raums, der die Seite dieses Eintrags gewählt hat. Ohne Raumauswahl `null`. |

## Auswahl des angrenzenden Raums

Ein **gebundener** **Raum-Express-IDs**-Eingang definiert neu, welche Seite der Grundfläche „vorne" ist: Der Node liest die `IfcRelSpaceBoundary`-Beziehungen des Bauteils für die gebundenen Räume aus und ermittelt, auf welcher Seite des Bauteils diese liegen. Ein **ungebundener** Eingang behält die platzierungsbasierte Standardseite.

- Mit `space_surface = "facing_space"` (Standard) beschreiben P1/P2/P5 die Seite, die dem zugeordneten Raum zugewandt ist; mit `"opposite"` die gegenüberliegende Seite. P7 (Centroid) bewegt sich nie.
- Räume auf **beiden Seiten** des Bauteils ergeben **zwei Einträge**, einen pro Seite: Jeder beschreibt die Punkte, die seinem eigenen Raum zugewandt sind (`adjacent_space_ref` nennt ihn) — bei `point_index = 1` liegt also ein Eintrag auf jeder Wandseite. Für P7 tragen beide Einträge denselben Centroid. Wer Elemente zählt, sollte nach `express_id` deduplizieren.
- Elemente, deren Bauteil von keinem gebundenen Raum begrenzt wird, werden **übersprungen**: kein Ergebniseintrag, kein Zähler. Eine gebundene, aber **leere** Raumliste begrenzt kein Bauteil, daher wird jedes Element übersprungen und das Ergebnis ist leer.
- Die Seite wird nur gedreht, wenn sie eindeutig ist: Die Raumrichtung muss parallel zur lokalen Y-Achse der Öffnung (der Öffnungsrichtung) verlaufen. Andernfalls wird das Element übersprungen, statt zu raten.

Türen ermitteln ihre Seite über die Wand, die ihre Öffnung trägt; `IfcWall`-Eingaben sind ihr eigenes Bauteil. Typische Verschaltung: Ein `ifc_element_filter` mit `IfcDoor` (oder `IfcWall`) speist die **Express-IDs**, ein zweiter `ifc_element_filter` mit `IfcSpace` — z. B. alle Räume eines Brandabschnitts — speist die **Raum-Express-IDs**.

## ElementRotation-Struktur

| Name | Typ | Beschreibung |
|------|-----|-------------|
| `rotation_x` | `float` | Rotation um globale X-Achse in Grad (0-360). |
| `rotation_y` | `float` | Rotation um globale Y-Achse in Grad (0-360). |
| `rotation_z` | `float` | Rotation um globale Z-Achse in Grad (0-360). |

## Beispiel

### Einzelne Tür (P7)

Eingabe:
```json
{
  "settings": {
    "point_index": 7
  },
  "inputs": {
    "express_ids": ["main:expr:18334"]
  }
}
```

Ausgabe:
```json
{
  "elements": [
    {
      "element_type": "IfcDoor",
      "express_id": "main:expr:18334",
      "point_index": 7,
      "position": [0.906, 0.0, 0.0],
      "rotation": {
        "rotation_x": 0.0,
        "rotation_y": 0.0,
        "rotation_z": 90.0
      }
    }
  ]
}
```

## Algorithmus

1. Jede `IfcDoor`-Entität per Express-ID laden und das zugehörige `IfcOpeningElement` über `IfcRelFillsElement` finden
2. Zugehörige Wand über `IfcRelVoidsElement` finden (für Thickness Detection und Raumseiten-Ermittlung)
3. 3D-Geometrie des Openings tessellieren und Bottom-Vertices (minimale Z-Höhe) extrahieren
4. Bei 4+ Bottom-Vertices: Vertices ins lokale Koordinatensystem transformieren, die Vorderachse (lokal +Y, bzw. die Raumrichtung bei gebundenen Räumen) als Trennlinie für Vorder-/Rückseite verwenden, P1-P4 via X-min/max Zuordnung, P5-P6 als Mittelpunkte, P7 als Centroid berechnen und zurück ins Weltkoordinatensystem transformieren
5. Bei >4 Bottom-Vertices: OBB (Oriented Bounding Box) berechnen und 4 extreme Eckpunkte via Min/Max bestimmen
6. Thickness Detection: Opening- und Wand-Dicke vergleichen, bei >1% Toleranz Opening-Vertices auf Wand-Grenzen clippen (placement-aligned)
7. Bei <4 Bottom-Vertices: Nur P7 (Centroid) berechnen
8. Rotation: Vollständige Placement-Matrix aus `ObjectPlacement` berechnen, Euler-Winkel (X, Y, Z) extrahieren und im Ergebnis speichern
9. Angeforderten Punkt zurückgeben

## Hinweise

- Alle Express-IDs in der Eingabeliste werden verarbeitet
- Ungültige Express-IDs werden stillschweigend übersprungen
- Nicht-IfcDoor/IfcWall Entitätstypen werden stillschweigend übersprungen
- Türen ohne zugehörige Öffnungen werden stillschweigend übersprungen
- **P1-P6:** Erfordern mindestens 4 Bottom-Vertices
- **P7:** Verfügbar für alle Öffnungen (auch mit 3 Bottom-Vertices)
- Der Algorithmus unterstützt IFC2x3 und IFC4-Schemata
- Vollständige 3D-Rotation wird über Placement-Matrix-Berechnung unterstützt
- Eckpunkte sind clockwise sortiert (Startpunkt: nächste Ecke zur Placement Location)
- **Thickness Detection:** Öffnungen die dicker als die Wand sind (>1% Toleranz) werden automatisch auf Wanddicke geclippt
- **Clipping-Methode:** Placement-aligned (orientiert sich an Wand-Placement, nicht symmetrisch)
- Rotation wird nur berechnet wenn `ObjectPlacement` verfügbar ist
- **Raumauswahl:** Mit gebundenem Raum-Eingang werden Elemente ohne zugeordneten angrenzenden Raum übersprungen; Räume auf beiden Seiten ergeben einen Eintrag pro Seite, und eine leer gebundene Raumliste überspringt jedes Element
- `express_id` Format: `<slug>:expr:<id>` (z.B. `main:expr:18334`)
- Positionskoordinaten sind auf 3 Dezimalstellen gerundet (Millimeter-Genauigkeit)
