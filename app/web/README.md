# RCC4All – Web Frontend

## Overview

This is the web frontend for RCC4All, built with [Nuxt 4](https://nuxt.com/) and styled with [Tailwind CSS](https://tailwindcss.com/).

The frontend provides the main user interface for the RCC4All platform, enabling collaboration across contracting authorities. Its central capability is a **visual scripting editor** where checking nodes are composed into reusable templates. From this authoring step, an execution plan JSON is produced and sent to the checking rule runner.

The web frontend also includes an optional, self-contained Nuxt CMS layer in [cms-layer/](./cms-layer) (disabled by default via `NUXT_CMS_ENABLED=false`). When enabled, it adds:
- Hierarchical groups (up to depth 5) with inherited admins, subgroup moving, and safe move-and-delete flows
- Invite-only authentication (`scrypt` + HTTP-only DB sessions) and user management
- Group-scoped projects, immutable versioned file revisions, and recorded workflow runs
- Pluggable project file and workflow providers in the node editor alongside local `.dev-files` and browser uploads

## Getting Started

### Prerequisites
- **Node.js**: 24+ (`npm >= 11.7`)
- **Python 3.11+** and **[uv](https://github.com/astral-sh/uv)** (with `uv sync` run in `../runner`) for workflow execution and schema generation

```env
# Optional: enable the built-in Nuxt CMS layer at runtime (defaults to false)
NUXT_CMS_ENABLED=false

# Optional: set to false to exclude ./cms-layer completely at build time
# NUXT_CMS_LAYER=false
```

## Key Features & Architecture

### Visual Scripting Editor
The core feature is a no-code editor where domain experts can compose reusable checking templates by connecting nodes. The editor outputs a JSON execution plan for the [runner](../runner).

### Workflow Execution

The visual scripting editor produces a workflow JSON that is executed by the [runner](../runner). The flow:
1. User creates nodes and connects them on the canvas
2. IFC models are assigned to named slots via the **Add IFC Model** button in the editor header. The reserved `main` slot is required; other slots have unique slugs. These slots are serialized as the workflow's `files` member. A **File Input** node selects one assigned model and outputs its slug. Connect it to an **IFC Element Filter** node's `model_slug` input to choose the model that the filter scans. Other IFC consumers select their model from each qualified reference, such as `main:expr:123`.
3. Workflow JSON is saved to `.dev-files/` and passed to the Python runner
4. Results are displayed on `/results` and saved to `.dev-files/`

### Current multi-model contract

Multi-model workflows use these contracts:

- Workflows list assigned IFC models in `files`; the main file uses the slug `main`.
- A File Input node selects one of those models with `settings.slug`.
- IFC node inputs use qualified references such as `main:expr:123`.
- Bind `ifc_element_filter.express_ids` before passing references to downstream IFC consumers. A bound empty list remains empty and does not trigger whole-model scanning.

### Saving and loading workflows

**Save** and **Load** sit at the right end of the model bar. Named workflows are stored under `app/web/.dev-files/workflow/` by default; the save dialog can place them in any folder inside `app/web/.dev-files` and lists the files already there, so an existing workflow can be picked and overwritten instead of creating a duplicate.

The saved file is the runner payload (`{ files, nodes, edges }`) plus each node's canvas `position`, so a workflow with a `main` model assigned can be executed directly — the runner rejects a workflow without one. Model paths are written relative to the workflow file (the runner's native convention) and translated back to `.dev-files`-relative paths when the file is loaded in the editor.

### Optional Nuxt CMS Layer (`cms-layer/`)

All CMS pages, components, Nitro REST APIs, Drizzle SQLite schema, auth, file storage, and node-editor providers live inside [cms-layer/](./cms-layer) and are loaded via `extends` in [nuxt.config.ts](./nuxt.config.ts):

- **Local `.dev-files` mode (`NUXT_CMS_ENABLED=false`, default)**: `/api/cms/**` returns `404`, the CMS plugin is a no-op, zero `.cms-data/` files are created, and the editor uses `app/web/.dev-files/` plus pure browser `.json` import/download.
- **CMS mode (`NUXT_CMS_ENABLED=true`)**: `.dev-files` endpoints return `404` and the editor works strictly against CMS projects (plus browser `.json` import/download). Run `npm run cms:seed` once to seed demo accounts (`super@test.com`, `admin@test.com`, `group@test.com`, `user@test.com`, password `1234`), groups, and sample projects.
- **Stripped at build time (`NUXT_CMS_LAYER=false`)**: excludes `./cms-layer` from Nuxt completely.

## Development Workflow

1. **Install and start the web frontend** (in `app/web`):
   ```bash
   npm ci
   npm run dev
   ```
   The dev server runs on `http://localhost:3001` (workflow editor at `/node-demo`).

2. **Generate runner schema types** (after runner changes or initial setup):
   ```bash
   npm run generate:schema
   ```
   Exports the Python per-node and workflow JSON Schemas from `../runner` into `../../shared/schemas/` and regenerates `app/schemas/generated/`.

3. **Run checks and tests**:
   ```bash
   npm run check
   npm run test:unit
   ```

## See Also

- [Top-level README](../../README.md) – Overview of the entire RCC4All project
- [Runner README](../runner/README.md) – Execution engine for checking rules
- [Nuxt Docs](https://nuxt.com/)
- [Tailwind CSS Docs](https://tailwindcss.com/)
