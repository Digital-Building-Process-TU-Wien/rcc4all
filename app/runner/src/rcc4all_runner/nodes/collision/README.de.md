---
title: Kollisionserkennung
description: Clash-Detection zwischen zwei Geometrielisten — volumetrisch (Solid-Domäne) oder koplanare 2D-Überlappung (Planar-Domäne).
categories: geometry,collision
---

Der `collision`-Node erkennt Kollisionen zwischen zwei Listen zwischengespeicherter Geometrien. Referenzen sind **voll qualifizierte Geometrie-Cache-Keys**: `<slug>:expr:<id>` (z. B. `main:expr:63`) für IFC-Elemente, `gen:<object_id>` für generierte Geometrie oder `inter:<id>` für Hilfsgeometrie. IFC-Referenzen werden gegen das darin genannte Modell aufgelöst. `gen:`- und `inter:`-Keys werden direkt aus dem gemeinsamen Geometrie-Cache gelesen. Die beiden Listen dürfen daher aus unterschiedlichen IFC-Dateien stammen. Jedes Element der Liste A wird gegen jedes Element der Liste B getestet (kartesisches Produkt). Die Einstellung `collision_domain` wählt eine von zwei Pipelines:

- **Solid** (Standard) — volumetrische Clash-Detection, drei Stufen pro Paar:
  1. **AABB-Präfilter** — Paare ohne überlappende Bounding-Boxes überspringen.
  2. **Boolesche Schnittmenge** — beide Netze zu wasserdichten Netzen reparieren, Schnittmenge berechnen. Eine Kollision liegt vor, wenn die Schnittmenge positives Volumen hat.
  3. **FCL-Fallback** — wenn Reparatur oder Boolesche Operation fehlschlagen, FCL dreiecksbasierte Kollisionserkennung auf den rohen Netzen verwenden. Über FCL entschiedene Kollisionen werden gemeldet, erzeugen aber kein Schnittmengennetz.
- **Planar** — koplanare 2D-Überlappung, z. B. zwischen `geometry_projection`-Grundflächen:
  1. **AABB-Präfilter** — derselbe unveränderte 3D-Bounding-Box-Test.
  2. **Koplanaritäts-Klassifizierung** — siehe Tabelle unten.
  3. **Shapely-Polygon-Schnittmenge** — das vereinigte 2D-Fußabdruckspolygon jedes eindeutigen Netzes wird einmal in seinem eigenen Ebenenbezugssystem berechnet; ein Paar drückt das Polygon der einen Seite in das Bezugssystem der anderen aus und schneidet sie. Positive Fläche = Kollision; nur punkt- oder kantenweise Berührung = keine Kollision. In der Planar-Domäne findet weder wasserdichte Reparatur noch ein FCL-Fallback statt.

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

## Kollisionsdomäne

| | `solid` | `planar` |
|---|---|---|
| Ziel | volumetrische Kollisionen zwischen Körpern | koplanare 2D-Überlappung (z. B. projizierte Grundflächen) |
| Kollision, wenn | Boolesche Schnittmenge positives Volumen hat | Polygon-Überlappung positive Fläche hat |
| Reparatur | wasserdichte Reparatur (vertex welding, hole filling, pymeshfix) | keine |
| Fallback | FCL-Dreieckskollision auf rohen Netzen | keiner |
| Flache (nicht wasserdichte) Geometrie | von FCL entschieden, kein Schnittmengennetz möglich | der Hauptanwendungsfall |
| Echte 3D-Geometrie | normaler Input | Fail-fast-Fehler mit benanntem Key |

Semantik der Ebenenbeziehungen in der Planar-Domäne (nach dem AABB-Präfilter):

| Ebenenbeziehung | Ergebnis |
|---|---|
| Koplanar | 2D-Polygon-Schnittmenge; positive Fläche = Kollision, nur punkt-/kantenweise Berührung = keine Kollision |
| Parallel, verschiedene Ebenen (z. B. Grundflächen auf verschiedenen Geschossen) | nicht kollidierend, kein Fehler — sie passieren nie den 3D-AABB-Präfilter |
| Nicht parallele Ebenen | Fehler `not coplanar` pro Paar |

Koplanaritätskonstanten (durch Grenzwerttests fixiert):

- Ebenen sind parallel, wenn ihr Normalenwinkel ≤ 1e-6 rad ist (`|dot| ≥ 1 − 5e-13`).
- Parallele Ebenen sind koplanar, wenn zusätzlich `|d_a − d_b| ≤ max(1e-9 m, 1e-9 × Paar-Bounding-Box-Diagonale)` gilt.
- Ein Netz ist planar, wenn seine Scheitelpunkte innerhalb von `1e-9 ×` seiner Bounding-Box-Diagonale um die Ausgleichsebene (beste Fit-Ebene via SVD) liegen. Leere, punktartige, linienartige Netze und Netze ohne Flächeninhalt sind degeneriert: planar, aber nie kollidierend — sie werden stillschweigend übersprungen.

## Modus

- **`boolean`** (Standard): meldet, welche Paare kollidieren, ohne Schnittmengengeometrie zu speichern.
- **`intersection_mesh`**: speichert zusätzlich das Schnittmengennetz jedes kollidierenden Paares unter einer deterministischen ID im Geometrie-Cache.

`mode` und `collision_domain` sind unabhängig: `planar` + `intersection_mesh` speichert z. B. die tatsächlichen 2D-Überlappungspolygone — mit Löchern und getrennten Inseln.

## Ergebnis

`CollisionResult` enthält drei Felder:

- `collisions: dict[key_a, list[key_b]]` — kollidierende Paare, gruppiert nach Seiten-A-ID.
- `errors: list[{key_a, key_b, error}]` — Paare, die nicht entschieden werden konnten (siehe Fehler-Taxonomie unten).
- `intersection_meshes: dict[paar_id, cache_id | null]` — nur im Modus `intersection_mesh`. Ordnet `"{key_a}__{key_b}"` die Cache-ID zu, unter der das Schnittmengennetz gespeichert wurde. `null` für Kollisionen ohne speicherbares Netz (über FCL entschieden in der Solid-Domäne oder gescheiterte Planar-Triangulierung). Im Modus `boolean` leer.

Nicht kollidierende Paare fehlen im Ergebnis.

## IDs der Schnittmengennetze

Im Modus `intersection_mesh` wird jedes kollidierende Paar mit berechenbarem Netz unter einer deterministischen, domänenspezifischen ID gespeichert:

```
solid:  inter:intersection_{key_a}_{key_b}
planar: inter:planar_intersection_{key_a}_{key_b}
```

Der separate Planar-Namensraum sorgt dafür, dass ein Solid-Lauf und ein Planar-Lauf über dasselbe Paar in einem Workflow sich nie eine ID streitig machen. Ist eine deterministische Basis-ID bereits belegt (die seitenweise Deduplizierung schließt Doppelpaare innerhalb eines Aufrufs aus, aber ein früherer Node kann dieselbe ID erzeugt haben), wird stattdessen der nächste freie Suffix `_1`, `_2`, … vergeben, statt zu scheitern; bestehende Einträge werden nie stillschweigend wiederverwendet. Suffixe sind laufzeitlokale, reihen- und cache-abhängige Handle.

Beide ID-Arten sind `inter:`-Keys und können an Geometrieknoten wie den measurement-Node übergeben werden. Umgekehrte Paare erhalten jeweils eine eigene ID. Über FCL entschiedene Kollisionen (Solid-Domäne) und gescheiterte Planar-Triangulierungen erscheinen mit einem `null`-Wert; es wird kein Netz gespeichert.

**Überlappungsfläche**: Die Planar-Ausgabe `intersection_meshes` in den `measurement`-Node mit `measurement_type: surface_area` einspeisen, um die Fläche jeder Überlappung in m² zu erhalten.

## Fehler-Taxonomie

| Fehler | Domäne | Geltungsbereich | Bedeutung |
|---|---|---|---|
| `non-watertight` / `boolean failed: ...` | solid | pro Paar | Reparatur oder Boolesche Operation fehlgeschlagen und FCL konnte nicht entscheiden |
| `not planar` | planar | Fail-fast, gesamter Lauf | ein Eingabenetz ist echt 3D — zuerst projizieren (z. B. via `geometry_projection`) |
| `not coplanar` | planar | pro Paar | AABB-überlappendes Paar auf nicht parallelen Ebenen |
| `planar intersection failed: ...` | planar | pro Paar | die Shapely-Polygon-Schnittmenge hat eine Ausnahme ausgelöst |

## Hinweise

- Nicht wasserdichte Netze werden bestmöglich repariert (vertex welding, hole filling, pymeshfix). Wenn Reparatur oder Boolesche Operation fehlschlagen, bietet FCL (Flexible Collision Library) dreiecksbasierte Kollisionserkennung auf rohen Dreiecksnetzen. Paare landen nur dann in `errors`, wenn sowohl Boolesche Operation als auch FCL fehlschlagen.
- Sich berührende Paare erzeugen Schnittmengen mit null Volumen und gelten als nicht kollidierend (Solid); kanten-/punktberührende Grundflächen erzeugen Überlappungen ohne Fläche und gelten als nicht kollidierend (Planar).
- **Planar-Einschränkung der Vorfahr-Ausschlussregel**: Der Vorfahr-Ausschluss versteht nur `<slug>:expr:<id>`-Keys. Abgeleitete Geometrie (`gen:`/`inter:`-Keys, z. B. projizierte Grundflächen) eines Elternelements und seiner Zerlegungsteile kollidieren daher, obwohl der Solid-Modus die zugrunde liegenden IFC-Elemente ausschließen würde. Eine Lineage-Registry soll dies wiederherstellen.
