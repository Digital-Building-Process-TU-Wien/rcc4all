/* GENERATED FILE - DO NOT EDIT. Regenerate with `npm run generate:schema`. */

/**
 * Retrieves footprint points (P1-P7) of IFC door openings for element creation.
 */
export interface GetElementCreationPositionDoorNodeSchema {
  settings: {
    /**
     * Which footprint point to return: 1-4 = corners (P1 is the left corner of the front side as seen by an observer looking along the front direction — the space-facing side when space express IDs are bound, the placement opening direction otherwise — then clockwise in plan view), 5-6 = midpoints, 7 = centroid. Point 7 is independent of the space input: exactly one entry per element.
     */
    point_index?: (1 | 2 | 3 | 4 | 5 | 6 | 7)
    /**
     * Deprecated compatibility field: the points always describe the side facing the matched adjacent space ('facing_space'). The former 'opposite' option was removed — legacy workflows carrying it fail validation until re-saved from the editor. P1/P2/P5 describe the space-facing side, P3/P4/P6 the opposite side. Inert when the space input is unbound or point_index is 7 (center mode).
     */
    space_surface?: 'facing_space'
  }
  result: {
    /**
     * List of element positions for all successfully processed elements.
     */
    elements?: {
      /**
       * IFC entity type (IfcDoor, IfcWall; any element type in center mode).
       */
      element_type: string
      /**
       * The qualified element reference (`<slug>:expr:<id>`).
       */
      express_id: string
      /**
       * Which point was returned (1-4 for corners, 5-6 for midpoints, 7 for centroid). P1-P6 require at least 4 bottom vertices.
       */
      point_index: number
      /**
       * World coordinates [x, y, z] in meters (rounded to 3 decimals / millimeter precision).
       */
      position: number[]
      /**
       * Euler rotation angles (X, Y, Z) in degrees (0-360). None if Placement is unavailable.
       */
      rotation?: ({
        /**
         * Rotation about global X-axis in degrees (0-360).
         */
        rotation_x: number
        /**
         * Rotation about global Y-axis in degrees (0-360).
         */
        rotation_y: number
        /**
         * Rotation about global Z-axis in degrees (0-360).
         */
        rotation_z: number
      } | null)
      /**
       * Which footprint side the point describes with space selection active: always 'front' (the side facing the entry's matched adjacent space); 'back' is legacy and no longer emitted. None when space selection is inactive.
       */
      selected_surface?: (('front' | 'back') | null)
      /**
       * Qualified reference (`<slug>:expr:<id>`) of the matched adjacent space that selected this entry's side. With spaces on both sides one entry per side is emitted, each with its own space. None when space selection is inactive.
       */
      adjacent_space_ref?: (string | null)
    }[]
    /**
     * Per-element failures; the affected elements are not part of `elements`.
     */
    errors?: {
      /**
       * The qualified element reference (`<slug>:expr:<id>`) that could not be processed.
       */
      express_id: string
      /**
       * IFC entity type when the element could be resolved; None for unknown references.
       */
      element_type?: (string | null)
      /**
       * The requested footprint point (1-7).
       */
      point_index: number
      /**
       * Why the element was skipped: 'element not found', 'unsupported element type' (side modes accept doors and walls only), 'door has no associated opening', 'no adjacent space bounds this door' (space-side resolution), 'door direction not parallel to opening' (default door-placement split), 'no tessellatable geometry', 'fewer than 4 bottom vertices' or 'no object placement'. Wall-clipping and footprint failures carry the underlying reason, e.g. 'footprint points need at least 4 bottom vertices, got 3'.
       */
      error: string
    }[]
  }
  inputs: {
    /**
     * Qualified element references (`<slug>:expr:<id>`) to get positions from. Bind ifc_element_filter output here.
     */
    express_ids?: string[]
    /**
     * Qualified space references (`<slug>:expr:<id>`) that select which footprint side the points describe. Bind ifc_element_filter output (spaces) here. A bound input activates the selection — even bound empty, in which case no space can match and every element is skipped (empty result); an unbound input (None) keeps the default (placement-based) side. Elements whose host no given space bounds are skipped; spaces on both sides yield one entry per side. Inert for point_index 7 (center mode): a bound space input neither filters nor duplicates the centroid entries.
     */
    space_express_ids?: (string[] | null)
  }
}
