import type { SchemaNodeType } from '~/schemas'

export type TiltOfComponentsNode = SchemaNodeType<'tilt_of_components'>
export type TiltOfComponentsSettings = NonNullable<TiltOfComponentsNode['data']['settings']>
export type ElementCategory = TiltOfComponentsSettings['element_category']
export type ComparisonMethod = TiltOfComponentsSettings['comparison_method']

export const ELEMENT_CATEGORY_OPTIONS: Array<{ value: ElementCategory, labelKey: string }> = [
  { value: '2d', labelKey: 'node.tiltOfComponents.category2d' },
  { value: '1d', labelKey: 'node.tiltOfComponents.category1d' },
  { value: 'pipe_fittings', labelKey: 'node.tiltOfComponents.categoryFittings' },
]

export const COMPARISON_METHOD_OPTIONS: Array<{ value: ComparisonMethod, labelKey: string }> = [
  { value: 'greater_than_lower', labelKey: 'node.tiltOfComponents.comparisonGreaterLower' },
  { value: 'less_than_upper', labelKey: 'node.tiltOfComponents.comparisonLessUpper' },
  { value: 'inside_interval', labelKey: 'node.tiltOfComponents.comparisonInsideInterval' },
  { value: 'outside_interval', labelKey: 'node.tiltOfComponents.comparisonOutsideInterval' },
  { value: 'exact_value', labelKey: 'node.tiltOfComponents.comparisonExactValue' },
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

export function requiresExactValue(method: ComparisonMethod | undefined): boolean {
  return method === 'exact_value'
}
