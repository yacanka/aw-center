import type { Job } from '@/features/jobs/api/jobs'

export function isMeetingMinutesJob(job: Job): boolean {
  return job.kind === 'jira.read_meeting_minutes'
}

/** Only a successful minutes import can serve as the source of a meeting task. */
export function supportsJiraIssueDraft(job: Job): boolean {
  return isMeetingMinutesJob(job) && job.status === 'succeeded'
}
