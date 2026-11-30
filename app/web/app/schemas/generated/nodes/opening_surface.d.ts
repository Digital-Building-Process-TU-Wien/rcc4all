/* GENERATED FILE - DO NOT EDIT. Regenerate with `npm run generate:schema`. */

/**
 * Retrieves per opening a watertight closed surface (envelope) or, depending on the output type, its cap faces (caps) or cut-surface tube / reveal faces (ring), and caches it as generated geometry.
 */
export interface OpeningSurfaceNodeSchema {
  settings: {
    /**
     * Which opening geometry to return as the result: 'envelope' (the watertight closed solid, the default), 'caps' (the opening's cap faces on the host surface planes, an open face set), or 'ring' (the cut-surface tube / reveal faces that bound the bore, an open face set).
     */
    output_type?: ('envelope' | 'caps' | 'ring')
  }
  result: {
    /**
     * Number of openings found on the input elements.
     */
    opening_count: number
    /**
     * Number of openings whose closed-surface geometry was retrieved into the geometry cache.
     */
    surface_count: number
    /**
     * Geometry-cache keys (`gen:`) of the retrieved opening closed surfaces, in opening order. Bind to geometry consumers such as measurement or collision.
     */
    geometry_keys?: string[]
    /**
     * Flat list of openings with their retrieved closed-surface data.
     */
    openings?: {
      /**
       * The qualified opening reference (`<slug>:expr:<id>`).
       */
      express_id: string
      /**
       * GlobalId of the opening element, empty when missing.
       */
      guid?: string
      /**
       * Qualified reference of the host element the opening voids.
       */
      host_express_id: string
      /**
       * Geometry-cache key (`gen:`) of the retrieved opening geometry, or None when it could not be retrieved.
       */
      geometry_key?: (string | null)
      /**
       * Which opening geometry this entry carries: 'envelope' (the closed solid, the default), 'caps' (the opening's cap faces on the host surface planes, an open face set), or 'ring' (the cut-surface tube / reveal faces that bound the bore, an open face set).
       */
      result_type?: ('envelope' | 'caps' | 'ring')
      /**
       * How the emitted geometry was derived. 'closed_cut_surface' (a through-bore whose cut-surface tube closed watertight) and 'lofted_caps' (the two cap faces were lofted/connected, possibly with a synthesized second cap) are the 'envelope' methods. 'caps_closed' (path-a: the generated closing caps in the host surface planes), 'caps_only' (the cap faces — for a lofted envelope exactly the pair it was built from, otherwise the identified faces), 'ring_surfaces' (path-a: the open cut-surface tube with its reveal ledges), and 'ring_lofted' (path-b: the newly generated connector faces between the caps). In every non-degenerate case 'caps' + 'ring' carry exactly the faces of the 'envelope'.
       */
      method?: (string | null)
      /**
       * Whether the emitted geometry is a closed, winding-consistent, positive-volume solid.
       */
      watertight?: boolean
      /**
       * Opening area in the plane of the host surface (the larger cap face), or None when it could not be retrieved.
       */
      area?: (number | null)
      /**
       * Horizontal extent of the opening in the host plane, or None when it could not be retrieved.
       */
      width?: (number | null)
      /**
       * Vertical extent of the opening in the host plane, or None when it could not be retrieved.
       */
      height?: (number | null)
      /**
       * Distance between the two cap faces along the host surface normal. None when only one cap face exists or it could not be retrieved.
       */
      depth?: (number | null)
      /**
       * Error reason when the opening closed surface could not be retrieved.
       */
      error?: (string | null)
    }[]
  }
  inputs: {
    /**
     * Qualified element references (`<slug>:expr:<id>`) of host building elements (e.g. walls, slabs, roofs) whose openings are retrieved. Bind ifc_element_filter output here.
     */
    express_ids: string[]
  }
}
