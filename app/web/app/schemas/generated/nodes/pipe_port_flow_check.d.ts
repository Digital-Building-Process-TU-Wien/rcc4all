/* GENERATED FILE - DO NOT EDIT. Regenerate with `npm run generate:schema`. */

/**
 * Checks whether pipe outlets lie strictly above or below their inlets according to the required flow direction.
 */
export interface PipePortFlowCheckNodeSchema {
  settings: {
    /**
     * 'rising' requires the SOURCE port (flow exits) to be strictly above the SINK port (flow enters); 'falling' requires it strictly below. Equal elevations fail both directions.
     */
    flow_direction?: ('rising' | 'falling')
  }
  result: {
    /**
     * Number of elements processed.
     */
    summary_element_count: number
    /**
     * Number of elements whose checks all passed.
     */
    summary_passed_count: number
    /**
     * Number of elements with at least one failed check, including unmeasurable elements.
     */
    summary_failed_count: number
    /**
     * Total number of checks across all elements, including synthetic unmeasurable checks.
     */
    summary_check_count: number
    /**
     * Qualified references of elements whose checks all passed.
     */
    passed_express_ids?: string[]
    /**
     * Qualified references of elements with at least one failed check, including unmeasurable elements.
     */
    failed_express_ids?: string[]
    /**
     * Ordered list of elements with their port flow checks.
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
     * Qualified element references (`<slug>:expr:<id>`) to check. Bind tilt_of_components.passed_express_ids to check only slope-sufficient elements; an ifc_element_filter output can check all matching elements.
     */
    express_ids: string[]
  }
}
