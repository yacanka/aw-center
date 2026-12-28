import type { IntegrationItem } from '@/features/integrations/api/integrationHub'
import type { Job } from '@/features/jobs/api/jobs'

/** Select the newest successful owner-scoped jobs for recent activity. */
export function recentSuccessfulJobs(jobs: Job[], limit = 4): Job[] {
  return jobs.filter((job) => job.status === 'succeeded').slice(0, Math.max(0, limit))
}

/** Return only configuration or live-health integration exceptions. */
export function integrationExceptions(integrations: IntegrationItem[]): IntegrationItem[] {
  return integrations.filter((item) => {
    const health = item.health?.status
    return item.status === 'attention' || health === 'degraded' || health === 'unavailable'
  })
}
