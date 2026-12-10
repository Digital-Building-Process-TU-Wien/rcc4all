---
title: Tageslichtbelichtung
description: OIB-RL-3-Tageslichtprüfung von Öffnungsflächen; pro Raum wird die belichtete Öffnungsfläche gegen die Grundfläche mit einer durch Vorbauten und Raumtiefe erhöhten Sollquote verglichen.
categories: geometry,validation
---

Der `light_exposure` Node prüft die Tageslichtbelichtung (OIB-RL-3) von Öffnungen, die der `opening_surface` Node erzeugt hat. Binden Sie den `openings`-Output von `opening_surface`; betreiben Sie ihn mit `output_type="caps"` und gebundenen Räumen (empfohlen `space_surface="opposite"`, damit die Deckflächen vom Raum weg zeigen). Für jede Öffnungsdeckfläche ist die belichtete Fläche das, was nach Abzug der projizierten Schatten der gebundenen Hindernisse übrig bleibt, unter:

1. **Freie Sicht** — ein gerades Prisma entlang der Deckflächennormalen (`clear_view_distance`).
2. **Schräger Lichteinfall** — Prismen im Höhenwinkel `vertical_angle` über der globalen XY-Ebene (OIB 3.9.1.2: 45° zur Horizontalen, unabhängig von der Neigung der Deckfläche), verankert am horizontalen Azimut der Deckflächennormalen und um bis zu `horizontal_angle` in `angle_step`-Schritten zu jeder Seite geschwenkt (`light_incidence_distance`). Horizontale Deckflächen (Lichtkuppeln) erhalten ein einziges, senkrecht zur Öffnungsfläche stehendes Prisma.

Pro Raum (Räume aus verbundenen Räumen: sich überschneidende Volumina oder gemeinsame elementlose `IfcRelSpaceBoundary`) trägt jede Öffnung ihre beste Belichtung auf oder unter einer Sollquotenstufe bei, und der Raum besteht, wenn die akkumulierten belichteten Flächen der verwendeten Öffnungen die Sollquote × Grundfläche erreichen (Grundfläche aus den XY-Fußabdrücken der Räume). Mit `planar_clear_view_enabled` (standardmäßig aktiv) muss der Raum zusätzlich die **planare freie Sicht** bestehen (OIB 3.9.1.1 auf einer bestimmten Höhe): mindestens `planar_min_passed_windows` seiner Öffnungen müssen ein freies Sichtband auf `planar_clear_view_height` über der Bodenkonstruktion liefern, nach außen um `planar_clear_view_distance` extrudiert (siehe unten).

## Planare freie Sicht

Für jede von der Raumprüfung verwendete Öffnung wird ein dünnes horizontales Sichtband aus der belichteten Lichteintrittsfläche auf der Sichthöhe geschnitten — die Bodenhöhe (die höchste `FLOORING`-Bodenkonstruktion, die zum Öffnungsfootprint passt, sonst die Unterkante des Raums) plus `planar_clear_view_height`. Das Band wird horizontal um `planar_clear_view_distance` von der Fassade weg extrudiert; die Öffnung besteht, wenn kein gebundenes Hindernis diese Sichtplatte schneidet. Da das Band aus der bereits reduzierten belichteten Fläche geschnitten wird, können Hindernisse, die die Belichtungsprüfung bereits entfernt hat (z. B. eine Stütze direkt vor dem Fenster), es auch nicht blockieren.

Liefern die verwendeten Öffnungen nicht genug freie Sichtbänder, eskaliert die Raumprüfung: die unverwendete Öffnung mit der kleinsten Sollquotenstufe kommt hinzu und die Quotenprüfung wird mit ihr erzwungen neu gerechnet — eine Öffnung pro Runde, bis die Anforderung erfüllt ist oder keine Kandidaten mehr übrig sind. Der Status jeder Öffnung (`passed`, `obstructed`, `wrong_elevation` — nichts auf Sichthöhe belichtet, oder `unsuitable` — horizontale Deckflächen/Lichtkuppeln) wird im Result gemeldet.

## Sollquotenleiter

Die Sollquote beginnt bei der Standard-`required_ratio` (standardmäßig 0,12). Mit `overhang_bonus_enabled` steigt sie mit dem Vorbau vor der Öffnung (der größte Hindernisabstand der gebundenen `overhang_obstacles` in der Deckflächenebene): über `overhang_bound1` wird sie zu `overhang_ratio2`, über `overhang_bound2` zu `overhang_ratio2` plus `overhang_extra_ratio` je angefangenem `overhang_extra_distance`. Mit `room_depth_increase_enabled` addieren tiefe Räume `room_depth_extra_ratio` je angefangenem `room_depth_interval` über `room_depth_limit`. Nur die an `overhang_obstacles` gebundenen Elemente erhöhen die Leiter, und nur, wenn sie im **selben Gebäude wie der Raum** liegen (vom Öffnungsträger aufgelöst; nicht auflösbar gilt als gleich). Ein gleichgebäudiges Element, das an beide Listen gebunden ist, wird auf reine Vorbau-Rolle herabgestuft — es wird aus der Lichtabschattung entfernt (wirft keinen Schatten) — während ein andersgebäudiges Vorbau-Element weiterhin Licht abschattet, wenn es an `obstacles` gebunden ist; alle gebundenen `obstacles` nehmen Licht.

## Inputs

| Name | Typ | Beschreibung |
|------|------|-------------|
| `openings` | `list[OpeningSurface]` | Öffnungsflächen von `opening_surface` (dessen `openings`-Output) |
| `obstacles` | `list[str]` | Vollqualifizierte Referenzen von Hindernissen (Wände, Decken, Dächer, Stützen, Balkone, Nachbargebäude) |
| `overhang_obstacles` | `list[str]` | Vollqualifizierte Referenzen der vorspringenden Elemente (Balkone, Decken, Dächer, Vordächer) aus demselben Gebäude wie der Raum, die die Vorbauleiter anheben |

`openings` und `obstacles` sind erforderlich; `overhang_obstacles` ist optional (Standard: keine) und nur bei aktiviertem `overhang_bonus_enabled` relevant. Alle Hindernis-Inputs werden ausschließlich explizit gebunden — kein Modell-Fallback. Öffnungen ohne `adjacent_space_ref` (Raumauswahl inaktiv) lassen die Validierung scheitern.

## Result

- `summary_space_count` / `summary_passed_count` / `summary_failed_count` — geprüfte / bestandene / fehlgeschlagene Räume (fehlgeschlagen = Quoten- oder planare Prüfung gescheitert).
- `summary_planar_passed_count` / `summary_planar_failed_count` — Räume, die die planare freie Sicht bestanden / nicht bestanden haben.
- `passed_space_express_ids` / `failed_space_express_ids` — Teilräume bestandener / fehlgeschlagener Räume.
- `elements` — harmonisierte Prüfergebnisse pro Raum (`light_exposure_ratio` plus `planar_clear_view`, wenn aktiviert), an `bcf_output` bindbar; jeder Raum trägt zusätzlich seine Raumnamen, Grundfläche, kombinierte belichtete Fläche, Quote, entscheidende Sollquote, die Raumtiefe der zuletzt hinzugefügten verwendeten Öffnung und seine Sichtfenster (`planar_passed_windows` / `planar_required_windows`).
- `openings` — Daten pro Öffnung: Deckflächen-, belichtete Fläche, bester Winkel, Vorbauabstand, Sollquotenstufe, Raumtiefe, die Lichteintrittsfläche je Sollquotenstufe (`levels`, ein Eintrag je unterschiedlicher Vorbau-Stufe), `used_for_check` (wahr, wenn die Öffnung im verwendeten Set der finalen Eskalationsrunde steht), Höhenwinkel und Extrusionslänge beider Prismen (`clear_prism`, `light_prism`), der Status der planaren freien Sicht (`planar_clear_view`) und der Geometrieschlüssel der Sichtplatte (`planar_prism_key`).
- `errors` — Fehler pro Öffnung/Raum/Hindernis; betroffene Einträge werden übersprungen.

## Workflow

`File Input` → `Ifc Element Filter` (Träger) → `opening_surface` (`output_type="caps"`, `space_surface="opposite"`, Räume über einen zweiten `Ifc Element Filter` auf `IFCSPACE` gebunden) → `openings` → **light_exposure** ← `obstacles` ← `Ifc Element Filter` (potenziell behindernde Elemente, inkl. Stützen) ← `overhang_obstacles` ← `Ifc Element Filter` (nur die vorspringenden Elemente, die die Vorbauleiter anheben; optional). Optional: `elements` → `bcf_output`; oder `openings` + `elements` → `light_exposure_ifc_generator`.

## Notes

- Öffnungen ohne ermittelbare oder degenerierte Deckflächengeometrie werden in `errors` gemeldet und ausgeschlossen; die Raumprüfung läuft mit den verbleibenden Öffnungen weiter.
- Räume ohne ermittelbare Grundfläche scheitern mit Missing-Prüfungen (Quote und planar).
- Eine Öffnung ist `used_for_check`, wenn sie im verwendeten Set der finalen Eskalationsrunde steht; fehlgeschlagene Räume melden das verwendete Set ihres besten Versuchs.
- Hindernisse, die nicht wasserdicht repariert werden können oder deren Boolesche Operation scheitert, werden in `errors` gemeldet und übersprungen.
- Horizontale Deckflächen (Lichtkuppeln) erhalten eine einzige, senkrecht zur Öffnungsfläche stehende Lichtrichtung ohne horizontalen Schwenk; geneigte Deckflächen (Dachflächenfenster) teilen die `vertical_angle`-über-XY-Lichtrichtungen der senkrechten Fenster.
- Horizontale Deckflächen sind für die planare freie Sicht `unsuitable`; Öffnungen ohne Belichtung auf Sichthöhe sind `wrong_elevation`. Alle gebundenen `obstacles` zählen für die planare Prüfung; `overhang_obstacles` blockieren das Sichtband nie (ein gleichgebäudiges, an beide Listen gebundenes Element wird auf reine Vorbau-Rolle herabgestuft).
