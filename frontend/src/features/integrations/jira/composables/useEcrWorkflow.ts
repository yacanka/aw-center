import { useIdempotentAction } from '@/shared/composables/useIdempotentAction'
import { computed, onMounted, ref, watch } from 'vue'
import type { UploadFileInfo } from 'naive-ui'
import { useRoute, useRouter } from 'vue-router'
import { formatApiError, getApiErrorCode } from '@/shared/api/apiError'
import {
  approveEcrWorkflow,
  createEcrWorkflow,
  fetchEcrWorkflow,
  fetchEcrWorkflows,
  preflightEcrWorkflow,
  publishEcrWorkflow,
  rejectEcrWorkflow,
  resumeEcrWorkflow,
  type EcrWorkflow
} from '../api/ecrWorkflows'
import { cancelJob } from '@/features/jobs/api/jobs'
import { useJiraStore } from '@/features/integrations/jira/stores/jira'
import { useProjectCatalogStore } from '@/features/projects/stores/projectCatalog'
import { useEcrApproval } from './useEcrApproval'
import { useWorkflowErrors } from './workflows/useWorkflowErrors'
import { useWorkflowList } from './workflows/useWorkflowList'
import { useWorkflowDetail } from './workflows/useWorkflowDetail'
import { useWorkflowActionKeys } from './workflows/useWorkflowActionKeys'

/** ECR-specific upload, review and JIRA publication policy for this screen. */
export function useEcrWorkflow() {
  const route = useRoute()
  const router = useRouter()
  const catalog = useProjectCatalogStore()
  const jiraStore = useJiraStore()
  const errors = useWorkflowErrors()
  const list = useWorkflowList(fetchEcrWorkflows, errors.list)
  const approval = useEcrApproval()
  const { idempotencyKeyFor } = useWorkflowActionKeys<'publish' | 'resume'>()
  const {
    selectedWorkflow,
    acting,
    loadingDetail,
    selectWorkflow,
    setSelectedWorkflow,
    refreshSelectedWorkflow,
    runAction,
    captureSelection,
    isDisposed
  } = useWorkflowDetail({
    fetchDetail: fetchEcrWorkflow,
    shouldPoll: (workflow) => workflow.status === 'publishing',
    onLoaded: approval.loadApproval,
    onSelect: (id) => router.replace({ query: { ...route.query, ecr_workflow: id } }),
    detailError: errors.detail,
    actionError: errors.action
  })
  const { approvalForm, approvalPayload } = approval
  const canApprove = computed(() => approval.readyForApproval.value && !acting.value)
  const files = ref<UploadFileInfo[]>([])
  const selectedPdf = computed(() => files.value[0]?.file || null)
  const selectedProjectSlugs = ref<string[]>([])
  const creating = ref(false)
  const creation = useIdempotentAction()
  watch(selectedPdf, creation.reset)

  const projectOptions = computed(() =>
    catalog.jiraProjects
      .filter((project) => catalog.hasJiraRole(project.slug, 'operator'))
      .map((project) => ({ label: project.name, value: project.slug }))
  )
  const canCreate = computed(
    () =>
      Boolean(selectedPdf.value) &&
      selectedProjectSlugs.value.length > 0 &&
      catalog.status === 'ready' &&
      !creating.value
  )
  const requiresJiraConnection = computed(() =>
    Boolean(
      selectedWorkflow.value?.allowed_actions.publish ||
      selectedWorkflow.value?.allowed_actions.resume
    )
  )
  const publicationProgress = computed(() => {
    if (!selectedWorkflow.value) return 0
    const publication = selectedWorkflow.value.publication
    const completedUnits = Number(publication.attachment_confirmed) + publication.subtasks_confirmed
    const totalUnits = 1 + publication.subtasks_total
    return totalUnits ? Math.round((completedUnits / totalUnits) * 100) : 0
  })

  onMounted(initialize)
  async function initialize(): Promise<void> {
    const current = captureSelection()
    await Promise.allSettled([loadProjects(), list.loadWorkflows(), refreshJiraConnection()])
    if (!current()) return
    const linkedWorkflow = route.query.ecr_workflow
    if (typeof linkedWorkflow === 'string') await selectWorkflow(linkedWorkflow, false)
  }

  async function loadProjects(): Promise<void> {
    try {
      await catalog.load(true)
    } catch {
      // The store exposes a fail-closed error state and the UI offers an explicit retry.
    }
  }

  async function refreshJiraConnection(): Promise<void> {
    try {
      await jiraStore.fetchJiraConnection()
    } catch {
      // Connection state remains disconnected; publication controls stay disabled.
    }
  }

  async function createWorkflow(): Promise<void> {
    if (isDisposed() || !canCreate.value || !selectedPdf.value) return
    const current = captureSelection()
    creating.value = true
    errors.creation.value = ''
    try {
      const pdf = selectedPdf.value
      const projects = [...selectedProjectSlugs.value]
      // Server-side replay compares the PDF digest and the unordered set of project slugs.
      const workflow = await creation.run(
        JSON.stringify([...new Set(projects)].sort()),
        (key) => createEcrWorkflow(pdf, projects, key),
        pdf
      )
      if (!current()) return
      files.value = []
      await list.loadWorkflows()
      if (!current()) return
      const loaded = await selectWorkflow(workflow.id)
      if (!loaded || isDisposed() || selectedWorkflow.value?.id !== workflow.id) return
      window.$message.success('The immutable ECR snapshot is ready for review.')
    } catch (error) {
      if (current()) errors.creation.value = formatApiError(error)
    } finally {
      if (!isDisposed()) creating.value = false
    }
  }

  async function checkEcrPreflight() {
    if (!approvalForm.project_key.trim()) return
    const payload = approvalPayload()
    const fingerprint = JSON.stringify(payload)
    await runAction(
      (workflow) => preflightEcrWorkflow(workflow, payload),
      (result) => approval.recordPreflight(result, fingerprint),
      handleActionError
    )
  }

  async function approveWorkflow() {
    if (canApprove.value)
      await runWorkflowAction((workflow) => approveEcrWorkflow(workflow, approvalPayload()))
  }

  function rejectWorkflow() {
    return runWorkflowAction(rejectEcrWorkflow)
  }

  function publishWorkflow() {
    return runWorkflowAction((workflow) =>
      publishEcrWorkflow(workflow, idempotencyKeyFor(workflow, 'publish'))
    )
  }

  function resumeWorkflow() {
    return runWorkflowAction((workflow) =>
      resumeEcrWorkflow(workflow, idempotencyKeyFor(workflow, 'resume'))
    )
  }

  async function cancelPublication() {
    const jobId = selectedWorkflow.value?.publication.job_id
    if (!jobId) return
    await runAction(
      () => cancelJob(jobId),
      async (_, current) => {
        await refreshSelectedWorkflow()
        if (current()) window.$message.success('Publication cancellation requested.')
      },
      handleActionError
    )
  }

  function runWorkflowAction(action: (workflow: EcrWorkflow) => Promise<EcrWorkflow>) {
    return runAction(
      action,
      async (workflow) => {
        setSelectedWorkflow(workflow)
        await Promise.all([list.loadWorkflows(), refreshSelectedWorkflow()])
      },
      handleActionError
    )
  }

  async function handleActionError(error: unknown, current: () => boolean): Promise<void> {
    const code = getApiErrorCode(error)
    if (code === 'ECR_VERSION_CONFLICT') {
      const loaded = await refreshSelectedWorkflow()
      if (current() && loaded) {
        errors.action.value = 'The workflow changed. The latest reviewed version has been loaded.'
      }
      return
    }
    jiraStore.invalidateIfSessionError(error)
    errors.action.value = formatApiError(error)
  }

  return {
    ...list,
    ...approval,
    catalog,
    jiraStore,
    errorMessage: errors.errorMessage,
    dismissError: errors.dismissError,
    selectedWorkflow,
    acting,
    loadingDetail,
    selectWorkflow,
    files,
    selectedProjectSlugs,
    creating,
    projectOptions,
    canCreate,
    canApprove,
    requiresJiraConnection,
    publicationProgress,
    loadProjects,
    createWorkflow,
    checkEcrPreflight,
    approveWorkflow,
    rejectWorkflow,
    publishWorkflow,
    resumeWorkflow,
    cancelPublication
  }
}
