import { computed, reactive, ref } from 'vue'
import type { EcrWorkflow, EcrSubtask, EcrApprovalInput, EcrSnapshot } from '../api/ecrWorkflows'
import type { JiraIssueDraftPreflight } from '../api/jiraIssueDrafts'
import type { JiraFieldValue } from '../models/jira'

/** Bind the readiness check to the exact normalized draft that was submitted. */
export function useEcrApproval(corrections?: () => Partial<EcrSnapshot>) {
  const preflightResult = ref<JiraIssueDraftPreflight | null>(null)
  const preflightFingerprint = ref('')
  const maxSubtasks = 20
  const approvalForm = reactive({
    project_key: '',
    extra_fields: {} as Record<string, JiraFieldValue>,
    subtasks: [] as EcrSubtask[]
  })

  const readyForApproval = computed(
    () =>
      Boolean(approvalForm.project_key.trim()) &&
      approvalForm.subtasks.every((subtask) => Boolean(subtask.summary.trim())) &&
      Boolean(preflightResult.value?.ready) &&
      !preflightDirty.value
  )
  const preflightDirty = computed(
    () => Boolean(preflightResult.value) && preflightFingerprint.value !== approvalFingerprint()
  )
  const loadedApprovalFingerprint = ref('')

  const approvalDirty = computed(() => approvalFingerprint() !== loadedApprovalFingerprint.value)

  function loadApproval(workflow: EcrWorkflow) {
    approvalForm.project_key = workflow.approval.project_key
    approvalForm.extra_fields = { ...workflow.approval.extra_fields }
    approvalForm.subtasks = workflow.approval.subtasks.map((subtask) => ({ ...subtask }))
    loadedApprovalFingerprint.value = approvalFingerprint()
    preflightResult.value = null
    preflightFingerprint.value = ''
  }

  function addSubtask(): void {
    if (approvalForm.subtasks.length >= maxSubtasks) return
    approvalForm.subtasks.push(emptySubtask())
  }

  function removeSubtask(index: number): void {
    approvalForm.subtasks.splice(index, 1)
  }

  function updateEcrField(identifier: string, value: JiraFieldValue): void {
    if (value === null || value === '' || (Array.isArray(value) && !value.length)) {
      delete approvalForm.extra_fields[identifier]
    } else {
      approvalForm.extra_fields[identifier] = value
    }
  }

  function approvalPayload(): EcrApprovalInput {
    return {
      ...(corrections && { corrections: corrections() }),
      project_key: approvalForm.project_key.trim(),
      extra_fields: { ...approvalForm.extra_fields },
      subtasks: approvalForm.subtasks.map(normalizeSubtask)
    }
  }

  function approvalFingerprint(): string {
    return JSON.stringify(approvalPayload())
  }

  function recordPreflight(result: JiraIssueDraftPreflight, fingerprint: string) {
    preflightResult.value = result
    preflightFingerprint.value = fingerprint
  }

  return {
    approvalForm,
    maxSubtasks,
    addSubtask,
    removeSubtask,
    updateEcrField,
    approvalDirty,
    readyForApproval,
    preflightDirty,
    preflightResult,
    loadApproval,
    approvalPayload,
    recordPreflight
  }
}

function normalizeSubtask(subtask: EcrSubtask): EcrSubtask {
  return {
    summary: subtask.summary.trim(),
    description: subtask.description.trim(),
    assignee: subtask.assignee.trim(),
    priority: subtask.priority.trim(),
    due_date: subtask.due_date?.trim() || null
  }
}

function emptySubtask(): EcrSubtask {
  return { summary: '', description: '', assignee: '', priority: '', due_date: null }
}
