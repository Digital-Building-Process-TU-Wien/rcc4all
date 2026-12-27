---
title: Startseite
hero:
  headline: RCC4All / RCC4OEAG
  title: Open-Source-Forschungsplattform für IFC-basiertes Prüfen.
  description: RCC4All ist ein Forschungsprototyp zur nachvollziehbaren Prüfung von IFC-basierten BIM-Modellen gegen regulatorische und technische Anforderungen.
  badges:
    - Forschungsprototyp
    - IFC-basiert
    - Open Source
  facts:
    - label: Institution
      value: TU Wien, Center of Digital Building Processes
    - label: Kontext
      value: RCC4OEAG-Forschungsprojekt, gefördert durch FFG COLLECTIVE RESEARCH
    - label: Lizenz
      value: Open Source unter der MIT-Lizenz
  primaryLink:
    label: Node-Editor öffnen
    to: /node-demo
sections:
  - anchor: research-context
    headline: Forschungskontext
    title: Von regulatorischem Text zu ausführbaren Prüfungen.
    description: Das Projekt untersucht, wie textuelle Anforderungen in maschinenlesbare und prüfbare Logik überführt werden können.
    display: grid
    cards:
      - title: Ausgangslage
        description: Anforderungen liegen meist als natürlichsprachiger Text vor, BIM-Modelle dagegen maschinenlesbar.
        icon: i-lucide-file-search
      - title: Ziel
        description: RCC4All soll daraus nachvollziehbare, reproduzierbare und offen dokumentierte Prüfungen machen.
        icon: i-lucide-target
      - title: Ansatz
        description: Das Projekt verbindet fachliche Regeldefinition, visuelle Modellierung und ausführbare Workflows auf Basis offener Standards.
        icon: i-lucide-waypoints
  - anchor: platform
    headline: Plattform
    title: Modulare Bausteine, ein Workflow.
    description: RCC4All kombiniert visuelles Authoring, lokale Ausführung und eine optionale Governance-Schicht in einer offenen Architektur.
    display: grid
    cards:
      - title: Web Frontend & Node-Editor
        description: Bietet den visuellen Workflow-Editor mit voller Unterstützung für lokale Dateien sowie eine erweiterbare Kollaborationsoberfläche.
        icon: i-lucide-panels-top-left
      - title: Runner
        description: Führt JSON-basierte Ausführungspläne gegen IFC- und IDS-Eingabedateien aus.
        icon: i-lucide-play-square
      - title: Optionaler CMS-Layer
        description: Verwaltet bei Aktivierung optional Gruppen, Projekte, Berechtigungen und versionierte Projektdaten.
        icon: i-lucide-database
  - anchor: process
    headline: Ablauf
    title: Wie der Prototyp eingesetzt wird.
    description: Die dokumentierte Prozesskette reicht von Modellauswahl und Modellierung bis zu Berichten und Helper Geometry.
    display: rows
    cards:
      - title: 1. Organisieren
        description: Arbeiten Sie direkt mit lokalen IFC-, IDS- und Workflow-Dateien oder nutzen Sie optionale Gruppen- und Projektbereiche.
        icon: i-lucide-folder-tree
      - title: 2. Modellieren
        description: Fachliche und technische Beteiligte erstellen wiederverwendbare Workflows im visuellen Editor.
        icon: i-lucide-pencil-ruler
      - title: 3. Ausführen
        description: Der Runner verarbeitet den Ausführungsplan und liefert Berichte sowie Helper Geometry.
        icon: i-lucide-play-square
entryPoints:
  anchor: entry-points
  headline: Einstiegspunkte
  title: Relevante Einstiege in den aktuellen Prototyp.
  description: Starten Sie sofort im Node-Editor mit lokalen Dateien oder erkunden Sie aktivierte Arbeitsbereichs-Module.
  coreCards:
    - title: Node-Editor
      description: Visuelle Workflow-Arbeitsfläche mit Unterstützung für lokale IFC-, IDS- und JSON-Dateien.
      icon: i-lucide-workflow
      badge: Lokal bereit
      linkLabel: Node-Editor öffnen
      to: /node-demo
statusSection:
  anchor: status
  headline: Projektstand
  title: Forschungsprototyp mit offener und erweiterbarer Grundlage.
---

RCC4All wird als offener Forschungsprototyp entwickelt und soll eine langfristig wartbare Grundlage für regulatorisches BIM-Checking schaffen.

Die aktuelle Plattform verbindet Forschung, visuelles Workflow-Authoring und prototypische Ausführung mit optionalen Kollaborations- und Governance-Modulen.
