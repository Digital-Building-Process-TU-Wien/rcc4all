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
zum selben Pfad gehören; in jedem nicht-degenerierten Fall tragen die Flächensätze `caps` und `ring` zusammen genau die Flächen des `envelope`.

Werden Raum-Express-IDs gebunden, gibt der Node die Deckelfläche zurück, die dem zugeordneten angrenzenden Raum zugewandt ist (oder die gegenüberliegende, gemäß der Einstellung space_surface). Eine Öffnung, deren eingefülltes Produkt und Öffnungsaussparung eine Begrenzung tragen, die aber auf keinen gebundenen Raum passt, wird übersprungen; eine Öffnung ohne Begrenzung auf Produkt oder Öffnungsaussparung wird als Fehler gemeldet. Räume auf beiden Seiten des Bauteils ergeben einen Eintrag pro Seite.

## Funktionsweise

Die Öffnung wird vor der Auswahl der Ausgabe klassifiziert; alle drei Ausgaben
gehen aus demselben Pfad hervor.

- **Geschlossener Ring (Fenster, ebene Ränder):** Die Schnittflächen schließen
  sich zu einem Ring. `envelope` gibt den geschlossenen wasserdichten Körper
  unverändert aus (`method = "closed_cut_surface"`); `caps` gibt die erzeugten
  Deckelflächen in den Oberflächenebenen des Bauteils aus (`caps_closed`, ein
  offener Flächensatz), wobei Schlussflächen senkrecht zum Bauteil
  (Laibungsabsätze, z. B. ein gestufter Sturz) an `ring` gehen; `ring` gibt die
  Schnittflächen/Laibungsflächen des Envelope plus diese Absätze aus
  (`ring_surfaces`).
- **Offener Ring (Tür / nicht-ebener Rand / gekrümmtes Bauteil):** Der
  Schnittflächenring bleibt offen; stattdessen werden die Deckelflächen der
  Öffnung aus den Oberflächenebenen des Bauteils analysiert. Wird nur eine
  Deckelfläche gefunden, wird eine zweite synthetisiert, indem die gefundene
  Deckelfläche um die Wandstärke kopiert und gegen die Laibungsflächen des Rings
  beschnitten wird. Die beiden Deckelflächen werden dann verbunden (durch neue
  Seitenflächen zwischen korrespondierenden Randpunkten im 3D-Raum) und bilden
  ein wasserdichtes Volumen. `envelope` gibt diesen Körper aus
  (`method = "lofted_caps"`); `caps` gibt das Deckelflächenpaar exakt so aus,
  wie es gebaut wurde (`caps_only`); `ring` gibt die Verbindungsflächen aus
  (`ring_lofted`).
- **Degeneriert (weder geschlossener Ring noch Loft):** `caps` gibt die erkannten
  Deckelflächen unverändert aus (`caps_only`, `watertight = false`); `envelope`
  und `ring` melden einen Fehler (es wird keine erfundene Geometrie erzeugt).

Die 3D-Verbindung verknüpft korrespondierende Randpunkte und toleriert daher
Bauteile, deren beiden dominanten Oberflächen nicht parallel sind (linear
veränderliche Dicke) sowie gekrümmte Bauteile.

## Eingänge

- **Express-IDs** (erforderlich): voll qualifizierte Elementreferenzen
  (`<slug>:expr:<id>`) von Bauteilen (z. B. Wände, Decken, Dächer), üblicherweise
  der Ausgang eines `ifc_element_filter`. Jede Referenz wird gegen das in ihr
  benannte Modell aufgelöst, daher sind modellübergreifende Listen erlaubt. Ein
  ungebundener Pflichteingang schlägt die Validierung fehl; eine leere gebundene
  Liste verarbeitet null Elemente.
- **Raum-Express-IDs** (optional): voll qualifizierte Raumreferenzen
  (`<slug>:expr:<id>`), die wählen, welche Deckelfläche zurückgegeben wird,
  üblicherweise der Ausgang eines auf `IfcSpace` gefilterten
  `ifc_element_filter`. Ein **gebundener** Eingang aktiviert die Auswahl — auch
  wenn die Liste leer ist, dann kann kein Raum matchen und jede Öffnung wird
  übersprungen (leeres Ergebnis). Ein **ungebundener** Eingang (Standard)
  deaktiviert die Auswahl und gibt beide Deckelflächen zurück; siehe
  [Auswahl des angrenzenden Raums](#auswahl-des-angrenzenden-raums).

## Einstellungen

- **Ausgabetyp** (`output_type`): `envelope` (Standard), `caps` oder `ring`. Mit
  `caps` und gebundenem Raum-Eingang wird nur die gewählte Deckelfläche
  zurückgegeben (beide, wenn die gebundenen Räume auf beiden Seiten des Bauteils
  liegen).
- **Raumfläche** (`space_surface`): welche Deckelfläche bei gebundenem
  Raum-Eingang zurückgegeben wird — `facing_space` (Standard) wählt die dem
  zugeordneten angrenzenden Raum zugewandte Deckelfläche, `opposite` die
  gegenüberliegende. Ohne Wirkung bei ungebundenem Raum-Eingang oder Räumen auf
  beiden Seiten des Bauteils.

## Auswahl des angrenzenden Raums

Ein **gebundener** **Raum-Express-IDs**-Eingang aktiviert eine
Deckelflächenauswahl pro Öffnung: Der Node liest die
`IfcRelSpaceBoundary`-Beziehungen der Öffnung für die gebundenen Räume aus —
zuerst die des eingefüllten Fensters/Türs (`IfcRelFillsElement`), dann die der
Öffnungsaussparung; das Bauteil wird nie konsultiert — und ermittelt, auf
welcher Seite sie liegen. Ein **ungebundener** Eingang behält beide Deckelflächen
(keine Auswahl).

- Zurückgegeben wird die Deckelfläche, die dem **zugeordneten Raum zugewandt**
  ist (`selected_surface = "front"`), bzw. mit `space_surface = "opposite"` die
  gegenüberliegende (`"back"`).
- Räume auf **beiden Seiten** ergeben **einen Eintrag pro Seite**, jeder trägt
  die gegenüber seinem eigenen zugeordneten Raum gewählte Deckelfläche und
  dessen Raumreferenz.
- Eine Öffnung, deren eingefülltes Produkt und Öffnungsaussparung eine Begrenzung
  tragen, die aber auf keinen gebundenen Raum passt, wird **übersprungen**; eine
  Öffnung ohne Begrenzung auf Produkt oder Öffnungsaussparung wird mit
  `"no adjacent space bounds this opening"` gemeldet. Eine gebundene, aber
  **leere** Raumliste begrenzt kein Bauteil, daher wird jede Öffnung
  übersprungen.
- Die Raumauswahl erfordert `output_type = "caps"`; bei jedem anderen Ausgabetyp
  meldet jede Öffnung `"space selection requires output type 'caps'"`.

Die Seite wird aus den (in Weltkoordinaten gedrehten) Normalen der
Begrenzungsflächen ermittelt; eine Begrenzungsfläche zählt nur, wenn sie parallel
zur Deckelflächenachse verläuft.

## Ausgaben

Eine flache Liste mit einem Eintrag pro Öffnung — Räume auf beiden Seiten des
Bauteils ergeben zwei Einträge:

- `opening_count`: Anzahl der Ergebniseinträge.
- `surface_count`: Anzahl der Öffnungsflächen im Geometrie-Cache (eine pro
  Eintrag).
- `geometry_keys`: die `gen:`-Geometrie-Cache-Schlüssel in Eintragsreihenfolge.
- `openings`: geordnete Liste, jeder Eintrag mit `express_id` / `guid` /
  `host_express_id`, `geometry_key`, `result_type` (`"envelope"` / `"caps"` /
  `"ring"`), `method`, `watertight`, `area` / `width` / `height` (Ausdehnung in
  der Ebene der Bauteiloberfläche), `depth`, `selected_surface` (`"front"` /
  `"back"`, oder `null`), `adjacent_space_ref` (oder `null`) und `error`.

## Generierte Geometrie

Jedes Ergebnis wird unter `gen:opening_surface_<slug>_<express_id>` gespeichert;
ein Beidseiten-Eintrag hängt die Express-ID des zugeordneten Raums an, sodass
jede Seite ihren eigenen Schlüssel erhält. Innerhalb eines Workflows wird am Ende
die ID des ausführenden Knotens angehängt (`..._<express_id>_<node_id>`), damit
zwei Knoteninstanzen, die dieselbe Öffnung verarbeiten, im gemeinsamen Cache nie
kollidieren. Das zwischengespeicherte Netz ist ein wasserdichter Körper, wenn
`watertight` wahr ist; `caps` / `ring`-Ergebnisse sind offene Flächensätze und
ergeben kein positives Volumen.

## Hinweise und Grenzen

- Nur Öffnungen mit einem zwischengespeicherten Body-Netz werden verarbeitet;
  Öffnungen ohne Tessellierungsgeometrie werden stattdessen als Fehlereintrag
  gemeldet.
- Jede Öffnung erscheint genau einmal, auch wenn ihr Bauteil mehrfach übergeben
  wird; Referenzen, die auf keine Entität auflösen, liefern keine Öffnungen.
- Gekrümmte Bauteile werden mit Oberflächenregion-Logik analysiert; eine runde
  Wand, die nur eine Deckelfläche zeigt, erhält ihre gegenüberliegende
  Deckelfläche synthetisiert.
- Öffnungen werden nur aus den Eingabe-Elementen selbst gesammelt, nicht aus
  Teilen zerlegter Elemente.
- Die Raumauswahl liest die `IfcRelSpaceBoundary`-Beziehungen der Öffnung
  (zuerst das eingefüllte Fenster/Tür, dann die Öffnungsaussparung; das Bauteil
  wird nie konsultiert). Öffnungen, deren Begrenzungen mit keinem gebundenen Raum
  übereinstimmen, können keine Seite ermitteln; mit gebundenen Räumen werden sie
  übersprungen. Eine Öffnung ohne Begrenzung auf Produkt oder Öffnungsaussparung
  wird als Fehler gemeldet. Nur planare Begrenzungsflächen (`IfcPlane`-Basen)
  werden ausgewertet.
