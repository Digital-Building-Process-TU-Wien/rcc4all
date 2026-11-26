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
