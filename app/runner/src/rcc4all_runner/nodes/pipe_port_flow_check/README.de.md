---
title: Prüfung der Rohr-Flussrichtung
description: Prüft, ob die IFC-Anschlussstellen SOURCE/SINK die konfigurierte Flusrichtung erfüllen — bei „steigend“ liegt SOURCE über SINK, bei „fallend“ darunter.
categories: geometry
---

Der `pipe_port_flow_check`-Node prüft die Flusrichtung von IFC-Elementen anhand
der Welthöhen ihrer `IfcDistributionPort`-Paare. In IFC bedeutet `SOURCE`, dass
Strömung das Element **verlässt**, und `SINK`, dass Strömung **eintritt**.

Verwenden Sie den Node stromabwärts von `tilt_of_components`: Binden Sie
`tilt_of_components.passed_express_ids` mit dem Eingang `express_ids` dieses
Nodes. Der Neigungs-Node misst die Größe des Gefälles; dieser Node prüft, ob das
Gefälle die richtige Richtung hat. So lässt sich beispielsweise prüfen, dass
Abgasrohre in Fließrichtung kontinuierlich steigen.

## Einstellungen

| Einstellung | Typ | Standard | Beschreibung |
|-------------|-----|----------|--------------|
| Flusrichtung | `rising` / `falling` | `rising` | `rising` verlangt, dass die `SOURCE`-Anschlussstelle über der `SINK`-Anschlussstelle liegt; `falling` darunter. |

Eine steigende Prüfung besteht nur bei `z(SOURCE) - z(SINK) > 0`; eine fallende
Prüfung besteht nur bei `z(SOURCE) - z(SINK) < 0`. Gleiche Höhen bestehen in
beiden Richtungen nicht.

## Eingaben

- **Express-IDs** (obligatorisch): qualifizierte Elemente-Referenzen
  (`<slug>:expr:<id>`). Typischerweise wird `tilt_of_components.passed_express_ids`
  gebunden. Eine leere gebundene Liste ergibt keine Elemente.

## Ausgaben

Der Node verwendet das harmonisierte Prüfschema, das auch
`tilt_of_components` und `loi_check` nutzen, sodass `bcf_output` das Ergebnis
direkt verarbeiten kann:

- `summary_element_count`, `summary_passed_count`, `summary_failed_count`,
  `summary_check_count`
- `passed_express_ids`, `failed_express_ids`
- `elements`: pro Eingabereferenz ein harmonisiertes Element mit je einer Prüfung
  pro `SOURCE`/`SINK`-Paar:
  - `key`: `sink_<sink_id>_source_<source_id>`
  - `check_parameter`: `"elevation difference"`
  - `actual_value`: vorzeichenbehaftete Differenz `z(SOURCE) - z(SINK)` in Metern
  - `unit`: `"m"`
  - `expected_value`: z. B. `"SOURCE more than 0 m above SINK"`

## Verhalten und Randfälle

- Unterstützt werden alle IFC-Elemente mit `SOURCE`/`SINK`-Anschlussstellen,
  einschließlich Rohrstrecken und Formstücke wie Bögen, T-Stücke und Kreuze.
- Anschlussstellen über `IfcRelNests` oder `IfcRelConnectsPortToElement` werden
  unterstützt. Die Positionen stammen aus `ObjectPlacement`.
- Bei Elementen mit mehreren Anschlussstellen wird jede `SOURCE` × `SINK`-
  Kombination einzeln geprüft; das Element besteht nur, wenn jedes Paar besteht.
- Anschlussstellen mit Flusrichtung `NOTDEFINED` oder `SOURCEANDSINK` werden
  ignoriert.
- Fehlende oder unbekannte Elemente, fehlende Anschlussstellen, fehlende oder
  ungültige Anschlussstellen-Platzierungen und Elemente ohne mindestens eine
  `SOURCE`- und eine `SINK`-Anschlussstelle schlagen mit einer
  `unmeasurable`-Prüfung fehl.
- Ein waagerechtes Paar besteht in beiden Richtungen nicht, da die
  Höhendifferenz strikt positiv oder negativ sein muss.

## Beispiel

TRVB-H-105-Abgasrohre sollen in Fließrichtung steigen. Konfigurieren Sie einen
`tilt_of_components`-Node stromaufwärts mit Kategorie `1d`, Vergleichsmethode
`less_than_upper` und Obergrenze `1°`, binden Sie dessen
`passed_express_ids`-Ausgang an diesen Node und wählen Sie `flow_direction =
rising`. Rohre mit zu geringem Gefälle werden stromaufwärts
gefiltert; Rohre, deren `SOURCE`-Anschlussstelle unter ihrer `SINK`-Anschlussstelle
liegt, werden hier beanstandet.