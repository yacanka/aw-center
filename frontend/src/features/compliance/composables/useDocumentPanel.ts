import { computed, ref, watch, type WatchSource } from 'vue'
import { formatApiError } from '@/shared/api/apiError'
import { useLatestRequest } from '@/shared/composables/useLatestRequest'
import type { ICompDoc } from '../models/compdocs'

interface PanelProps {
  project: string
  document: ICompDoc
  show: boolean
  canEdit?: boolean
}

export interface DocumentRequest {
  project: string
  documentId: string
  isCurrent: () => boolean
}

type PanelTask = (request: DocumentRequest) => Promise<void>

interface PanelOptions {
  reset: () => void
  load?: PanelTask
  onError?: (error: unknown) => void
  /** Tracking has its own version and keeps the draft when switching tabs. */
  retainDraft?: () => boolean
}

/** Serialize panel operations and invalidate their effects when the selection changes.
 * Tasks must check isCurrent() after awaiting requests before committing results.
 */
export function useDocumentPanel(props: PanelProps, options: PanelOptions) {
  const selection = useLatestRequest()
  const pending = ref<'load' | 'action' | null>(null)
  const busy = computed(() => pending.value !== null)
  const actionLoading = computed(() => pending.value === 'action')

  async function run(task: PanelTask, kind: 'load' | 'action' = 'action') {
    const project = props.project
    const documentId = props.document.id
    if (!project || !documentId || busy.value || selection.isDisposed()) return
    if (!props.show && !options.retainDraft) return
    const isCurrent = selection.capture()
    pending.value = kind
    try {
      await task({ project, documentId, isCurrent })
    } catch (error) {
      if (!isCurrent()) return
      if (options.onError) options.onError(error)
      else window.$message.error(formatApiError(error))
    } finally {
      if (isCurrent()) pending.value = null
    }
  }

  function reload() {
    if (options.load) return run(options.load, 'load')
  }

  const scope: WatchSource[] = [() => props.project, () => props.document.id, () => props.show]
  if (!options.retainDraft)
    scope.push(
      () => props.document.version,
      () => props.canEdit
    )
  watch(
    scope,
    ([project, id, visible], [previousProject, previousId]) => {
      if (options.retainDraft && project === previousProject && id === previousId) {
        if (visible && !options.retainDraft()) void reload()
        return
      }
      selection.invalidate()
      pending.value = null
      options.reset()
      if (visible) void reload()
    },
    { immediate: true }
  )

  return { busy, actionLoading, reload, run, capture: selection.capture }
}
