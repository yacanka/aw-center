import type { Job } from '@/features/jobs/api/jobs'

export function isMeetingMinutesJob(job: Job): boolean {
  return job.kind === 'jira.read_meeting_minutes'
}

/** Only a successful minutes import can serve as the source of a meeting task. */
export function supportsJiraIssueDraft(job: Job): boolean {
  return isMeetingMinutesJob(job) && job.status === 'succeeded'
}

/** A transport failure can occur after AW Center has recorded the operation. */
export function minutesOutcomeUnknown(cause: unknown): boolean {
  const { code, response } = (cause ?? {}) as { code?: string; response?: { status?: number } }
  if (code === 'ERR_CANCELED') return false
  return !response?.status || response.status === 408 || response.status >= 500
}
