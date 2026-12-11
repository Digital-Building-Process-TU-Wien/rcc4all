/* GENERATED FILE - DO NOT EDIT. Regenerate with `npm run generate:schema`. */

/**
 * Builds a self-contained IFC4X3 model of the opening surfaces retrieved by the opening_surface node (envelope solids or the caps / ring open face sets), placed into the source model's spatial structure.
 */
export interface OpeningSurfaceIfcGeneratorNodeSchema {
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
     * Number of generated opening closed-surface proxies.
     */
    element_count: number
    /**
     * Number of building storeys replicated from the source model.
     */
    storey_count: number
    /**
     * Ordered list of generated proxies with their spatial relation.
     */
    elements?: {
      /**
       * Qualified reference of the source opening (`<slug>:expr:<id>`).
       */
      opening_ref: string
      /**
       * GlobalId of the generated IfcBuildingElementProxy.
       */
      element_guid: string
      /**
       * Number of polygonal faces written for this opening closed surface.
       */
      face_count?: number
      /**
       * Which source opening geometry this proxy carries: 'envelope' (the closed solid), 'caps' (the opening's cap faces), or 'ring' (the cut-surface tube / reveal faces).
       */
      result_type?: ('envelope' | 'caps' | 'ring')
      /**
       * How the source geometry was derived: 'closed_cut_surface' or 'lofted_caps' (envelope volumes); 'caps_closed' (path-a closing caps) or 'caps_only' (identified cap faces) for 'caps' results; 'ring_surfaces' (path-a cut-surface tube) or 'ring_lofted' (path-b connector faces) for 'ring' results.
       */
      method?: (string | null)
      /**
       * Volume of the opening solid written as an IfcQuantityVolume, in cubic metres. None for 'caps'/'ring' results (open face sets) or when it could not be retrieved.
       */
      volume?: (number | null)
      /**
       * Qualified reference of the host element the opening voids.
       */
      host_ref?: (string | null)
      /**
       * Qualified reference of the source building storey replicated in the result and containing the proxy, or None when the host is not inside a storey or its storey was not replicated.
       */
      storey_ref?: (string | null)
      /**
       * Opening area written as an IfcQuantityArea on the proxy.
       */
      area?: (number | null)
      /**
       * Error reason when the proxy could not be generated.
       */
      error?: (string | null)
    }[]
  }
  inputs: {
    /**
     * Opening closed-surface results of the opening_surface node. Bind its 'openings' output here.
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
      /**
       * Which cap was emitted with space selection active: 'front' (the cap facing this entry's matched adjacent space) or 'back' (the opposite cap). Spaces on both sides of the host yield one entry per side, each marked against its own matched space. None when space selection is inactive or nothing was emitted.
       */
      selected_surface?: (('front' | 'back') | null)
      /**
       * Qualified reference (`<slug>:expr:<id>`) of the matched adjacent space that selected the emitted cap. None when space selection is inactive or matched no space.
       */
      adjacent_space_ref?: (string | null)
    }[]
  }
}
