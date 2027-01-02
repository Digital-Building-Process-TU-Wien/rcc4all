/* GENERATED FILE - DO NOT EDIT. Regenerate with `npm run generate:schema`. */

/**
 * Exports the computed daylight geometry (clear-view prisms, light-incidence prisms, exposed opening areas, and sight slabs) as a standalone IFC4X3 model grouped by room.
 */
export interface LightExposureIfcGeneratorNodeSchema {
  settings: {
    /**
     * Name of the generated IFC file. Written into the workflow output directory (the folder containing the workflow file).
     */
    output_filename?: string
  }
  result: {
    /**
     * Absolute path of the generated IFC file.
     */
    output_path: string
    /**
     * Number of generated light-exposure elements.
     */
    element_count: number
    /**
     * Number of generated per-room IfcGroups.
     */
    group_count?: number
    /**
     * Number of building storeys replicated from the source model.
     */
    storey_count: number
    /**
     * Ordered list of generated elements with their spatial relation.
     */
    elements?: {
      /**
       * Qualified reference of the source opening (`<slug>:expr:<id>`).
       */
      opening_ref: string
      /**
       * Which light-exposure geometry this element carries: 'clear_prism' or 'light_prism' (both written as an IfcSpatialZone), 'exposed_area' (an IfcBuildingElementProxy) or 'planar_slab' (the used opening's sight slab, an IfcSpatialZone).
       */
      part: ('clear_prism' | 'light_prism' | 'exposed_area' | 'planar_slab')
      /**
       * GlobalId of the generated IFC element.
       */
      element_guid: string
      /**
       * Number of polygonal faces written for this part.
       */
      face_count?: number
      /**
       * The sweep angle in degrees for a light-incidence prism, else None.
       */
      angle?: (number | null)
      /**
       * Light entry area in m² written as an IfcQuantityArea for the reduced area part, else None for the prism parts.
       */
      area?: (number | null)
      /**
       * Qualified reference of the host element the opening voids.
       */
      host_ref?: (string | null)
      /**
       * Qualified reference of the source building storey replicated in the result and containing the element, or None when the host is not inside a storey or its storey was not replicated.
       */
      storey_ref?: (string | null)
      /**
       * Error reason when the element could not be generated.
       */
      error?: (string | null)
    }[]
    /**
     * Per-room groups with their combined check values.
     */
    groups?: {
      /**
       * GlobalId of the generated IfcGroup.
       */
      group_guid: string
      /**
       * Name of the IfcGroup (the room's first space name).
       */
      name: string
      /**
       * Qualified references of the room's member spaces.
       */
      space_refs?: string[]
      /**
       * True when this room is really used as a wintergarden: a habitable room fell back on a connecting opening (a used light entry area) in front of it. A garden flagged in wintergarden_spaces but that no room connected to stays False.
       */
      is_wintergarden?: boolean
      /**
       * Number of light entry areas, prisms and sight slabs related to the group.
       */
      member_count?: number
      /**
       * The room's combined actual light entry to floor area ratio, or None when the floor area is not determinable.
       */
      light_entry_to_floor_ratio?: (number | null)
      /**
       * The required ratio the room's check was decided at, or None when the floor area is not determinable.
       */
      required_light_entry_to_floor_ratio?: (number | null)
      /**
       * Qualified reference of the source building storey the group is referenced in, or None when not determinable.
       */
      storey_ref?: (string | null)
      /**
       * Error reason when the group could not be generated.
       */
      error?: (string | null)
    }[]
  }
  inputs: {
    /**
     * Per-opening light exposure results of the light_exposure node. Bind its 'openings' output here (each entry carries the cached prism, exposed-area and sight-slab geometry keys).
     */
    openings: {
      /**
       * Qualified reference of the opening (`<slug>:expr:<id>`).
       */
      express_id: string
      /**
       * Qualified reference of the host element the opening voids.
       */
      host_express_id?: string
      /**
       * Geometry-cache key (`gen:`) of the opening's cap surface.
       */
      geometry_key?: (string | null)
      /**
       * Qualified reference of the space the cap was selected against.
       */
      adjacent_space_ref?: (string | null)
      /**
       * Cap surface area in m², or None when unavailable.
       */
      surface_area?: (number | null)
      /**
       * Light-exposed cap area in m² at the reported required-ratio level — the best level for an unused opening, the level its room's check credited for a used one — or None when it could not be computed.
       */
      exposed_area?: (number | null)
      /**
       * Horizontal sweep angle in degrees of the reported exposure: the best level for an unused opening, the used level for a used one (0 = straight on).
       */
      best_angle?: (number | null)
      /**
       * Largest obstruction distance in metres in the cap plane at the reported required-ratio level, or 0 when nothing obstructs.
       */
      overhang_distance?: (number | null)
      /**
       * Required-ratio level the reported exposure was measured at: the best level for an unused opening, the level its room's check credited for a used one.
       */
      required_ratio?: (number | null)
      /**
       * Room depth in metres measured in front of this light entry area, or None when it could not be determined.
       */
      room_depth?: (number | null)
      /**
       * Light entry area per required-ratio level, ascending: one entry per distinct level (one when no or one overhang applies, several when several overhang distances apply).
       */
      levels?: {
        /**
         * One required-ratio level of the opening (overhang ladder plus the opening's room-depth extra).
         */
        required_ratio: number
        /**
         * The opening's best light entry area in m² at this required-ratio level.
         */
        area: number
      }[]
      /**
       * True when this opening is part of its room's final used set — the openings accumulated until the required ratio was reached (plus planar-escalation additions).
       */
      used_for_check?: boolean
      /**
       * True when this opening links a normal room to a wintergarden, or links two wintergardens. A normal↔garden link is credited to the inner room with its full cap area at a single required-ratio level (the standard ratio plus the room-depth extra), no obstruction analysis and no prisms; the garden-side entry is excluded from the garden room's usable contributions. A garden↔garden link is fully obstructed in both directions: neither side is a light entry area. Every side of a connecting opening is flagged True.
       */
      connecting?: boolean
      /**
       * Qualified reference of the wintergarden this connecting opening links to, set on the inner room's side only. None on the garden-side entry of a normal↔garden link, on both sides of a garden↔garden link (neither is a light entry area), and on standard openings.
       */
      paired_garden_ref?: (string | null)
      /**
       * The clear-view prism's direction elevation and extrusion length, or None when unknown.
       */
      clear_prism?: ({
        /**
         * Elevation in degrees of the prism's extrusion direction above the global XY plane (0 for the clear-view prism of a vertical window, about 90 for a light dome), or None when unknown.
         */
        vertical_angle?: (number | null)
        /**
         * Extrusion length in metres of the prism, or None when unknown.
         */
        length?: (number | null)
      } | null)
      /**
       * The light-incidence prism's direction elevation and extrusion length, or None when unknown.
       */
      light_prism?: ({
        /**
         * Elevation in degrees of the prism's extrusion direction above the global XY plane (0 for the clear-view prism of a vertical window, about 90 for a light dome), or None when unknown.
         */
        vertical_angle?: (number | null)
        /**
         * Extrusion length in metres of the prism, or None when unknown.
         */
        length?: (number | null)
      } | null)
      /**
       * Geometry-cache key (`gen:`) of the straight clear-view prism, or None when it could not be generated.
       */
      clear_prism_key?: (string | null)
      /**
       * Geometry-cache key (`gen:`) of the light-incidence prism at the reported sweep angle, or None when it could not be generated.
       */
      light_prism_key?: (string | null)
      /**
       * Geometry-cache key (`gen:`) of the exposed (reduced) light entry area face set at the reported required-ratio level, or None when nothing is exposed.
       */
      exposed_geometry_key?: (string | null)
      /**
       * Planar clear view status at the used level: 'passed', 'obstructed', 'wrong_elevation' (nothing exposed at the sight height), 'unsuitable' (horizontal caps), or None when disabled, unused or errored.
       */
      planar_clear_view?: (string | null)
      /**
       * Geometry-cache key (`gen:`) of the sight-band prism at the used level.
       */
      planar_prism_key?: (string | null)
      /**
       * Horizontal extrusion length in metres of the sight slab, or None when the opening has no sight slab.
       */
      planar_slab_length?: (number | null)
      /**
       * Height of the sight band above the floor elevation in metres, or None when the opening has no sight slab.
       */
      planar_slab_height?: (number | null)
    }[]
    /**
     * Per-room check results of the light_exposure node. Bind its 'elements' output here; one IfcGroup per room relates that room's light entry areas and prisms.
     */
    spaces: {
      /**
       * The element reference(s) this element carries. Usually a single raw reference (`<slug>:expr:<id>`, an `inter:intersection_...` helper key, or a `_`-joined distance pair) that bcf_output expands into IFC member objects for viewpoints.
       */
      express_ids: string[]
      /**
       * IFC entity class (e.g. IFCWALL) or 'unknown' for missing entities.
       */
      class_name: string
      /**
       * Human-readable IFC element name (Name attribute), when available.
       */
      element_name?: string
      /**
       * Containing building storey name, when available.
       */
      storey_name?: string
      /**
       * True if at least one check on this element failed.
       */
      failed: boolean
      /**
       * List of check results for this element.
       */
      checks?: {
        /**
         * Stable identifier for this check (e.g. a property key or 'surface_0').
         */
        key: string
        /**
         * The parameter being checked (e.g. the property name, or 'angle').
         */
        check_parameter: string
        /**
         * Expected value as a string, number or boolean (empty for is_true / is_false and range checks). Values stay typed here; the bcf_output node formats them into display strings when rendering topics.
         */
        expected_value?: (string | number | boolean | number | null)
        /**
         * Measured/read value as a string, number or boolean, or empty if the value is missing. Values stay typed here; the bcf_output node formats them into display strings when rendering topics.
         */
        actual_value?: (string | number | boolean | number | null)
        /**
         * Measurement unit of the compared value, or empty when unknown.
         */
        unit?: string
        /**
         * True when the value is not present / could not be measured.
         */
        missing?: boolean
        /**
         * Whether the check passed.
         */
        passed: boolean
        /**
         * Whether the checked property exists with a non-empty value, exists but is empty, or is missing. None for checks that are not property reads.
         */
        value_state?: (('present' | 'empty' | 'missing') | null)
        /**
         * The comparison operator that was applied (empty for checks with none).
         */
        expected_value_condition?: string
        /**
         * Lower barrier used for numeric range checks, or empty for single-value checks.
         */
        expected_value_min?: string
        /**
         * Upper barrier used for numeric range checks, or empty for single-value checks.
         */
        expected_value_max?: string
      }[]
    }[]
  }
}
