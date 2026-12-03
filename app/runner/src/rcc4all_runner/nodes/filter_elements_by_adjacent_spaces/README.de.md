---
title: Elemente nach angrenzenden Räumen filtern
description: Filtert IFC-Elemente (z. B. Wände) nach den Eigenschaften der angrenzenden Räume, wobei die angrenzenden Räume über IfcRelSpaceBoundary-Beziehungen ermittelt werden.
categories: IFC, Filter
---

Der Node `filter_elements_by_adjacent_spaces` nimmt eine Liste von IFC-Elementen
(üblicherweise `IfcWall`) entgegen und behält nur diejenigen, für die die
Eigenschaften ihrer *angrenzenden Räume* eine konfigurierte Strategie erfüllen.
Die angrenzenden Räume werden **nicht** vom Nutzer angegeben — sie werden über
die `IfcRelSpaceBoundary`-Beziehungen des Modells ermittelt.

Für jedes Eingabe-Element liest der Node die Raumgrenz-Beziehungen, bei denen
das Element der `RelatedBuildingElement` ist, und sammelt den `RelatingSpace`.
Die angrenzenden Räume des Elements werden anschließend gemeinsam mit einer
`strategy` und optionalen Filterzeilen (Eigenschaftsbedingungen) ausgewertet.
Eine Wand ist ein positiver Treffer, wenn die Strategie über ihre angrenzenden
Räume `True` liefert; `mode` entscheidet dann, ob positive Treffer behalten
(`include`) oder der Rest behalten wird (`exclude`).

## Anwendungsbeispiel

- Aus allen Wänden eines Modells nur die Wände behalten, die Räume einer
  bestimmten Einheit begrenzen (gleiche `UnitId` über alle angrenzenden Räume).
- Wände behalten, die zwei verschiedene Raumtypen trennen (verschiedene Werte).
- Korridore ausschließen: Wände behalten, bei denen **kein** angrenzender Raum
  ein Korridor ist.

## Mehrere Strategien kombinieren (Verkettung)

Ein Element wird immer über **eine** `strategy` ausgewertet. Um mehrere
Strategien gleichzeitig anzuwenden (z. B. „alle angrenzenden Räume sind Balkone“
**und** „kein angrenzender Raum ist ein Korridor“), hängst du einfach mehrere
`filter_elements_by_adjacent_spaces`-Nodes hintereinander: Verbinde den
`express_ids`-Ausgang eines Nodes mit dem `express_ids`-Eingang des nächsten.
Ein Element bleibt genau dann erhalten, wenn es **jede** der verketteten
Strategien erfüllt — die Kette bildet also die Schnittmenge (UND) der einzelnen
Strategien:

```
[ifc_element_filter] → [Strategie A] → [Strategie B] → [Strategie C] → …
```

Vorteile: keine zusätzliche Logik nötig, pro Strategie eigene
Boundary-Einstellungen möglich, und jeder Zwischenknoten zeigt, welche Elemente
welche Strategie erfüllt haben (gut zum Nachvollziehen).

**Wichtig:** Die Kette ist eine **Schnittmenge**. Sobald du eine **Vereinigung**
brauchst („Element behalten, wenn es *irgendeine* Strategie erfüllt“), reicht
Verkettung nicht mehr — dann müsste das Node-Design erweitert werden.

## Einstellungen (Settings)

| Einstellung | Typ | Standard | Beschreibung |
|-------------|-----|----------|--------------|
| Strategie | enum | `no_keyword_used` | Wie die angrenzenden Räume zu einem Treffer ausgewertet werden (siehe unten). |
| Modus | enum | `include` | `include` behält Elemente mit passender Strategie; `exclude` behält Elemente ohne passende Strategie. |
| Filterzeilen | `list` | `[]` | Eigenschaftsbedingungen auf den angrenzenden Räumen (siehe unten). |

### Strategie

Jede Strategie wertet die angrenzenden Räume eines Elements anders aus und
braucht eine andere Anzahl an Filterzeilen:

| Strategie | Bedeutung | Zeilen-Regel |
|-----------|-----------|----------------|
| `no_keyword_used` | Element hat mindestens einen angrenzenden Raum; mit Filterzeilen: mindestens ein Raum erfüllt alle Zeilen. | beliebig |
| `all_elements_must_comply` | Element hat mindestens einen angrenzenden Raum **und** jeder angrenzende Raum erfüllt alle Filterzeilen. | ≥ 1 Zeile |
| `no_element_may_comply` | Element hat mindestens einen angrenzenden Raum **und** kein angrenzender Raum erfüllt die Filterzeilen („außer …“). | ≥ 1 Zeile |
| `same_property_values_for_all_elements` | Element hat mindestens einen angrenzenden Raum und alle angrenzenden Räume teilen für jede Filterzeile denselben (nicht-leeren) Wert. | ≥ 1 Zeile, *kein Wert* |
| `different_property_values_for_any_element` | Element hat mindestens einen angrenzenden Raum und, je Filterzeile, mindestens ein Raum weicht im Wert ab (bzw. mit Wert: mindestens ein Gleich- und ein Ungleich-Treffer). | ≥ 1 Zeile, Wert optional |
| `different_elements_for_each_property_value` | Jede Filterzeile kann einem **eigenen** angrenzenden Raum zugeordnet werden (System verschiedener Repräsentanten / Bipartite-Matching). | ≥ 2 Zeilen, jeweils mit Wert |

Jedes Element **ohne** angrenzenden Raum (via `IfcRelSpaceBoundary`) wird
automatisch gewarnt und aus dem Ergebnis **verworfen** – unabhängig von `mode`
und `strategy`. Die Strategie und der Modus greifen erst, wenn ein Element
mindestens einen angrenzenden Raum hat. Nutzen Sie die `warnings`-Ausgabe,
um den leeren Fall zu erkennen.

### Filterzeile

Eine Filterzeile ist eine Bedingung auf die angrenzenden Räume (immer `IFCSPACE`).
Sie kombiniert mit UND-Logik ein optionales `PredefinedType`-Gate und eine
optionale Eigenschaftsprüfung. Jede Zeile liest einen Wert aus einem direkten
IFC-Attribut **und/oder** einer PropertySet-Eigenschaft (`property_set` +
`property_name`), Attribut zuerst, wenn kein `property_set` angegeben ist:

| Feld | Typ | Beschreibung |
|------|-----|--------------|
| `predefined_type` | `str` | Optionaler `IFCSPACE`-`PredefinedType`-Wert. Leer bedeutet beliebiger PredefinedType. Wenn gesetzt, erfüllen nur angrenzende Räume mit diesem `PredefinedType` (case-insensitive) die Zeile. |
| `property_set` | `str` | Optionaler IFC-PropertySet-Name (z. B. `Pset_SpaceFireSafety`). Leer versucht zuerst ein direktes Attribut, dann jedes PropertySet. |
| `property_name` | `str` | Name der Eigenschaft oder des direkten IFC-Attributs (z. B. `FireRisk`, `UnitId`, `PredefinedType`, `Name`). Leer bedeutet kein Wertvergleich. Mindestens eines von `predefined_type` und `property_name` ist erforderlich. |
| `operator` | enum | `==`, `!=`, `<`, `>`, `<=`, `>=`, `contains`, `starts_with`, `ends_with`. |
| `value` | `str` | Erwarteter Vergleichswert. Erforderlich für `different_elements_for_each_property_value`; optional für `different_property_values_for_any_element`; **verboten** für `same_property_values_for_all_elements`. |

## Inputs

- **Express IDs** (erforderlich): eine Liste voll qualifizierter Element-Referenzen
  (`<slug>:expr:<id>`). Üblicherweise an die Ausgabe eines `ifc_element_filter`
  gebunden. Ein nicht gebundener Pflicht-Input schlägt fehl; eine leere gebundene
  Liste liefert ein leeres Ergebnis.

## Outputs

Das Ergebnis ist eine Filterliste plus eine strukturierte Aufschlüsselung pro
Element. Der Executor umhüllt jedes Node-Ergebnis in einen Umschlag
`{ label, type, result }`, wobei das `result`-Objekt nur die folgenden Felder trägt:

- `express_ids`: voll qualifizierte Referenzen der gefilterten Elemente (die vom
  Modus behaltenen Elemente).
- `guids`: voll qualifizierte GUID-Referenzen (`<slug>:guid:<GlobalId>`) für
  dieselben Elemente, ausgerichtet auf `express_ids`. Elemente ohne `GlobalId`
  fehlen in beiden Listen.
- `warnings`: nicht-fatale Diagnosen. Ein Eintrag pro verworfenem Element (die
  qualifizierte Referenz; warum solche Elemente verworfen werden, steht in
  *Strategie*) plus eine modellbezogene Meldung, wenn ein Modell keine
  `IfcRelSpaceBoundary`-Beziehungen enthält und der Filter daher leer ist.
- `elements`: geordnete Liste aus
  - `express_id` (voll qualifizierte Referenz), `class_name` (IFC-Klasse oder `unknown`)
  - `adjacent_spaces`: geordnete, deduplizierte Liste aus
    - `space_reference` (voll qualifizierte Referenz des Raums)
    - `space_name` (der `Name` des Raums, sonst leer)
    - `properties`: ausgewertete Eigenschaftswerte, je `Pset.Property` (oder
      nackt `Property`) für die konfigurierten Filterzeilen

Der Node löst ausschließlich `IfcRelSpaceBoundary`-Beziehungen auf — er liest
oder tesselliert keine Geometrie und ist daher kostengünstig ausführbar.
