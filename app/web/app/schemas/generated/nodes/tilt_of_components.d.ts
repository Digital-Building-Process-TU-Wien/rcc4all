/* GENERATED FILE - DO NOT EDIT. Regenerate with `npm run generate:schema`. */

/**
 * Measure the tilt of building components relative to the horizontal plane and flag components outside configured angle or slope limits.
 */
export interface TiltOfComponentsNodeSchema {
  settings: {
    /**
     * '2d' measures the two largest flat surfaces (walls & slabs); '1d' measures the longitudinal axis of elongated elements (beams, columns, pipes, ducts); 'pipe_fittings' traces the pipe path of fittings (bends, tees, reducers) between their sockets and checks slope and sag per traced path.
     */
    element_category?: ('2d' | '1d' | 'pipe_fittings')
    /**
     * How the measured tilt is checked against the limits. 'greater_than_lower' / 'less_than_upper' use the single lower / upper limit; 'inside_interval' / 'outside_interval' use the interval barriers; 'exact_value' uses the exact value.
     */
    comparison_method?: ('greater_than_lower' | 'less_than_upper' | 'inside_interval' | 'outside_interval' | 'exact_value')
    /**
     * Unit of the comparison limits (lower_limit, upper_limit, interval_lower, interval_upper and exact_value). 'deg' uses degrees; 'slope_percent' uses percent slope (rise over horizontal run x 100) and is converted to degrees before comparison. Tolerance and horizontal_separation_angle always use degrees. Results are always reported in degrees.
     */
    limit_unit?: ('deg' | 'slope_percent')
    /**
     * Tilt is flagged when it exceeds this value (comparison_method = greater_than_lower). Interpreted in limit_unit.
     */
    lower_limit?: number
    /**
     * Tilt is flagged when it is below this value (comparison_method = less_than_upper). Interpreted in limit_unit.
     */
    upper_limit?: number
    /**
     * Lower barrier used for inside_interval / outside_interval. Interpreted in limit_unit.
     */
    interval_lower?: number
    /**
     * Upper barrier used for inside_interval / outside_interval. Interpreted in limit_unit.
     */
    interval_upper?: number
    /**
     * Target value used by exact_value. The tilt is flagged when it deviates from this value by more than the tolerance. Interpreted in limit_unit.
     */
    exact_value?: number
    /**
     * Maximum horizontal angle deviation between two triangles to still count as the same surface. Used to merge the facets of curved / round objects. Only used by the 2d category.
     */
    horizontal_separation_angle?: number
    /**
     * Maximum depth of a local dip (sag) along a traced fitting path before it is flagged. Only used by the pipe_fittings category.
     */
    sag_tolerance?: number
    /**
     * Shared tolerance added/subtracted to the angle limits when flagging. Does not apply to the pipe_fittings sag check (see sag_tolerance).
     */
    tolerance?: number
  }
  result: {
    /**
     * Number of elements processed.
     */
    summary_element_count: number
    /**
     * Number of checked elements with no flagged surface/axis/path.
     */
    summary_passed_count: number
    /**
     * Number of checked elements with at least one flagged surface/axis/path.
     */
    summary_failed_count: number
    /**
     * Total number of surface/axis/path checks across all elements.
     */
    summary_check_count: number
    /**
     * Qualified references of elements whose checks all passed. Only elements with at least one check are included.
     */
    passed_express_ids?: string[]
    /**
     * Qualified references of elements with at least one flagged check. Only elements with at least one check are included.
     */
    failed_express_ids?: string[]
    /**
     * Ordered list of elements with their tilt checks.
     */
    elements?: {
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
  inputs: {
    /**
     * Qualified element references (`<slug>:expr:<id>`) to measure. Bind ifc_element_filter output here.
     */
    express_ids: string[]
  }
}
