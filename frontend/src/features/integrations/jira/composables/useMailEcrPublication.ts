import { computed, ref } from 'vue'
import { useLatestRequest } from '@/shared/composables/useLatestRequest'
import { usePolling } from '@/shared/composables/usePolling'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import {
  fetchEcrWorkflow,
  publishEcrWorkflow,
  resumeEcrWorkflow,
  type EcrWorkflow
} from '../api/ecrWorkflows'
import { useJiraStore } from '../stores/jira'
import { useWorkflowActionKeys } from './workflows/useWorkflowActionKeys'

/** Follow independent durable jobs. Reloads only read state; never dispatch from URL parameters. */
export function useMailEcrPublication() {
  const lifetime = useLatestRequest()
  const jira = useJiraStore()
  const { idempotencyKeyFor } = useWorkflowActionKeys<'publish' | 'resume'>()
  const workflows = ref<EcrWorkflow[]>([])
  const errors = ref<Record<string, ErrorFeedback>>({})
  const busy = ref(false)
  const polling = usePolling(refresh, 1500)
  const parents = computed(() => workflows.value.filter((w) => w.publication.jira_issue_key))
  const attached = computed(() => parents.value.filter((w) => w.publication.attachment_confirmed))
  const published = computed(() => attached.value.filter((w) => w.status === 'published'))
  const pending = computed(() => workflows.value.some((w) => w.status === 'publishing'))
  const complete = computed(
    () => !!workflows.value.length && workflows.value.length === published.value.length
  )

  async function run(targets: EcrWorkflow[], action: 'read' | 'publish' | 'resume') {
    if (busy.value || lifetime.isDisposed()) return
    const current = lifetime.begin()
    polling.stop()
    busy.value = true
    try {
      for (const workflow of targets) {
        if (!current()) return
        const { id } = workflow
        delete errors.value[id]
        try {
          const updated = await perform(workflow, action)
          if (!current()) return
          workflows.value[workflows.value.findIndex((w) => w.id === id)] = updated
        } catch (error) {
          if (!current()) return
          jira.invalidateIfSessionError(error)
          errors.value[id] = formatApiErrorFeedback(error)
        }
      }
    } finally {
      if (current()) {
        busy.value = false
        polling.schedule(
          workflows.value.some((w) => w.status === 'publishing' && !errors.value[w.id])
        )
      }
    }
  }

  function perform(workflow: EcrWorkflow, action: 'read' | 'publish' | 'resume') {
    if (action === 'publish' && workflow.allowed_actions.publish) {
      return publishEcrWorkflow(workflow, idempotencyKeyFor(workflow, 'publish'))
    }
    if (action === 'resume' && workflow.allowed_actions.resume) {
      return resumeEcrWorkflow(workflow, idempotencyKeyFor(workflow, 'resume'))
    }
    return fetchEcrWorkflow(workflow.id)
  }

  function refresh() {
    return run(
      workflows.value.filter((w) => w.status === 'publishing' && !errors.value[w.id]),
      'read'
    )
  }

  function follow(batch: EcrWorkflow[], publish: boolean) {
    workflows.value = batch
    if (publish) return run(batch, 'publish')
    polling.schedule(pending.value)
  }

  function retry(workflow: EcrWorkflow) {
    if (errors.value[workflow.id]) return run([workflow], 'read')
    return run([workflow], workflow.status === 'approved' ? 'publish' : 'resume')
  }

  return { workflows, parents, attached, published, pending, complete, busy, errors, follow, retry }
}
