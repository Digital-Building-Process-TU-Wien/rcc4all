---
title: Öffnungsflächen
description: Ermittelt pro Öffnung eine wasserdichte geschlossene Oberfläche (envelope) oder je nach Ausgabetyp ihre Deckelflächen (caps) bzw. ihre Schnittflächen/Laibungsflächen (ring) und speichert sie als generierte Geometrie.
categories: geometry
---

Der `opening_surface`-Node ermittelt für jede Öffnung der Eingabe-Elemente genau
eine **wasserdichte geschlossene Oberfläche**, die den Öffnungsraum füllt. Er
kombiniert entweder die Deckelflächen mit den Schnittflächen, wenn diese einen
geschlossenen Ring bilden (bei Fenstern), oder verbindet die Deckelflächen der
Öffnung linear, wenn die Schnittflächen einen offenen Ring bilden (bei Türen),
sodass beide als geschlossener Körper mit positivem Volumen enden.

Über die Einstellung **Ausgabetyp** (`output_type`) wird gewählt, welche
Geometrie der Öffnung zurückgegeben und gespeichert wird: `envelope`
(Standard) ist der wasserdichte geschlossene Körper, `caps` die Deckelflächen
der Öffnung und `ring` die Schnittflächen/Laibungsflächen, die den
Hohlraum begrenzen — die letzten beiden als offene (nicht wasserdichte)
Flächensätze. Die Öffnung wird einmal klassifiziert, sodass alle drei Ausgaben
zum selben Pfad gehören; in jedem nicht-entarteten Fall tragen die Flächensätze
`caps` und `ring` zusammen genau die Flächen des `envelope`.

## Funktionsweise

Für jedes Eingabe-Element werden die Öffnungen (`IfcRelVoidsElement`) und ihre
zwischengespeicherten Body-Netze sowie das Netz des Bauteils aufgelöst. Danach:

Die Öffnung wird vor der Auswahl der Ausgabe klassifiziert, sodass `envelope`,
`caps` und `ring` alle zum selben Pfad konsistent sind:

- **Pfad a — geschlossener Ring (Fenster, ebene Ränder):** Die Schnittflächen
  schließen sich zu einem geschlossenen Ring. `envelope` gibt den geschlossenen,
  wasserdichten Körper unverändert aus (`method = "closed_cut_surface"`);
  `caps` gibt die erzeugten Deckelflächen in den Oberflächenebenen des Bauteils
  aus (`caps_closed`, ein offener Flächensatz) — Schlussflächen, die senkrecht
  auf dem Bauteil stehen (Laibungsabsätze, z. B. ein gestufter Sturz), gehen an
  `ring`; `ring` gibt die Schnittflächen/Laibungsflächen des
  Envelope plus diese Absätze aus (`ring_surfaces`).
- **Pfad b — offener Ring (Tür / nicht-ebener Rand / gekrümmtes Bauteil):** Der
  Schnittflächenring bleibt offen. Stattdessen werden die Deckelflächen der
  Öffnung aus den Oberflächenebenen des Bauteils analysiert. Werden **zwei**
  Deckelflächen gefunden, werden beide verwendet; wird **nur eine** gefunden,
  wird eine zweite synthetisiert, indem die gefundene Deckelfläche um die
  Wandstärke kopiert und gegen die Laibungsflächen des Rings beschnitten wird.
  Die beiden Deckelflächen werden dann **verbunden** (durch neue Seitenflächen
  zwischen korrespondierenden Randpunkten im 3D-Raum) und bilden ein
  wasserdichtes Volumen. `envelope` gibt diesen Körper aus
  (`method = "lofted_caps"`); `caps` gibt das Deckelflächenpaar exakt so aus,
  wie das Envelope daraus gebaut wurde — die erkannten Flächen unverändert
  oder das neu gefächerte / synthetisierte Paar (`caps_only`); `ring` gibt die
  neu erzeugten Verbindungsflächen zwischen den Deckelflächen aus
  (`ring_lofted`).
- **Pfad c — entartet (weder geschlossener Ring noch Loft):** `caps` gibt die
  erkannten Deckelflächen unverändert aus (`caps_only`, `watertight = false`);
  `envelope` und `ring` melden einen Fehler (es wird keine erfundene Geometrie
  erzeugt).

In jedem nicht-entarteten Fall tragen die Ausgaben `caps` und `ring` zusammen
genau die Flächen des `envelope`.

Die Verbindung verknüpft korrespondierende Randpunkte im 3D-Raum und toleriert
daher Bauteile, deren beiden dominanten Oberflächen nicht parallel sind (eine
Wand oder Decke mit linear veränderlicher Dicke) sowie gekrümmte Bauteile.

## Anwendungsbeispiel

- Querschnitts- / Brandabschnittsprüfungen: Ermitteln Sie das geschlossene
  Volumen einer Tür, eines Fensters oder Schachts, um es zu vermessen und mit dem
  Bauteil zu vergleichen.
- Kollisions- oder Abstandsprüfungen gegen den tatsächlichen Hohlraum, den eine
  Öffnung in Wand, Decke oder Dach schneidet.

## Eingänge

- **Express-IDs** (erforderlich): eine Liste voll qualifizierter
  Elementreferenzen (`<slug>:expr:<id>`) von Bauteilen (z. B. Wände, Decken,
  Dächer). Üblicherweise mit dem Ausgang eines `ifc_element_filter` verbunden.
  Jede Referenz wird gegen das in ihr benannte Modell aufgelöst, daher sind
  modellübergreifende Listen erlaubt. Ein ungebundener Pflichteingang schlägt die
  Validierung fehl; eine leere gebundene Liste verarbeitet null Elemente.

## Einstellungen

- **Ausgabetyp** (`output_type`): Welche Öffnungsgeometrie der Node zurückgibt
  und speichert:
  - `envelope` (Standard): der wasserdichte geschlossene Körper.
  - `caps`: die Deckelflächen der Öffnung — exakt das Paar, aus dem das
    Envelope gebaut wurde, als offener (nicht wasserdichter) Flächensatz.
  - `ring`: die Schnittflächen/Laibungsflächen, die den Hohlraum
    begrenzen, plus erzeugte Laibungsabsätze (Schlussflächen senkrecht zum
    Bauteil, z. B. ein gestufter Sturz), als offener (nicht wasserdichter)
    Flächensatz. Zusammen tragen die Flächensätze `caps` und `ring` genau die
    Flächen des `envelope`.

## Ausgaben

Das Ergebnis ist eine flache Liste mit einem Eintrag pro Öffnung:

- `opening_count`: Anzahl der gefundenen Öffnungen
- `surface_count`: Anzahl der Öffnungen, deren Geometrie in den
  Geometrie-Cache übernommen wurde
- `geometry_keys`: die `gen:`-Geometrie-Cache-Schlüssel der ermittelten
  Öffnungsgeometrie in Öffnungsreihenfolge
- `openings`: geordnete Liste mit
  - `express_id` (qualifizierte Öffnungsreferenz), `guid` (GlobalId der
    Öffnung), `host_express_id` (qualifizierte Bauteilreferenz)
  - `geometry_key`: Geometrie-Cache-Schlüssel der ermittelten Öffnungsgeometrie
  - `result_type`: `"envelope"`, `"caps"` oder `"ring"`
  - `method`: `"closed_cut_surface"` / `"lofted_caps"` (envelope),
    `"caps_closed"` / `"caps_only"` (caps), `"ring_surfaces"` / `"ring_lofted"`
    (ring)
  - `watertight`: ob die ausgegebene Geometrie ein geschlossener, konsistent
    gewickelter Körper mit positivem Volumen ist
  - `area` / `width` / `height`: Ausdehnung der Öffnung in der Ebene der
    Bauteiloberfläche (die größere Deckelfläche)
  - `depth`: Abstand zwischen den beiden Deckelflächen entlang der Normalen der
    Bauteiloberfläche
  - `error`: Grund, wenn die Geometrie nicht ermittelt werden konnte

## Generierte Geometrie

Jede ermittelte Öffnungsgeometrie wird als generierte Geometrie
unter `gen:opening_surface_<slug>_<express_id>` gespeichert. Das
zwischengespeicherte Netz ist ein wasserdichter Körper, wenn `watertight` wahr
ist; ein `caps_only`-Eintrag ist die unveränderte Deckelgeometrie, und
`caps` / `ring`-Ergebnisse sind offene Flächensätze. Die Schlüssel sind
benutzerreferenzierbare `gen:`-Schlüssel und können an Geometriekonsumenten wie
measurement oder collision gebunden werden. Nicht wasserdichte (`caps` / `ring`)
Ergebnisse ergeben kein positives Volumen.

## Hinweise und Grenzen

- Nur Öffnungen mit einem zwischengespeicherten Body-Netz werden verarbeitet;
  Öffnungen ohne Tessellierungsgeometrie werden stattdessen als Fehlereintrag
  gemeldet.
- Jede Öffnung erscheint genau einmal, auch wenn ihr Bauteil mehrfach übergeben
  wird. Referenzen, die auf keine Entität auflösen, liefern keine Öffnungen.
- Gekrümmte Bauteile werden mit Oberflächenregion-Logik analysiert; eine runde
  Wand, die nur eine Deckelfläche zeigt, erhält ihre gegenüberliegende
  Deckelfläche synthetisiert.
- Öffnungen werden nur aus den Eingabe-Elementen selbst gesammelt, nicht aus
  Teilen zerlegter Elemente.
