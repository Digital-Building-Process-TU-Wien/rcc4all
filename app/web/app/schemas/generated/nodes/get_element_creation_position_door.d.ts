/* GENERATED FILE - DO NOT EDIT. Regenerate with `npm run generate:schema`. */

/**
 * Extract footprint points (P1–P7) and orientation from IFC door openings for placing downstream 3D geometry.
 */
export interface GetElementCreationPositionDoorNodeSchema {
  settings: {
    /**
     * Which footprint point to return: 1-4 = corners (clockwise from closest to placement), 5-6 = midpoints, 7 = centroid.
     */
    point_index?: (1 | 2 | 3 | 4 | 5 | 6 | 7)
    /**
     * Which footprint side the points describe when space express IDs are bound: the side facing the matched adjacent space ('facing_space', the default) or the opposite side ('opposite'). P1-P6 move to the selected side, P7 stays the centroid. Inert when the space input is unbound.
     */
    space_surface?: ('facing_space' | 'opposite')
  }
  result: {
    /**
     * List of element positions (P7) for all processed doors and walls.
     */
    elements?: {
      /**
       * IFC entity type (IfcDoor or IfcWall).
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
       * Which footprint side the point describes with space selection active: 'front' (the side facing the entry's matched adjacent space) or 'back' (the opposite side). None when space selection is inactive.
       */
      selected_surface?: (('front' | 'back') | null)
      /**
       * Qualified reference (`<slug>:expr:<id>`) of the matched adjacent space that selected this entry's side. With spaces on both sides one entry per side is emitted, each with its own space. None when space selection is inactive.
       */
      adjacent_space_ref?: (string | null)
    }[]
  }
  inputs: {
    /**
     * Qualified element references (`<slug>:expr:<id>`) to get positions from. Bind ifc_element_filter output here.
     */
    express_ids?: string[]
    /**
     * Qualified space references (`<slug>:expr:<id>`) that select which footprint side the points describe. Bind ifc_element_filter output (spaces) here. A bound input activates the selection — even bound empty, in which case no space can match and every element is skipped (empty result); an unbound input (None) keeps the default (placement-based) side. Elements whose host no given space bounds are skipped; spaces on both sides yield one entry per side.
     */
    space_express_ids?: (string[] | null)
  }
}
