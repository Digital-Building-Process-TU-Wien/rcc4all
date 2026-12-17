import type { SchemaNodeType } from '~/schemas'

export type TiltOfComponentsNode = SchemaNodeType<'tilt_of_components'>
export type TiltOfComponentsSettings = NonNullable<TiltOfComponentsNode['data']['settings']>
export type ElementCategory = TiltOfComponentsSettings['element_category']
export type ComparisonMethod = TiltOfComponentsSettings['comparison_method']

export const ELEMENT_CATEGORY_OPTIONS: Array<{ value: ElementCategory, labelKey: string }> = [
  { value: '2d', labelKey: 'node.tiltOfComponents.category.2d' },
  { value: '1d', labelKey: 'node.tiltOfComponents.category.1d' },
]

export const COMPARISON_METHOD_OPTIONS: Array<{ value: ComparisonMethod, labelKey: string }> = [
  { value: 'greater_than_lower', labelKey: 'node.tiltOfComponents.method.greater_than_lower' },
  { value: 'less_than_upper', labelKey: 'node.tiltOfComponents.method.less_than_upper' },
  { value: 'inside_interval', labelKey: 'node.tiltOfComponents.method.inside_interval' },
  { value: 'outside_interval', labelKey: 'node.tiltOfComponents.method.outside_interval' },
]

export function requiresLowerLimit(method: ComparisonMethod | undefined): boolean {
  return method === 'greater_than_lower'
}

export function requiresUpperLimit(method: ComparisonMethod | undefined): boolean {
  return method === 'less_than_upper'
}

export function requiresInterval(method: ComparisonMethod | undefined): boolean {
  return method === 'inside_interval' || method === 'outside_interval'
}
