---
title: Öffnungsflächen-IFC-Generator
description: Erstellt ein eigenständiges IFC4X3-Modell aus den vom opening_surface-Node ermittelten Öffnungsflächen (envelope-Körper oder die offenen Flächensätze caps / ring) und ordnet es der räumlichen Struktur des Quellmodells zu.
categories: geometry
---

Der `opening_surface_ifc_generator`-Node erstellt ein eigenständiges IFC4X3-Modell,
in dem jede vom `opening_surface`-Node ermittelte Öffnungsfläche zu einem
`IfcBuildingElementProxy` wird. Welcher **Ausgabetyp** in den gebundenen
`opening_surface`-Ergebnissen steckt, wird geschrieben: Ein `envelope`-Ergebnis
wird zum geschlossenen Proxy-Körper, `caps`- und `ring`-Ergebnisse werden als
ihre offenen Flächensätze geschrieben.

## Funktionsweise

Für jeden Eintrag wird das zwischengespeicherte Geometrienetz aufgelöst und seine
ebenen Flächengruppen werden zu polygonalen Flächen einer
`IfcPolygonalFaceSet` pro Gruppe abgeflacht und als Body eines einzelnen
`IfcBuildingElementProxy` geschrieben. Jeder Eintrag ist ein Element — eine Öffnung mit Räumen auf beiden Seiten des
Bauteils ergibt zwei Einträge und damit zwei Elemente.

Das Projekt-/Gelände-/Gebäude-/Geschossgerüst wird aus jedem Quellmodell
übernommen, und jeder Proxy wird in das neue Geschoss eingeordnet, das das
Geschoss seines Bauteils spiegelt. Eine geschlossene `envelope`-Öffnung wird als
`IfcQuantityVolume` und die Öffnungsfläche als `IfcQuantityArea` geschrieben. Die
Ausgabetypen `caps` und `ring` sind offene Flächensätze; sie erhalten eine
Flächenmenge, aber keine Volumenmenge.

## Eingänge

- **Öffnungen** (erforderlich): die Öffnungsergebnisse des `opening_surface`-Nodes.
  Binden Sie hier dessen `openings`-Ausgang an. Dies muss an echte Geometrie
  gebunden sein; ein ungebundener Pflichteingang lässt den Node fehlschlagen.
- **Ausgabedateiname** (Einstellungen): der Name der erzeugten IFC-Datei, die in
  das Workflow-Ausgabeverzeichnis geschrieben wird.

## Ausgaben

- `output_path`: absoluter Pfad der erzeugten IFC-Datei
- `element_count`: Anzahl der erzeugten Proxys
- `storey_count`: Anzahl der aus dem Quellmodell übernommenen Geschosse
- `elements`: geordnete Liste mit einem Eintrag pro Öffnung:
  - `opening_ref`: qualifizierte Referenz der Quellöffnung
  - `element_guid`: GlobalId des erzeugten Proxys
  - `face_count`: Anzahl der geschriebenen polygonalen Flächen
  - `result_type`: `"envelope"`, `"caps"` oder `"ring"`
  - `method`: wie die Quellgeometrie ermittelt wurde (`"closed_cut_surface"` /
    `"lofted_caps"` für envelope, `"caps_closed"` / `"caps_only"` für caps,
    `"ring_surfaces"` / `"ring_lofted"` für ring)
  - `volume`: das Volumen in Kubikmetern (`IfcQuantityVolume`) oder `None` bei
    `caps` / `ring`-Ergebnissen
  - `host_ref` / `storey_ref`: Referenzen von Quellbauteil und -geschoss
  - `area`: die Öffnungsfläche (`IfcQuantityArea`)
  - `error`: Grund, wenn der Proxy nicht erzeugt werden konnte

## Hinweise und Grenzen

- Für jede Öffnung mit zwischengespeicherter Geometrie wird ein Proxy erzeugt.
  Öffnungen ohne Geometrie werden stattdessen als Fehlereintrag gemeldet.
- Der Proxy wird am Weltursprung geschrieben; seine Geometrie trägt die absoluten
  Koordinaten der geschlossenen Öffnungsoberfläche aus dem Quellmodell.
