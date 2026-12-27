---
title: Elemente nach angrenzenden Räumen filtern
description: Filtert IFC-Elemente (z. B. Wände) nach den Eigenschaften ihrer angrenzenden Räume.
categories: IFC, Filter
---

Nimmt eine Liste von IFC-Elementen (z. B. Wänden) entgegen und behält nur jene, deren angrenzende Räume die konfigurierte **Strategie** und **Filterzeilen** erfüllen. Angrenzende Räume werden automatisch über die Raumgrenzen des IFC-Modells ermittelt.

## Einstellungen

- **Strategie**: Wie die angrenzenden Räume ausgewertet werden:
  - **Mindestens ein angrenzender Raum erfüllt die Zeilen** — mindestens ein angrenzender Raum erfüllt alle Filterzeilen.
  - **Alle Elemente müssen entsprechen** — jeder angrenzende Raum erfüllt alle Filterzeilen.
  - **Kein Element darf entsprechen (außer ...)** — kein angrenzender Raum erfüllt die Filterzeilen.
  - **Gleiche Eigenschaftswerte für alle Elemente** — alle angrenzenden Räume teilen denselben Wert für jede Zeile (**Wert** leer lassen).
  - **Mindestens ein angrenzender Raum weicht im Wert ab** — die angrenzenden Räume unterscheiden sich im Wert für jede Zeile.
  - **Jede Filterzeile trifft einen eigenen angrenzenden Raum** — jede Filterzeile passt zu einem eigenen angrenzenden Raum (erfordert mindestens zwei Zeilen).
- **Modus**: **Einschließen** behält Treffer; **Ausschließen** behält Nicht-Treffer (unter Elementen mit mindestens einem angrenzenden Raum).
- **Filterzeilen**: Eigenschafts- oder Attributbedingungen für die angrenzenden Räume.

## Hinweise

- Elemente ohne angrenzenden Raum werden übersprungen und in **Warnungen** gemeldet.
- Um mehrere Strategien zu kombinieren (UND-Logik), schalten Sie mehrere dieser Nodes hintereinander (**Elemente** → **Elemente**).
