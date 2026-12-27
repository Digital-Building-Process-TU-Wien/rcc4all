<script setup lang="ts">
import type { ReportHtmlLabels, ReportIssue } from '~/utils/check-report'
import { buildCheckReport, buildCheckReportHtml } from '~/utils/check-report'

interface Props {
  results: unknown
  showDeveloperData?: boolean
  reportFileName?: string | null
  meta?: Array<{ label: string, value: string }>
}

const props = withDefaults(defineProps<Props>(), {
  showDeveloperData: false,
  reportFileName: null,
  meta: () => [],
})

type SortKey
  = | 'elementName'
    | 'className'
    | 'storeyName'
    | 'referenceDisplay'
    | 'nodeLabel'
    | 'property'
    | 'condition'
    | 'actualValue'
    | 'expectedValue'
    | 'reason'

const JSON_EXTENSION_RE = /\.json$/i

const { t, te, locale } = useI18n()
const toast = useToast()

const report = computed(() => buildCheckReport(props.results))

const searchQuery = ref('')
const nodeFilter = ref('all')
const typeFilter = ref('all')
const storeyFilter = ref('all')
const sortKey = ref<SortKey>('elementName')
const sortDirection = ref<'asc' | 'desc'>('asc')

watch(report, () => {
  searchQuery.value = ''
  nodeFilter.value = 'all'
  typeFilter.value = 'all'
  storeyFilter.value = 'all'
  sortKey.value = 'elementName'
  sortDirection.value = 'asc'
})

function uniqueValues(values: Array<string | undefined>): string[] {
  return Array.from(new Set(values.map(value => value?.trim() ?? '').filter(Boolean)))
    .sort((a, b) => a.localeCompare(b, undefined, { numeric: true, sensitivity: 'base' }))
}

const nodeOptions = computed(() => [
  { label: t('report.filterRuleAll'), value: 'all' },
  ...uniqueValues(report.value.issues.map(issue => issue.nodeLabel)).map(value => ({ label: value, value })),
])

const typeOptions = computed(() => [
  { label: t('report.filterTypeAll'), value: 'all' },
  ...uniqueValues(report.value.issues.map(issue => issue.className)).map(value => ({ label: value, value })),
])

const storeyOptions = computed(() => [
  { label: t('report.filterStoreyAll'), value: 'all' },
  ...uniqueValues(report.value.issues.map(issue => issue.storeyName)).map(value => ({ label: value, value })),
])

const hasActiveFilters = computed(() =>
  Boolean(searchQuery.value.trim())
  || nodeFilter.value !== 'all'
  || typeFilter.value !== 'all'
  || storeyFilter.value !== 'all',
)

function clearFilters() {
  searchQuery.value = ''
  nodeFilter.value = 'all'
  typeFilter.value = 'all'
  storeyFilter.value = 'all'
}

function conditionText(condition: string): string {
  if (!condition)
    return ''
  const key = `node.loiCheck.condition.${condition}`
  return te(key) ? t(key) : condition
}

function reasonText(issue: ReportIssue): string {
  if (issue.reason === 'missing')
    return t('report.reasonMissing')
  if (issue.reason === 'empty')
    return t('report.reasonEmpty')
  return t('report.reasonMismatch')
}

function reasonColor(issue: ReportIssue): 'error' | 'warning' {
  return issue.reason === 'mismatch' ? 'error' : 'warning'
}

function actualText(issue: ReportIssue): string {
  if (issue.actualValue)
    return issue.actualValue
  if (issue.reason === 'missing')
    return t('report.reasonMissing')
  if (issue.reason === 'empty')
    return t('report.reasonEmpty')
  return '—'
}

function expectedText(issue: ReportIssue): string {
  return issue.expectedValue || '—'
}

function sortValue(issue: ReportIssue, key: SortKey): string {
  if (key === 'reason')
    return reasonText(issue)
  if (key === 'condition')
    return conditionText(issue.condition)
  if (key === 'actualValue')
    return actualText(issue)
  if (key === 'expectedValue')
    return expectedText(issue)
  return issue[key] || ''
}

function toggleSort(key: SortKey) {
  if (sortKey.value === key) {
    sortDirection.value = sortDirection.value === 'asc' ? 'desc' : 'asc'
    return
  }
  sortKey.value = key
  sortDirection.value = 'asc'
}

function sortIcon(key: SortKey): string {
  if (sortKey.value !== key)
    return 'i-lucide-chevrons-up-down'
  return sortDirection.value === 'asc' ? 'i-lucide-arrow-up' : 'i-lucide-arrow-down'
}

const filteredIssues = computed(() => {
  const query = searchQuery.value.trim().toLowerCase()
  const filtered = report.value.issues.filter((issue) => {
    if (nodeFilter.value !== 'all' && issue.nodeLabel !== nodeFilter.value)
      return false
    if (typeFilter.value !== 'all' && issue.className !== typeFilter.value)
      return false
    if (storeyFilter.value !== 'all' && issue.storeyName !== storeyFilter.value)
      return false
    if (!query)
      return true
    const haystack = [
      issue.elementName,
      issue.className,
      issue.storeyName,
      issue.reference,
      issue.referenceDisplay,
      issue.nodeLabel,
      issue.property,
      issue.propertyKey,
      issue.condition,
      conditionText(issue.condition),
      issue.actualValue,
      issue.expectedValue,
      reasonText(issue),
    ].join(' ').toLowerCase()
    return haystack.includes(query)
  })
  const direction = sortDirection.value === 'asc' ? 1 : -1
  return [...filtered].sort((a, b) =>
    sortValue(a, sortKey.value).localeCompare(sortValue(b, sortKey.value), undefined, {
      numeric: true,
      sensitivity: 'base',
    }) * direction,
  )
})

const conditionLabels = computed<Record<string, string>>(() => {
  const map: Record<string, string> = {}
  for (const issue of report.value.issues) {
    if (issue.condition && !(issue.condition in map))
      map[issue.condition] = conditionText(issue.condition)
  }
  return map
})

const htmlLabels = computed<ReportHtmlLabels>(() => ({
  title: t('report.title'),
  summary: t('report.htmlSummary'),
  generated: t('report.htmlGenerated'),
  checked: t('report.summaryChecked'),
  passed: t('report.passedElements'),
  failed: t('report.summaryFailed'),
  checks: t('report.summaryChecks'),
  checksPassed: t('report.htmlChecksPassed'),
  checksFailed: t('report.htmlChecksFailed'),
  passRate: t('report.htmlPassRate'),
  issues: t('report.issuesTitle'),
  noIssues: t('report.htmlNoIssues'),
  element: t('report.element'),
  type: t('report.type'),
  storey: t('report.storey'),
  reference: t('report.reference'),
  rule: t('report.rule'),
  condition: t('report.condition'),
  actual: t('report.actual'),
  expected: t('report.expected'),
  reason: t('report.reason'),
  reasonMissing: t('report.reasonMissing'),
  reasonEmpty: t('report.reasonEmpty'),
  reasonMismatch: t('report.reasonMismatch'),
  actualEmpty: t('report.htmlActualEmpty'),
  missing: t('report.htmlMissing'),
}))

function currentReportHtml(): string {
  return buildCheckReportHtml(report.value, {
    labels: htmlLabels.value,
    conditionLabels: conditionLabels.value,
    locale: locale.value,
    meta: props.meta,
  })
}

function reportBaseName(): string {
  const raw = (props.reportFileName ?? '').replace(JSON_EXTENSION_RE, '').trim()
  return raw || 'check-report'
}

function exportReport() {
  const html = currentReportHtml()
  const blob = new Blob([html], { type: 'text/html;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `${reportBaseName()}-report.html`
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
  toast.add({ title: t('report.exported'), color: 'success' })
}

function printReport() {
  const iframe = document.createElement('iframe')
  iframe.style.position = 'fixed'
  iframe.style.width = '0'
  iframe.style.height = '0'
  iframe.style.border = '0'
  iframe.setAttribute('aria-hidden', 'true')
  document.body.appendChild(iframe)
  const doc = iframe.contentWindow?.document
  if (!doc) {
    iframe.remove()
    return
  }
  doc.open()
  doc.write(currentReportHtml())
  doc.close()
  setTimeout(() => {
    iframe.contentWindow?.focus()
    iframe.contentWindow?.print()
  }, 50)
  setTimeout(() => iframe.remove(), 60_000)
}

async function copyReference(issue: ReportIssue) {
  const value = issue.reference || issue.referenceDisplay
  if (!value)
    return
  try {
    await navigator.clipboard.writeText(value)
    toast.add({ title: t('report.copied'), description: value, color: 'success' })
  }
  catch {
    toast.add({ title: t('report.copyFailed'), color: 'error' })
  }
}

function topicLabel(count: number): string {
  return t('report.topicCount', count)
}
</script>

<template>
  <div class="space-y-4">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div class="flex flex-wrap items-center gap-2">
        <UBadge v-if="report.summary.issuesCount === 0 && report.summary.elementsChecked > 0" color="success" variant="subtle">
          {{ t('report.noIssues') }}
        </UBadge>
        <UBadge v-if="report.summary.topicsWritten > 0" color="neutral" variant="outline">
          {{ topicLabel(report.summary.topicsWritten) }}
        </UBadge>
      </div>
      <div class="flex flex-wrap items-center gap-2">
        <UButton
          color="neutral"
          variant="outline"
          size="xs"
          icon="i-lucide-file-down"
          :label="t('report.exportReport')"
          @click="exportReport"
        />
        <UButton
          color="neutral"
          variant="outline"
          size="xs"
          icon="i-lucide-printer"
          :label="t('report.printReport')"
          @click="printReport"
        />
      </div>
    </div>

    <UAlert
      v-if="report.summary.elementsChecked === 0 && report.issues.length === 0"
      color="info"
      variant="subtle"
      icon="i-lucide-info"
      :title="t('report.noResults')"
    />

    <template v-else>
      <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <div class="rounded-lg border border-default bg-elevated/30 p-3">
          <p class="text-xs font-medium uppercase tracking-wide text-muted">
            {{ t('report.summaryChecked') }}
          </p>
          <p class="mt-1 text-2xl font-semibold text-highlighted">
            {{ report.summary.elementsChecked }}
          </p>
        </div>
        <div class="rounded-lg border border-default bg-elevated/30 p-3">
          <p class="text-xs font-medium uppercase tracking-wide text-muted">
            {{ t('report.passedElements') }}
          </p>
          <p class="mt-1 text-2xl font-semibold text-highlighted">
            {{ report.summary.elementsPassed }}
          </p>
        </div>
        <div class="rounded-lg border border-default bg-elevated/30 p-3">
          <p class="text-xs font-medium uppercase tracking-wide text-muted">
            {{ t('report.summaryFailed') }}
          </p>
          <p class="mt-1 text-2xl font-semibold" :class="report.summary.issuesCount > 0 ? 'text-error' : 'text-highlighted'">
            {{ report.summary.issuesCount }}
          </p>
        </div>
        <div class="rounded-lg border border-default bg-elevated/30 p-3">
          <p class="text-xs font-medium uppercase tracking-wide text-muted">
            {{ t('report.summaryChecks') }}
          </p>
          <p class="mt-1 text-2xl font-semibold text-highlighted">
            {{ report.summary.checksTotal }}
          </p>
          <p class="mt-0.5 text-xs text-muted">
            {{ t('report.htmlChecksPassed') }}: {{ report.summary.checksPassed }}
            · {{ t('report.htmlChecksFailed') }}: {{ report.summary.checksFailed }}
          </p>
        </div>
        <div class="rounded-lg border border-default bg-elevated/30 p-3">
          <p class="text-xs font-medium uppercase tracking-wide text-muted">
            {{ t('report.htmlPassRate') }}
          </p>
          <p class="mt-1 text-2xl font-semibold text-highlighted">
            {{ report.summary.passRate === null ? '—' : `${report.summary.passRate}%` }}
          </p>
        </div>
      </div>

      <div class="space-y-3">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h3 class="text-sm font-semibold text-highlighted">
            {{ t('report.issuesTitle') }}
            <span class="font-normal text-muted">({{ report.summary.issuesCount }})</span>
          </h3>
          <p v-if="filteredIssues.length !== report.issues.length" class="text-xs text-muted">
            {{ t('report.showingCount', { shown: filteredIssues.length, total: report.issues.length }) }}
          </p>
        </div>

        <div v-if="report.issues.length" class="flex flex-wrap items-end gap-2">
          <UInput
            v-model="searchQuery"
            icon="i-lucide-search"
            size="sm"
            :placeholder="t('report.searchPlaceholder')"
            :aria-label="t('report.searchPlaceholder')"
            class="w-60"
          />
          <USelect
            v-model="nodeFilter"
            :items="nodeOptions"
            value-key="value"
            label-key="label"
            size="sm"
            class="w-44"
          />
          <USelect
            v-model="typeFilter"
            :items="typeOptions"
            value-key="value"
            label-key="label"
            size="sm"
            class="w-40"
          />
          <USelect
            v-model="storeyFilter"
            :items="storeyOptions"
            value-key="value"
            label-key="label"
            size="sm"
            class="w-40"
          />
          <UButton
            v-if="hasActiveFilters"
            color="neutral"
            variant="ghost"
            size="sm"
            icon="i-lucide-x"
            :label="t('projects.clearFilters')"
            @click="clearFilters"
          />
        </div>

        <div v-if="!report.issues.length" class="rounded-lg border border-dashed border-default px-4 py-6 text-center text-sm text-muted">
          {{ t('report.noIssues') }}
        </div>
        <div v-else-if="!filteredIssues.length" class="rounded-lg border border-dashed border-default px-4 py-6 text-center text-sm text-muted">
          {{ t('library.noNodesMatch') }}
        </div>
        <div v-else class="overflow-x-auto rounded-lg border border-default">
          <table class="w-full border-collapse text-left text-xs">
            <thead class="bg-elevated text-muted">
              <tr>
                <th class="whitespace-nowrap border-b border-default px-3 py-2 font-semibold">
                  <button type="button" class="inline-flex items-center gap-1" :title="t('report.sortBy', { column: t('report.element') })" @click="toggleSort('elementName')">
                    {{ t('report.element') }}
                    <UIcon :name="sortIcon('elementName')" class="size-3" :class="sortKey === 'elementName' ? 'text-primary' : 'opacity-50'" />
                  </button>
                </th>
                <th class="whitespace-nowrap border-b border-default px-3 py-2 font-semibold">
                  <button type="button" class="inline-flex items-center gap-1" :title="t('report.sortBy', { column: t('report.type') })" @click="toggleSort('className')">
                    {{ t('report.type') }}
                    <UIcon :name="sortIcon('className')" class="size-3" :class="sortKey === 'className' ? 'text-primary' : 'opacity-50'" />
                  </button>
                </th>
                <th class="whitespace-nowrap border-b border-default px-3 py-2 font-semibold">
                  <button type="button" class="inline-flex items-center gap-1" :title="t('report.sortBy', { column: t('report.storey') })" @click="toggleSort('storeyName')">
                    {{ t('report.storey') }}
                    <UIcon :name="sortIcon('storeyName')" class="size-3" :class="sortKey === 'storeyName' ? 'text-primary' : 'opacity-50'" />
                  </button>
                </th>
                <th class="whitespace-nowrap border-b border-default px-3 py-2 font-semibold">
                  <button type="button" class="inline-flex items-center gap-1" :title="t('report.sortBy', { column: t('report.reference') })" @click="toggleSort('referenceDisplay')">
                    {{ t('report.reference') }}
                    <UIcon :name="sortIcon('referenceDisplay')" class="size-3" :class="sortKey === 'referenceDisplay' ? 'text-primary' : 'opacity-50'" />
                  </button>
                </th>
                <th class="whitespace-nowrap border-b border-default px-3 py-2 font-semibold">
                  <button type="button" class="inline-flex items-center gap-1" :title="t('report.sortBy', { column: t('report.rule') })" @click="toggleSort('property')">
                    {{ t('report.rule') }}
                    <UIcon :name="sortIcon('property')" class="size-3" :class="sortKey === 'property' ? 'text-primary' : 'opacity-50'" />
                  </button>
                </th>
                <th class="whitespace-nowrap border-b border-default px-3 py-2 font-semibold">
                  <button type="button" class="inline-flex items-center gap-1" :title="t('report.sortBy', { column: t('report.condition') })" @click="toggleSort('condition')">
                    {{ t('report.condition') }}
                    <UIcon :name="sortIcon('condition')" class="size-3" :class="sortKey === 'condition' ? 'text-primary' : 'opacity-50'" />
                  </button>
                </th>
                <th class="whitespace-nowrap border-b border-default px-3 py-2 font-semibold">
                  <button type="button" class="inline-flex items-center gap-1" :title="t('report.sortBy', { column: t('report.actual') })" @click="toggleSort('actualValue')">
                    {{ t('report.actual') }}
                    <UIcon :name="sortIcon('actualValue')" class="size-3" :class="sortKey === 'actualValue' ? 'text-primary' : 'opacity-50'" />
                  </button>
                </th>
                <th class="whitespace-nowrap border-b border-default px-3 py-2 font-semibold">
                  <button type="button" class="inline-flex items-center gap-1" :title="t('report.sortBy', { column: t('report.expected') })" @click="toggleSort('expectedValue')">
                    {{ t('report.expected') }}
                    <UIcon :name="sortIcon('expectedValue')" class="size-3" :class="sortKey === 'expectedValue' ? 'text-primary' : 'opacity-50'" />
                  </button>
                </th>
                <th class="whitespace-nowrap border-b border-default px-3 py-2 font-semibold">
                  <button type="button" class="inline-flex items-center gap-1" :title="t('report.sortBy', { column: t('report.reason') })" @click="toggleSort('reason')">
                    {{ t('report.reason') }}
                    <UIcon :name="sortIcon('reason')" class="size-3" :class="sortKey === 'reason' ? 'text-primary' : 'opacity-50'" />
                  </button>
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="issue in filteredIssues" :key="issue.id" class="border-b border-default last:border-b-0 hover:bg-elevated/40">
                <td class="max-w-56 px-3 py-2 align-top">
                  <span class="block break-words font-medium text-highlighted">{{ issue.elementName || '—' }}</span>
                </td>
                <td class="whitespace-nowrap px-3 py-2 align-top text-toned">
                  {{ issue.className || '—' }}
                </td>
                <td class="whitespace-nowrap px-3 py-2 align-top text-toned">
                  {{ issue.storeyName || '—' }}
                </td>
                <td class="whitespace-nowrap px-3 py-2 align-top">
                  <span class="inline-flex items-center gap-1 font-mono text-xs text-toned">
                    {{ issue.referenceDisplay || '—' }}
                    <UButton
                      v-if="issue.reference"
                      color="neutral"
                      variant="ghost"
                      size="xs"
                      icon="i-lucide-copy"
                      :title="t('report.copyReference')"
                      :aria-label="t('report.copyReference')"
                      @click="copyReference(issue)"
                    />
                  </span>
                </td>
                <td class="px-3 py-2 align-top">
                  <span v-if="issue.nodeLabel && issue.nodeLabel !== issue.property" class="block text-toned">{{ issue.nodeLabel }}</span>
                  <span v-if="issue.property" class="block break-words font-medium text-highlighted">{{ issue.property }}</span>
                  <span v-if="issue.propertyKey && issue.propertyKey !== issue.property" class="block break-all font-mono text-xs text-muted">{{ issue.propertyKey }}</span>
                </td>
                <td class="whitespace-nowrap px-3 py-2 align-top text-toned">
                  {{ conditionText(issue.condition) || '—' }}
                </td>
                <td class="max-w-48 px-3 py-2 align-top">
                  <span class="block break-words" :class="issue.actualValue ? 'text-highlighted' : 'italic text-muted'">
                    {{ actualText(issue) }}
                  </span>
                </td>
                <td class="max-w-48 px-3 py-2 align-top">
                  <span class="block break-words text-toned">{{ expectedText(issue) }}</span>
                </td>
                <td class="whitespace-nowrap px-3 py-2 align-top">
                  <UBadge :color="reasonColor(issue)" variant="subtle" size="xs">
                    {{ reasonText(issue) }}
                  </UBadge>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div v-if="report.artifacts.length" class="space-y-1 rounded-lg border border-default bg-elevated/30 p-3">
        <p class="text-xs font-medium uppercase tracking-wide text-muted">
          {{ t('report.artifact') }}
        </p>
        <div v-for="artifact in report.artifacts" :key="`${artifact.nodeId}:${artifact.outputPath}`" class="flex flex-wrap items-center gap-2 text-xs">
          <UIcon name="i-lucide-file-archive" class="size-3.5 text-primary" />
          <span class="font-medium text-highlighted">{{ artifact.label }}</span>
          <span v-if="artifact.outputPath" class="font-mono text-muted">{{ artifact.outputPath }}</span>
          <UBadge v-if="artifact.topicCount > 0" color="neutral" variant="outline" size="xs">
            {{ topicLabel(artifact.topicCount) }}
          </UBadge>
        </div>
      </div>
    </template>

    <details v-if="showDeveloperData" class="rounded-lg border border-default bg-default/50">
      <summary class="cursor-pointer px-3 py-2 text-xs font-medium text-muted">
        {{ t('report.developerData') }}
      </summary>
      <pre class="max-h-96 overflow-auto border-t border-default p-3 font-mono text-xs">{{ JSON.stringify(results, null, 2) }}</pre>
    </details>
  </div>
</template>
