---
title: Home
hero:
  headline: RCC4All / RCC4OEAG
  title: Open-source research platform for IFC-based checking.
  description: RCC4All is a research prototype for transparent checking of IFC-based BIM models against regulatory and technical requirements.
  badges:
    - Research Prototype
    - IFC-based
    - Open Source
  facts:
    - label: Institution
      value: TU Wien, Center of Digital Building Processes
    - label: Context
      value: RCC4OEAG research project, funded by FFG COLLECTIVE RESEARCH
    - label: License
      value: Open source under the MIT License
  primaryLink:
    label: Open Node Editor
    to: /node-demo
sections:
  - anchor: research-context
    headline: Research Context
    title: From regulatory text to executable checks.
    description: The project explores how textual requirements can be translated into machine-readable and executable checking logic.
    display: grid
    cards:
      - title: Problem
        description: Requirements are usually written as natural-language text, while BIM models are machine-readable.
        icon: i-lucide-file-search
      - title: Goal
        description: RCC4All turns that gap into transparent, reproducible, openly documented checks.
        icon: i-lucide-target
      - title: Approach
        description: The project connects domain rule definition, visual authoring, and executable workflows based on open standards.
        icon: i-lucide-waypoints
  - anchor: platform
    headline: Platform
    title: Modular components, one workflow.
    description: RCC4All combines visual authoring, local execution, and an optional governance layer in an open architecture.
    display: grid
    cards:
      - title: Web Frontend & Node Editor
        description: Provides the visual workflow editor with full local file support and an extensible collaboration UI.
        icon: i-lucide-panels-top-left
      - title: Runner
        description: Executes JSON-based plans against IFC and IDS input files.
        icon: i-lucide-play-square
      - title: Optional CMS Layer
        description: Optionally manages groups, projects, permissions, and versioned project data when enabled.
        icon: i-lucide-database
  - anchor: process
    headline: Process
    title: How the prototype is used.
    description: The documented flow runs from model selection and visual authoring to reports and helper geometry.
    display: rows
    cards:
      - title: 1. Organize
        description: Work directly with local IFC, IDS, and workflow files, or use optional group and project spaces.
        icon: i-lucide-folder-tree
      - title: 2. Author
        description: Domain and technical users create reusable workflows in the visual editor.
        icon: i-lucide-pencil-ruler
      - title: 3. Execute
        description: The runner processes the execution plan and returns reports plus helper geometry.
        icon: i-lucide-play-square
entryPoints:
  anchor: entry-points
  headline: Entry Points
  title: Relevant entry points in the current prototype.
  description: Start authoring workflows immediately with local files, or explore enabled workspace modules.
  coreCards:
    - title: Node Editor
      description: Visual workflow canvas with local IFC, IDS, and JSON workflow support.
      icon: i-lucide-workflow
      badge: Local-ready
      linkLabel: Open Node Editor
      to: /node-demo
statusSection:
  anchor: status
  headline: Status
  title: Research prototype with an open, extensible foundation.
---

RCC4All is developed as an open research prototype aimed at a maintainable foundation for regulatory BIM checking.

The current platform connects research, visual workflow authoring, and prototype execution with optional collaboration and governance modules.
