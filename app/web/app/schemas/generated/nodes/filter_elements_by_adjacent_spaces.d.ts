/* GENERATED FILE - DO NOT EDIT. Regenerate with `npm run generate:schema`. */

/**
 * Filter IFC elements (e.g. walls) by the properties of the spaces they are adjacent to, discovering the adjacent spaces through IfcRelSpaceBoundary relationships.
 */
export interface FilterElementsByAdjacentSpacesNodeSchema {
  settings: {
    /**
     * How the adjacent spaces of an element are evaluated into a match: 'no_keyword_used' (element has at least one adjacent space; with filter rows, at least one space satisfies all rows), 'all_elements_must_comply' (every adjacent space satisfies all filter rows), 'no_element_may_comply' (no adjacent space satisfies the filter rows), 'same_property_values_for_all_elements' (all adjacent spaces share the same value), 'different_property_values_for_any_element' (at least one value differs), or 'different_elements_for_each_property_value' (each filter row matches a distinct space). All value comparisons are case-insensitive.
     */
    strategy?: ('no_keyword_used' | 'all_elements_must_comply' | 'no_element_may_comply' | 'same_property_values_for_all_elements' | 'different_property_values_for_any_element' | 'different_elements_for_each_property_value')
    /**
     * 'include' keeps elements for which the strategy evaluates to a match; 'exclude' keeps elements for which it does not. Only applies to elements with at least one adjacent space; elements without any adjacent space are warned and dropped regardless of the mode.
     */
    mode?: ('include' | 'exclude')
    /**
     * Property conditions evaluated on the adjacent spaces.
     */
    filters?: {
      /**
       * Optional IFCSPACE PredefinedType value. Empty means any predefined type. When set, only adjacent spaces whose PredefinedType equals this value (case-insensitive) satisfy the row.
       */
      predefined_type?: string
      /**
       * Optional IFC PropertySet name (e.g. Pset_SpaceFireSafety). Empty means a direct IFC attribute is tried first, then every PropertySet is searched.
       */
      property_set?: string
      /**
       * Name of the property or direct IFC attribute to read on the space (e.g. FireRisk, UnitId, PredefinedType, Name). Empty means no value comparison; at least one of 'predefined_type' and 'property_name' is required.
       */
      property_name?: string
      /**
       * Comparison operator used for value comparisons. Only '==' is allowed for the 'same_property_values_for_all_elements' and 'different_property_values_for_any_element' strategies, which compare values for equality.
       */
      operator?: ('==' | '!=' | '<' | '>' | '<=' | '>=' | 'contains' | 'starts_with' | 'ends_with')
      /**
       * Expected value to compare against. Required for property rows of 'different_elements_for_each_property_value' (predefined-type rows need no value); optional for 'different_property_values_for_any_element'; unused (forbidden) for 'same_property_values_for_all_elements'. In 'no_keyword_used', 'all_elements_must_comply', and 'no_element_may_comply' an empty value is a presence check: with '==' the space must have the property (a non-empty value, since values are trimmed), with '!=' it must not; every other operator requires a value.
       */
      value?: string
    }[]
  }
  result: {
    /**
     * Qualified references of the filtered elements.
     */
    express_ids?: string[]
    /**
     * Qualified GUID references (`<slug>:guid:<GlobalId>`) aligned with express_ids. Empty string for elements without a GlobalId.
     */
    guids?: string[]
    /**
     * Filtered elements with their discovered adjacent spaces.
     */
    elements?: {
      /**
       * Qualified element reference (`<slug>:expr:<id>`).
       */
      express_id: string
      /**
       * IFC entity class (e.g. IFCWALL) or 'unknown'.
       */
      class_name: string
      /**
       * Ordered, de-duplicated list of spaces the element is adjacent to.
       */
      adjacent_spaces?: {
        /**
         * Qualified reference (`<slug>:expr:<id>`) of the adjacent space.
         */
        space_reference: string
        /**
         * Name of the adjacent space, or empty when unnamed.
         */
        space_name?: string
        /**
         * Evaluated property values keyed by 'Pset.Property' (or bare 'Property'), for the filter rows configured in settings. When a row uses 'predefined_type', the reserved key '__PredefinedType__' additionally holds the space's upper-cased PredefinedType.
         */
        properties?: {
          [k: string]: string
        }
      }[]
    }[]
    /**
     * Non-fatal diagnostics. Includes a per-element warning when an element has no adjacent space via IfcRelSpaceBoundary (such elements are dropped from the result regardless of mode/strategy), a per-element warning when a kept element has no GlobalId (its aligned guid entry is left empty), a model-level warning when a model has no IfcRelSpaceBoundary relationships at all, and a per-model warning when IfcExternalSpatialElement space boundaries are skipped (only IFCSPACE entities are used as adjacent spaces).
     */
    warnings?: string[]
  }
  inputs: {
    /**
     * Qualified element references (`<slug>:expr:<id>`) of the elements to filter (typically IfcWall). Bind an ifc_element_filter output here.
     */
    express_ids: string[]
  }
}
