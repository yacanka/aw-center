import { usePolling } from '@/shared/composables/usePolling'
import { ref, shallowRef, type Ref } from 'vue'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { useLatestRequest } from '@/shared/composables/useLatestRequest'

interface WorkflowDetailOptions<T> {
  fetchDetail: (id: string) => Promise<T>
  shouldPoll: (workflow: T) => boolean
  onLoaded: (workflow: T) => void
  onSelect?: (id: string) => Promise<unknown>
  detailError: Ref<ErrorFeedback>
  actionError: Ref<ErrorFeedback>
  intervalMs?: number
}

/**
 * A selection can span many reads. Actions supersede pending reads, while switching
 * selection invalidates the entire action, including follow-up reads and timers.
 */
export function useWorkflowDetail<T extends { id: string }>(options: WorkflowDetailOptions<T>) {
  const selectedWorkflow = shallowRef<T | null>(null)
  const loadingDetail = ref(false)
  const acting = ref(false)
  const selection = useLatestRequest()
  const detail = useLatestRequest()
  const { detailError, actionError } = options
  const polling = usePolling(refreshSelectedWorkflow, options.intervalMs)

  function scheduleRefresh() {
    const workflow = selectedWorkflow.value
    polling.schedule(
      !loadingDetail.value && !acting.value && !!workflow && options.shouldPoll(workflow)
    )
  }

  function setSelectedWorkflow(workflow: T) {
    selectedWorkflow.value = workflow
    options.onLoaded(workflow)
  }

  async function selectWorkflow(id: string, updateUrl = true) {
    if (selection.isDisposed()) return
    selection.invalidate()
    acting.value = false
    loadingDetail.value = true
    actionError.value = ''
    return readDetail(id, updateUrl)
  }

  async function refreshSelectedWorkflow() {
    const id = selectedWorkflow.value?.id
    if (selection.isDisposed() || !id) return false
    return readDetail(id, false)
  }

  async function readDetail(id: string, updateUrl: boolean): Promise<boolean> {
    const current = detail.begin()
    polling.stop()
    try {
      const workflow = await options.fetchDetail(id)
      if (!current()) return false
      setSelectedWorkflow(workflow)
      if (updateUrl) await options.onSelect?.(id)
      if (current()) detailError.value = ''
      return current()
    } catch (error) {
      if (current()) detailError.value = formatApiErrorFeedback(error)
      return false
    } finally {
      if (current()) {
        loadingDetail.value = false
        scheduleRefresh()
      }
    }
  }

  async function runAction<R>(
    action: (workflow: T) => Promise<R>,
    onSuccess: (result: R, current: () => boolean) => void | Promise<void>,
    onError: (error: unknown, current: () => boolean) => void | Promise<void>
  ) {
    const workflow = selectedWorkflow.value
    if (!workflow || selection.isDisposed() || loadingDetail.value || acting.value) return
    const current = selection.capture()
    detail.invalidate()
    polling.stop()
    acting.value = true
    actionError.value = ''
    try {
      const result = await action(workflow)
      if (current()) await onSuccess(result, current)
    } catch (error) {
      if (current()) await onError(error, current)
    } finally {
      if (current()) {
        acting.value = false
        scheduleRefresh()
      }
    }
  }

  return {
    selectedWorkflow,
    loadingDetail,
    acting,
    selectWorkflow,
    setSelectedWorkflow,
    refreshSelectedWorkflow,
    runAction,
    captureSelection: selection.capture,
    isDisposed: selection.isDisposed
  }
}
