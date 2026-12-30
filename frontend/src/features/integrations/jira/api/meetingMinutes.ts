import { apiClient } from '@/shared/api/http'
import { fetchJobs, type Job, type JobStatus } from '@/features/jobs/api/jobs'
import { isMeetingMinutesJob } from '../models/meetingMinutes'
import type { IJiraField } from '../models/jira'
import type { JiraSubtaskItem } from './jiraSubtasks'

export interface MinutesAction {
  no: string
  action_item: string
  assignee: string
  responsible: string
  due_date: string
}

export async function readMeetingMinutes(
  file: File,
  reference: string,
  project: string
): Promise<Job> {
  const data = new FormData()
  data.append('project_slugs', project)
  data.append('file', file)
  return (
    await apiClient.post<Job>('integrations/jira/meeting-minutes/jobs/', data, {
      headers: { 'X-Request-ID': reference }
    })
  ).data
}

/** A duplicate upload can point to an older job. Never infer identity from the file name. */
export async function findMeetingImport(reference: string) {
  const page = await fetchJobs(1, 2, { kind: 'jira.read_meeting_minutes', reference })
  const candidate = page.results[0]
  return page.count === 1 &&
    candidate &&
    candidate.request_id === reference &&
    isMeetingMinutesJob(candidate)
    ? candidate
    : undefined
}

const actionsPath = (draftId: string) => `integrations/jira/meeting-minutes/${draftId}/actions/`

export async function fetchMeetingActions(draftId: string, signal?: AbortSignal) {
  return (
    await apiClient.get<
      { job_id: string; status: JobStatus } | { actions: MinutesAction[]; fields: IJiraField[] }
    >(actionsPath(draftId), { signal })
  ).data
}

export async function publishMeetingActions(draftId: string, items: JiraSubtaskItem[]) {
  return (await apiClient.post<Job>(actionsPath(draftId), { items })).data
}
