import { showErrorMessage } from '@/shared/services/notify'
import { ref, watch } from 'vue'
import { formatApiErrorFeedback } from '@/shared/api/apiError'
import { useLatestRequest } from '@/shared/composables/useLatestRequest'
import type { ICompDoc } from '../models/compdocs'

interface PanelProps {
  project: string
  document: ICompDoc
  show: boolean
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
}

/** Serialize panel operations and invalidate their effects when the selection changes.
 * Tasks must check isCurrent() after awaiting requests before committing results.
 */
export function useDocumentPanel(props: PanelProps, options: PanelOptions) {
  const selection = useLatestRequest()
  const busy = ref(false)

  async function run(task: PanelTask) {
    const project = props.project
    const documentId = props.document.id
    if (!project || !documentId || busy.value || selection.isDisposed()) return
    if (!props.show) return
    const isCurrent = selection.capture()
    busy.value = true
    try {
      await task({ project, documentId, isCurrent })
    } catch (error) {
      if (!isCurrent()) return
      if (options.onError) options.onError(error)
      else showErrorMessage(formatApiErrorFeedback(error))
    } finally {
      if (isCurrent()) busy.value = false
    }
  }

  function reload() {
    if (options.load) return run(options.load)
  }

  watch(
    [() => props.project, () => props.document.id, () => props.show, () => props.document.version],
    () => {
      selection.invalidate()
      busy.value = false
      options.reset()
      if (props.show) void reload()
    },
    { immediate: true }
  )

  return { busy, reload, run }
}
