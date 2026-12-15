import type { Component } from 'vue'

export interface AppLandingCardExtension {
  actionLabelKey: string
  descriptionKey: string
  icon: string
}

export interface AppNavExtension {
  id: string
  to: string
  labelKey: string
  /** Optional reactive visibility predicate (defaults to visible). */
  visible?: () => boolean
  /** Optional entry card rendered on the landing page when active. */
  landingCard?: AppLandingCardExtension
}

export interface AppWidgetExtension {
  id: string
  component: Component
}
