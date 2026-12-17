# File Input (`file_input`) — Specification

The `file_input` node selects one of the IFC models assigned to the workflow and outputs its slug. Connect its `model_slug` output to an `ifc_element_filter`'s `model_slug` input to make the filter scan that model — this is the only model port in the graph.

All other nodes consume **fully qualified element references** (`<slug>:expr:<id>`); each reference names its own model, so consumers of element references have no model inputs.

Without a `file_input`, `ifc_element_filter` scans the main model (`main`).

## Settings

- `model_slug: str` (default: `"main"`): Slug of the IFC model this node refers to.

## Outputs

- `model_slug: str`: Slug of the selected IFC model, for binding to `ifc_element_filter`'s `model_slug` input.
