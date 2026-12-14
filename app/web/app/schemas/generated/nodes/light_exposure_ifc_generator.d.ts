/* GENERATED FILE - DO NOT EDIT. Regenerate with `npm run generate:schema`. */

/**
 * Builds a self-contained IFC4X3 model of the light-exposure geometry the light_exposure node computes (the clear-view prism, the best-angle light-incidence prism, the reduced exposed light entry area and the used openings' sight slabs) with ZDB-style data and per-room groups, placed into the source model's spatial structure.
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
       * Light-exposed cap area in m² at the best required-ratio level, or None when it could not be computed.
       */
      exposed_area?: (number | null)
      /**
       * Horizontal sweep angle in degrees whose level achieved the best exposed area (0 = straight on).
       */
      best_angle?: (number | null)
      /**
       * Largest obstruction distance in metres in the cap plane at the best angle, or 0 when nothing obstructs.
       */
      overhang_distance?: (number | null)
      /**
       * Required-ratio level the reported exposure was measured at.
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
       * Geometry-cache key (`gen:`) of the light-incidence prism at the best sweep angle, or None when it could not be generated.
       */
      light_prism_key?: (string | null)
      /**
       * Geometry-cache key (`gen:`) of the exposed (reduced) light entry area face set at the best angle, or None when nothing is exposed.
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
         * Expected value as a string (empty for is_true / is_false and range checks).
         */
        expected_value?: string
        /**
         * Measured/read value as a string, or empty if the value is missing.
         */
        actual_value?: string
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
      /**
       * Room floor area in m² from the space footprint, or None when not determinable.
       */
      floor_area?: (number | null)
      /**
       * Sum of the room's opening areas counted towards the check, in m².
       */
      exposed_area?: number
      /**
       * Exposed area divided by floor area.
       */
      ratio?: number
      /**
       * The required-ratio level the room's pass/fail was decided at.
       */
      required_ratio?: number
      /**
       * Names of the room's member spaces (the space's reference string when its name is missing).
       */
      space_names?: string[]
      /**
       * Maximum room depth in metres among the openings the room's check used, or None when not determinable.
       */
      room_depth?: (number | null)
      /**
       * Openings with an unobstructed sight band, or None when the check did not run.
       */
      planar_passed_windows?: (number | null)
      /**
       * Required openings with an unobstructed sight band, or None when not run.
       */
      planar_required_windows?: (number | null)
    }[]
  }
}
