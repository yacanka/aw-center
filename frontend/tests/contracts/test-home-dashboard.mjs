import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import {
  integrationExceptions,
  recentSuccessfulJobs
} from '../../src/app/services/homeDashboard.ts'
import { buildWorkMetrics } from '../../src/features/jobs/jobMetrics.ts'

test('summarizes only active owner-scoped work states', () => {
  const metrics = buildWorkMetrics({
    available: true,
    active_workers: 1,
    counts: { awaiting_confirmation: 2, queued: 3, running: 4, cancel_requested: 1, failed: 9 }
  })

  assert.deepEqual(
    metrics.map(({ label, value, status }) => [label, value, status]),
    [
      ['Waiting for review', 2, 'awaiting_confirmation'],
      ['Queued', 3, 'queued'],
      ['In progress', 5, 'running,cancel_requested']
    ]
  )
})

test('selects bounded successful activity without exposing failed jobs', () => {
  const jobs = [
    { id: 'failed', status: 'failed' },
    { id: 'newest', status: 'succeeded' },
    { id: 'older', status: 'succeeded' }
  ]

  assert.deepEqual(
    recentSuccessfulJobs(jobs, 1).map(({ id }) => id),
    ['newest']
  )
})

test('keeps only configuration and live-health integration exceptions', () => {
  const integrations = [
    { id: 'ready', status: 'ready', health: { status: 'available' } },
    { id: 'config', status: 'attention' },
    { id: 'degraded', status: 'ready', health: { status: 'degraded' } },
    { id: 'checking', status: 'ready', health: { status: 'checking' } }
  ]

  assert.deepEqual(
    integrationExceptions(integrations).map(({ id }) => id),
    ['config', 'degraded']
  )
})

test('home retains attention and opens recent activity on demand, with work counts in My Jobs', async () => {
  const [home, mainView, commandPalette, jobs, jobCenter] = await Promise.all([
    readFile(new URL('../../src/app/pages/Home.vue', import.meta.url), 'utf8'),
    readFile(new URL('../../src/app/layouts/ProtectedLayout.vue', import.meta.url), 'utf8'),
    readFile(
      new URL('../../src/app/components/navigation/CommandPalette.vue', import.meta.url),
      'utf8'
    ),
    readFile(new URL('../../src/app/components/home/JobOverview.vue', import.meta.url), 'utf8'),
    readFile(new URL('../../src/features/jobs/pages/JobCenter.vue', import.meta.url), 'utf8')
  ])

  assert.match(home, /<ActionCenter/)
  assert.doesNotMatch(home, /QuickAccess|IntegrationExceptions|Work overview/)
  assert.match(home, /<n-drawer[^>]*placement="right"[\s\S]*<JobOverview/)
  assert.match(mainView, /provide\(MAIN_MENU_OPTIONS_KEY, menuOptions\)/)
  assert.match(commandPalette, /watch\(\s*\(\) => menuKey\(route\),\s*rememberVisitedCommand/)
  assert.match(jobs, /fetchJobs\(1, 4, \{ status: 'succeeded', ordering: '-completed_at' \}\)/)
  assert.doesNotMatch(jobs, /fetchJobSystemStatus/)
  assert.match(jobCenter, /buildWorkMetrics\(systemStatus\.value\)/)
})
