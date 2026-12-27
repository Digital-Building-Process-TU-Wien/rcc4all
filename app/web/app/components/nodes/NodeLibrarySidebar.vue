<script setup lang="ts">
import type { AvailableNode, SupportedLocale } from '~/utils/nodes'
import { getAvailableNodes } from '~/utils/nodes'

interface Props {
  hasNodes: boolean
  hasMainModel: boolean
  nodeCount: number
  isRunning?: boolean
  insideSubworkflow?: boolean
  hasSubworkflowOutput?: boolean
  backTarget?: string
  backLabel?: string
}

const props = withDefaults(defineProps<Props>(), {
  isRunning: false,
  insideSubworkflow: false,
  hasSubworkflowOutput: false,
  backTarget: '/',
  backLabel: '',
})

const emit = defineEmits<{
  addNode: [node: AvailableNode]
  addInput: []
  addOutput: []
  runWorkflow: []
  clearCanvas: []
}>()

const canRun = computed(() => props.hasNodes && props.hasMainModel && !props.isRunning)

const { locale, t } = useI18n()

const availableNodes = computed(() => {
  const nodes = getAvailableNodes(locale.value as SupportedLocale)
  nodes.push({
    nodeName: 'JsonOutput',
    label: t('node.jsonOutput.title'),
    categories: ['Other'],
    description: t('node.jsonOutput.description'),
  })
  nodes.push({
    nodeName: 'subworkflow',
    label: t('node.subworkflow.title'),
    categories: ['Other'],
    description: t('node.subworkflow.description'),
  })
  return nodes
})

const viewMode = ref<'all' | 'categories'>('all')
const searchQuery = ref('')
const expandedCategories = ref<Set<string>>(new Set(['IFC', '3D operation', 'Demo', 'Filter', 'Other']))

function setViewMode(mode: 'all' | 'categories') {
  viewMode.value = mode
}

const filteredNodes = computed(() => {
  const query = searchQuery.value.trim().toLowerCase()
  if (!query)
    return availableNodes.value

  return availableNodes.value.filter(node =>
    node.label.toLowerCase().includes(query)
    || node.nodeName.toLowerCase().includes(query)
    || (node.description?.toLowerCase().includes(query) ?? false),
  )
})

const nodesByCategory = computed(() => {
  const query = searchQuery.value.trim().toLowerCase()
  const result: Record<string, AvailableNode[]> = {}
  const categoryLabels = new Map<string, string>()

  availableNodes.value.forEach((node) => {
    let nodeMatches = true
    if (query) {
      nodeMatches = node.label.toLowerCase().includes(query)
        || node.nodeName.toLowerCase().includes(query)
        || (node.description?.toLowerCase().includes(query) ?? false)
    }

    if (!nodeMatches)
      return

    const normalizedCategories = node.categories
      .map(cat => cat.trim())
      .filter(Boolean)

    if (normalizedCategories.length > 0) {
      normalizedCategories.forEach((cat) => {
        const key = cat.toLowerCase()
        const displayLabel = categoryLabels.get(key) ?? cat
        if (!categoryLabels.has(key))
          categoryLabels.set(key, displayLabel)

        let categoryMatches = true
        if (query) {
          categoryMatches = key.includes(query)
        }

        if (categoryMatches || nodeMatches) {
          if (!result[displayLabel])
            result[displayLabel] = []
          if (!result[displayLabel].some(n => n.nodeName === node.nodeName)) {
            result[displayLabel].push(node)
          }
        }
      })
    }
    else {
      if (!result.Other)
        result.Other = []
      result.Other.push(node)
    }
  })

  Object.values(result).forEach((nodes) => {
    nodes.sort((a, b) => a.label.localeCompare(b.label))
  })

  return result
})

const displayedCategories = computed(() => {
  return Object.keys(nodesByCategory.value).sort()
})

const displayedNodes = computed(() => {
  if (viewMode.value === 'all') {
    return filteredNodes.value
  }
  return Object.values(nodesByCategory.value).flat()
})

function toggleCategory(category: string) {
  if (expandedCategories.value.has(category)) {
    expandedCategories.value.delete(category)
  }
  else {
    expandedCategories.value.add(category)
  }
  expandedCategories.value = new Set(expandedCategories.value)
}

function isCategoryExpanded(category: string) {
  return expandedCategories.value.has(category)
}

const draggedNode = ref<AvailableNode | null>(null)

function handleDragStart(event: DragEvent, node: AvailableNode) {
  draggedNode.value = node
  event.dataTransfer?.setData('application/node', node.nodeName)
  event.dataTransfer!.effectAllowed = 'copy'
}

function handleDragEnd() {
  draggedNode.value = null
}

function handleAddNode(node: AvailableNode) {
  emit('addNode', node)
}
</script>

<template>
  <UDashboardSidebar class="flex min-h-0 border-r border-default bg-elevated/50" style="min-width: 20rem">
    <template #header>
      <div class="flex w-full items-center gap-2">
        <UButton
          :to="backTarget"
          color="neutral"
          variant="ghost"
          icon="i-lucide-arrow-left"
          :label="backLabel || t('library.backHome')"
          :title="backLabel || t('library.backHome')"
          class="min-w-0 justify-start"
        />
      </div>
    </template>

    <template #default>
      <div class="flex min-w-0 items-center gap-3">
        <div class="flex size-10 shrink-0 items-center justify-center rounded-lg bg-primary text-inverted">
          <Icon name="i-lucide-box" class="size-5" />
        </div>
        <p class="truncate text-sm font-semibold text-highlighted">
          {{ t('library.title') }}
        </p>
      </div>
      <div class="flex flex-col gap-2 px-3 pb-4">
        <div v-if="insideSubworkflow" class="flex flex-col gap-2 rounded-xl border border-default bg-default/80 p-3">
          <p class="text-xs font-semibold uppercase tracking-tight text-muted">
            {{ t('node.subworkflow.portsTitle') }}
          </p>
          <UButton
            icon="i-lucide-log-in"
            color="primary"
            variant="soft"
            block
            :label="t('node.subworkflow.addInput')"
            @click="emit('addInput')"
          />
          <UButton
            v-if="!hasSubworkflowOutput"
            icon="i-lucide-log-out"
            color="primary"
            variant="soft"
            block
            :label="t('node.subworkflow.addOutput')"
            @click="emit('addOutput')"
          />
          <p v-else class="text-xs text-muted">
            {{ t('node.subworkflow.singleOutputHint') }}
          </p>
        </div>

        <div class="rounded-xl border border-default bg-default/80 p-3">
          <p class="text-sm font-medium text-highlighted">
            {{ t('library.addAvailableNodes') }}
          </p>
          <p class="mt-1 text-xs text-muted">
            {{ t('library.chooseNodeType') }}
          </p>
        </div>

        <div class="flex items-center gap-2 rounded-lg border border-default bg-default/50 p-1">
          <UButton
            :variant="viewMode === 'all' ? 'soft' : 'ghost'"
            color="neutral"
            size="sm"
            :label="t('library.viewAll')"
            icon="i-lucide-list"
            class="flex-1"
            @click="setViewMode('all')"
          />
          <UButton
            :variant="viewMode === 'categories' ? 'soft' : 'ghost'"
            color="neutral"
            size="sm"
            :label="t('library.viewCategories')"
            icon="i-lucide-folder-tree"
            class="flex-1"
            @click="setViewMode('categories')"
          />
        </div>

        <UInput
          id="node-library-search"
          v-model="searchQuery"
          name="node-library-search"
          icon="i-lucide-search"
          :placeholder="t('library.filterNodes')"
          :aria-label="t('library.filterNodes')"
          size="sm"
          clearable
        />

        <template v-if="viewMode === 'all'">
          <NodePaletteItem
            v-for="node in displayedNodes"
            :key="node.nodeName"
            :node="node"
            :draggable="true"
            @drag-start="handleDragStart"
            @drag-end="handleDragEnd"
            @add="handleAddNode"
          />
          <div v-if="!displayedNodes.length" class="py-4 text-center text-sm text-muted">
            {{ t('library.noNodesMatch') }}
          </div>
        </template>

        <template v-else>
          <CategoryNodeList
            v-for="category in displayedCategories"
            :key="category"
            :category="category"
            :nodes="nodesByCategory[category] || []"
            :is-expanded="isCategoryExpanded(category)"
            :draggable="true"
            @toggle="toggleCategory"
            @add="handleAddNode"
            @drag-start="handleDragStart"
            @drag-end="handleDragEnd"
          />
          <div v-if="!displayedCategories.length" class="py-4 text-center text-sm text-muted">
            {{ t('library.noNodesMatch') }}
          </div>
        </template>
      </div>
    </template>

    <template #footer>
      <div class="flex flex-col gap-2 px-3 pb-4">
        <UButton
          :color="hasNodes && hasMainModel ? 'primary' : 'neutral'"
          :variant="hasNodes && hasMainModel ? 'solid' : 'outline'"
          icon="i-lucide-play"
          :label="isRunning ? t('library.running') : t('library.runWorkflow')"
          :disabled="!canRun"
          :title="hasMainModel ? undefined : t('library.runNeedsModel')"
          :class="!hasNodes || !hasMainModel ? 'bg-elevated! text-muted! opacity-100! ring-default!' : ''"
          block
          @click="emit('runWorkflow')"
        />
        <p v-if="!hasMainModel" class="flex items-start gap-1.5 text-xs text-muted">
          <Icon name="i-lucide-info" class="mt-0.5 size-3.5 shrink-0" />
          <span>{{ t('library.runNeedsModel') }}</span>
        </p>
        <UButton
          color="neutral"
          variant="outline"
          block
          icon="i-lucide-eraser"
          :label="t('library.clearCanvas')"
          :disabled="!hasNodes"
          :title="t('library.clearCanvas')"
          class="justify-start"
          @click="emit('clearCanvas')"
        />
      </div>
    </template>
  </UDashboardSidebar>
</template>
