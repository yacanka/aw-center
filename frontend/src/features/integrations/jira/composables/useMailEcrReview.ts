import { computed, ref, watch } from 'vue'
import { errorText } from '@/shared/api/errorLanguage'
import { useLatestRequest } from '@/shared/composables/useLatestRequest'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import {
  approveEcrWorkflow,
  createEcrWorkflow,
  preflightEcrWorkflow,
  rejectEcrWorkflow,
  type EcrSnapshot
} from '../api/ecrWorkflows'
import { useJiraStore } from '../stores/jira'
import { useEcrApproval } from './useEcrApproval'
import type { MailReview } from './useMailEcrDocuments'

export function reviewedChanges(review: MailReview): Partial<EcrSnapshot> {
  const values = review.values
  const keys = Object.keys(review.original) as (keyof EcrSnapshot)[]
  return Object.fromEntries(
    keys
      .filter((key) => values[key] !== review.original[key])
      .map((key) => [key, values[key].trim()])
  )
}

/** Keep the source immutable. Only the operator's explicitly reviewed changes travel with the plan. */
export function useMailEcrReview(file: File, review: MailReview, decided: () => void) {
  const jira = useJiraStore()
  const lifetime = useLatestRequest()
  const approval = useEcrApproval(() => reviewedChanges(review))
  const { approvalForm, approvalPayload, recordPreflight, preflightResult, preflightDirty } =
    approval
  approvalForm.project_key = review.projectKey
  approvalForm.extra_fields = review.fields
  watch(
    () => approvalForm.project_key,
    (value) => {
      review.projectKey = value
    }
  )
  const busy = ref(false)
  const error = ref<ErrorFeedback>('')
  const valid = computed(
    () =>
      review.projects.length > 0 &&
      review.projects.length <= 9 &&
      !!approvalForm.project_key.trim() &&
      !!review.values.title.trim() &&
      !!review.values.ecr_number.trim()
  )

  async function decide(action: 'approve' | 'reject' | 'check') {
    if (busy.value || (action !== 'reject' && !valid.value)) return
    busy.value = true
    error.value = ''
    const current = lifetime.begin()
    try {
      if (action === 'reject' && !review.projects.length && !review.workflow) {
        // No authorized scope was chosen, so there is no persisted record to reject.
        review.rejected = true
        decided()
        return
      }
      const projects = [...review.projects].sort()
      const workflow =
        review.workflow ??
        (await review.creation.run(
          JSON.stringify(projects),
          (key) => createEcrWorkflow(file, projects, key),
          file
        ))
      if (!current()) return
      review.workflow = workflow
      if (workflow.status !== 'review') {
        error.value = errorText(
          'This review has already changed. Check My ECR workflows before continuing.',
          'Bu inceleme güncellendi. Devam etmeden önce My ECR workflows ekranını kontrol edin.'
        )
        return
      }
      if (action === 'reject') {
        review.workflow = await rejectEcrWorkflow(workflow)
        review.rejected = true
      } else {
        const payload = approvalPayload()
        const fingerprint = JSON.stringify(payload)
        const firstCheck = !preflightResult.value
        const result = await preflightEcrWorkflow(workflow, payload)
        if (!current()) return
        recordPreflight(result, fingerprint)
        if (!result.ready || preflightDirty.value || action === 'check') return
        if (firstCheck && (result.effectivity_suggestion || result.warnings.length)) return
        review.workflow = await approveEcrWorkflow(workflow, payload)
      }
      if (current()) decided()
    } catch (cause) {
      if (!current()) return
      jira.invalidateIfSessionError(cause)
      error.value = formatApiErrorFeedback(cause)
    } finally {
      if (current()) busy.value = false
    }
  }

  return { ...approval, jira, busy, valid, error, decide }
}
