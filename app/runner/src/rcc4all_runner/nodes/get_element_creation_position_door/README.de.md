---
title: Ermittle Einfügepunkt Tür
description: Ermittelt Fußpunktpunkte (P1-P7) von IFC-Türöffnungen für die Elementerstellung.
categories: IFC, Geometrie
---

Der `get_element_creation_position_door` Node extrahiert Fußpunktpunkte aus der Grundfläche von IFC-Türöffnungen. Er verwendet das `ObjectPlacement` jeder Öffnung, um die Weltkoordinaten auf Bodenhöhe zu berechnen; im Standardfall (ohne gebundenen Raum-Eingang) verankert eine **Tür** ihre Vorne/Hinten-Trennung an der **positiven Y-Achse der Tür**, mit Rückfall auf die Öffnungsachse nur, wenn die Türrichtung nicht (nahezu) parallel zur Durchgangsachse der Öffnung steht (das Element wird dann übersprungen).

Werden **Raum-Express-IDs** gebunden, beschreiben die Punkte die Seite, die dem zugeordneten angrenzenden Raum zugewandt ist, statt der platzierungsbasierten Standardseite: P1–P6 wechseln auf die raumzugewandte Seite. Räume auf beiden Seiten ergeben einen Eintrag pro Seite. **Der Center-Modus (P7) ist vollständig unabhängig vom Raum-Eingang**: Er liefert immer genau einen Centroid-Eintrag pro Element — kein Filtern, keine Duplizierung pro Seite.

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
- P1-P4: 4 Eckpunkte — P1 ist die linke Ecke der Vorderseite aus Sicht eines Beobachters, der entlang der Vorderachse blickt; dann läuft P1 → P2 → P3 → P4 im Uhrzeigersinn (Draufsicht)
- P1/P2/P5 beschreiben immer die Vorder-(raumzugewandte)-Seite; P3/P4/P6 die gegenüberliegende Rückseite
- P5: Mittelpunkt zwischen P1 und P2
- P6: Mittelpunkt zwischen P3 und P4
- P7: Centroid (geometrischer Mittelpunkt)
- P1-P6 erfordern mindestens 4 Bottom-Vertices; weniger erzeugen im Seitenmodus einen Fehler-Eintrag (P7 funktioniert weiterhin über den Centroid)
- Bei >4 Bottom-Vertices: OBB-basierte (Oriented Bounding Box) Eckpunktbestimmung
- „Vorne" ist das lokale +Y des Placements; für eine **Tür** ohne gebundenen Raum-Eingang ist das die **positive Y-Achse der Tür** (ihres Placements), mit Rückfall auf die Öffnungsachse nur, wenn die Türrichtung nicht (nahezu) parallel zur Durchgangsachse der Öffnung steht — dann wird das Element übersprungen. Für eine **Wand** und im öffnungsreferenzierten Standard ist „Vorne" die Öffnungsrichtung (das lokale +Y des Placements). Mit gebundenem Raum-Eingang ist es die Seite, die dem zugeordneten angrenzenden Raum zugewandt ist (nur P1–P6; bei Räumen auf beiden Seiten ein Eintrag pro Seite), verankert an der Öffnung.

## Einstellungen

| Name | Typ | Standard | Beschreibung |
|------|-----|----------|--------------|
| `point_index` | `1-7` | `7` | Welcher Fußpunkt zurückgegeben werden soll: 1-4 = Eckpunkte (P1 = linke Ecke der Vorderseite aus Sicht entlang der Vorderachse, dann im Uhrzeigersinn), 5-6 = Mittelpunkte, 7 = Zentrumspunkt. P1-P6 erfordern mindestens 4 Bottom-Vertices. Punkt 7 ist unabhängig vom Raum-Eingang: genau ein Eintrag pro Element. |
| `space_surface` | `"facing_space"` | `"facing_space"` | Veraltet — Kompatibilitätsfeld: Die Punkte beschreiben immer die Seite, die dem zugeordneten angrenzenden Raum zugewandt ist. Die frühere Option "opposite" wurde entfernt; Alt-Workflows, die sie tragen, scheitern an der Validierung, bis sie im Editor neu gespeichert werden. Ohne Wirkung bei ungebundenem Raum-Eingang oder point_index 7 (Center-Modus). |

## Eingänge

| Name | Typ | Beschreibung |
|------|-----|-------------|
| `express_ids` | `list[str]` | Liste von IFC-Elementreferenzen im Format `<slug>:expr:<id>` (z.B. `main:expr:18334`). Seitenmodi (P1–P6) verarbeiten Türen und Wände; der Center-Modus (P7) verarbeitet jeden Elementtyp. Alle IDs in der Liste werden verarbeitet. |
| `space_express_ids` | `list[str] \| None` | Optionale Liste von IFC-Raumreferenzen (`<slug>:expr:<id>`), die wählen, welche Grundflächenseite die Punkte beschreiben. Hier den Ausgang eines `ifc_element_filter` (Räume) binden. Ein **gebundener** Eingang aktiviert die Auswahl — auch wenn er leer gebunden ist, dann kann kein Raum matchen und jedes Element wird übersprungen (leeres Ergebnis); ein **ungebundener** Eingang (Standard) behält die platzierungsbasierte Seite. Ohne Wirkung bei point_index 7 (Center-Modus). |

## Ausgänge

| Name | Typ | Beschreibung |
|------|-----|-------------|
| `elements` | `list[ElementPositionResult]` | Liste von Element-Positionen. Ein Eintrag pro erfolgreich verarbeitetem Element — bei Räumen auf beiden Seiten des Bauteils einer pro Seite (nur P1–P6); der Center-Modus liefert immer genau einen Eintrag pro Element. |
| `errors` | `list[ElementPositionError]` | Pro-Element-Fehler mit Grund; die betroffenen Elemente sind nicht Teil von `elements`. Der Raumseiten-Filter (kein matchender gebundener Raum) ist intentional und bleibt außerhalb von `errors`. |

## ElementPositionResult-Struktur

| Name | Typ | Beschreibung |
|------|-----|-------------|
| `element_type` | `str` | Der IFC-Entitätstyp (IfcDoor, IfcWall; im Center-Modus jeder Elementtyp). |
| `express_id` | `str` | Die qualifizierte Referenz (`<slug>:expr:<id>`). Bei Räumen auf beiden Seiten von beiden Einträgen geteilt. |
| `point_index` | `int` | Welcher Punkt zurückgegeben wurde (1-7). P1-P6 erfordern mindestens 4 Bottom-Vertices. |
| `position` | `list[float]` | Weltkoordinaten `[x, y, z]` in Metern auf Bodenhöhe (auf 3 Dezimalstellen gerundet). |
| `rotation` | `ElementRotation \| None` | Euler-Rotationswinkel (X°, Y°, Z°) in Grad (0-360). None wenn Placement nicht verfügbar. |
| `selected_surface` | `"front" \| "back" \| None` | Welche Grundflächenseite der Punkt bei aktiver Raumauswahl beschreibt: immer `front` (die Seite, die dem zugeordneten angrenzenden Raum dieses Eintrags zugewandt ist); `back` ist veraltet und wird nicht mehr emittiert. Ohne Raumauswahl `null`. |
| `adjacent_space_ref` | `str \| None` | Qualifizierte Referenz des zugeordneten angrenzenden Raums, der die Seite dieses Eintrags gewählt hat. Ohne Raumauswahl `null`. |

## Auswahl des angrenzenden Raums

Ein **gebundener** **Raum-Express-IDs**-Eingang definiert neu, welche Seite der Grundfläche „vorne" ist: Der Node liest die `IfcRelSpaceBoundary`-Beziehungen des Bauteils für die gebundenen Räume aus und ermittelt, auf welcher Seite des Bauteils diese liegen. Ein **ungebundener** Eingang behält die platzierungsbasierte Standardseite.

Türen ermitteln ihre Seite über eine **Quellen-Kaskade**: zuerst die `IfcRelSpaceBoundary`-Einträge der **Tür selbst**, dann die des Opening-Voids — die Host-Wand wird nie konsultiert, so wird eine Tür nie einem Raum zugeordnet, den die Tür selbst nicht begrenzt, nur weil sie an derselben Wand liegt. `IfcWall`-Eingaben sind ihr eigenes Bauteil. Eine Tür ohne Boundary auf Tür- oder Öffnungs-Ebene wird als Fehler gemeldet (`no adjacent space bounds this door`); eine Tür mit Boundaries, die aber auf keinen gebundenen Raum matchen, bleibt ein intentional stiller Skip.

- P1/P2/P5 beschreiben immer die Seite, die dem zugeordneten Raum zugewandt ist (P3/P4/P6 die gegenüberliegende Seite); die frühere Option `space_surface = "opposite"` wurde entfernt. P7 (Centroid) bewegt sich nie — und ist vollständig unabhängig vom Raum-Eingang: Der Center-Modus liefert immer genau einen Eintrag pro Element, ohne Filtern oder Duplizierung pro Seite.
- Räume auf **beiden Seiten** des Bauteils ergeben **zwei Einträge**, einen pro Seite (nur P1–P6): Jeder beschreibt die Punkte, die seinem eigenen Raum zugewandt sind (`adjacent_space_ref` nennt ihn) — bei `point_index = 1` liegt also ein Eintrag auf jeder Wandseite. Wer Elemente zählt, sollte nach `express_id` deduplizieren.
- Elemente, deren Bauteil von keinem gebundenen Raum begrenzt wird, werden **übersprungen** (nur P1–P6): kein Ergebniseintrag, kein Zähler. Eine gebundene, aber **leere** Raumliste begrenzt kein Bauteil, daher wird jedes Element übersprungen und das Ergebnis ist leer. Der Center-Modus (P7) ignoriert den Raum-Eingang vollständig.
- Die Seite wird nur gedreht, wenn sie eindeutig ist: Die Raumrichtung muss parallel zur lokalen Y-Achse der Öffnung (der Öffnungsrichtung) verlaufen. Andernfalls wird das Element übersprungen, statt zu raten.

Typische Verschaltung: Ein `ifc_element_filter` mit `IfcDoor` (oder `IfcWall`) speist die **Express-IDs**, ein zweiter `ifc_element_filter` mit `IfcSpace` — z. B. alle Räume eines Brandabschnitts — speist die **Raum-Express-IDs**.

## ElementRotation-Struktur

| Name | Typ | Beschreibung |
|------|-----|-------------|
| `rotation_x` | `float` | Rotation um globale X-Achse in Grad (0-360). |
| `rotation_y` | `float` | Rotation um globale Y-Achse in Grad (0-360). |
| `rotation_z` | `float` | Rotation um globale Z-Achse in Grad (0-360). |

## ElementPositionError-Struktur

| Name | Typ | Beschreibung |
|------|-----|-------------|
| `express_id` | `str` | Die qualifizierte Referenz (`<slug>:expr:<id>`), die nicht verarbeitet werden konnte. |
| `element_type` | `str \| None` | IFC-Entitätstyp, wenn das Element aufgelöst werden konnte; `null` bei unbekannten Referenzen. |
| `point_index` | `int` | Der angeforderte Fußpunkt (1-7). |
| `error` | `str` | Grund des Überspringens: `element not found`, `unsupported element type` (Seitenmodi akzeptieren nur Türen und Wände), `door has no associated opening`, `no adjacent space bounds this door` (Raumseiten-Auflösung), `door direction not parallel to opening` (Standard-Tür-Platzierungs-Split), `no tessellatable geometry`, `fewer than 4 bottom vertices` oder `no object placement`. Wand-Clipping- und Fußpunkt-Fehler führen den zugrundeliegenden Grund mit sich, z.B. `footprint points need at least 4 bottom vertices, got 3`. |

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

Im Center-Modus (point_index = 7) liefert jedes Element direkt seinen
Fußpunkt-Centroid — Türen aus ihrer tragenden Öffnung (bei Überdickte auf die
Wand geclippt), alles andere aus seiner eigenen Geometrie — und die
angrenzende-Raum-Auswahl wird vollständig übersprungen. Die folgenden Schritte
beschreiben den Seitenpunkt-Pfad:

1. Jede `IfcDoor`-Entität per Express-ID laden und das zugehörige `IfcOpeningElement` über `IfcRelFillsElement` finden
2. Zugehörige Wand über `IfcRelVoidsElement` finden (nur für Thickness Detection; die Host-Wand wird nie für die Space-Boundary-Auflösung verwendet)
3. 3D-Geometrie des Openings tessellieren und Bottom-Vertices (minimale Z-Höhe) extrahieren
4. Bei 4+ Bottom-Vertices: Vertices ins lokale Koordinatensystem transformieren, die Vorderachse (die **positive lokale +Y-Achse der Tür** ohne gebundenen Raum-Eingang, sonst das lokale +Y der Öffnung, bzw. die Raumrichtung bei gebundenen Räumen) als Trennlinie für Vorder-/Rückseite verwenden, P1-P4 über die Welt-Lateralachse (links/rechts eines Beobachters, der entlang der Vorderachse blickt) zuordnen, P5-P6 als Mittelpunkte und P7 als Centroid berechnen
5. Bei >4 Bottom-Vertices: OBB (Oriented Bounding Box) berechnen und 4 extreme Eckpunkte via Min/Max bestimmen
6. Thickness Detection: Opening- und Wand-Dicke vergleichen, bei >1% Toleranz Opening-Vertices auf Wand-Grenzen clippen (placement-aligned)
7. Weniger als 4 Bottom-Vertices oder fehlendes `ObjectPlacement` erzeugen einen Fehler-Eintrag statt eines Ergebnisses (kein Centroid-Fallback)
8. Rotation: Vollständige Placement-Matrix aus `ObjectPlacement` berechnen, Euler-Winkel (X, Y, Z) extrahieren und im Ergebnis speichern
9. Angeforderten Punkt zurückgeben; Elemente, die nicht verarbeitet werden können, landen mit Grund in `errors`

## Hinweise

- Alle Express-IDs in der Eingabeliste werden verarbeitet
- **Fehlermeldung:** Elemente, die nicht verarbeitet werden können, werden in `errors` (mit Grund) gemeldet und aus `elements` ausgeschlossen: unbekannte Referenzen, nicht unterstützte Elementtypen (Seitenmodi), Türen ohne zugehörige Öffnung, Türen ohne Space-Boundary auf Tür-/Öffnungs-Ebene (Raummodus), fehlende tessellierbare Geometrie, weniger als 4 Bottom-Vertices oder fehlendes Placement. Der Raumseiten-Filter (Boundaries vorhanden, aber kein matchender gebundener Raum) bleibt ein intentionaler stiller Skip. Ein degeneriertes Wand-Clipping (weniger als 4 resultierende Bottom-Vertices) oder eine Host-Wand, die nicht geclippt werden kann, wird pro Element mit dem zugrundeliegenden Grund gemeldet, statt den gesamten Lauf abzubrechen
- **P1-P6:** Erfordern mindestens 4 Bottom-Vertices
- **P7:** Verfügbar für alle Elemente mit Geometrie (auch Öffnungen mit 3 Bottom-Vertices). Eine Tür, deren Öffnung beim Wand-Clip auf weniger als 4 Bottom-Vertices degeneriert, bleibt auch im Center-Modus ein Fehler pro Element
- **Geometrie-Fallback:** Scheitert die Tessellierung für alle Kontexttypen, werden P1–P6 aus dem achsenparallel umschlossenen Bounding-Box-Rechteck abgeleitet — eine Näherung für rotierte Elemente; P7 (BBox-Zentrum) bleibt für zentriersymmetrische Shapes korrekt
- Der Algorithmus unterstützt IFC2x3 und IFC4-Schemata
- Vollständige 3D-Rotation wird über Placement-Matrix-Berechnung unterstützt
- Eckpunkte laufen im Uhrzeigersinn, beginnend mit P1 — der linken Ecke der Vorderseite aus Sicht eines Beobachters entlang der Vorderachse (bzw. zum gebundenen Raum)
- **Thickness Detection:** Öffnungen die dicker als die Wand sind (>1% Toleranz) werden automatisch auf Wanddicke geclippt
- **Clipping-Methode:** Placement-aligned (orientiert sich an Wand-Placement, nicht symmetrisch)
- Rotation wird nur berechnet wenn `ObjectPlacement` verfügbar ist
- **Raumauswahl (nur P1–P6):** Mit gebundenem Raum-Eingang werden Elemente ohne zugeordneten angrenzenden Raum übersprungen; Räume auf beiden Seiten ergeben einen Eintrag pro Seite, und eine leer gebundene Raumliste überspringt jedes Element. Der Center-Modus (P7) ignoriert den Raum-Eingang vollständig
- `express_id` Format: `<slug>:expr:<id>` (z.B. `main:expr:18334`)
- Positionskoordinaten sind auf 3 Dezimalstellen gerundet (Millimeter-Genauigkeit)
