/* GENERATED FILE - DO NOT EDIT. Regenerate with `npm run generate:schema`. */

/**
 * Clash detection between two geometry lists — automatic per-pair resolution between volumetric (solid) checks, coplanar 2D footprint overlap, and plane slicing.
 */
export interface CollisionNodeSchema {
  settings: {
    /**
     * 'boolean' reports which pairs collide without storing intersection geometry. 'intersection_mesh' additionally stores each collision's intersection mesh in the geometry cache under a deterministic key (documented in the README).
     */
    mode?: ('boolean' | 'intersection_mesh')
    /**
     * 'auto' (default) resolves each pair by its geometry: volumetric pairs run the solid pipeline (watertight repair, boolean intersection, FCL fallback), coplanar flat pairs use 2D footprint overlap, and a volumetric x planar pair is decided by slicing the volumetric mesh on the planar side's plane. 'solid' forces the volumetric pipeline for every pair (flat geometry is FCL-decided, without intersection meshes). 'planar' decides every pair on planes: volumetric partners are sliced, volumetric pairs are reported as errors.
     */
    collision_domain?: ('auto' | 'solid' | 'planar')
  }
  result: {
    /**
     * Grouped by side-A cache key; each value lists the side-B cache keys it collides with. Only colliding pairs are included.
     */
    collisions?: {
      [k: string]: string[]
    }
    /**
     * Pairs whose collision could not be decided (e.g. non-watertight, boolean failure, non-parallel planes, or both meshes volumetric in the planar domain).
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
       * Error reason, e.g. 'non-watertight' or 'boolean failed: ...' in the solid pipeline, 'not coplanar' or 'planar intersection failed: ...' between planar meshes, 'slice failed: ...' when a volumetric mesh could not be sliced on a planar partner's plane and FCL could not decide either, or 'both meshes are volumetric' for volumetric pairs in the planar domain.
       */
      error: string
    }[]
    /**
     * Only populated in 'intersection_mesh' mode. Maps a pair key '{key_a}__{key_b}' to the geometry-cache key under which the intersection mesh was stored: 'inter:intersection_{key_a}_{key_b}' in every domain (a '_n' suffix is appended when the base key is already occupied). A null value signals a collision decided without a storable mesh (FCL-decided, or a failed triangulation). Empty in 'boolean' mode.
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
