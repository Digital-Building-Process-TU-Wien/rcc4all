/* GENERATED FILE - DO NOT EDIT. Regenerate with `npm run generate:schema`. */

/**
 * Clash detection between two geometry lists — volumetric (solid domain) or coplanar 2D footprint overlap (planar domain).
 */
export interface CollisionNodeSchema {
  settings: {
    /**
     * 'boolean' reports which pairs collide without storing intersection geometry. 'intersection_mesh' additionally stores each collision's intersection mesh in the geometry cache under a deterministic key (documented in the README).
     */
    mode?: ('boolean' | 'intersection_mesh')
    /**
     * 'solid' (default) detects volumetric clashes: watertight repair, positive-volume boolean intersection, and an FCL fallback for non-repairable meshes. 'planar' detects coplanar 2D overlap (e.g. between geometry_projection footprints): positive-area polygon overlap counts as a collision. Footprint overlap therefore requires 'planar'; solid mode reports flat footprints only via the FCL fallback.
     */
    collision_domain?: ('solid' | 'planar')
  }
  result: {
    /**
     * Grouped by side-A cache key; each value lists the side-B cache keys it collides with. Only colliding pairs are included.
     */
    collisions?: {
      [k: string]: string[]
    }
    /**
     * Pairs whose collision could not be decided (e.g. non-watertight, boolean failure, or non-parallel planes in the planar domain).
     */
    errors?: {
      /**
       * Cache key of the first geometry in the failed pair.
       */
      key_a: string
      /**
       * Cache key of the second geometry in the failed pair.
       */
      key_b: string
      /**
       * Error reason, e.g. 'non-watertight' or 'boolean failed: ...' in the solid domain, or 'not coplanar' / 'planar intersection failed: ...' in the planar domain.
       */
      error: string
    }[]
    /**
     * Only populated in 'intersection_mesh' mode. Maps a pair key '{key_a}__{key_b}' to the geometry-cache key under which the intersection mesh was stored: 'inter:intersection_{key_a}_{key_b}' in the solid domain, 'inter:planar_intersection_{key_a}_{key_b}' in the planar domain (a '_n' suffix is appended when the base key is already occupied). A null value signals a collision decided without a storable mesh (FCL-decided in the solid domain, or a failed planar triangulation). Empty in 'boolean' mode.
     */
    intersection_meshes?: {
      [k: string]: (string | null)
    }
  }
  inputs: {
    /**
     * First list of geometry cache references (`<slug>:expr:<id>`, `gen:<object_id>` or `inter:<id>`), in the order to test. Bind ifc_element_filter output here. Also accepts a dict (e.g., geometry_projection's `projected_geometries` output); in this case, the dict's non-null values (cache keys) are used in insertion order.
     */
    list_a: (string[] | {
      [k: string]: (string | null)
    })
    /**
     * Second list of geometry cache references (`<slug>:expr:<id>`, `gen:<object_id>` or `inter:<id>`) to test the first list against. Mixed-model lists are allowed; each reference resolves against its own model. Also accepts a dict (e.g., geometry_projection's `projected_geometries` output); non-null values are used as cache keys. A dict whose values are all null is treated like an empty List B.
     */
    list_b: (string[] | {
      [k: string]: (string | null)
    })
  }
}
