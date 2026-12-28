import { showErrorMessage } from '@/shared/services/notify'
import { errorText } from '@/shared/api/errorLanguage'
import { createUuid } from '@/shared/utils/uuid'
import { computed, ref, type Ref } from 'vue'
import { useLatestRequest } from '@/shared/composables/useLatestRequest'
import {
  isAllocationActive,
  useAllocationMonitor,
  type AllocationState
} from './useAllocationMonitor'
import {
  createCoverPageAllocation,
  fetchCoverPageAllocation,
  fetchExistingCoverPageAllocation,
  fetchNumberingOptions,
  resumeCoverPageAllocation,
  type CoverPageAllocation
} from '../api/compdocNumbering'
import { buildCompdocUpdatePayload } from '../api/compdocPayload'
import type { ICompDoc } from '../models/compdocs'
import {
  documentNumberingContext,
  numberingDocument,
  useNumberingContext
} from './numberingContext'
import { resolvedChapters } from '../models/documentPanels'
import {
  errorFeedback,
  formatApiErrorFeedback,
  getApiErrorCode,
  type ErrorFeedback
} from '@/shared/api/apiError'

interface NumberingRow extends AllocationState {
  document: ICompDoc
  operationId: string
  selected: boolean
  selectedChapter: string | null
}

/** Each row retains its own durable allocation identity, including after uncertain responses. */
export function useBulkNumbering(
  project: string,
  canEdit: Ref<boolean>,
  acceptDocument: (document: unknown) => void,
  visibleDocuments: Ref<ICompDoc[]>
) {
  const visible = ref(false)
  const loading = ref(false)
  const submitting = ref(false)
  const started = ref(false)
  const configured = ref(false)
  const available = ref(false)
  const formats = ref<string[]>([])
  const format = ref('')
  const submittedContext = ref<Record<string, string>>()
  const rows = ref<NumberingRow[]>([])
  const context = useNumberingContext(
    ref(project),
    format,
    computed(() => visible.value && available.value),
    submittedContext,
    computed(() =>
      rows.value
        .filter((row) => row.selected)
        .map((row) => numberingDocument(row.document, row.selectedChapter))
    )
  )
  const usesAta = computed(() => context.fields.value.some((field) => field.key === 'ata'))
  let pageIds = ''
  const currentPageIds = () =>
    visibleDocuments.value
      .map((doc) => doc.id)
      .sort()
      .join(',')
  const error = ref<ErrorFeedback>('')
  const modal = useLatestRequest()
  const monitor = useAllocationMonitor({
    project: () => project,
    enabled: () => visible.value && !submitting.value,
    rows: () => rows.value,
    intervalMs: 2000,
    accept
  })
  const { refreshing, refresh } = monitor
  const selected = computed(() => rows.value.filter((row) => row.selected))
  const completed = computed(
    () => selected.value.filter((row) => row.allocation?.status === 'completed').length
  )
  const actionable = computed(() =>
    selected.value.filter(
      (row) =>
        row.allocation?.status !== 'completed' &&
        row.allocation?.can_resume !== false &&
        row.allocation?.job?.status !== 'reconciliation_required' &&
        (!isAllocationActive(row.allocation) || row.error)
    )
  )
  const canSubmit = computed(
    () =>
      visible.value &&
      canEdit.value &&
      available.value &&
      formats.value.includes(format.value) &&
      (started.value || context.valid.value) &&
      !loading.value &&
      !submitting.value &&
      !refreshing.value &&
      actionable.value.length > 0
  )

  async function open() {
    if (modal.isDisposed() || submitting.value) return
    visible.value = true
    if (pageIds !== currentPageIds()) {
      monitor.stop()
      started.value = false
    }
    if (started.value) await refresh()
    else await load()
  }

  async function load() {
    if (loading.value || started.value || !visible.value || modal.isDisposed()) return
    const isCurrent = modal.begin()
    loading.value = true
    error.value = ''
    rows.value = []
    available.value = false
    submittedContext.value = undefined
    pageIds = currentPageIds()
    const documents: ICompDoc[] = JSON.parse(
      JSON.stringify(
        visibleDocuments.value.filter((document) => document.id && !document.cover_page_no.trim())
      )
    )
    try {
      await loadConnection(isCurrent)
      if (!isCurrent()) return
      rows.value = documents.map((document) => ({
        document,
        operationId: createUuid(),
        selected: true,
        selectedChapter: null,
        allocation: null,
        error: ''
      }))
    } catch (cause) {
      if (isCurrent()) error.value = formatApiErrorFeedback(cause)
    } finally {
      if (isCurrent()) loading.value = false
    }
  }

  async function loadConnection(isCurrent: () => boolean) {
    const options = await fetchNumberingOptions(project)
    if (!isCurrent()) return
    configured.value = options.configured === true
    available.value = options.available
    formats.value = options.formats
    if (!started.value && !options.formats.includes(format.value)) {
      format.value = options.formats.length === 1 ? options.formats[0] : ''
    }
  }

  async function refreshConnection() {
    const isCurrent = modal.capture()
    try {
      await loadConnection(isCurrent)
    } catch (cause) {
      if (isCurrent()) showErrorMessage(formatApiErrorFeedback(cause))
    }
  }

  async function chooseMore() {
    if (submitting.value || refreshing.value || completed.value !== selected.value.length) return
    started.value = false
    await load()
  }

  function accept(row: NumberingRow, allocation: CoverPageAllocation) {
    if (modal.isDisposed()) return
    const wasCompleted = row.allocation?.status === 'completed'
    if (
      allocation.job?.id !== row.allocation?.job?.id ||
      row.allocation?.job?.status !== 'failed'
    ) {
      if (allocation.job?.error_code === 'INTEGRATION_CONNECTION_REQUIRED') available.value = false
    }
    row.allocation = allocation
    row.error = ''
    if (!wasCompleted && allocation.status === 'completed' && allocation.document) {
      acceptDocument(allocation.document)
    }
  }

  async function submitRow(row: NumberingRow) {
    try {
      if (!visibleDocuments.value.some((document) => document.id === row.document.id)) {
        row.error = 'This document is no longer on the visible table page.'
        return
      }
      const existing = row.allocation
        ? await fetchCoverPageAllocation(project, row.allocation.id)
        : await fetchExistingCoverPageAllocation(project, row.document.id!)
      if (modal.isDisposed() || !canEdit.value) return
      if (existing) {
        accept(row, existing)
        if (
          existing.status !== 'completed' &&
          existing.can_resume !== false &&
          existing.job?.status !== 'reconciliation_required' &&
          !isAllocationActive(existing)
        ) {
          accept(row, await resumeCoverPageAllocation(project, existing))
        }
        return
      }
      accept(
        row,
        await createCoverPageAllocation(
          project,
          row.operationId,
          buildCompdocUpdatePayload(row.document),
          row.document.id,
          format.value,
          documentNumberingContext(
            submittedContext.value || {},
            numberingDocument(row.document, row.selectedChapter)
          ),
          Object.hasOwn(submittedContext.value || {}, 'ata') &&
            resolvedChapters(row.document).length > 1
            ? (row.selectedChapter ?? undefined)
            : undefined
        )
      )
    } catch (cause) {
      if (!modal.isDisposed()) {
        if (getApiErrorCode(cause) === 'INTEGRATION_CONNECTION_REQUIRED') available.value = false
        row.error = formatApiErrorFeedback(cause)
      }
    }
  }

  async function submit() {
    if (!canSubmit.value || modal.isDisposed()) return
    monitor.stop()
    submitting.value = true
    if (!started.value) submittedContext.value = { ...context.payload.value }
    started.value = true
    const pending = [...actionable.value]
    for (const row of pending) {
      if (modal.isDisposed() || !canEdit.value || !available.value) break
      await submitRow(row)
    }
    if (modal.isDisposed()) return
    submitting.value = false
    monitor.schedule()
  }

  function close() {
    if (submitting.value) return
    modal.invalidate()
    visible.value = false
    loading.value = false
    monitor.stop()
  }

  function status(row: NumberingRow): ErrorFeedback {
    if (row.error) return row.error
    const allocation = row.allocation
    if (!allocation) return row.selected ? 'Ready' : 'Not selected'
    if (allocation.status === 'completed') return allocation.number
    if (allocation.can_resume === false)
      return errorText('Only the requester can resume.', 'Yalnızca talep sahibi devam edebilir.')
    if (allocation.job?.status === 'reconciliation_required')
      return errorText(
        'Review the existing request in Unfinished number allocations.',
        'Yarım kalan numara tahsislerinden mevcut talebi inceleyin.'
      )
    if (isAllocationActive(allocation)) return allocation.job?.message || 'Queued'
    return errorFeedback(
      allocation.error_detail || allocation.job?.message || 'Needs attention',
      allocation.job?.recovery_hint
    )
  }

  return {
    context,
    usesAta,
    visible,
    loading,
    submitting,
    refreshing,
    started,
    available,
    configured,
    formats,
    format,
    error,
    rows,
    selected,
    completed,
    canSubmit,
    actionable,
    open,
    load,
    refreshConnection,
    chooseMore,
    submit,
    refresh,
    close,
    status
  }
}
