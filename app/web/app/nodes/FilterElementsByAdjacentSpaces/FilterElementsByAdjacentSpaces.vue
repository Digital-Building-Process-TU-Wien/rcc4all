<script setup lang="ts">
import type { SchemaNodeType } from '~/schemas'
import type { IfcFilterIndex, IfcFilterProperty } from '~/utils/ifc-filter-types'
import { useScopedNode } from '~/composables/useScopedNode'

interface Props {
  node: FilterElementsByAdjacentSpacesNode
}

type FilterElementsByAdjacentSpacesNode = SchemaNodeType<'filter_elements_by_adjacent_spaces'>

type Settings = NonNullable<FilterElementsByAdjacentSpacesNode['data']['settings']>
type Filter = NonNullable<Settings['filters']>[number]
type Strategy = NonNullable<Settings['strategy']>
type FilterOperator = NonNullable<Filter['operator']>

const props = defineProps<Props>()
const node = useScopedNode<FilterElementsByAdjacentSpacesNode>(props.node.id)
const { t } = useI18n()

// The filters always evaluate the adjacent spaces, which are IFCSPACE entities.
// Property suggestions therefore come from the shared IFC index, pinned to IFCSPACE.
const { data: filterIndex } = useFetch<IfcFilterIndex>('/list/ifc-4.3-filter-index.json', {
  default: () => ({ entities: [] }),
})

const spaceEntity = computed(
  () => (filterIndex.value?.entities ?? []).find(entity => entity.code === 'IFCSPACE'),
)

const strategies: Strategy[] = [
  'no_keyword_used',
  'all_elements_must_comply',
  'no_element_may_comply',
  'same_property_values_for_all_elements',
  'different_property_values_for_any_element',
  'different_elements_for_each_property_value',
]

const operators: FilterOperator[] = [
  '==',
  '!=',
  '<',
  '>',
  '<=',
  '>=',
  'contains',
  'starts_with',
  'ends_with',
]

if (!node.value.data.settings) {
  node.value.data.settings = {
    strategy: 'no_keyword_used',
    mode: 'include',
    filters: [],
  }
}
else {
  node.value.data.settings.filters ??= []
}

const settings = computed(() => node.value.data.settings!)

function filters(): NonNullable<typeof settings.value.filters> {
  if (!settings.value.filters)
    settings.value.filters = []
  return settings.value.filters
}

function addFilter() {
  filters().push({
    predefined_type: '',
    property_set: '',
    property_name: '',
    operator: '==',
    value: '',
  })
}

function removeFilter(index: number) {
  filters().splice(index, 1)
}

function uniqueByCode<T extends { code: string }>(items: T[]): T[] {
  return [...new Map(items.map(item => [item.code, item])).values()]
    .sort((a, b) => a.code.localeCompare(b.code))
}

function spacePropertySets() {
  return spaceEntity.value?.propertySets ?? []
}

// The pseudo-set "Attributes" is not a real PropertySet; an empty property_set
// already means "direct attribute first", so it is excluded from the options.
function spacePropertySetOptions() {
  return spacePropertySets().filter(propertySet => propertySet.code !== 'Attributes')
}

function spacePredefinedTypes() {
  return spaceEntity.value?.predefinedTypes ?? []
}

function getPropertySetForFilter(filter: Filter) {
  if (!filter.property_set)
    return undefined
  return spacePropertySets().find(propertySet => propertySet.code === filter.property_set)
}

// Property suggestions for a filter's property_name, based on the selected
// property_set: that set alone, or (when empty) direct attributes plus every
// PropertySet of IFCSPACE.
function getPropertiesForFilter(filter: Filter): IfcFilterProperty[] {
  const propertySet = getPropertySetForFilter(filter)
  if (propertySet)
    return propertySet.properties

  // A non-empty property_set that is not in the index yields no suggestions.
  if (filter.property_set)
    return []

  return uniqueByCode(spacePropertySets().flatMap(candidate => candidate.properties))
}

function getPropertyForFilter(filter: Filter): IfcFilterProperty | undefined {
  if (!filter.property_name)
    return undefined
  return getPropertiesForFilter(filter).find(property => property.code === filter.property_name)
}

function isBooleanProperty(property: IfcFilterProperty | undefined): boolean {
  return property?.dataType.toLowerCase() === 'boolean'
}

function isNumberProperty(property: IfcFilterProperty | undefined): boolean {
  const dataType = property?.dataType.toLowerCase() ?? ''
  return ['integer', 'number', 'real'].includes(dataType)
}

// Reset a value that no longer fits the (re)selected property, mirroring the
// ifc_element_filter row behaviour.
function clearInvalidValue(filter: Filter) {
  const property = getPropertyForFilter(filter)
  if (!property)
    return

  if (property.allowedValues.length && filter.value && !property.allowedValues.some(allowed => allowed.value === filter.value)) {
    filter.value = ''
    return
  }

  if (isBooleanProperty(property) && filter.value && !['true', 'false'].includes(filter.value.toLowerCase())) {
    filter.value = ''
    return
  }

  if (isNumberProperty(property) && filter.value && Number.isNaN(Number(filter.value))) {
    filter.value = ''
  }
}

function updatePropertyName(filter: Filter) {
  clearInvalidValue(filter)
}

function updatePropertySet(filter: Filter) {
  updatePropertyName(filter)
}

function requiresValueHint(strategy: Strategy | undefined) {
  return strategy === 'different_elements_for_each_property_value'
}

function forbidsValue(strategy: Strategy | undefined) {
  return strategy === 'same_property_values_for_all_elements'
}

// In these strategies an empty value is a presence check: with '==' the
// space must have the property, with '!=' it must not.
function allowsEmptyValueHint(strategy: Strategy | undefined) {
  return (
    strategy === 'no_keyword_used'
    || strategy === 'all_elements_must_comply'
    || strategy === 'no_element_may_comply'
  )
}

// Both equality strategies compare values against each other and only accept
// the '==' operator; any other operator is rejected by the backend validator.
function forbidsOtherOperators(strategy: Strategy | undefined) {
  return strategy === 'same_property_values_for_all_elements' || strategy === 'different_property_values_for_any_element'
}

// A filter row is either a predefined_type row or a property row (never both).
// When one side is set the other inputs are disabled so the backend validator
// never sees a combined row.
function hasPredefinedType(filter: Filter): boolean {
  return Boolean(filter.predefined_type?.trim())
}

function hasPropertyRow(filter: Filter): boolean {
  return Boolean(filter.property_set?.trim() || filter.property_name?.trim())
}

function onStrategyChange() {
  // `same_property_values_for_all_elements` compares for equality and does not
  // accept a filter value, so clear any entered values to keep the model valid.
  if (forbidsValue(settings.value.strategy)) {
    filters().forEach((filter) => {
      filter.value = ''
    })
  }
  // Both equality strategies only allow the '==' operator; reset any other
  // operator so the backend validator never sees an invalid combination.
  if (forbidsOtherOperators(settings.value.strategy)) {
    filters().forEach((filter) => {
      filter.operator = '=='
    })
  }
}

function strategyLabel(strategy: Strategy): string {
  return t(`node.filterElementsByAdjacentSpaces.strategy.${strategy}`)
}

function operatorLabel(operator: FilterOperator): string {
  switch (operator) {
    case 'contains': return t('node.ifcElementFilter.operatorContains')
    case 'starts_with': return t('node.ifcElementFilter.operatorStartsWith')
    case 'ends_with': return t('node.ifcElementFilter.operatorEndsWith')
    default: return operator
  }
}
</script>

<template>
  <div class="flex flex-col gap-3 px-2">
    <div>
      <div class="text-sm font-bold text-slate-800 uppercase tracking-wide">
        {{ t('node.filterElementsByAdjacentSpaces.title') }}
      </div>
      <p class="mt-1 text-xs text-slate-500">
        {{ t('node.filterElementsByAdjacentSpaces.description') }}
      </p>
    </div>

    <div class="flex flex-col gap-2">
      <label class="text-xs font-semibold uppercase tracking-tight text-slate-600">
        {{ t('node.filterElementsByAdjacentSpaces.strategyHeader') }}
      </label>
      <select
        v-model="settings.strategy"
        class="w-full rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-sm text-slate-800"
        @change="onStrategyChange"
      >
        <option v-for="strategy in strategies" :key="strategy" :value="strategy">
          {{ strategyLabel(strategy) }}
        </option>
      </select>
    </div>

    <div class="flex flex-col gap-2">
      <label class="text-xs font-semibold uppercase tracking-tight text-slate-600">
        {{ t('node.filterElementsByAdjacentSpaces.modeHeader') }}
      </label>
      <select
        v-model="settings.mode"
        class="w-full rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-sm text-slate-800"
      >
        <option value="include">
          {{ t('node.ifcElementFilter.include') }}
        </option>
        <option value="exclude">
          {{ t('node.ifcElementFilter.exclude') }}
        </option>
      </select>
    </div>

    <div class="flex flex-col gap-2">
      <label class="text-xs font-semibold uppercase tracking-tight text-slate-600">
        {{ t('node.filterElementsByAdjacentSpaces.filtersHeader') }}
      </label>

      <div v-if="!filters().length" class="rounded border border-dashed border-slate-200 p-4 text-center">
        <p class="text-xs text-slate-500">
          {{ t('node.ifcElementFilter.noRowsAdded') }}
        </p>
      </div>

      <div v-else class="overflow-hidden rounded-lg border border-slate-200 bg-white">
        <div class="grid grid-cols-6 gap-px bg-slate-200 text-xs font-semibold uppercase tracking-tight text-slate-600">
          <div class="bg-slate-100 px-2 py-2">
            {{ t('node.ifcElementFilter.predefinedHeader') }}
          </div>
          <div class="bg-slate-100 px-2 py-2">
            {{ t('node.ifcElementFilter.psetHeader') }}
          </div>
          <div class="bg-slate-100 px-2 py-2">
            {{ t('node.ifcElementFilter.propertyHeader') }}
          </div>
          <div class="bg-slate-100 px-2 py-2">
            {{ t('node.ifcElementFilter.opHeader') }}
          </div>
          <div class="bg-slate-100 px-2 py-2">
            {{ t('node.ifcElementFilter.valueHeader') }}
          </div>
          <div class="bg-slate-100 px-2 py-2" />
        </div>

        <div class="flex flex-col">
          <div
            v-for="(filter, index) in filters()"
            :key="index"
            class="grid grid-cols-6 gap-px border-t border-slate-200 bg-slate-200"
          >
            <div class="bg-white p-1">
              <input
                v-model="filter.predefined_type"
                :list="`filters-by-adjacent-spaces-predefined-${index}`"
                :placeholder="t('node.property.any')"
                :disabled="hasPropertyRow(filter)"
                class="w-full rounded border border-slate-200 px-1 py-1 text-xs text-slate-800 disabled:bg-slate-100"
              >
              <datalist :id="`filters-by-adjacent-spaces-predefined-${index}`">
                <option
                  v-for="predefinedType in spacePredefinedTypes()"
                  :key="predefinedType.code"
                  :label="predefinedType.name"
                  :value="predefinedType.code"
                />
              </datalist>
            </div>
            <div class="bg-white p-1">
              <input
                v-model="filter.property_set"
                :list="`filters-by-adjacent-spaces-pset-${index}`"
                :placeholder="t('node.ifcElementFilter.optional')"
                :disabled="hasPredefinedType(filter)"
                class="w-full rounded border border-slate-200 px-1 py-1 text-xs text-slate-800 disabled:bg-slate-100"
                @change="updatePropertySet(filter)"
                @blur="updatePropertySet(filter)"
              >
              <datalist :id="`filters-by-adjacent-spaces-pset-${index}`">
                <option
                  v-for="propertySet in spacePropertySetOptions()"
                  :key="propertySet.code"
                  :value="propertySet.code"
                />
              </datalist>
            </div>
            <div class="bg-white p-1">
              <input
                v-model="filter.property_name"
                :list="`filters-by-adjacent-spaces-property-${index}`"
                :placeholder="t('node.filterElementsByAdjacentSpaces.propertyNamePlaceholder')"
                :disabled="hasPredefinedType(filter)"
                class="w-full rounded border border-slate-200 px-1 py-1 text-xs text-slate-800 disabled:bg-slate-100"
                @change="updatePropertyName(filter)"
                @blur="updatePropertyName(filter)"
              >
              <datalist :id="`filters-by-adjacent-spaces-property-${index}`">
                <option
                  v-for="property in getPropertiesForFilter(filter)"
                  :key="property.code"
                  :label="property.name"
                  :value="property.code"
                />
              </datalist>
            </div>
            <div class="bg-white p-1">
              <select
                v-model="filter.operator"
                :disabled="hasPredefinedType(filter) || forbidsOtherOperators(settings.strategy)"
                class="w-full rounded border border-slate-200 bg-white px-1 py-1 text-xs text-slate-800 disabled:bg-slate-100"
              >
                <option v-for="operator in operators" :key="operator" :value="operator">
                  {{ operatorLabel(operator) }}
                </option>
              </select>
            </div>
            <div class="bg-white p-1">
              <select
                v-if="getPropertyForFilter(filter)?.allowedValues.length"
                v-model="filter.value"
                :disabled="hasPredefinedType(filter) || forbidsValue(settings.strategy)"
                class="w-full rounded border border-slate-200 bg-white px-1 py-1 text-xs text-slate-800 disabled:bg-slate-100"
              >
                <option value="">
                  {{ t('node.property.any') }}
                </option>
                <option
                  v-for="allowedValue in getPropertyForFilter(filter)?.allowedValues"
                  :key="allowedValue.value"
                  :value="allowedValue.value"
                >
                  {{ allowedValue.value }}
                </option>
              </select>
              <select
                v-else-if="isBooleanProperty(getPropertyForFilter(filter))"
                v-model="filter.value"
                :disabled="hasPredefinedType(filter) || forbidsValue(settings.strategy)"
                class="w-full rounded border border-slate-200 bg-white px-1 py-1 text-xs text-slate-800 disabled:bg-slate-100"
              >
                <option value="">
                  {{ t('node.property.any') }}
                </option>
                <option value="true">
                  true
                </option>
                <option value="false">
                  false
                </option>
              </select>
              <input
                v-else-if="isNumberProperty(getPropertyForFilter(filter))"
                :value="filter.value"
                type="number"
                :disabled="hasPredefinedType(filter) || forbidsValue(settings.strategy)"
                :placeholder="t('node.property.value')"
                class="w-full rounded border border-slate-200 px-1 py-1 text-xs text-slate-800 disabled:bg-slate-100"
                @input="filter.value = (($event.target as HTMLInputElement).value)"
              >
              <input
                v-else
                v-model="filter.value"
                :disabled="hasPredefinedType(filter) || forbidsValue(settings.strategy)"
                :placeholder="t('node.property.value')"
                class="w-full rounded border border-slate-200 px-1 py-1 text-xs text-slate-800 disabled:bg-slate-100"
              >
            </div>
            <div class="flex items-center justify-center bg-white p-1">
              <button
                type="button"
                class="rounded px-2 py-1 text-xs text-red-600 hover:bg-red-50"
                :title="t('node.property.removeRow')"
                @click="removeFilter(index)"
              >
                {{ t('node.property.remove') }}
              </button>
            </div>
          </div>
        </div>
      </div>

      <div class="flex flex-col gap-2">
        <button
          type="button"
          class="rounded-lg border border-blue-200 bg-blue-50 px-3 py-2 text-sm font-medium text-blue-700 hover:bg-blue-100"
          @click="addFilter"
        >
          {{ t('node.property.addFilterRow') }}
        </button>
        <p v-if="requiresValueHint(settings.strategy)" class="text-xs text-amber-600">
          {{ t('node.filterElementsByAdjacentSpaces.valueRequiredHint') }}
        </p>
        <p v-else-if="forbidsValue(settings.strategy)" class="text-xs text-slate-500">
          {{ t('node.filterElementsByAdjacentSpaces.valueForbiddenHint') }}
        </p>
        <p v-else-if="allowsEmptyValueHint(settings.strategy)" class="text-xs text-slate-500">
          {{ t('node.filterElementsByAdjacentSpaces.valuePresenceHint') }}
        </p>
      </div>
    </div>

    <div class="border-t border-slate-200 pt-3">
      <label class="mb-2 block text-xs font-semibold uppercase tracking-tight text-slate-500">{{ t('node.property.outputs') }}</label>
      <div class="flex flex-wrap gap-2">
        <span class="rounded-full bg-green-50 px-2 py-1 text-xs font-medium text-green-700">express_ids</span>
        <span class="rounded-full bg-green-50 px-2 py-1 text-xs font-medium text-green-700">guids</span>
        <span class="rounded-full bg-green-50 px-2 py-1 text-xs font-medium text-green-700">elements</span>
        <span class="rounded-full bg-amber-50 px-2 py-1 text-xs font-medium text-amber-700">warnings</span>
      </div>
    </div>
  </div>
</template>
