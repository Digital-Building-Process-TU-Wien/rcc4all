---
title: Belichtung IFC-Generator
description: Baut ein eigenständiges IFC4X3-Modell der Tageslichtgeometrie, die der light_exposure-Node berechnet (das Sichtprisma, das Lichtprisma im besten Winkel, die reduzierte belichtete Lichteintrittsfläche und die Sichtbänder der benutzten Öffnungen), mit ZDB-Daten und Gruppen pro Raum, platziert in der Raumstruktur des Quellmodells.
categories: geometry
---

Der `light_exposure_ifc_generator`-Node baut ein eigenständiges IFC4X3-Modell, in
dem die Tageslichtgeometrie jeder Öffnung in die Raumstruktur des Quellmodells
geschrieben wird. Binden Sie hier den **openings**-Output (betrieben mit
`output_type="caps"` und gebundenen Räumen) und den **elements**-Output (die
Raumergebnisse) des `light_exposure`-Nodes ein.

## Was geschrieben wird

Für jede Öffnung schreibt der Node in das Stockwerk, das den Host der Öffnung
enthält:

- **ClearViewPrism** — das gerade Sichtprisma, geschrieben als `IfcSpatialZone`
  mit `PredefinedType` `LIGHTING`.
- **LightIncidencePrism_&lt;Index&gt;_&lt;Winkel&gt;deg** — das Lichtprisma im
  gemeldeten Schwenkwinkel (dem Winkel, bei dem die gemeldete Belichtung
  gemessen wurde: der beste Winkel für eine unbenutzte Öffnung, der benutzte
  Winkel für eine benutzte); der Winkel ist Teil des Elementnamens und des
  `ObjectType`, und der Teil wird als `IfcSpatialZone` mit `PredefinedType`
  `LIGHTING` geschrieben.
- **ExposedArea** — die reduzierte (belichtete) Lichteintrittsfläche auf der
  gemeldeten Sollquotenstufe (beste Stufe für eine unbenutzte Öffnung, die vom
  Raum gutgeschriebene Stufe für eine benutzte), als offene Flächengruppe,
  geschrieben als `IfcBuildingElementProxy`. Die ExposedArea einer benutzten
  Öffnung ist daher genau das Polygon, aus dem ihr Sichtband herausgeschnitten
  wird.
- **PlanarClearViewSlab** — das Sichtband (die planare Sichtfläche, extrudiert
  um die planare Sichtweite) jeder **benutzten** Öffnung, die die Planar-Prüfung
  als `passed` oder `obstructed` bewertet hat; geschrieben als `IfcSpatialZone`
  mit `PredefinedType` `LIGHTING`. Unbenutzte Öffnungen und die übrigen
  Planar-Status schreiben kein Band.

Jedes Element trägt seine Belichtungsdaten im Property-Set `ZDB_LightEntryData`
und seine Maße im Quantity-Set `ZDB_LightEntryQuantities`:

- **Lichteintrittsfläche** — Quantities `LightEntryArea` (die verbleibende
  Fläche) und `OriginalArea` (die ursprüngliche Deckfläche); Properties
  `OverhangDistance` (`IfcLengthMeasure`), `RoomDepth` (`IfcLengthMeasure`),
  `LightEntryToFloorRatio` (`IfcPositiveRatioMeasure`, die resultierende
  Sollquote der Öffnung inkl. ihres Raumtiefen-Aufschlags),
  `LightEntryAreaPerRequiredRatio` (`IfcPropertyTableValue`: die
  Lichteintrittsfläche je Sollquotenstufe — ein Eintrag bei keiner oder einer
  Vorbau-Stufe, mehrere bei mehreren; Werte auf höchstens 4 Dezimalstellen
  gerundet) und `UsedForCheck` (`IfcBoolean`, wahr, wenn die Fläche beim
  Prüflevel des Raums eingegangen ist). Lichteintrittsflächen mit
  `UsedForCheck` = wahr werden gelb eingefärbt (ein gemeinsamer
  `IfcSurfaceStyle` `UsedLightEntryArea`); alle übrigen Elemente behalten das
  Standard-Erscheinungsbild.
- **Prismen** — Properties `VerticalAngle` und `HorizontalAngle` (`IfcReal`, der
  Höhenwinkel der Prismenrichtung über der globalen XY-Ebene und der horizontale
  Schwenkwinkel); Quantity `Length` (`IfcQuantityLength`, die Extrusionslänge).
- **Sichtband** — Quantity `Length` (`IfcQuantityLength`, die horizontale
  Extrusionslänge des Bandes); Properties `HeightAboveFloor`
  (`IfcLengthMeasure`, die Höhe des Sichtbands über dem Boden) und
  `ProvidesClearView` (`IfcBoolean`, wahr, wenn die planare Sicht der Öffnung
  bestanden hat). Bänder mit `ProvidesClearView` = wahr werden gelb eingefärbt
  (ein gemeinsamer `IfcSurfaceStyle` `UsedPlanarClearViewSlab`); verstellte
  Bänder behalten das Standard-Erscheinungsbild.

Pro Raum schreibt der Node eine **IfcGroup**, benannt nach dem ersten Raum des
Raums, die alle Lichteintrittsflächen, Prismen und Sichtbänder des Raums
verknüpft (`IfcRelAssignsToGroup`) und im Stockwerk des Raums referenziert wird
(`IfcRelReferencedInSpatialStructure`). Ihr `ZDB_LightEntryData`-Set trägt die
kombinierten Prüfwerte: `IsWintergarden` (`IfcBoolean`, nur true, wenn der Raum
wirklich als Wintergarten genutzt wird — ein bewohnbarer Raum hat davor eine
verbindende Lichteintrittsfläche verwendet; ein Garten, mit dem kein Raum
verbunden ist, bleibt false), `LightEntryToFloorRatio`
(die kombinierte Ist-Quote), `RequiredLightEntryToFloorRatio` (die
entscheidende Sollquote), `SpaceNames` (`IfcLabel`, die Raumnamen, mit `"; "`
verbunden), `RoomArea`, `TotalLightEntryArea` (`IfcAreaMeasure`) und
`RelevantRoomDepth` (`IfcLengthMeasure`, die Raumtiefe der Öffnung, deren
Sollquote die Prüfung entschieden hat). Räume ohne ermittelbare Grundfläche
behalten die Gruppe, verlieren aber die Quoten- und Flächen-Properties.

## Funktionsweise

Der `light_exposure`-Node speichert die beiden Prismen und die reduzierte Fläche
pro Öffnung zwischen (über die Felder `clear_prism_key`, `light_prism_key` und
`exposed_geometry_key` seines Ergebnisses) sowie das Sichtband jeder
planar-geprüften Öffnung (`planar_prism_key`). Dieser Node löst jedes
zwischengespeicherte Mesh auf und flacht dessen ebene Flächengruppen zu einem
`IfcPolygonalFaceSet` ab, das als Body eines Elements pro Teil geschrieben wird.
Alle exportierten Property- und Quantity-Werte stammen aus den Ergebnisdaten des
`light_exposure`-Nodes.

## Hinweise

- Benötigt ein `output_dir` im Ausführungskontext (vom Workflow gesetzt).
- Wie bei `opening_surface_ifc_generator` erzeugt eine Öffnung mit fehlender
  Geometrie ein Fehlerelement, während die übrigen Teile dieser Öffnung weiterhin
  geschrieben werden.
- Öffnungen, deren angrenzender Raum zu keinem der gebundenen Räume gehört,
  bleiben ohne Gruppe (ihre Elemente werden trotzdem geschrieben).
- Verbindende Öffnungen tragen keine Prismen und kein Sichtband —
  `clear_prism_key`, `light_prism_key` und `planar_prism_key` sind auf beiden
  Seiten `None`. Eine Verbindung zu einem normalen Raum (ein Wintergarten
  verbindet einen gewöhnlichen Raum) wird nur auf der **innenseitigen** Seite
  geschrieben (`paired_garden_ref` gesetzt): ihre `ExposedArea` entspricht der
  vollen Öffnungsfläche (die Verbindungsgutschrift ist unbehindert). Der
  gartenseitige Eintrag ist keine Lichteintrittsfläche, daher wird für ihn
  nichts geschrieben. Eine Verbindung zwischen zwei Wintergärten (ein Fenster
  zwischen zwei Wintergärten) ist in beide Richtungen vollständig verdeckt:
  keine der beiden Seiten ist eine Lichteintrittsfläche, daher wird für keine
  Seite etwas geschrieben.
