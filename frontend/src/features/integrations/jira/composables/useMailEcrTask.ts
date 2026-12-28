import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useLatestRequest } from '@/shared/composables/useLatestRequest'
import { errorText } from '@/shared/api/errorLanguage'
import { formatApiErrorFeedback, getApiErrorCode, type ErrorFeedback } from '@/shared/api/apiError'
import { useProjectCatalogStore } from '@/features/projects/stores/projectCatalog'
import type { IMsg } from '@/features/tools/models/outlook'
import { fetchEcrWorkflow, type EcrWorkflow } from '../api/ecrWorkflows'
import { useJiraStore } from '../stores/jira'
import { useMailEcrDocuments, type MailDocument } from './useMailEcrDocuments'
import { useMailEcrPublication } from './useMailEcrPublication'

/** Only non-secret workflow IDs survive navigation. Mail and file objects stay in this page. */
export function useMailEcrTask(message: IMsg | null, consumed: (key: string) => void) {
  const route = useRoute()
  const router = useRouter()
  const jira = useJiraStore()
  const catalog = useProjectCatalogStore()
  const lifecycle = useLatestRequest()
  const docs = useMailEcrDocuments()
  const publication = useMailEcrPublication()
  const { reviews, reading, needsFile, documents } = docs
  const { workflows, parents, complete } = publication
  const checking = ref(false)
  const checked = ref(false)
  const connectionOpen = ref(false)
  const savedTokenInvalid = ref(false)
  const error = ref<ErrorFeedback>('')
  const recoveryTarget = ref<'acceleratorOutlook' | 'ecrTask' | 'retry' | 'access'>('retry')
  const selected = ref<MailDocument>()
  const finished = ref(false)
  const listBusy = ref(false)
  const listProgress = ref(0)
  const approved = computed(() =>
    reviews.value.flatMap((r) => (r.workflow?.status === 'approved' ? [r.workflow] : []))
  )
  const remaining = computed(
    () => reviews.value.filter((r) => !r.rejected && r.workflow?.status !== 'approved').length
  )
  const noApproved = computed(
    () =>
      !remaining.value &&
      !!reviews.value.length &&
      !approved.value.length &&
      !workflows.value.length
  )
  const step = computed(() => {
    if (!checked.value) return 1
    if (!workflows.value.length) return reading.value || needsFile.value ? 2 : 3
    if (parents.value.length < workflows.value.length) return 4
    if (!complete.value) return 5
    return finished.value ? 7 : 6
  })

  async function initialize() {
    if (checking.value) return
    const current = lifecycle.begin()
    checking.value = true
    savedTokenInvalid.value = false
    recoveryTarget.value = 'retry'
    error.value = ''
    try {
      if (!jira.isJiraConnected) await jira.restoreJiraConnection()
      else await jira.fetchJiraConnection()
      if (!current()) return
      if (!jira.isJiraConnected) {
        connectionOpen.value = true
        return
      }
      if (checked.value) return
      await catalog.load(true)
      if (!current()) return
      if (!docs.options.value.length) {
        recoveryTarget.value = 'access'
        error.value = errorText(
          'A JIRA publisher role on an enabled project is required to publish ECRs from mail. Ask your project administrator for access.',
          'Postadan ECR yayımlamak için proje yöneticinizden etkin bir projede JIRA yayıncı yetkisi isteyin.'
        )
        return
      }
      const batch = route.query.batch
      if (batch) {
        const restored = await restoreBatch(batch)
        if (!current()) return
        if (!restored.length) {
          recoveryTarget.value = 'ecrTask'
          error.value = errorText(
            'This batch is unavailable. Open My ECR workflows to check your reviews.',
            'Bu gruba erişilemiyor. İncelemelerinizi ECR işlemlerinizden kontrol edin.'
          )
          return
        }
        publication.follow(restored, false)
      } else if (message) {
        checked.value = true
        await docs.read(message.attachments, consumed)
        if (current() && !documents.value.length)
          documents.value.push({ name: errorText('No PDF attachment found', 'PDF eki bulunamadı') })
      } else {
        recoveryTarget.value = 'acceleratorOutlook'
        error.value = errorText(
          'Reopen the MSG file in Outlook Task to read its private attachments.',
          'Ekleri okumak için MSG dosyasını Outlook Task ekranında yeniden açın.'
        )
        return
      }
      if (current()) checked.value = true
    } catch (cause) {
      if (!current()) return
      jira.invalidateIfSessionError(cause)
      savedTokenInvalid.value = getApiErrorCode(cause) === 'JIRA_SAVED_TOKEN_INVALID'
      error.value = formatApiErrorFeedback(cause)
      if (!jira.isJiraConnected) connectionOpen.value = true
    } finally {
      if (current()) checking.value = false
    }
  }

  async function restoreBatch(batch: unknown) {
    if (typeof batch !== 'string') return []
    const ids = [...new Set(batch.split(','))]
    if (
      ids.length > 100 ||
      ids.some((id) => !/^[a-f\d]{8}-(?:[a-f\d]{4}-){3}[a-f\d]{12}$/i.test(id))
    )
      return []
    const result: EcrWorkflow[] = []
    for (const id of ids) {
      if (lifecycle.isDisposed()) return []
      const workflow = await fetchEcrWorkflow(id)
      if (['review', 'rejected'].includes(workflow.status) || workflow.approval.subtasks.length)
        return []
      result.push(workflow)
    }
    return result
  }

  function reconnected() {
    connectionOpen.value = false
    if (!checked.value) void initialize()
  }

  async function decided() {
    selected.value = undefined
    if (remaining.value || !approved.value.length || workflows.value.length) return
    const batch = approved.value
    const current = lifecycle.capture()
    // Do not let the next navigation or a page reload re-run publication.
    await router.replace({ query: { task: 'ecr', batch: batch.map((w) => w.id).join(',') } })
    if (current()) await publication.follow(batch, true)
  }

  onMounted(initialize)
  return {
    ...docs,
    ...publication,
    jira,
    step,
    checked,
    checking,
    connectionOpen,
    reconnected,
    savedTokenInvalid,
    recoveryTarget,
    error,
    selected,
    remaining,
    approved,
    noApproved,
    decided,
    initialize,
    finished,
    listBusy,
    listProgress
  }
}
