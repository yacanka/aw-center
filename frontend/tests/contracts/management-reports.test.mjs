import assert from 'node:assert/strict'
import { test } from 'vitest'
import {
  normalizeReportScope,
  formatReportDelta,
  compatibleBaselines,
  createReportRequestGuard
} from '../../src/features/management-reports/services/managementReportHelpers.ts'

test('requires one authorized project without merging scopes', () => {
  assert.equal(normalizeReportScope('hys', ['ozgur', 'hys']), 'hys')
  assert.throws(() => normalizeReportScope(['hys', 'ozgur'], ['ozgur', 'hys']), /Select/)
  assert.throws(() => normalizeReportScope('unknown', ['ozgur']), /authorized/)
  assert.throws(() => normalizeReportScope(null, ['ozgur']), /Select/)
})

test('keeps missing baseline distinct from a zero net change and labels percentage points', () => {
  assert.equal(formatReportDelta(null), '—')
  assert.equal(formatReportDelta(0), '0')
  assert.equal(formatReportDelta(3), '+3')
  assert.equal(formatReportDelta(-1.2, true), '-1.2 pp')
})

test('offers only older identical-scope/schema snapshots for explicit baseline', () => {
  const current = {
    id: 'current',
    captured_at: '2026-10-27T12:00:00Z',
    schema_version: 1,
    project_slugs: ['hys']
  }
  const baseline = {
    id: 'old',
    captured_at: '2026-10-20T12:00:00Z',
    schema_version: 1,
    project_slugs: ['hys']
  }
  assert.deepEqual(
    compatibleBaselines(
      [
        baseline,
        current,
        { ...baseline, id: 'scope', project_slugs: ['ozgur'] },
        { ...baseline, id: 'multi', project_slugs: ['hys', 'ozgur'] },
        { ...baseline, id: 'schema', schema_version: 2 }
      ],
      current
    ),
    [baseline]
  )
})

test('invalidates slow scope/report responses and aborts superseded requests', () => {
  const guard = createReportRequestGuard()
  const first = guard.begin()
  const second = guard.begin()
  assert.equal(first.signal.aborted, true)
  assert.equal(first.isCurrent(), false)
  assert.equal(second.isCurrent(), true)
  guard.cancel()
  assert.equal(second.signal.aborted, true)
  assert.equal(second.isCurrent(), false)
})

test('report transport submits only editable fields and downloads a saved UUID with baseline', async () => {
  const { default: axiosLib } = await import('axios')
  const { apiClient: axios } = await import('../../src/shared/api/http.ts')
  const api = await import('../../src/features/management-reports/api/managementReports.ts')
  const originalGet = axios.get
  const originalPost = axios.post
  const calls = []
  const controller = new AbortController()
  axios.get = async (...args) => {
    calls.push(['get', ...args])
    return { data: args[0].endsWith('options/') ? { projects: [] } : new Blob(['pdf']) }
  }
  axios.post = async (...args) => {
    calls.push(['post', ...args])
    return { data: { report: { id: 'saved' } } }
  }
  try {
    assert.deepEqual(await api.fetchReportOptions(controller.signal), [])
    await api.captureReport('ozgur', 'Weekly', 'Context', controller.signal, 'one-capture')
    await api.downloadReportPdf('saved/uuid', 'baseline', controller.signal)
    assert.deepEqual(calls[1], [
      'post',
      '/api/management-reports/reports/',
      { project_slugs: ['ozgur'], title: 'Weekly', management_note: 'Context' },
      { signal: controller.signal, headers: { 'Idempotency-Key': 'one-capture' } }
    ])
    assert.deepEqual(calls[2], [
      'get',
      '/api/management-reports/reports/saved%2Fuuid/pdf/',
      {
        params: { baseline: 'baseline', risk: [] },
        paramsSerializer: { indexes: null },
        responseType: 'blob',
        signal: controller.signal
      }
    ])
  } finally {
    axios.get = originalGet
    axios.post = originalPost
  }
})

test('a late network completion cannot replace the report for the new scope', async () => {
  const guard = createReportRequestGuard()
  let rendered = null
  let finishOld
  const oldResponse = new Promise((resolve) => {
    finishOld = resolve
  })
  const first = guard.begin()
  const firstRender = oldResponse.then((value) => {
    if (first.isCurrent()) rendered = value
  })
  const second = guard.begin()
  if (second.isCurrent()) rendered = { project: 'hys', savedId: 'new-report' }
  finishOld({ project: 'ozgur', savedId: 'old-report' })
  await firstRender
  assert.deepEqual(rendered, { project: 'hys', savedId: 'new-report' })
})

test('PDF JSON Blob failures preserve the API error contract and diagnostic reference', async () => {
  const { default: axiosLib } = await import('axios')
  const { apiClient: axios } = await import('../../src/shared/api/http.ts')
  const { downloadReportPdf } =
    await import('../../src/features/management-reports/api/managementReports.ts')
  const { formatApiError, getApiErrorCode } = await import('../../src/shared/api/apiError.ts')
  const payload = {
    detail: 'Project access was revoked.',
    code: 'permission_denied',
    request_id: 'report-request-42'
  }
  const failure = new axiosLib.AxiosError('Request failed with status code 403')
  failure.response = {
    status: 403,
    data: new Blob([JSON.stringify(payload)], { type: 'application/json' })
  }
  const originalGet = axios.get
  axios.get = async () => {
    throw failure
  }
  try {
    await assert.rejects(downloadReportPdf('saved'), (error) => {
      assert.equal(error, failure)
      assert.equal(error.response.status, 403)
      assert.deepEqual(error.response.data, payload)
      assert.equal(getApiErrorCode(error), 'permission_denied')
      assert.equal(formatApiError(error), 'Project access was revoked.')
      return true
    })
  } finally {
    axios.get = originalGet
  }
})

test('non-JSON PDF errors retain their status and explain the gateway failure safely', async () => {
  const { default: axiosLib } = await import('axios')
  const { apiClient: axios } = await import('../../src/shared/api/http.ts')
  const { downloadReportPdf } =
    await import('../../src/features/management-reports/api/managementReports.ts')
  const { formatApiError } = await import('../../src/shared/api/apiError.ts')
  const failure = new axiosLib.AxiosError('Request failed with status code 502')
  const body = new Blob(['<html>upstream failure</html>'], { type: 'text/html' })
  failure.response = { status: 502, data: body }
  const originalGet = axios.get
  axios.get = async () => {
    throw failure
  }
  try {
    await assert.rejects(downloadReportPdf('saved'), (error) => {
      assert.equal(error, failure)
      assert.equal(error.response.data, body)
      assert.match(formatApiError(error), /gateway/i)
      assert.doesNotMatch(formatApiError(error), /upstream failure|html/)
      return true
    })
  } finally {
    axios.get = originalGet
  }
})
