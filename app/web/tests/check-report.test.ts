import type { ReportHtmlLabels } from '../app/utils/check-report'
import assert from 'node:assert/strict'
import { test } from 'node:test'
import {
  buildCheckReport,
  buildCheckReportHtml,
  formatReportReference,
} from '../app/utils/check-report'

const labels: ReportHtmlLabels = {
  title: 'Check result',
  summary: 'Summary',
  generated: 'Generated on {date}',
  checked: 'Elements checked',
  passed: 'Passed elements',
  failed: 'Issues',
  checks: 'Checks',
  checksPassed: 'Checks passed',
  checksFailed: 'Checks failed',
  passRate: 'Pass rate',
  issues: 'Issues',
  noIssues: 'No issues found.',
  element: 'Element',
  type: 'Type',
  storey: 'Storey',
  reference: 'GUID / Express ID',
  rule: 'Rule',
  condition: 'Condition',
  actual: 'Actual',
  expected: 'Expected',
  reason: 'Reason',
  reasonMissing: 'Property missing',
  reasonEmpty: 'Property is empty',
  reasonMismatch: 'Value does not match',
  actualEmpty: '(empty)',
  missing: '(missing)',
}

function sampleResults() {
  return {
    check: {
      label: 'FireRating',
      type: 'loi_check',
      result: {
        elements: [
          {
            express_ids: ['main:expr:101'],
            class_name: 'IfcWall',
            element_name: 'W-01 <script>alert(1)</script>',
            storey_name: 'EG',
            failed: true,
            checks: [
              {
                key: 'Pset_WallCommon.FireRating',
                check_parameter: 'FireRating',
                actual_value: '',
                expected_value: '',
                expected_value_condition: 'is_filled',
                passed: false,
                missing: false,
                value_state: 'empty',
              },
              {
                key: 'Pset_WallCommon.LoadBearing',
                check_parameter: 'LoadBearing',
                actual_value: 'true',
                expected_value: 'true',
                expected_value_condition: 'is_true',
                passed: true,
                missing: false,
                value_state: 'present',
              },
            ],
          },
          {
            express_ids: ['main:expr:202'],
            class_name: 'IfcWall',
            element_name: 'W-02',
            storey_name: 'OG',
            failed: false,
            checks: [
              {
                key: 'Pset_WallCommon.FireRating',
                check_parameter: 'FireRating',
                actual_value: 'F90',
                expected_value: '',
                expected_value_condition: 'is_filled',
                passed: true,
                missing: false,
                value_state: 'present',
              },
            ],
          },
        ],
      },
    },
    bcf: {
      label: 'BCF',
      type: 'bcf_output',
      result: {
        output_path: 'out/check-results.bcf',
        topic_count: 2,
        viewpoint_count: 1,
      },
    },
  }
}

test('formatReportReference shortens express IDs and GUID references', () => {
  assert.equal(formatReportReference('main:expr:12345'), '#12345')
  assert.equal(formatReportReference('main:guid:2O2Fr$t4X7Zf8NOew3FLOH'), '2O2Fr$t4X7Zf8NOew3FLOH')
  assert.equal(formatReportReference('plain-ref'), 'plain-ref')
  assert.equal(formatReportReference(''), '')
})

test('buildCheckReport summarizes elements, checks, issues, and BCF outputs', () => {
  const report = buildCheckReport(sampleResults())

  assert.equal(report.summary.elementsChecked, 2)
  assert.equal(report.summary.elementsPassed, 1)
  assert.equal(report.summary.elementsFailed, 1)
  assert.equal(report.summary.checksTotal, 3)
  assert.equal(report.summary.checksPassed, 2)
  assert.equal(report.summary.checksFailed, 1)
  assert.equal(report.summary.issuesCount, 1)
  assert.equal(report.summary.passRate, 67)
  assert.equal(report.summary.topicsWritten, 2)

  assert.equal(report.issues.length, 1)
  const issue = report.issues[0]!
  assert.equal(issue.nodeLabel, 'FireRating')
  assert.equal(issue.elementName, 'W-01 <script>alert(1)</script>')
  assert.equal(issue.storeyName, 'EG')
  assert.equal(issue.referenceDisplay, '#101')
  assert.equal(issue.property, 'FireRating')
  assert.equal(issue.condition, 'is_filled')
  assert.equal(issue.reason, 'empty')
  assert.equal(issue.valueState, 'empty')

  assert.equal(report.artifacts.length, 1)
  assert.equal(report.artifacts[0]?.topicCount, 2)
  assert.equal(report.artifacts[0]?.outputPath, 'out/check-results.bcf')
})

test('buildCheckReport accepts saved result wrappers and empty payloads', () => {
  const wrapped = buildCheckReport({ success: true, exitCode: 0, results: sampleResults() })
  assert.equal(wrapped.summary.issuesCount, 1)
  assert.equal(wrapped.summary.elementsChecked, 2)

  const empty = buildCheckReport(null)
  assert.equal(empty.summary.elementsChecked, 0)
  assert.equal(empty.summary.passRate, null)
  assert.deepEqual(empty.issues, [])
  assert.deepEqual(empty.artifacts, [])

  const unstructured = buildCheckReport({ csv: { label: 'CSV', type: 'csv_output', result: { rows: 3 } } })
  assert.equal(unstructured.summary.elementsChecked, 0)
})

test('buildCheckReportHtml produces an escaped printable report', () => {
  const report = buildCheckReport(sampleResults())
  const html = buildCheckReportHtml(report, {
    labels,
    conditionLabels: { is_filled: 'is filled' },
    locale: 'en',
    generatedAt: new Date('2026-12-27T10:30:00Z'),
    meta: [{ label: 'Project', value: 'Demo <Project>' }],
  })

  assert.match(html, /<title>Check result<\/title>/)
  assert.match(html, /W-01 &lt;script&gt;alert\(1\)&lt;\/script&gt;/)
  assert.doesNotMatch(html, /<script>alert\(1\)<\/script>/)
  assert.match(html, /Demo &lt;Project&gt;/)
  assert.match(html, /Property is empty/)
  assert.match(html, /is filled/)
})
