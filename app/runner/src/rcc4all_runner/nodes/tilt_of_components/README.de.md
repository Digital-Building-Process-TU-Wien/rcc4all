---
title: Neigung von Bauteilen
description: Misst die Neigung von Bauteilen (Wände/Decken als 2D-Flächen, längliche Bauteile als 1D-Achsen, Rohrformstücke als nachvollzogene Verläufe mit Gefälle- und Durchhangprüfung) und kennzeichnet Bauteile, deren Neigung den konfigurierten Vergleichsgrenzwert verletzt.
categories: geometry
---

Der `tilt_of_components`-Node misst die Neigung von IFC-Bauteilen relativ zur
horizontalen Ebene und kennzeichnet Bauteile, die außerhalb eines konfigurierten
Grenzwerts liegen. Der Neigungswert entspricht stets dem **kleineren Winkel zwischen
der dominanten Fläche/Achse des Bauteils und der horizontalen Ebene**: eine vertikale
Wand oder Stütze misst `90°`, eine horizontale Decke, ein Träger oder ein Rohr `0°`.

Ein **Element-Kategorie**-Auswahlfeld entscheidet, welcher Algorithmus für jedes
Eingabe-Element verwendet wird:

- **2D (Wände & Decken):** Die Dreiecke des Netzes werden anhand ihrer
  Normalenvektoren zu Flächen gruppiert. Die beiden größten Flächen (Vorder- und
  Rückseite) werden gemessen. Die Neigung jeder Fläche ist der Durchschnittswinkel
  ihrer Dreiecks-Normalen zur horizontalen Ebene (komplementiert, um unter `90°`
  zu bleiben).
- **1D (längliche Bauteile):** Die Längsachse wird als Hauptkomponente der
  Oberfläche bestimmt, integriert über die Dreiecke flächengewichtet
  (flächengewichtete PCA — Richtung der größten Streuung), und ihre
  Abweichung von der horizontalen Ebene wird gemessen. Das funktioniert für
  Träger, Stützen, Rohre, Leitungen und andere längliche Bauteile unabhängig
  davon, wie die Oberfläche trianguliert ist — auch bei offenen Hüllflächen ohne
  Endkappen. Hat ein Bauteil keine ausgeprägte Längsrichtung (z. B. ein Rohrstück
  kürzer als sein Durchmesser), ist die Achse nicht messbar: das
  Bauteil wird mit `actual_value="unmeasurable"` und `missing=true`
  **gekennzeichnet**.
- **Rohrformstücke (Bögen, T-Stücke, Reduzierungen):** Die Stutzen (die offenen
  Mündungen) des Formstücks werden durch Clustern der Randlinien des Netzes
  erkannt, und der Rohrverlauf wird durch Schnittebenen senkrecht zur lokalen
  Richtung nachvollzogen (es wird keine Strömungsrichtung gelesen — die
  Prüfung ist richtungsagnostisch). Ein Formstück mit zwei Stutzen liefert
  einen Stutzen-zu-Stutzen-Verlauf; Formstücke mit mehr Stutzen (T-Stücke,
  Kreuze) liefern je Stutzen einen Arm bis zum Knotenpunkt. Jeder nachvollzogene
  Verlauf liefert zwei Prüfungen: das **Gefälle** zwischen seinen Endpunkten
  und den **Durchhang** — die Tiefe
  einer lokalen Senke entlang des Verlaufs, die ein endpunktbasiertes Gefälle
  nicht sehen kann. Die Prüfung ist fail-closed: Ein Formstück mit weniger als
  zwei Stutzen, einem unvollständigen Verlauf oder einem von keinem vollständigen
  Verlauf abgedeckten Stutzen — ebenso wie fehlende oder leere Geometrie — wird
  mit `actual_value="unmeasurable"` **gekennzeichnet** und zählt als
  fehlgeschlagen.

## Anwendungsbeispiel

- Prüfen, ob alle Wände im Modell vertikal sind (2D-Kategorie, "größer als
  Untergrenze" mit Untergrenze `89°`).
- Prüfen, ob alle Stützen lotrecht sind (1D-Kategorie).
- Prüfen, ob Träger horizontal und nicht durchhängend sind.
- Prüfen, ob Gefälleleitungen das vorgesehene Gefälle einhalten (1D-Kategorie).
- Prüfen, ob Rohrformstücke von Abgasleitungen um mindestens `1°` geneigt sind,
  ohne innere Senken. Für ein striktes `1°`-Minimum die `Toleranz` auf `0` setzen
  — die gemeinsame Toleranz verschiebt den effektiven Winkelgrenzwert (Standard
  `0,1°` senkt ihn auf `0,9°`). Kombinieren Sie diesen Node mit
  `pipe_port_flow_check`, wenn das Formstück auch in Fließrichtung steigen muss.

## Einstellungen

| Einstellung | Typ | Standard | Beschreibung |
|-------------|-----|----------|--------------|
| Element-Kategorie | `2d` / `1d` / `pipe_fittings` | `2d` | `2d` misst Wände & Decken (zwei größte Flächen); `1d` misst längliche Bauteile (Längsachse); `pipe_fittings` vollzieht den Rohrverlauf von Formstücken (Bögen, T-Stücke, Reduzierungen) zwischen ihren Stutzen nach. |
| Vergleichsmethode | Auswahl | `greater_than_lower` | Wie die gemessene Neigung mit den Grenzwerten verglichen wird (siehe unten). |
| Grenzwerteinheit | `deg` / `slope_percent` | `deg` | Einheit der Grenzwerte unten. `slope_percent` ist das Gefälle in Prozent (Höhenunterschied geteilt durch horizontale Länge × 100) und wird vor dem Vergleich in Grad umgerechnet. Toleranz und horizontaler Trennungswinkel verwenden immer Grad; Ergebnisse werden immer in Grad angegeben. |
| Untergrenze | Zahl | `0` | Bauteil wird gekennzeichnet, wenn die Neigung größer als dieser Wert ist (Methode `greater_than_lower`). In der Grenzwerteinheit eingegeben. |
| Obergrenze | Zahl | `90` | Bauteil wird gekennzeichnet, wenn die Neigung unter diesem Wert liegt (Methode `less_than_upper`). In der Grenzwerteinheit eingegeben. |
| Intervall-Untergrenze | Zahl | `0` | Untere Grenze für die Intervallmethoden. In der Grenzwerteinheit eingegeben. |
| Intervall-Obergrenze | Zahl | `90` | Obere Grenze für die Intervallmethoden. In der Grenzwerteinheit eingegeben. |
| Exakter Wert | Zahl | `0` | Zielwert für die Methode `exact_value`: Eine Abweichung davon, die größer als die Toleranz ist, wird gekennzeichnet. In der Grenzwerteinheit eingegeben. |
| Horizontaler Trennungswinkel (°) | Zahl | `5` | Maximale horizontale Winkelabweichung zwischen zwei Dreiecken, um noch als dieselbe Fläche zu gelten (fasst Facetten gekrümmter/runder Objekte zusammen). Wird nur von der 2D-Kategorie verwendet. |
| Durchhangtoleranz (m) | Zahl | `0.001` | Maximale Tiefe einer lokalen Senke entlang eines nachvollzogenen Formstückverlaufs, bevor sie gekennzeichnet wird. Wird nur von der Kategorie `pipe_fittings` verwendet. |
| Toleranz (°) | Zahl | `0.1` | Gemeinsame Toleranz, die beim Kennzeichnen zu den Winkel-Grenzwerten addiert bzw. subtrahiert wird. Gilt nicht für die Durchhangprüfung von Rohrformstücken (siehe Durchhangtoleranz). |

### Vergleichsmethoden

| Wert | Kennzeichnet, wenn |
|------|--------------------|
| `greater_than_lower` | `Neigung > Untergrenze + Toleranz` |
| `less_than_upper` | `Neigung < Obergrenze - Toleranz` |
| `inside_interval` | `Intervall-Untergrenze - Toleranz < Neigung < Intervall-Obergrenze + Toleranz` |
| `outside_interval` | `Neigung < Intervall-Untergrenze - Toleranz` oder `Neigung > Intervall-Obergrenze + Toleranz` |
| `exact_value` | `abs(Neigung - Exakter Wert) > Toleranz` |

Ein Intervallpaar wird von beiden Intervallmethoden wiederverwendet, da jeweils
nur eine Vergleichsmethode aktiv ist.

Bei `limit_unit = slope_percent` wird jeder Grenzwert vor dem obigen Vergleich
mit `Grad(atan(Wert / 100))` umgerechnet (z. B. `1 %` ≈ `0,5729°`,
`100 %` = `45°`); die Formeln verwenden dann Grad und die gradbasierte
Toleranz. Kein endlicher Prozentsatz erreicht `90°`, daher müssen senkrechte
Grenzwerte in Grad eingegeben werden.

## Eingaben

- **Express-IDs** (erforderlich): Liste voll qualifizierter Referenzen
  (`<slug>:expr:<id>`) der zu messenden IFC-Elemente. Üblicherweise mit
  `ifc_element_filter.express_ids` verbunden. Jede Referenz wird gegen das in
  ihr genannte Modell aufgelöst; gemischte Listen aus mehreren Modellen sind
  erlaubt. Ohne Verbindung schlägt die Eingabevalidierung fehl.

## Ausgaben

Das Ergebnis ist eine schlanke, strukturierte Prüfung pro Element. Der Executor
umhüllt jede Node-Ausgabe mit `{ label, type, result }`, wobei `label`
(Laufzeitname) und `type` (`"tilt_of_components"`) im äußeren Envelope liegen —
das `result`-Objekt der Node selbst enthält nur die folgenden Felder:

- `summary_element_count` (verarbeitete Elemente), `summary_passed_count` /
  `summary_failed_count` (auf Elementebene: Elemente mit mindestens
  einer gekennzeichneten Fläche/Achse/Verlauf bzw. ohne) und `summary_check_count`
  (Gesamtzahl der Flächen-/Achsen-/Verlaufsprüfungen über alle Elemente).
- `passed_express_ids`, `failed_express_ids`: flache Listen der voll
  qualifizierten Referenzen, die die gemessenen Elemente partitionieren.
- `elements`: geordnete Liste aus
  - `express_ids` (Liste, meist eine einzelne voll qualifizierte Referenz
    `<slug>:expr:<id>`), `class_name` (IFC-Klasse oder `unknown`)
  - `failed`: true, wenn mindestens eine Prüfung gekennzeichnet wurde
  - `checks`: Liste von `TiltCheck`:
    - `key`: `"surface_0"` / `"surface_1"` (2D), `"axis"` (1D) oder
      `"path_{i}_slope"` / `"path_{i}_sag"` je nachvollzogenem Verlauf
      (Rohrformstücke)
    - `check_parameter`: `"angle"` (Gefälle) oder `"dip depth"` (Durchhang)
    - `expected_value`: lesbare Soll-Bedingung, aus Vergleichsmethode und
      Grenzwerten kombiniert (z. B. „kleiner oder gleich X")
    - `actual_value` (° bzw. m, als String), `unit` (`"deg"` bzw. `"m"`),
      `missing` (`true` bei nicht messbaren Prüfungen), `passed`
    - `expected_value_condition`, `expected_value_min`, `expected_value_max`:
      immer `""` (die gesamte Erwartung steckt in `expected_value`)

Ein 2D-Element liefert bis zu zwei Prüfungen (Vorder-/Rückseite); ein
1D-Element eine Prüfung (seine Achse); ein Rohrformstück zwei Prüfungen je
nachvollzogenem Verlauf (Gefälle + Durchhang) — ein Verlauf bei zwei Stutzen,
einer je Stutzen bei T-Stücken und Kreuzen. `summary_check_count` zählt
einzelne Prüfungen, nicht Elemente.

Ein 1D-`actual_value` ist entweder der gemessene Winkel oder `"unmeasurable"`
(keine ausgeprägte Längsrichtung); nicht messbare Bauteile zählen stets als
fehlgeschlagen. Dasselbe gilt für Rohrformstücke, deren Stutzen oder Verläufe
sich nicht vollständig nachvollziehen lassen, sowie für Rohrformstücke ohne
jede Geometrie.

### Gefälle- und Durchhangprüfung von Rohrformstücken

Das **Gefälle** eines nachvollzogenen Verlaufs ist der richtungsagnostische
Winkel zwischen seinen Endpunkten (`atan(Steigung / horizontaler Verlauf)`),
verglichen mit der konfigurierten Vergleichsmethode — z. B. fällt „kleiner als
Obergrenze" mit Obergrenze `1°` Verläufe durch, die um weniger als `1°`
steigen. Die **Durchhangprüfung** misst die tiefste innere lokale Senke des
nachvollzogenen Verlaufs unterhalb der Maxima auf beiden Seiten; eine Senke,
die tiefer als die Durchhangtoleranz ist, wird gekennzeichnet, selbst wenn das
Gesamtgefälle ausreicht (ein S-Bogen mit innerer Senke würde die reine
Gefälleprüfung bestehen). Von Abzweigen oder Knickecken beeinflusste Schnitte
werden aus dem Durchhangprofil ausgeklammert, und die Durchhangtoleranz
(standardmäßig `1 mm`) nimmt Verrauschung der Triangulierung auf. Gefälle wird auf
2 Dezimalstellen und Senkentiefen auf 4 Dezimalstellen (0,1 mm) gerundet, bevor
verglichen wird, sodass der angezeigte `actual_value` immer zur
Bestanden/Nicht-bestanden-Entscheidung passt; die Durchhangprüfung verwendet
nur die `Durchhangtoleranz`, nicht die Winkel-`Toleranz`.

## Hilfsgeometrie

Gekennzeichnete Prüfungen speichern eine Hilfsgeometrie im Geometrie-Cache zur
Visualisierung:

- 2D: die gekennzeichneten Flächen-Dreiecke unter `inter:tilt_surface_<ref>_<index>`
- 1D: einen dünnen Achszylinder unter `inter:tilt_axis_<ref>`
- Rohrformstücke: eine dünne Röhre entlang jedes fehlgeschlagenen Verlaufs
  unter `inter:tilt_path_<ref>_<index>`

Dabei ist `<ref>` die voll qualifizierte Element-Referenz des betreffenden
Bauteils. Dies sind `inter:`-Schlüssel — gültige Geometrie-Cache-Keys, aber
keine Element-Referenzen und nie zu einer Entität aufgelöst.

Nicht messbare 1D-Bauteile und Rohrformstücke hinterlegen keine Hilfsgeometrie
(es gibt keine sinnvolle Achse bzw. keinen sinnvollen Verlauf zum Zeichnen).

## Hinweise zu Öffnungen

Bei Wänden mit Fenster-/Türöffnungen ist die Öffnungsaussparung bereits vom
Wandnetz subtrahiert, sodass der Ansatz der zwei größten Flächen weiterhin die
korrekten Vorder-/Rückseiten findet. Eine dedizierte Verarbeitung von Öffnungen
(`IfcRelVoidsElement`) ist in dieser Version nicht umgesetzt.

## Verbund- / zerlegte Elemente

Manche Modelle bilden ein Verbundelement (z. B. eine mehrschichtige Wand) als ein
über `IfcRelAggregates` (oder verschachtelt über `IfcRelNests`) in
`IfcBuildingElementPart`-Teilelemente zerlegtes Element ab, wobei jeder Teil eine
eigene Body-Geometrie besitzt. Hat ein solches Element kein eigenes
tesseliertes `Body`-Netz, erzeugt der gemeinsame Geometrie-Cache vor der
Messung ein kombiniertes Netz aus allen Teilen (rekursiv, mit Boolescher
Vereinigung). Die Teile selbst bleiben dabei gelistet und werden unabhängig
gemessen, sodass sowohl die gesamte Wand als auch ihre Schichten im Ergebnis
erscheinen.
