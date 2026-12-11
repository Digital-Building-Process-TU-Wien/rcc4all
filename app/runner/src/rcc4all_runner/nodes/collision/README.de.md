---
title: Kollisionserkennung
description: Clash-Detection zwischen zwei Geometrielisten — automatische Auflösung pro Paar zwischen volumetrischen (Solid) Prüfungen, koplanarer 2D-Überlappung und Ebenenschnitten.
categories: geometry,collision
---

Der `collision`-Node erkennt Kollisionen zwischen zwei Listen zwischengespeicherter Geometrien. Referenzen sind **voll qualifizierte Geometrie-Cache-Keys**: `<slug>:expr:<id>` (z. B. `main:expr:63`) für IFC-Elemente, `gen:<object_id>` für generierte Geometrie oder `inter:<id>` für Hilfsgeometrie. IFC-Referenzen werden gegen das darin genannte Modell aufgelöst. `gen:`- und `inter:`-Keys werden direkt aus dem gemeinsamen Geometrie-Cache gelesen. Die beiden Listen dürfen daher aus unterschiedlichen IFC-Dateien stammen. Jedes Element der Liste A wird gegen jedes Element der Liste B getestet (kartesisches Produkt).

Jedes Paar wird automatisch von der Pipeline entschieden, die seine Geometrie verlangt: Flache Grundrisse können nur in 2D entschieden werden, Volumen über die Boolesche Schnittmenge (siehe Auflösungstabelle unten).

## Pipelines

- **Solid-Pipeline** — volumetrische Clash-Detection, drei Stufen pro Paar:
  1. **AABB-Präfilter** — Paare ohne überlappende Bounding-Boxes überspringen.
  2. **Boolesche Schnittmenge** — beide Netze zu wasserdichten Netzen reparieren, Schnittmenge berechnen. Eine Kollision liegt vor, wenn die Schnittmenge positives Volumen hat.
  3. **FCL-Fallback** — wenn Reparatur oder Boolesche Operation fehlschlagen, FCL dreiecksbasierte Kollisionserkennung auf den rohen Netzen verwenden. Über FCL entschiedene Kollisionen werden gemeldet, erzeugen aber kein Schnittmengennetz.
- **Planar-Pipeline** — koplanare 2D-Überlappung, z. B. zwischen `geometry_projection`-Grundflächen:
  1. **AABB-Präfilter** — ein skalenbewusster 3D-Bounding-Box-Test mit einer Toleranz, die auf die kombinierte Diagonale des Paares skaliert.
  2. **Koplanaritäts-Klassifizierung** — siehe Tabelle unten.
  3. **Shapely-Polygon-Schnittmenge** — das vereinigte 2D-Fußabdruckspolygon jedes eindeutigen Netzes wird einmal in seinem eigenen Ebenenbezugssystem berechnet; ein Paar drückt das Polygon der einen Seite in das Bezugssystem der anderen aus und schneidet sie. Positive Fläche = Kollision; nur punkt- oder kantenweise Berührung = keine Kollision.
- **Slice-Pipeline** — ein volumetrisch x planar Paar, z. B. ein 3D-Element gegen einen projizierten Grundriss:
  1. **AABB-Präfilter** — ein skalenbewusster 3D-Bounding-Box-Test mit einer Toleranz, die auf die kombinierte Diagonale des Paares skaliert.
  2. **Wasserdichte Reparatur + Ebenenschnitt** — das volumetrische Netz wird wasserdicht repariert und entlang der Ebene der Planar-Seite geschnitten; es entsteht das gefüllte Querschnittspolygon dort, wo der Körper die Ebene durchdringt. Reparaturen werden pro Netz zwischengespeichert, Querschnitte pro (Netz, Ebene) — viele Grundrisse auf einer Ebene teilen sich daher einen zwischengespeicherten Querschnitt (das volumetrische Netz wird in beiden Normalenrichtungen geschnitten, sodass Tangierung von beiden Seiten erfasst wird).
  3. **Shapely-Schnittmenge** — das Querschnittspolygon wird in dieser Ebene mit dem Fußabdruckspolygon der Planar-Seite geschnitten. Positive Fläche = Kollision; das gespeicherte Schnittmengennetz ist genau dort, wo das Element die Ebene durchdringt. Wenn Reparatur oder Schnitt fehlschlagen, greift wie in der Solid-Pipeline der gestaffelte Fallback und FCL entscheidet über die rohen Netze (Kollision gemeldet, kein Schnittmengennetz).

### Automatische Auflösung pro Paar

Jedes Paar wird nach der seitenweisen Deduplizierung, dem Selbst-/Vorfahr-Überspringen und dem AABB-Präfilter aufgelöst:

| Paar | Pipeline |
|---|---|
| planar x planar, koplanar | 2D-Fußabdruck-Schnittmenge |
| volumetrisch x planar | volumetrisches Netz entlang der Ebene der Planar-Seite schneiden |
| volumetrisch x volumetrisch | Solid-Pipeline |
| planar x planar, nicht parallele Ebenen | Fehler `not coplanar` pro Paar |
| degeneriertes Netz beteiligt (leer, linienartig, ohne Flächeninhalt) | stillschweigend übersprungen |

Die Klassifizierung erfolgt pro eindeutigem Netz, einmal pro Lauf: Ein Netz ist planar, wenn jeder Scheitelpunkt innerhalb von `1e-9 x` seiner Bounding-Box-Diagonale um die Ausgleichsebene liegt (maximaler Punkt-zu-Ebene-Abstand, wächst also nicht mit der Scheitelpunktanzahl); andernfalls ist es volumetrisch.

### Slice-Semantik

| Situation | Ergebnis |
|---|---|
| Element durchdringt die Ebene innerhalb des Grundrisses | Kollision; das gespeicherte Schnittmengennetz liegt genau dort, wo das Element die Fläche durchdringt |
| Element vollständig auf einer Seite der Ebene | keine Kollision |
| Element liegt exakt auf der Ebene oder berührt sie von unten (Tangierung) | Kollision mit der vollen Flächen-Querschnittsfläche, unabhängig davon, auf welcher Seite das Material liegt — der Querschnitt wird in beiden Normalenrichtungen geschnitten, was FCLs Verhalten bei berührenden Dreiecken entspricht, obwohl eine strenge Boolesche Schnittmenge null Volumen hätte |
| Volumetrisches Element umschließt eine Grundrissregion vollständig | Kollision — Ebenenbelegung; weicht von FCLs reiner Oberflächenkontakt-Semantik ab |
| Nur kanten- oder punktweise Berührung | keine Kollision |

**Hinweis**: Für Grundriss-x-Grundriss-Prüfungen **beide** Seiten projizieren (z. B. mit `geometry_projection`); die Mischung aus 3D-Elementen und projizierten Grundrissen ist der volumetrisch-x-planar-Fall, den die Slice-Pipeline behandelt. Beachten Sie die Folge der Tangierung: Ein Element, das auf der Projektionsebene liegt — oder unmittelbar unter ihr, z. B. eine Platte unter einer z=0-Projektionsebene — "kollidiert" mit einem Grundriss auf dieser Ebene; binden Sie die Ausgabe einer Projektion also nicht gegen genau die Elemente, aus denen sie projiziert wurde (der Selbstpaar-Ausschluss greift nur innerhalb einer Seite, wie zuvor — dasselbe gilt für FCLs Berührungsverhalten in der Solid-Pipeline).

## Eingaben

| Name | Typ | Beschreibung |
|------|-----|--------------|
| `list_a` | `list[string]` \| `dict[string, string \| null]` | Erste Liste von Geometrie-Cache-Keys — `<slug>:expr:<id>`, `gen:<object_id>` oder `inter:<id>` (erforderlich) |
| `list_b` | `list[string]` \| `dict[string, string \| null]` | Zweite Liste von Geometrie-Cache-Keys — gleiche Kodierung (erforderlich) |

Beide Listen sind erforderlich. Eine leere Liste bedeutet null Elemente — es werden keine Paare getestet (kein Ganzmodell-Fallback). Eine missgebildete Referenz oder eine Referenz ohne zwischengespeicherte Geometrie löst einen Fehler aus.

**Dict-Eingabe**: Beide Eingaben akzeptieren auch ein Dict (z. B. die `projected_geometries`-Ausgabe des `geometry_projection`-Nodes). Die Nicht-Null-Werte des Dicts (Cache-Keys) werden in Einfügereihenfolge verwendet; Null-Werte werden übersprungen. Ein Dict, dessen Werte alle null sind, wird wie eine leere Liste behandelt.

## Paarbildung

- **Selbstpaare** werden übersprungen. Vorfahr-/Nachfahr-Paare über `IfcRelAggregates`/`IfcRelNests` ebenfalls (nur innerhalb desselben Modells, nur `<slug>:expr:<id>`-Keys).
- **Seitenweise Deduplizierung**: Duplikate innerhalb einer Seite (wiederholte Listeneinträge oder Dict-Werte) werden vor der Paarbildung verworfen — das erste Vorkommen gewinnt, die Reihenfolge bleibt erhalten. Die getesteten Paare sind das kartesische Produkt der deduplizierten Seiten, sodass ein geordnetes Paar nie doppelt verarbeitet wird und ein `key_b` nie doppelt innerhalb einer `collisions`-Gruppe erscheint.
- **Umgekehrte Paare sind verschieden**: Sowohl `X→Y` als auch `Y→X` werden ausgegeben, wenn beide Anordnungen vorkommen.

## Ebenenbeziehungen & Koplanaritätskonstanten

Semantik der Ebenenbeziehungen in der Planar-Pipeline (nach dem AABB-Präfilter):

| Ebenenbeziehung | Ergebnis |
|---|---|
| Koplanar | 2D-Polygon-Schnittmenge; positive Fläche = Kollision, nur punkt-/kantenweise Berührung = keine Kollision |
| Parallel, verschiedene Ebenen (z. B. Grundflächen auf verschiedenen Geschossen) | nicht kollidierend, kein Fehler — der skalenbewusste AABB-Präfilter lässt überlappende Grundflächen durch, sodass die Ebenenbeziehungs-Prüfung selbst entscheidet (siehe Koplanaritätskonstanten); sie ist nur nicht kollidierend |
| Nicht parallele Ebenen | Fehler `not coplanar` pro Paar |

Koplanaritätskonstanten (durch Grenzwerttests fixiert):

- Ebenen sind parallel, wenn ihr Normalenwinkel ≤ 1e-6 rad ist (`|dot| ≥ 1 − 5e-13`).
- Parallele Ebenen sind koplanar, wenn zusätzlich der Abstand `|n_a · (o_b − o_a)|` (der Abstand zwischen den beiden Ebenenpunkten entlang der gemeinsamen Normalen) ≤ `max(1e-9 m, 1e-9 × Paar-Bounding-Box-Diagonale)` gilt. Dies ist translationsinvariant: es hängt nicht vom Weltursprung ab, sodass georeferenzierte Modelle mit großen Koordinaten korrekt klassifiziert werden.
- Ein Netz ist planar, wenn jeder Scheitelpunkt innerhalb von `1e-9 ×` seiner Bounding-Box-Diagonale um die Ausgleichsebene liegt (maximaler Punkt-zu-Ebene-Abstand, unabhängig von der Scheitelpunktanzahl). Leere, punktartige, linienartige Netze und Netze ohne Flächeninhalt sind degeneriert: nie kollidierend — sie werden stillschweigend übersprungen.

## Modus

- **`boolean`** (Standard): meldet, welche Paare kollidieren, ohne Schnittmengengeometrie zu speichern.
- **`intersection_mesh`**: speichert zusätzlich das Schnittmengennetz jedes kollidierenden Paares unter einer deterministischen ID im Geometrie-Cache.

Im Modus `intersection_mesh` speichert die Planar-Pipeline die tatsächlichen 2D-Überlappungspolygone (mit Löchern und getrennten Inseln), die Slice-Pipeline die koplanare Überlappung aus Querschnitt und Grundriss und die Solid-Pipeline das Boolesche Schnittvolumen.

## Ergebnis

`CollisionResult` enthält drei Felder:

- `collisions: dict[key_a, list[key_b]]` — kollidierende Paare, gruppiert nach Seiten-A-ID.
- `errors: list[{key_a, key_b, error}]` — Paare, die nicht entschieden werden konnten (siehe Fehler-Taxonomie unten).
- `intersection_meshes: dict[paar_id, cache_id | null]` — nur im Modus `intersection_mesh`. Ordnet `"{key_a}__{key_b}"` die Cache-ID zu, unter der das Schnittmengennetz gespeichert wurde. `null` für Kollisionen ohne speicherbares Netz (über FCL entschieden oder gescheiterte Triangulierung). Im Modus `boolean` leer.

Nicht kollidierende Paare fehlen im Ergebnis.

## IDs der Schnittmengennetze

Im Modus `intersection_mesh` speichert jede Pipeline jedes kollidierende Paar mit berechenbarem Netz unter derselben deterministischen ID:

```
inter:intersection_{key_a}_{key_b}
```

Der vereinheitlichte Namensraum bedeutet, dass die ID nicht mehr erfasst, welche Pipeline das Netz erzeugt hat. Ist eine deterministische Basis-ID bereits belegt (die seitenweise Deduplizierung schließt Doppelpaare innerhalb eines Aufrufs aus, aber ein früherer Node kann dieselbe ID erzeugt haben), wird stattdessen der nächste freie Suffix `__1`, `__2`, … vergeben, statt zu scheitern; bestehende Einträge werden nie stillschweigend wiederverwendet. Der `__n`-Suffix wird beim erneuten Auflösen der ID entfernt, sodass die Mitglieder auflösbar bleiben. Suffixe sind laufzeitlokale, reihen- und cache-abhängige Handle.

Gespeicherte IDs sind `inter:`-Keys und können an Geometrieknoten wie den measurement-Node übergeben werden. Umgekehrte Paare erhalten jeweils eine eigene ID. Über FCL entschiedene Kollisionen und gescheiterte Triangulierungen erscheinen mit einem `null`-Wert; es wird kein Netz gespeichert.

**Überlappungsfläche**: Die Ausgabe `intersection_meshes` (Planar-/Slice-Pipeline) in den `measurement`-Node mit `measurement_type: surface_area` einspeisen, um die Fläche jeder Überlappung in m² zu erhalten.

## Fehler-Taxonomie

| Fehler | Geltungsbereich | Bedeutung |
|---|---|---|
| `non-watertight` / `boolean failed: ...` | pro Paar | Solid-Pipeline: Reparatur oder Boolesche Operation fehlgeschlagen und FCL konnte nicht entscheiden |
| `not coplanar` | pro Paar | AABB-überlappendes Planar-Paar auf nicht parallelen Ebenen |
| `planar intersection failed: ...` | pro Paar | die Shapely-Polygon-Schnittmenge hat eine Ausnahme ausgelöst (Planar-/Slice-Pipeline) |
| `slice failed: ...` | pro Paar | ein volumetrisches Netz ließ sich nicht entlang der Ebene eines Planar-Partners schneiden und FCL konnte ebenfalls nicht entscheiden |

Gescheiterte Reparaturen oder Schnitte allein erzeugen **keinen** Fehler — das Paar fällt zunächst auf FCL zurück; der Fehler erscheint erst, wenn FCL fehlt oder ebenfalls fehlschlägt.

## Hinweise

- Nicht wasserdichte Netze werden bestmöglich repariert (vertex welding, hole filling, pymeshfix). Wenn Reparatur oder Boolesche Operation fehlschlagen, bietet FCL (Flexible Collision Library) dreiecksbasierte Kollisionserkennung auf rohen Dreiecksnetzen. Paare landen nur dann in `errors`, wenn sowohl Boolesche Operation als auch FCL fehlschlagen.
- Sich berührende Paare erzeugen Schnittmengen mit null Volumen und gelten als nicht kollidierend (Solid); kanten-/punktberührende Grundrisse erzeugen Überlappungen ohne Fläche und gelten als nicht kollidierend (Planar/Slice). Ein Körper, der eine Ebene tangential berührt, ist die dokumentierte Ausnahme: Tangierung gilt von beiden Seiten als Kollision (siehe Slice-Semantik-Tabelle).
- **Planar-Einschränkung der Vorfahr-Ausschlussregel**: Der Vorfahr-Ausschluss versteht nur `<slug>:expr:<id>`-Keys. Abgeleitete Geometrie (`gen:`/`inter:`-Keys, z. B. projizierte Grundrisse) eines Elternelements und seiner Zerlegungsteile kollidieren daher, obwohl die zugrunde liegenden IFC-Elemente selbst ausgeschlossen würden. Eine Lineage-Registry soll dies wiederherstellen.
