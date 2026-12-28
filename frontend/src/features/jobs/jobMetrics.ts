import type { JobSystemStatus } from './api/jobs'

/** Each owner-scoped count links to the statuses included in its total. */
export function buildWorkMetrics(systemStatus: JobSystemStatus | null) {
  const counts = systemStatus?.counts ?? {}
  return [
    {
      label: 'Waiting for review',
      status: 'awaiting_confirmation',
      value: counts.awaiting_confirmation ?? 0
    },
    { label: 'Queued', status: 'queued', value: counts.queued ?? 0 },
    {
      label: 'In progress',
      status: 'running,cancel_requested',
      value: (counts.running ?? 0) + (counts.cancel_requested ?? 0)
    }
  ] as const
}
