import type { JobSystemStatus } from './api/jobs'

/** Each owner-scoped count links to the statuses included in its total. */
export function buildWorkMetrics(systemStatus: JobSystemStatus | null) {
  const counts = systemStatus?.counts ?? {}
  return [
    { label: 'All', turkishLabel: 'Tümü', status: 'all' },
    {
      label: 'Needs attention',
      turkishLabel: 'Müdahale bekliyor',
      status: 'attention',
      value: systemStatus?.attention_count,
      badge: 'warning'
    },
    {
      label: 'In progress',
      turkishLabel: 'Devam ediyor',
      status: 'running,cancel_requested',
      value: (counts.running ?? 0) + (counts.cancel_requested ?? 0),
      badge: 'info'
    },
    {
      label: 'Completed',
      turkishLabel: 'Tamamlandı',
      status: 'succeeded',
      value: counts.succeeded ?? 0,
      badge: 'success'
    }
  ] as const
}
