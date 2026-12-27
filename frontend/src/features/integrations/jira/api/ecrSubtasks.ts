import { apiClient } from '@/shared/api/http'
import type { Job, JobStatus } from '@/features/jobs/api/jobs'
import type { IJiraField } from '../models/jira'
import type { JiraSubtaskItem } from './jiraSubtasks'

type EcrSubtaskPlan = { fields: IJiraField[] } | { job_id: string; status: JobStatus }

const url = (workflowId: string) => `workflows/ecr/${workflowId}/subtasks/`

/** A published parent has either editable fields or an existing immutable batch. */
export async function fetchEcrSubtasks(workflowId: string) {
  return (await apiClient.get<EcrSubtaskPlan>(url(workflowId))).data
}

/** The server derives both the parent issue and the operation key from the workflow. */
export async function publishEcrSubtasks(workflowId: string, items: JiraSubtaskItem[]) {
  return (await apiClient.post<Job>(url(workflowId), { items })).data
}
