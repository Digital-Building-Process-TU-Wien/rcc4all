import type { Component } from 'vue'

export interface AppLandingCardExtension {
  actionLabelKey: string
  descriptionKey: string
  icon: string
  badgeKey?: string
  order?: number
}

export interface AppNavExtension {
  id: string
  to: string
  labelKey: string
  icon?: string
  order?: number
  /** Optional reactive visibility predicate (defaults to visible). */
  visible?: () => boolean
  /** Optional entry card rendered on the landing page when active. */
  landingCard?: AppLandingCardExtension
}

export interface AppHeaderWidgetExtension {
  id: string
  order?: number
  component: Component
}

export interface AppEditorToolbarWidgetExtension {
  id: string
  order?: number
  /** Optional sourceId rendered by this widget so the editor hides its generic badge for that source. */
  handlesSourceId?: string
  component: Component
}
