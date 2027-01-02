<script setup lang="ts">
import type { Node } from '@vue-flow/core'
import type { NodeData } from '~/utils/nodes'
import { useFlowStore } from '@/stores/flow'
import { useFlowGraph } from '~/composables/useFlowGraph'
import { useScopedNode } from '~/composables/useScopedNode'
import {
  arePortsCompatible,
  describeSchema,
  findPortMismatchSchemas,
  getInputLabel,
  getRequiredNodeInputs,
  resolveScopeContext,
} from '~/schemas'
import { matchCompatibleOutput, splitReference, wouldCreateBindingCycle } from '~/utils/workflow-bindings'

interface Props {
  nodeId: string
  inputName: string
  /** Overrides the schema-derived label (used for localized labels). */
  label?: string
  disabled?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  label: undefined,
  disabled: false,
})

const store = useFlowStore()
const node = useScopedNode<Node<NodeData>>(props.nodeId)
const { t } = useI18n()
const { getPortLabel, getPortHint } = usePortLabel()
const { getBindingOptions } = useFlowGraph()

const requiredInputs = computed(() => new Set(getRequiredNodeInputs(node.value)))
const bindingOptions = computed(() => getBindingOptions(props.nodeId))
const scopeContext = computed(() =>
  resolveScopeContext(
    store.scopeStack,
    store.nodes.map(entry => ({ id: entry.id, data: entry.data as NodeData })),
  ),
)

// Sentinel for the explicit "None" entry in the binding dropdowns. Selecting it
// removes the binding so the input falls back to its default.
const NONE_VALUE = '__none__'

// Keeps a user-selected source visible while they choose between ambiguous
// outputs (or see why no outputs are compatible) without writing a guess.
const pendingSource = ref<string | undefined>(undefined)
const cycleError = ref('')

watch(() => [props.nodeId, props.inputName], () => {
  pendingSource.value = undefined
  cycleError.value = ''
})

const compatibleSourceOptions = computed(() => {
  const current = getBindingSource()
  return bindingOptions.value.filter(option =>
    option.id === current
    || option.outputs.some(output =>
      arePortsCompatible(node.value, props.inputName, option.node, output, scopeContext.value),
    ),
  )
})

const hasNoSourceOptions = computed(() =>
  compatibleSourceOptions.value.length === 0 && !pendingSource.value,
)

const currentBindings = computed<Record<string, string>>(() => node.value.data!.input_bindings || {})

function resolveInputLabel(): string {
  if (props.label !== undefined)
    return props.label
  return getPortLabel(node.value.data?.nodeName, props.inputName, getInputLabel(node.value, props.inputName))
}

const inputHint = computed(() => getPortHint(node.value.data?.nodeName, props.inputName))

function getBindingSource(): string | undefined {
  const binding = currentBindings.value[props.inputName]
  if (binding) {
    const parsed = splitReference(binding)
    return parsed ? parsed[0] : binding
  }
  return pendingSource.value
}

function getBindingOutput(): string | undefined {
  const binding = currentBindings.value[props.inputName]
  if (!binding)
    return undefined
  return splitReference(binding)?.[1]
}

/** The source dropdown always offers an explicit "None" entry to clear the binding. */
function getSourceSelectValue(): string {
  return getBindingSource() ?? NONE_VALUE
}

function getSourceOptions(): { label: string, value: string }[] {
  return [
    { label: t('bindings.none'), value: NONE_VALUE },
    ...compatibleSourceOptions.value.map(opt => ({ label: opt.label, value: opt.id })),
  ]
}

function getOutputOptions(): { label: string, value: string }[] {
  const sourceId = getBindingSource()
  if (!sourceId)
    return []

  const option = bindingOptions.value.find(opt => opt.id === sourceId)
  if (!option)
    return []

  return [
    { label: t('bindings.none'), value: NONE_VALUE },
    ...option.outputs
      .filter(output => arePortsCompatible(node.value, props.inputName, option.node, output, scopeContext.value))
      .map(output => ({ label: getPortLabel(option.node.data?.nodeName, output), value: output })),
  ]
}

function clearPendingSource() {
  pendingSource.value = undefined
}

function clearBinding() {
  clearPendingSource()
  cycleError.value = ''
  const bindings = { ...currentBindings.value }
  delete bindings[props.inputName]
  node.value.data!.input_bindings = bindings
}

function allNodeBindings(): Record<string, Record<string, string> | undefined> {
  const map: Record<string, Record<string, string> | undefined> = {}
  for (const entry of store.nodes) {
    const bindings = (entry.data?.input_bindings ?? {}) as Record<string, string>
    if (entry.id === props.nodeId) {
      const withoutCurrent = { ...bindings }
      delete withoutCurrent[props.inputName]
      map[entry.id] = withoutCurrent
    }
    else {
      map[entry.id] = bindings
    }
  }
  return map
}

function updateBinding(sourceId?: string, outputField?: string) {
  const currentSource = getBindingSource()
  const currentOutput = getBindingOutput()

  const sourceChanged = sourceId !== undefined && sourceId !== currentSource
  const newSource = sourceId ?? currentSource
  // Changing the source invalidates the previous output; re-resolve it below.
  let newOutput = outputField ?? (sourceChanged ? undefined : currentOutput)

  const bindings = { ...currentBindings.value }
  cycleError.value = ''

  if (newSource && !newOutput) {
    const sourceOption = bindingOptions.value.find(opt => opt.id === newSource)
    const match = sourceOption
      ? matchCompatibleOutput(sourceOption.node, node.value, props.inputName, sourceOption.outputs, scopeContext.value)
      : { kind: 'incompatible' as const }

    if (match.kind === 'matched') {
      newOutput = match.output
    }
    else {
      // Leave the binding blank rather than guessing; keep the source selected
      // so the user can pick an output right away.
      pendingSource.value = newSource
      delete bindings[props.inputName]
      node.value.data!.input_bindings = bindings
      return
    }
  }

  if (newSource && newOutput) {
    if (wouldCreateBindingCycle(newSource, props.nodeId, store.edges, allNodeBindings())) {
      pendingSource.value = newSource
      cycleError.value = t('bindings.cycleError')
      return
    }
    clearPendingSource()
    bindings[props.inputName] = `${newSource}.${newOutput}`
    node.value.data!.input_bindings = bindings
    store.ensureBindingEdge(newSource, props.nodeId)
    return
  }

  clearPendingSource()
  delete bindings[props.inputName]
  node.value.data!.input_bindings = bindings
}

function getInputWarning(): string | null {
  const binding = currentBindings.value[props.inputName]
  if (binding) {
    const parsed = splitReference(binding)
    if (!parsed)
      return null
    const [sourceId, outputField] = parsed
    const sourceNode = bindingOptions.value.find(opt => opt.id === sourceId)?.node
      ?? store.nodes.find(n => n.id === sourceId)
    if (!sourceNode)
      return null

    if (!arePortsCompatible(node.value, props.inputName, sourceNode, outputField, scopeContext.value)) {
      const { sourceSchema, targetSchema } = findPortMismatchSchemas(
        node.value,
        props.inputName,
        sourceNode,
        outputField,
        scopeContext.value,
      )
      const actualLabel = sourceSchema ? describeSchema(sourceSchema) : 'unknown'
      const expectedLabel = targetSchema ? describeSchema(targetSchema) : 'unknown'
      return `${t('bindings.typeMismatch')}: ${actualLabel} → ${expectedLabel}`
    }
    return null
  }

  const pending = pendingSource.value
  if (pending) {
    const sourceOption = bindingOptions.value.find(opt => opt.id === pending)
    const match = sourceOption
      ? matchCompatibleOutput(sourceOption.node, node.value, props.inputName, sourceOption.outputs, scopeContext.value)
      : { kind: 'incompatible' as const }
    if (match.kind === 'ambiguous')
      return t('bindings.ambiguousOutputs')
    if (match.kind === 'incompatible')
      return t('bindings.noCompatibleOutputs')
  }

  if (requiredInputs.value.has(props.inputName))
    return t('bindings.required')

  return null
}
</script>

<template>
  <div>
    <label class="text-xs font-semibold uppercase tracking-tight text-slate-500">
      {{ resolveInputLabel() }}
      <span v-if="requiredInputs.has(inputName)" class="text-warning">*</span>
    </label>

    <div class="grid grid-cols-2 gap-2 mt-1">
      <USelect
        :model-value="getSourceSelectValue()"
        :items="getSourceOptions()"
        value-key="value"
        label-key="label"
        :placeholder="t('bindings.selectSourceNode')"
        :disabled="disabled"
        @update:model-value="(value: string) => value === NONE_VALUE ? clearBinding() : updateBinding(value)"
      />

      <USelect
        :model-value="getBindingOutput()"
        :items="getOutputOptions()"
        value-key="value"
        label-key="label"
        :placeholder="t('bindings.selectOutput')"
        :disabled="disabled || !getBindingSource()"
        @update:model-value="(value: string) => value === NONE_VALUE ? clearBinding() : updateBinding(undefined, value)"
      />
    </div>

    <div v-if="cycleError || getInputWarning()" class="mt-1 flex items-center gap-1 text-xs text-warning">
      <Icon name="i-lucide-triangle-alert" class="size-3" />
      <span>{{ cycleError || getInputWarning() }}</span>
    </div>

    <p v-if="hasNoSourceOptions" class="mt-1 text-xs text-muted">
      {{ store.nodes.length <= 1 ? t('bindings.noSourceNodes') : t('bindings.noCompatibleSources') }}
    </p>

    <p v-if="inputHint" class="mt-1 text-xs text-muted">
      {{ inputHint }}
    </p>
  </div>
</template>
