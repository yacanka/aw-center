import { computed, ref, watch } from 'vue'
import { fetchJob, isActiveJobStatus, type Job } from '@/features/jobs/api/jobs'
import { useSessionStore } from '@/features/session/stores/session'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { useLatestRequest } from '@/shared/composables/useLatestRequest'
import { usePolling } from '@/shared/composables/usePolling'
import { fetchEcrSubtasks, publishEcrSubtasks } from '../api/ecrSubtasks'
import type { EcrWorkflow } from '../api/ecrWorkflows'
import { resumeSubtaskJob } from '../api/jiraSubtasks'
import type { IJiraField, ISubtaskItem } from '../models/jira'
import { toSubtaskRequest } from '../models/subtaskItems'

interface Target {
  id: string
  issue: string
  fields?: IJiraField[]
  job?: Pick<Job, 'id' | 'status' | 'progress' | 'message'>
  error?: ErrorFeedback
}

/** Keep each published parent independent. Never submit on restore or resume an uncertain write automatically. */
export function useEcrSavedSubtasks(workflows: () => EcrWorkflow[]) {
  const session = useSessionStore()
  const owner = session.getUser.id
  const requests = useLatestRequest()
  const targets = ref<Target[]>([])
  const rows = ref<ISubtaskItem[]>([])
  const choosing = ref(false)
  const requesting = ref(false)
  const skipped = ref(false)
  const active = computed(() =>
    targets.value.filter((target) => !target.error && isActiveJobStatus(target.job?.status))
  )
  const busy = computed(() => requesting.value || active.value.length > 0)
  const pending = computed(() => targets.value.filter((target) => !target.job && target.fields))
  const done = computed(
    () =>
      skipped.value ||
      (targets.value.length > 0 &&
        targets.value.every((target) => target.job?.status === 'succeeded'))
  )
  const progress = computed(() => {
    if (done.value) return 100
    const total = targets.value.reduce(
      (sum, { job }) => sum + (job?.status === 'succeeded' ? 100 : job?.progress || 0),
      0
    )
    return targets.value.length ? Math.round(total / targets.value.length) : 0
  })
  const canSkip = computed(
    () =>
      targets.value.length > 0 &&
      !busy.value &&
      !done.value &&
      targets.value.every((target) => !target.job && !(target.error && target.fields))
  )
  const canApply = computed(
    () =>
      !busy.value &&
      !done.value &&
      pending.value.length > 0 &&
      rows.value.length > 0 &&
      rows.value.length <= 100 &&
      rows.value.every(
        (row) =>
          typeof row.summary === 'string' && row.summary.trim() && row.summary.trim().length <= 255
      )
  )
  const polling = usePolling(() =>
    run(active.value, async (target) => {
      if (target.job) target.job = await fetchJob(target.job.id)
    })
  )

  // One request at a time bounds JIRA traffic. A failed parent never erases other receipts.
  async function run(batch: Target[], action: (target: Target) => Promise<void>) {
    if (requesting.value || !batch.length) return
    const current = requests.begin()
    polling.stop()
    requesting.value = true
    for (const target of batch) {
      if (!current()) return
      target.error = undefined
      try {
        await action(target)
      } catch (error) {
        target.error = formatApiErrorFeedback(error)
      }
    }
    if (!current()) return
    requesting.value = false
    polling.schedule(active.value.length > 0)
  }

  async function inspect(target: Target) {
    const result = await fetchEcrSubtasks(target.id)
    if ('job_id' in result) {
      target.job = { id: result.job_id, status: result.status, progress: 0, message: '' }
      target.fields = undefined
    } else {
      target.fields = result.fields
    }
  }

  async function restore() {
    if (busy.value || done.value) return
    await run(targets.value, inspect)
    if (
      !requests.isDisposed() &&
      !busy.value &&
      pending.value.length &&
      !targets.value.some((target) => target.error)
    )
      choosing.value = true
  }

  async function apply() {
    if (!canApply.value || !choosing.value) return
    // Freeze the selected rows before closing the editor and starting the first parent.
    const items = JSON.parse(JSON.stringify(rows.value.map(toSubtaskRequest)))
    choosing.value = false
    await run(pending.value, async (target) => {
      target.job = await publishEcrSubtasks(target.id, items)
    })
  }

  function skip() {
    if (!canSkip.value) return
    choosing.value = false
    skipped.value = true
  }

  async function resume(target: Target) {
    const job = target.job
    if (
      busy.value ||
      !targets.value.includes(target) ||
      !job ||
      !['failed', 'reconciliation_required'].includes(job.status)
    )
      return
    await run([target], async (item) => {
      item.job = await resumeSubtaskJob(job.id, 'ecr-resume-' + job.id)
    })
  }

  // Reopening must wait for SubtaskList to load and emit the owner's current selection.
  watch(
    choosing,
    () => {
      rows.value = []
    },
    { flush: 'sync' }
  )
  watch(
    [
      () => session.getUser.id,
      () =>
        workflows()
          .map((workflow) => workflow.id)
          .join(',')
    ],
    () => {
      requests.invalidate()
      polling.stop()
      requesting.value = choosing.value = skipped.value = false
      rows.value = []
      targets.value = []
      if (!owner || session.getUser.id !== owner) return
      targets.value = workflows().map(({ id, publication }) => ({
        id,
        issue: publication.jira_issue_key
      }))
      void restore()
    },
    { immediate: true, flush: 'sync' }
  )

  return {
    targets,
    pending,
    rows,
    choosing,
    busy,
    done,
    skipped,
    progress,
    canApply,
    canSkip,
    apply,
    skip,
    restore,
    resume
  }
}
