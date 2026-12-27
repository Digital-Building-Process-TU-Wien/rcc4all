---
title: Belichtung
description: Tageslichtprüfung nach OIB-RL-3: vergleicht pro Raum die unverschattete Öffnungsfläche mit der Grundfläche inklusive Vorbau-, Raumtiefen- und freier Sichtprüfung.
categories: geometry,validation
---

Prüft die Tageslichtbelichtung (OIB-RL-3) von Räumen auf Basis der Deckelflächen aus **Öffnungsflächen**. Für jede Öffnung werden Verschattungen durch **Hindernisse** unter freier Sicht und schrägem Lichteinfall abgezogen und die belichtete Fläche pro Raum mit dem erforderlichen Anteil der Grundfläche verglichen.

## Verwendung

1. Führen Sie **Öffnungsflächen** mit **Ausgabetyp** = **Deckelflächen**, verbundenen **Räumen** und **Deckelfläche** = **Dem Raum abgewandt (gegenüberliegend)** aus und verbinden Sie dessen Ausgabe **Öffnungen** hier.
2. Verbinden Sie **Hindernisse** mit einem **Ifc Element Filter** für potenziell verschattende Bauteile (Wände, Decken, Stützen, Balkone, Nachbargebäude).
3. Aktivieren und konfigurieren Sie bei Bedarf **Vorbauten**, **Raumtiefe**, **Planare freie Sicht**, **Raumformkoeffizient** oder verbinden Sie **Wintergartenräume** für verglaste Vorräume.

## Ausgaben

- **Elemente**: Raumergebnisse für **BCF-Ausgabe** oder **Belichtung IFC-Generator** (Eingang **Räume**).
- **Öffnungen**: Belichtungsdaten und Hilfsgeometrie pro Öffnung für **Belichtung IFC-Generator**.
- **Bestandene Räume** / **Fehlgeschlagene Räume** sowie Zusammenfassungszähler.
