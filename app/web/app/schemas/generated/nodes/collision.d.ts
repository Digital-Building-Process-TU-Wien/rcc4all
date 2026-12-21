/* GENERATED FILE - DO NOT EDIT. Regenerate with `npm run generate:schema`. */

/**
 * Clash detection between two geometry lists — automatic per-pair resolution between volumetric (solid) checks, coplanar 2D footprint overlap, and plane slicing.
 */
export interface CollisionNodeSchema {
  settings: {
    /**
     * 'boolean' reports which pairs collide without storing geometry. Every '*_mesh' mode additionally stores the chosen boolean operation's result for each colliding pair in the geometry cache under a deterministic key (documented in the README): 'intersection_mesh' (overlap of A and B), 'difference_a_mesh' (A minus B), 'difference_b_mesh' (B minus A), 'non_overlapping_mesh' (both elements outside the overlap), or 'union_mesh' (A combined with B). A is always the geometry from list A and B the geometry from list B.
     */
    mode?: ('boolean' | 'intersection_mesh' | 'difference_a_mesh' | 'difference_b_mesh' | 'non_overlapping_mesh' | 'union_mesh')
  }
  result: {
    /**
     * Grouped by side-A cache key; each value lists the side-B cache keys it collides with. Only colliding pairs are included.
     */
    collisions?: {
      [k: string]: string[]
    }
    /**
     * Pairs whose collision could not be decided (e.g. non-watertight, boolean failure, non-parallel planes, or a failed slice with FCL unavailable).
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
       * Error reason, e.g. 'non-watertight' or 'boolean failed: ...' in the solid pipeline, 'not coplanar' or 'planar intersection failed: ...' between planar meshes, or 'slice failed: ...' when a volumetric mesh could not be sliced on a planar partner's plane and FCL could not decide either.
       */
      error: string
    }[]
    /**
     * Only populated in a mesh mode. Maps a pair key '{key_a}__{key_b}' to the geometry-cache key under which the chosen operation's result was stored: 'inter:<op>_{key_a}_{key_b}', where <op> is 'intersection', 'difference_a', 'difference_b', 'non_overlapping', or 'union' for every pipeline (a '__n' suffix is appended when the base key is already occupied). A null value signals a colliding pair without a storable result (FCL-decided, an empty operation result, or a failed triangulation/boolean). Empty in 'boolean' mode.
     */
    operation_meshes?: {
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
