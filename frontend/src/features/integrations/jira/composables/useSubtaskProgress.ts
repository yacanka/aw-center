import { useJiraConnectionNavigation } from './useJiraConnectionNavigation'
import { useIdempotentAction } from '@/shared/composables/useIdempotentAction'
import { computed, ref, watch } from 'vue'
import { usePageJob } from '@/features/jobs/composables/usePageJob'
import { isActiveJobStatus, type Job } from '@/features/jobs/api/jobs'
import { resumeSubtaskJob } from '@/features/integrations/jira/api/jiraSubtasks'
import { errorFeedback, formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { messageContent } from '@/shared/services/notify'

type ProgressStatus = 'default' | 'success' | 'warning' | 'error'

/** Render durable job updates in the original generator's progress bar. */
export function useSubtaskProgress(queryKey: 'subtask_job' | 'excel_subtask_job') {
  const { job, active, errorMessage, setJob } = usePageJob(queryKey)
  const submitting = ref(false)
  const { reconnectJira } = useJiraConnectionNavigation()
  const loadingBar = ref({
    show: false,
    status: 'success' as ProgressStatus,
    percentage: 0,
    content: ''
  })
  const busy = computed(() => submitting.value || active.value)
  let notifiedResult = ''
  const submission = useIdempotentAction()

  function notify(status: Exclude<ProgressStatus, 'default'>, description: ErrorFeedback): void {
    window.$notification[status]({
      title: status[0].toUpperCase() + status.slice(1),
      description: messageContent(description),
      duration: typeof description === 'string' ? 3000 : 0
    })
  }

  watch(job, (current) => {
    if (!current) return
    if (current.kind !== 'dcc.create_jira_subtasks') {
      loadingBar.value = {
        show: true,
        status: 'error',
        percentage: 0,
        content: 'This is not a subtask job.'
      }
      return
    }
    const status: ProgressStatus = isActiveJobStatus(current.status)
      ? 'default'
      : current.status === 'succeeded'
        ? 'success'
        : current.status === 'cancelled'
          ? 'warning'
          : 'error'
    loadingBar.value = {
      show: true,
      status,
      percentage: status === 'success' ? 100 : current.progress,
      content: status === 'default' ? current.message : ''
    }
    const result = `${current.id}:${current.status}`
    if (status !== 'default' && notifiedResult !== result) {
      notifiedResult = result
      notify(status, errorFeedback(current.message, current.recovery_hint))
    }
  })

  watch(errorMessage, (message) => {
    if (!message) return
    loadingBar.value.status = 'error'
    loadingBar.value.content = typeof message === 'string' ? message : message.detail
    notify('error', message)
  })

  async function enqueue(
    action: (idempotencyKey: string) => Promise<Job>,
    fingerprint: string,
    file?: File
  ): Promise<void> {
    if (busy.value) return
    submitting.value = true
    loadingBar.value = {
      show: true,
      status: 'default',
      percentage: 0,
      content: 'Preparing subtask creation...'
    }
    try {
      const accepted = await submission.run(fingerprint, action, file)
      setJob(accepted)
    } catch (error) {
      loadingBar.value.status = 'error'
      loadingBar.value.content = ''
      notify('error', formatApiErrorFeedback(error))
      void reconnectJira(error)
    } finally {
      submitting.value = false
    }
  }

  async function submit(
    action: (idempotencyKey: string) => Promise<Job>,
    fingerprint: string,
    file?: File
  ): Promise<void> {
    if (busy.value) return
    const create = () => enqueue(action, `create:${fingerprint}`, file)
    const previous = job.value
    if (
      previous?.kind === 'dcc.create_jira_subtasks' &&
      ['failed', 'reconciliation_required', 'cancelled'].includes(previous.status)
    ) {
      const resumable = previous.status !== 'cancelled'
      window.$dialog.warning({
        title: 'Previous subtask batch',
        content: resumable
          ? 'The previous batch may have created subtasks. Resume checks its markers and uses the original rows, not your current edits. Creating a new batch uses the current form and may duplicate existing subtasks. Close this dialog to cancel.'
          : 'The cancelled batch may have created subtasks. Creating a new batch uses the current form and may duplicate them. Close this dialog to cancel.',
        positiveText: resumable ? 'Resume previous batch' : 'Create new batch',
        negativeText: resumable ? 'Create new batch' : 'Cancel',
        onPositiveClick: resumable
          ? () => enqueue((key) => resumeSubtaskJob(previous.id, key), `resume:${previous.id}`)
          : create,
        onNegativeClick: resumable ? create : undefined
      })
      return
    }
    await create()
  }

  return { loadingBar, busy, submit }
}
