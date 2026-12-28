import { isJiraConnectionError, useJiraConnectionNavigation } from './useJiraConnectionNavigation'
import { errorText } from '@/shared/api/errorLanguage'
import { workbookIssues, type WorkbookIssues } from '../models/workbookIssues'
import { useIdempotentAction } from '@/shared/composables/useIdempotentAction'
import { computed, ref, shallowRef, watch } from 'vue'
import { jobFeedback } from '@/features/jobs/jobFeedback'
import { usePageJob } from '@/features/jobs/composables/usePageJob'
import { isActiveJobStatus, type Job } from '@/features/jobs/api/jobs'
import { resumeSubtaskJob } from '@/features/integrations/jira/api/jiraSubtasks'
import { errorFeedback, formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { messageContent } from '@/shared/services/notify'

type ProgressStatus = 'default' | 'success' | 'warning' | 'error'

/** Render durable job updates in the original generator's progress bar. */
export function useSubtaskProgress(queryKey: 'subtask_job' | 'excel_subtask_job') {
  const { job, active, errorMessage, setJob, openJobCenter } = usePageJob(queryKey)
  const submitting = ref(false)
  const connectionError = shallowRef<unknown>()
  const stoppedJob = computed(() => {
    const current = job.value
    return current?.kind === 'dcc.create_jira_subtasks' &&
      ['failed', 'reconciliation_required'].includes(current.status)
      ? current
      : undefined
  })
  const workbookProblem = ref<WorkbookIssues>()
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
      title: errorText(
        status[0].toUpperCase() + status.slice(1),
        { error: 'Hata', warning: 'Uyarı', success: 'Başarılı' }[status]
      ),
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
        content: errorText(
          'This is not a subtask job. Open the relevant job in Job Center.',
          'Bu bir alt görev işi değil. İş Merkezi’nden ilgili işi açın.'
        )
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
      if (status !== 'error') notify(status, errorFeedback(current.message, current.recovery_hint))
    }
  })

  async function reconnect(error: unknown) {
    if (!isJiraConnectionError(error)) return
    connectionError.value = error
    if ((await reconnectJira(error)) && connectionError.value === error)
      connectionError.value = undefined
  }

  const recovery = computed(() => {
    const error = connectionError.value
    if (error)
      return {
        message: formatApiErrorFeedback(error),
        actionLabel: errorText('Reconnect', 'Yeniden bağlan'),
        action: () => reconnect(error)
      }
    const previous = stoppedJob.value
    if (!previous || workbookProblem.value) return
    return {
      message: jobFeedback(previous),
      code: previous.error_code,
      jobId: previous.id,
      actionLabel: errorText('Resume previous batch', 'Önceki işleme devam et'),
      secondaryLabel: errorText('Open job', 'İşi aç'),
      action: () => {
        if (busy.value || stoppedJob.value?.id !== previous.id) return
        window.$dialog.warning({
          title: errorText('Resume previous batch', 'Önceki işleme devam et'),
          content: errorText(
            'Check the original rows in JIRA and create only missing subtasks? Current edits will stay out of this batch.',
            'JIRA’da önceki satırlar kontrol edilsin ve yalnızca eksik alt görevler oluşturulsun mu? Güncel düzenlemeleriniz bu işleme dahil edilmeyecek.'
          ),
          positiveText: errorText('Resume', 'Devam et'),
          negativeText: errorText('Cancel', 'İptal'),
          onPositiveClick: () => resume(previous)
        })
      }
    }
  })

  function resume(previous: Job) {
    if (stoppedJob.value?.id !== previous.id) return
    return enqueue((key) => resumeSubtaskJob(previous.id, key), `resume:${previous.id}`)
  }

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
    connectionError.value = undefined
    workbookProblem.value = undefined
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
      if (file) workbookProblem.value = workbookIssues(error)
      if (workbookProblem.value) {
        loadingBar.value.show = false
      } else if (isJiraConnectionError(error)) {
        loadingBar.value.show = false
        await reconnect(error)
      } else notify('error', formatApiErrorFeedback(error))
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
        title: errorText('Previous subtask batch', 'Önceki alt görevler'),
        content: resumable
          ? errorText(
              'The previous batch may have created subtasks. Resume checks its markers and uses the original rows, not your current edits. Creating a new batch uses the current form and may duplicate existing subtasks. Close this dialog to cancel.',
              'Bazı alt görevler oluşturulmuş olabilir. Devam ederseniz önceki satırlar kontrol edilir ve yalnızca eksikler oluşturulur. Yeni işlem güncel formu kullanır ve aynı görevleri tekrar oluşturabilir.'
            )
          : errorText(
              'The cancelled batch may have created subtasks. Creating a new batch uses the current form and may duplicate them. Close this dialog to cancel.',
              'İptal edilen işlemde bazı görevler oluşmuş olabilir. Yeni işlem aynı görevleri tekrar oluşturabilir.'
            ),
        positiveText: resumable
          ? errorText('Resume previous batch', 'Önceki işleme devam et')
          : errorText('Create new batch', 'Yeni işlem başlat'),
        negativeText: resumable
          ? errorText('Create new batch', 'Yeni işlem başlat')
          : errorText('Cancel', 'İptal'),
        onPositiveClick: resumable ? () => resume(previous) : create,
        onNegativeClick: resumable ? create : undefined
      })
      return
    }
    await create()
  }

  return { loadingBar, busy, submit, workbookProblem, recovery, openJobCenter }
}
