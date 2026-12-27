export type ReportIssueReason = 'missing' | 'empty' | 'mismatch'

export interface ReportIssue {
  id: string
  nodeId: string
  nodeLabel: string
  nodeType: string
  expressIds: string[]
  reference: string
  referenceDisplay: string
  className: string
  elementName: string
  storeyName: string
  propertyKey: string
  property: string
  condition: string
  actualValue: string
  expectedValue: string
  missing: boolean
  valueState: string | null
  reason: ReportIssueReason
}

export interface ReportArtifact {
  nodeId: string
  label: string
  type: string
  outputPath: string
  topicCount: number
  viewpointCount: number
}

export interface CheckReportSummary {
  elementsChecked: number
  elementsPassed: number
  elementsFailed: number
  checksTotal: number
  checksPassed: number
  checksFailed: number
  issuesCount: number
  passRate: number | null
  topicsWritten: number
}

export interface CheckReport {
  summary: CheckReportSummary
  issues: ReportIssue[]
  artifacts: ReportArtifact[]
}

export interface ReportHtmlLabels {
  title: string
  summary: string
  generated: string
  checked: string
  passed: string
  failed: string
  checks: string
  checksPassed: string
  checksFailed: string
  passRate: string
  issues: string
  noIssues: string
  element: string
  type: string
  storey: string
  reference: string
  rule: string
  condition: string
  actual: string
  expected: string
  reason: string
  reasonMissing: string
  reasonEmpty: string
  reasonMismatch: string
  actualEmpty: string
  missing: string
}

export interface ReportHtmlOptions {
  labels: ReportHtmlLabels
  conditionLabels?: Record<string, string>
  locale?: string
  generatedAt?: Date
  meta?: Array<{ label: string, value: string }>
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value)
}

function asString(value: unknown): string {
  if (typeof value === 'string')
    return value
  if (typeof value === 'number' || typeof value === 'boolean')
    return String(value)
  return ''
}

function normalizeResultsPayload(raw: unknown): Record<string, unknown> {
  if (!isRecord(raw))
    return {}
  const looksLikeResultWrapper = 'success' in raw
    || 'exitCode' in raw
    || 'parseError' in raw
    || 'resultsPath' in raw
    || 'stderr' in raw
  if (looksLikeResultWrapper && isRecord(raw.results))
    return raw.results
  return raw
}

const EXPR_REFERENCE_RE = /(?:^|:)expr:(\d+)$/
const GUID_REFERENCE_RE = /(?:^|:)guid:(.+)$/

export function formatReportReference(raw: string): string {
  const first = raw.split(',')[0]?.trim() ?? ''
  if (!first)
    return ''
  const exprMatch = EXPR_REFERENCE_RE.exec(first)
  if (exprMatch)
    return `#${exprMatch[1]}`
  const guidMatch = GUID_REFERENCE_RE.exec(first)
  if (guidMatch)
    return guidMatch[1] ?? first
  return first
}

function resolveReason(check: Record<string, unknown>, valueState: string | null): ReportIssueReason {
  if (valueState === 'missing')
    return 'missing'
  if (valueState === 'empty')
    return 'empty'
  const condition = asString(check.expected_value_condition)
  if ((condition === 'is_filled' || condition === 'is_present') && check.missing === true)
    return 'missing'
  if (check.missing === true)
    return 'missing'
  return 'mismatch'
}

function expectedValueText(check: Record<string, unknown>): string {
  const condition = asString(check.expected_value_condition)
  if (condition === 'between' || condition === 'outside') {
    const min = asString(check.expected_value_min)
    const max = asString(check.expected_value_max)
    if (min || max)
      return `${min || '—'} … ${max || '—'}`
  }
  return asString(check.expected_value)
}

export function buildCheckReport(rawResults: unknown): CheckReport {
  const results = normalizeResultsPayload(rawResults)
  const issues: ReportIssue[] = []
  const artifacts: ReportArtifact[] = []
  const seenArtifacts = new Set<string>()
  let elementsChecked = 0
  let elementsPassed = 0
  let elementsFailed = 0
  let checksTotal = 0
  let checksPassed = 0
  let checksFailed = 0

  for (const [nodeId, rawEntry] of Object.entries(results)) {
    if (!isRecord(rawEntry))
      continue
    const result = isRecord(rawEntry.result) ? rawEntry.result : rawEntry
    const nodeLabel = asString(rawEntry.label) || nodeId
    const nodeType = asString(rawEntry.type)

    if (Array.isArray(result.elements)) {
      for (const rawElement of result.elements) {
        if (!isRecord(rawElement))
          continue
        const expressIds = Array.isArray(rawElement.express_ids)
          ? rawElement.express_ids.map(item => asString(item)).filter(Boolean)
          : []
        const className = asString(rawElement.class_name)
        const elementName = asString(rawElement.element_name)
        const storeyName = asString(rawElement.storey_name)
        const reference = expressIds.join(', ')
        const referenceDisplay = formatReportReference(reference)
        const checks = Array.isArray(rawElement.checks)
          ? rawElement.checks.filter(isRecord)
          : []

        elementsChecked += 1
        const elementHasFailure = rawElement.failed === true || checks.some(check => check.passed !== true)
        if (elementHasFailure)
          elementsFailed += 1
        else
          elementsPassed += 1

        if (checks.length === 0) {
          if (rawElement.failed === true) {
            issues.push({
              id: `${nodeId}:${reference || elementsChecked}:missing-check`,
              nodeId,
              nodeLabel,
              nodeType,
              expressIds,
              reference,
              referenceDisplay,
              className,
              elementName,
              storeyName,
              propertyKey: '',
              property: '',
              condition: '',
              actualValue: '',
              expectedValue: '',
              missing: false,
              valueState: null,
              reason: 'mismatch',
            })
          }
          continue
        }

        checks.forEach((check, checkIndex) => {
          checksTotal += 1
          const passed = check.passed === true
          if (passed) {
            checksPassed += 1
            return
          }
          checksFailed += 1
          const condition = asString(check.expected_value_condition)
          const valueState = typeof check.value_state === 'string' ? check.value_state : null
          const actualValue = asString(check.actual_value)
          const property = asString(check.check_parameter) || asString(check.key)
          issues.push({
            id: `${nodeId}:${reference || elementsChecked}:${checkIndex}`,
            nodeId,
            nodeLabel,
            nodeType,
            expressIds,
            reference,
            referenceDisplay,
            className,
            elementName,
            storeyName,
            propertyKey: asString(check.key),
            property,
            condition,
            actualValue,
            expectedValue: expectedValueText(check),
            missing: check.missing === true,
            valueState,
            reason: resolveReason(check, valueState),
          })
        })
      }
    }

    const outputPath = asString(result.output_path)
    const topicCount = typeof result.topic_count === 'number' ? result.topic_count : 0
    if (nodeType === 'bcf_output' || topicCount > 0 || (outputPath.toLowerCase().endsWith('.bcf'))) {
      const artifactKey = `${nodeId}:${outputPath}`
      if (!seenArtifacts.has(artifactKey)) {
        seenArtifacts.add(artifactKey)
        artifacts.push({
          nodeId,
          label: nodeLabel,
          type: nodeType || 'bcf_output',
          outputPath,
          topicCount,
          viewpointCount: typeof result.viewpoint_count === 'number' ? result.viewpoint_count : 0,
        })
      }
    }
  }

  const passRate = checksTotal > 0 ? Math.round((checksPassed / checksTotal) * 100) : null
  return {
    summary: {
      elementsChecked,
      elementsPassed,
      elementsFailed,
      checksTotal,
      checksPassed,
      checksFailed,
      issuesCount: issues.length,
      passRate,
      topicsWritten: artifacts.reduce((sum, artifact) => sum + artifact.topicCount, 0),
    },
    issues,
    artifacts,
  }
}

function escapeHtml(value: string): string {
  return value
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll('\'', '&#39;')
}

function reasonLabel(reason: ReportIssueReason, labels: ReportHtmlLabels): string {
  if (reason === 'missing')
    return labels.reasonMissing
  if (reason === 'empty')
    return labels.reasonEmpty
  return labels.reasonMismatch
}

function displayCell(value: string, issue: ReportIssue, labels: ReportHtmlLabels, isActual = false): string {
  if (value)
    return escapeHtml(value)
  if (isActual && issue.reason === 'missing')
    return escapeHtml(labels.missing)
  if (isActual && issue.reason === 'empty')
    return escapeHtml(labels.actualEmpty)
  return '—'
}

export function buildCheckReportHtml(report: CheckReport, options: ReportHtmlOptions): string {
  const { labels } = options
  const generatedAt = options.generatedAt ?? new Date()
  const dateText = new Intl.DateTimeFormat(options.locale, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(generatedAt)
  const generatedText = labels.generated.replace('{date}', dateText)
  const passRateText = report.summary.passRate === null ? '—' : `${report.summary.passRate}%`
  const metaRows = (options.meta ?? [])
    .filter(item => item.value)
    .map(item => `<div><span class="meta-label">${escapeHtml(item.label)}:</span> ${escapeHtml(item.value)}</div>`)
    .join('')
  const metaBlock = metaRows ? `<div class="meta">${metaRows}</div>` : ''
  const conditionLabels = options.conditionLabels ?? {}

  const issueRows = report.issues.map((issue) => {
    const conditionText = issue.condition
      ? (conditionLabels[issue.condition] ?? issue.condition)
      : ''
    const ruleParts: string[] = []
    if (issue.nodeLabel && issue.nodeLabel !== issue.property)
      ruleParts.push(escapeHtml(issue.nodeLabel))
    if (issue.property)
      ruleParts.push(`<strong>${escapeHtml(issue.property)}</strong>`)
    if (issue.propertyKey && issue.propertyKey !== issue.property)
      ruleParts.push(`<span class="mono muted">${escapeHtml(issue.propertyKey)}</span>`)
    return `<tr>
      <td>${escapeHtml(issue.elementName || '—')}</td>
      <td>${escapeHtml(issue.className || '—')}</td>
      <td>${escapeHtml(issue.storeyName || '—')}</td>
      <td class="mono">${escapeHtml(issue.referenceDisplay || '—')}</td>
      <td>${ruleParts.join('<br>') || '—'}</td>
      <td>${escapeHtml(conditionText || '—')}</td>
      <td>${displayCell(issue.actualValue, issue, labels, true)}</td>
      <td>${displayCell(issue.expectedValue, issue, labels)}</td>
      <td>${escapeHtml(reasonLabel(issue.reason, labels))}</td>
    </tr>`
  }).join('')

  const issuesBlock = report.issues.length
    ? `<table>
        <thead>
          <tr>
            <th>${escapeHtml(labels.element)}</th>
            <th>${escapeHtml(labels.type)}</th>
            <th>${escapeHtml(labels.storey)}</th>
            <th>${escapeHtml(labels.reference)}</th>
            <th>${escapeHtml(labels.rule)}</th>
            <th>${escapeHtml(labels.condition)}</th>
            <th>${escapeHtml(labels.actual)}</th>
            <th>${escapeHtml(labels.expected)}</th>
            <th>${escapeHtml(labels.reason)}</th>
          </tr>
        </thead>
        <tbody>${issueRows}</tbody>
      </table>`
    : `<p class="empty">${escapeHtml(labels.noIssues)}</p>`

  return `<!DOCTYPE html>
<html lang="${escapeHtml(options.locale ?? 'en')}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${escapeHtml(labels.title)}</title>
<style>
  * { box-sizing: border-box; }
  body { font-family: system-ui, -apple-system, "Segoe UI", sans-serif; color: #0f172a; margin: 32px; line-height: 1.45; }
  h1 { font-size: 22px; margin: 0 0 4px; }
  h2 { font-size: 16px; margin: 28px 0 10px; }
  .generated, .muted, .meta-label { color: #64748b; }
  .generated { font-size: 12px; }
  .meta { margin-top: 12px; font-size: 12px; display: grid; gap: 2px; }
  .meta-label { font-weight: 600; }
  .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 10px; margin-top: 16px; }
  .kpi { border: 1px solid #e2e8f0; border-radius: 8px; padding: 10px 12px; }
  .kpi-label { font-size: 11px; text-transform: uppercase; letter-spacing: 0.04em; color: #64748b; }
  .kpi-value { font-size: 22px; font-weight: 700; margin-top: 2px; }
  .kpi-sub { font-size: 11px; color: #64748b; margin-top: 2px; }
  table { width: 100%; border-collapse: collapse; font-size: 12px; margin-top: 8px; }
  th { text-align: left; background: #f1f5f9; border-bottom: 2px solid #cbd5e1; padding: 7px 8px; font-size: 11px; text-transform: uppercase; letter-spacing: 0.03em; color: #475569; }
  td { border-bottom: 1px solid #e2e8f0; padding: 7px 8px; vertical-align: top; word-break: break-word; }
  tr:nth-child(even) td { background: #f8fafc; }
  .mono { font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 11px; }
  .empty { padding: 18px; border: 1px dashed #cbd5e1; border-radius: 8px; color: #475569; text-align: center; }
  @media print { body { margin: 12mm; } thead { display: table-header-group; } tr { break-inside: avoid; } }
</style>
</head>
<body>
  <header>
    <h1>${escapeHtml(labels.title)}</h1>
    <div class="generated">${escapeHtml(generatedText)}</div>
    ${metaBlock}
  </header>
  <section>
    <h2>${escapeHtml(labels.summary)}</h2>
    <div class="kpis">
      <div class="kpi"><div class="kpi-label">${escapeHtml(labels.checked)}</div><div class="kpi-value">${report.summary.elementsChecked}</div></div>
      <div class="kpi"><div class="kpi-label">${escapeHtml(labels.passed)}</div><div class="kpi-value">${report.summary.elementsPassed}</div></div>
      <div class="kpi"><div class="kpi-label">${escapeHtml(labels.failed)}</div><div class="kpi-value">${report.summary.issuesCount}</div></div>
      <div class="kpi"><div class="kpi-label">${escapeHtml(labels.checks)}</div><div class="kpi-value">${report.summary.checksTotal}</div><div class="kpi-sub">${escapeHtml(labels.checksPassed)}: ${report.summary.checksPassed} · ${escapeHtml(labels.checksFailed)}: ${report.summary.checksFailed}</div></div>
      <div class="kpi"><div class="kpi-label">${escapeHtml(labels.passRate)}</div><div class="kpi-value">${passRateText}</div></div>
    </div>
  </section>
  <section>
    <h2>${escapeHtml(labels.issues)} (${report.summary.issuesCount})</h2>
    ${issuesBlock}
  </section>
</body>
</html>
`
}
