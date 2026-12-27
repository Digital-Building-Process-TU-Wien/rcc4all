/* GENERATED FILE - DO NOT EDIT. Regenerate with `npm run generate:schema`. */

/**
 * OIB-RL-3 daylight exposure check comparing each room's unobstructed opening area against its floor area, including overhang, room depth, and planar clear view checks.
 */
export interface LightExposureNodeSchema {
  settings: {
    /**
     * The whole light entry area must provide a clear view for this distance; a space (volume) in front of the light entry area is checked for obstacles (OIB 3.9.1.1 clear view).
     */
    clear_view_distance?: number
    /**
     * Extrusion length in metres of the angled light-incidence prisms (OIB 3.9.1.2 free light incidence).
     */
    light_incidence_distance?: number
    /**
     * Required vertical angle alpha for the free light incidence, in degrees — this defines one required angle (OIB 3.9.1.2: 45 to the horizontal, independent of the cap's tilt; 0 = horizontal, 90 = vertical). Horizontal caps ignore it — their light direction is perpendicular to the opening surface.
     */
    vertical_angle?: number
    /**
     * Allowed horizontal rotation β of the free light incidence to each side of the cap normal, in degrees — this defines a range of possible angles. Capped below 90: the projection along the light direction degenerates at 90.
     */
    horizontal_angle?: number
    /**
     * Step in degrees of the horizontal sweep; angles are evaluated from 0 outward to both sides (order of ascending absolute angle).
     */
    angle_step?: number
    /**
     * Light entry area ratio for windows/doors with unobstructed light incidence; the base ratio of the required-ratio ladder, relative to the room's floor area.
     */
    required_ratio?: number
    /**
     * Light entry area ratio for windows/doors with obstructed light incidence due to an overhang; the overhang bounds represent the distance from the facade.
     */
    overhang_bonus_enabled?: boolean
    /**
     * Overhang distance in metres up to which the light entry area ratio for unobstructed light incidence applies; above it the required light entry area ratio applies.
     */
    overhang_bound1?: number
    /**
     * Overhang distance in metres above which the required light entry area ratio is raised by 'Additional ratio' per started 'Per distance'.
     */
    overhang_bound2?: number
    /**
     * Required light entry area ratio for an overhang beyond max overhang 1; raised per started step beyond max overhang 2.
     */
    overhang_ratio2?: number
    /**
     * Interval above the max overhang for increasing the required value.
     */
    overhang_extra_distance?: number
    /**
     * Ratio added per started step of overhang beyond max overhang 2.
     */
    overhang_extra_ratio?: number
    /**
     * Increase the light entry area ratio for rooms deeper than the max room depth.
     */
    room_depth_increase_enabled?: boolean
    /**
     * Room depth in metres above which the light entry area ratio increases.
     */
    room_depth_limit?: number
    /**
     * Step length in metres of room depth beyond the max room depth; every started interval adds 'Additional light entry area ratio'.
     */
    room_depth_interval?: number
    /**
     * Ratio added per started interval of room depth.
     */
    room_depth_extra_ratio?: number
    /**
     * Check the planar clear view (OIB 3.9.1.1 at a specific height): the room passes when enough openings provide an unobstructed sight band at the sight height.
     */
    planar_clear_view_enabled?: boolean
    /**
     * Height in metres above the floor elevation at which the sight band is sliced.
     */
    planar_clear_view_height?: number
    /**
     * Horizontal extrusion length in metres of the sight band away from the opening.
     */
    planar_clear_view_distance?: number
    /**
     * Number of openings per room that must provide an unobstructed sight band.
     */
    planar_min_passed_windows?: number
    /**
     * Require a room shape coefficient: in rooms with an irregular shape the depth in front of the light entry objects can differ from the actual room depth, so the room is flagged for manual verification when the coefficient falls below the threshold.
     */
    room_shape_coefficient_enabled?: boolean
    /**
     * Minimum accepted room shape coefficient a/c — the calculated room depth divided by the maximum distance between two vertices of the room footprint (holes removed). The value can vary from 0 to 1; when a equals b the value is 0.707 (square room). Below it a manual verification of the room depth is required.
     */
    room_shape_coefficient?: number
  }
  result: {
    /**
     * Number of spaces (rooms) checked.
     */
    summary_space_count: number
    /**
     * Number of rooms that passed the light exposure check.
     */
    summary_passed_count: number
    /**
     * Number of rooms that failed the light exposure check.
     */
    summary_failed_count: number
    /**
     * Number of rooms that passed the planar clear view check.
     */
    summary_planar_passed_count?: number
    /**
     * Rooms that failed the planar clear view check (including missing ones).
     */
    summary_planar_failed_count?: number
    /**
     * Qualified references of the member spaces of passed rooms.
     */
    passed_space_express_ids?: string[]
    /**
     * Qualified references of the member spaces of failed rooms.
     */
    failed_space_express_ids?: string[]
    /**
     * Per-room harmonized check results (key 'light_exposure_ratio'); bindable to bcf_output elements.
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
    /**
     * Per-opening exposure data (plain reporting, not checks).
     */
    openings?: {
      /**
       * Qualified reference of the opening (`<slug>:expr:<id>`).
       */
      express_id: string
      /**
       * Qualified reference of the host element the opening voids.
       */
      host_express_id?: string
      /**
       * Geometry-cache key (`gen:`) of the opening's cap surface.
       */
      geometry_key?: (string | null)
      /**
       * Qualified reference of the space the cap was selected against.
       */
      adjacent_space_ref?: (string | null)
      /**
       * Cap surface area in m², or None when unavailable.
       */
      surface_area?: (number | null)
      /**
       * Light-exposed cap area in m² at the reported required-ratio level — the best level for an unused opening, the level its room's check credited for a used one — or None when it could not be computed.
       */
      exposed_area?: (number | null)
      /**
       * Horizontal sweep angle in degrees of the reported exposure: the best level for an unused opening, the used level for a used one (0 = straight on).
       */
      best_angle?: (number | null)
      /**
       * Largest obstruction distance in metres in the cap plane at the reported required-ratio level, or 0 when nothing obstructs.
       */
      overhang_distance?: (number | null)
      /**
       * Required-ratio level the reported exposure was measured at: the best level for an unused opening, the level its room's check credited for a used one.
       */
      required_ratio?: (number | null)
      /**
       * Room depth in metres measured in front of this light entry area, or None when it could not be determined.
       */
      room_depth?: (number | null)
      /**
       * Light entry area per required-ratio level, ascending: one entry per distinct level (one when no or one overhang applies, several when several overhang distances apply).
       */
      levels?: {
        /**
         * One required-ratio level of the opening (overhang ladder plus the opening's room-depth extra).
         */
        required_ratio: number
        /**
         * The opening's best light entry area in m² at this required-ratio level.
         */
        area: number
      }[]
      /**
       * True when this opening is part of its room's final used set — the openings accumulated until the required ratio was reached (plus planar-escalation additions).
       */
      used_for_check?: boolean
      /**
       * True when this opening links a normal room to a wintergarden, or links two wintergardens. A normal↔garden link is credited to the inner room with its full cap area at a single required-ratio level (the standard ratio plus the room-depth extra), no obstruction analysis and no prisms; the garden-side entry is excluded from the garden room's usable contributions. A garden↔garden link is fully obstructed in both directions: neither side is a light entry area. Every side of a connecting opening is flagged True.
       */
      connecting?: boolean
      /**
       * Qualified reference of the wintergarden this connecting opening links to, set on the inner room's side only. None on the garden-side entry of a normal↔garden link, on both sides of a garden↔garden link (neither is a light entry area), and on standard openings.
       */
      paired_garden_ref?: (string | null)
      /**
       * The clear-view prism's direction elevation and extrusion length, or None when unknown.
       */
      clear_prism?: ({
        /**
         * Elevation in degrees of the prism's extrusion direction above the global XY plane (0 for the clear-view prism of a vertical window, about 90 for a light dome), or None when unknown.
         */
        vertical_angle?: (number | null)
        /**
         * Extrusion length in metres of the prism, or None when unknown.
         */
        length?: (number | null)
      } | null)
      /**
       * The light-incidence prism's direction elevation and extrusion length, or None when unknown.
       */
      light_prism?: ({
        /**
         * Elevation in degrees of the prism's extrusion direction above the global XY plane (0 for the clear-view prism of a vertical window, about 90 for a light dome), or None when unknown.
         */
        vertical_angle?: (number | null)
        /**
         * Extrusion length in metres of the prism, or None when unknown.
         */
        length?: (number | null)
      } | null)
      /**
       * Geometry-cache key (`gen:`) of the straight clear-view prism, or None when it could not be generated.
       */
      clear_prism_key?: (string | null)
      /**
       * Geometry-cache key (`gen:`) of the light-incidence prism at the reported sweep angle, or None when it could not be generated.
       */
      light_prism_key?: (string | null)
      /**
       * Geometry-cache key (`gen:`) of the exposed (reduced) light entry area face set at the reported required-ratio level, or None when nothing is exposed.
       */
      exposed_geometry_key?: (string | null)
      /**
       * Planar clear view status at the used level: 'passed', 'obstructed', 'wrong_elevation' (nothing exposed at the sight height), 'unsuitable' (horizontal caps), or None when disabled, unused or errored.
       */
      planar_clear_view?: (string | null)
      /**
       * Geometry-cache key (`gen:`) of the sight-band prism at the used level.
       */
      planar_prism_key?: (string | null)
      /**
       * Horizontal extrusion length in metres of the sight slab, or None when the opening has no sight slab.
       */
      planar_slab_length?: (number | null)
      /**
       * Height of the sight band above the floor elevation in metres, or None when the opening has no sight slab.
       */
      planar_slab_height?: (number | null)
    }[]
    /**
     * Per-opening/space/obstacle failures; affected entries are skipped.
     */
    errors?: {
      /**
       * Qualified reference of the opening, space or obstacle the error concerns.
       */
      reference: string
      /**
       * Error reason.
       */
      error: string
    }[]
  }
  inputs: {
    /**
     * Opening surfaces from opening_surface (bind its 'openings' output here). Run opening_surface with output_type 'caps' and bound spaces so each entry carries its cap geometry_key and the matched adjacent space; recommended space_surface 'opposite' so caps face away from the space.
     */
    openings: {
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
    /**
     * Qualified element references (`<slug>:expr:<id>`) of potentially obstructing elements (walls, slabs, roofs, columns, neighbouring buildings). Bind ifc_element_filter output here. Explicit binding only — no whole-model fallback.
     */
    obstacles: string[]
    /**
     * Qualified element references (`<slug>:expr:<id>`) of the obstructing elements that raise the required ratio via the overhang ladder (e.g. projecting balconies, slabs, roofs). Bind ifc_element_filter output here. Explicit binding only. Only elements of the same building as the opening's space (unresolvable counts as same) raise the ladder, and a same-building element is taken out of the light-obstruction set entirely (it counts only as overhang, never as a light obstruction).
     */
    overhang_obstacles?: string[]
    /**
     * Qualified space references (`<slug>:expr:<id>`) of the spaces that count as wintergardens (glazed anterooms). Bind ifc_element_filter output (spaces) here, e.g. a Name filter for winter gardens. A space (or the room merging it with its neighbours) flagged here is checked deferred against the combined footprint of itself plus the rooms that use a 'connecting' opening — an opening that links an inner room to the garden — or, when no room used such a connecting opening to it, standalone with only its own floor area and standard glazing. The connecting opening is credited to the inner room with its full cap area at the standard ratio plus the room-depth extra measured into that room. Every reference must also be bound to opening_surface's spaces (`space_express_ids`) — a garden missing from that set fails the node hard (`ValueError`, Java's RE.ErrorWintergardens precheck) instead of silently running without it. Unbound (None) disables the feature entirely — behaviour is identical to a run without it.
     */
    wintergarden_spaces?: (string[] | null)
  }
}
