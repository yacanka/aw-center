import { computed, onScopeDispose, ref, shallowRef, watch } from 'vue'
import { PendingImportReceipt } from '../api/importReceipt'
import { errorText } from '@/shared/api/errorLanguage'
import type { UploadCustomRequestOptions } from 'naive-ui'
import { formatApiErrorFeedback, getApiErrorCode } from '@/shared/api/apiError'
import { notifyError } from '@/shared/services/notify'
import {
  confirmCompdocImport,
  previewCompdocImport,
  type ImportDiagnostic,
  type ImportResult,
  type ImportPreview,
  type ImportProgress
} from '@/features/compliance/api/compdocImports'
import { useCompdocController } from '@/features/compliance/composables/compdocController'
import { popupStore } from '@/app/stores/popupStore'
import {
  diagnosticDetails,
  diagnosticDocument,
  diagnosticSource
} from '../models/importDiagnostics'
import { notifyImportResult } from './importNotification'

const REFRESHABLE_CODES = new Set(['VERSION_CONFLICT', 'COMPDOC_IMPORT_PREVIEW_EXPIRED'])
export const REFRESHED_IMPORT_NOTICE = 'The preview was refreshed; review it again.'

/** A refreshed preview always needs a second, explicit confirmation. */
export function shouldRefreshImportPreview(error: unknown) {
  return REFRESHABLE_CODES.has(getApiErrorCode(error) || '')
}

/** Invalidate pending UI work even if the same project is immediately reopened. */
export function useImportRequests(collectionPath: () => string, reset: () => void) {
  let active: AbortController | undefined
  const pendingReceipt = shallowRef<PendingImportReceipt>()
  async function confirm(action: () => Promise<ImportResult>, signal: AbortSignal) {
    if (!pendingReceipt.value) {
      try {
        return await action()
      } catch (error) {
        if (signal.aborted || !(error instanceof PendingImportReceipt)) throw error
        pendingReceipt.value = error
      }
    }
    const receipt = pendingReceipt.value
    const result = await receipt.check(signal)
    if (!signal.aborted) pendingReceipt.value = undefined
    return result
  }
  const progress = ref<ImportProgress | null>(null)
  function cancel() {
    active?.abort()
    active = undefined
    progress.value = null
  }
  function start() {
    cancel()
    active = new AbortController()
    const { signal } = active
    function report(update: ImportProgress) {
      if (!signal.aborted) progress.value = update
    }
    return { signal, report }
  }
  watch(collectionPath, reset, { flush: 'sync' })
  onScopeDispose(reset)
  return { start, cancel, progress, pendingReceipt, confirm }
}

/** Coordinate the preview-confirm workflow for one CompDoc workbook import. */
export function useCompdocImport(uploadUrl: () => string) {
  const showModal = ref(false)
  const showPreviewModal = ref(false)
  const confirmingImport = ref(false)
  const validating = ref(false)
  const mode = ref<'automatic' | 'manual'>('automatic')
  const mapping = ref<Record<string, string>>({})
  const source = ref<ImportPreview | null>(null)
  const previewNotice = ref('')
  const pendingFile = ref<File | null>(null)
  const preview = ref<ImportPreview | null>(null)
  const requests = useImportRequests(uploadUrl, resetUploadState)
  const busy = computed(() => validating.value || confirmingImport.value)
  const canConfirm = computed(
    () =>
      !busy.value &&
      Boolean(preview.value?.confirmation_token) &&
      !preview.value?.missing_columns.length
  )
  watch(
    [mode, mapping],
    () => {
      if (!source.value || confirmingImport.value) return
      requests.cancel()
      if (validating.value) window.$loadingBar.finish()
      validating.value = false
      preview.value = null
      previewNotice.value = errorText(
        'Linking changed. Validate the import to review the updated preview.',
        'Eşleştirme değişti. Önizlemeyi yenilemek için tekrar doğrulayın.'
      )
    },
    { deep: true, flush: 'sync' }
  )
  const callbacks = ref<Pick<UploadCustomRequestOptions, 'onFinish' | 'onError'> | null>(null)
  const store = useCompdocController()

  function setActive(show: boolean) {
    if (show) showModal.value = true
    else if (!busy.value) resetUploadState()
  }

  async function handleUploadReq(options: UploadCustomRequestOptions) {
    if (!options.file.file) return
    if (busy.value) return
    resetUploadState()
    setActive(true)
    pendingFile.value = options.file.file
    callbacks.value = { onFinish: options.onFinish, onError: options.onError }
    await loadPreview(options.file.file)
  }

  async function replaceWorkbook(file: File | null) {
    if (busy.value || requests.pendingReceipt.value) return
    callbacks.value?.onError()
    resetUploadState()
    setActive(true)
    if (!file) return
    pendingFile.value = file
    await loadPreview(file)
  }

  async function loadPreview(file: File, refreshed = false) {
    const { signal, report } = requests.start()
    const path = uploadUrl()
    const selectedMapping = mode.value === 'manual' ? { ...mapping.value } : undefined
    validating.value = true
    preview.value = null
    window.$loadingBar.start()
    try {
      const result = await previewCompdocImport(path, file, selectedMapping, report, signal)
      if (signal.aborted) return
      if (!source.value) {
        mapping.value = Object.fromEntries(
          result.mapped_columns.map((row) => [row.source, row.target])
        )
        source.value = result
      }
      preview.value = result
      previewNotice.value = refreshed ? REFRESHED_IMPORT_NOTICE : ''
      showModal.value = false
      showPreviewModal.value = true
      window.$loadingBar.finish()
    } catch (error: unknown) {
      if (signal.aborted) return
      if (!source.value) callbacks.value?.onError()
      showUploadError(error)
    } finally {
      if (!signal.aborted) {
        validating.value = false
        requests.cancel()
      }
    }
  }

  async function validateImport() {
    if (!pendingFile.value || busy.value || requests.pendingReceipt.value) return
    await loadPreview(pendingFile.value)
  }

  async function confirmImport() {
    if (!canConfirm.value || !pendingFile.value || !preview.value?.confirmation_token) return
    const request = requests.start()
    confirmingImport.value = true
    window.$loadingBar.start()
    try {
      await submitImport(pendingFile.value, preview.value.confirmation_token, request)
    } catch (error: unknown) {
      if (!request.signal.aborted) await recoverConfirmation(error)
    } finally {
      if (!request.signal.aborted) {
        confirmingImport.value = false
        requests.cancel()
      }
    }
  }

  async function submitImport(
    file: File,
    token: string,
    { signal, report }: ReturnType<typeof requests.start>
  ) {
    const result = await requests.confirm(
      () =>
        confirmCompdocImport(
          uploadUrl(),
          file,
          token,
          mode.value === 'manual' ? { ...mapping.value } : undefined,
          report,
          signal
        ),
      signal
    )
    if (signal.aborted) return
    callbacks.value?.onFinish()
    notifyImportResult(result)
    if (result.invalid_documents?.length)
      showInvalidDocuments(result.invalid_documents, result.rejected_count)
    await Promise.allSettled([
      store.fetchCompdocs(),
      store.fetchReferencePanels(),
      store.fetchCompDocFields()
    ])
    if (!signal.aborted) resetUploadState()
  }

  async function recoverConfirmation(error: unknown) {
    if (requests.pendingReceipt.value) {
      previewNotice.value = requests.pendingReceipt.value.message
      window.$loadingBar.error()
      return
    }
    if (pendingFile.value && shouldRefreshImportPreview(error)) {
      confirmingImport.value = false
      await loadPreview(pendingFile.value, true)
      return
    }
    callbacks.value?.onError()
    preview.value = null
    showUploadError(error)
  }

  function cancelPreview() {
    if (confirmingImport.value) return
    callbacks.value?.onError()
    resetUploadState()
  }

  function resetUploadState() {
    requests.cancel()
    requests.pendingReceipt.value = undefined
    if (busy.value) window.$loadingBar.finish()
    confirmingImport.value = false
    source.value = null
    mode.value = 'automatic'
    mapping.value = {}
    validating.value = false
    pendingFile.value = null
    preview.value = null
    previewNotice.value = ''
    callbacks.value = null
    showPreviewModal.value = false
    showModal.value = false
  }

  return {
    pendingReceipt: requests.pendingReceipt,
    mode,
    mapping,
    source,
    pendingFile,
    validating,
    busy,
    canConfirm,
    validateImport,
    showModal,
    showPreviewModal,
    confirmingImport,
    previewNotice,
    preview,
    progress: requests.progress,
    setActive,
    handleUploadReq,
    replaceWorkbook,
    confirmImport,
    cancelPreview
  }
}

function showUploadError(error: unknown) {
  window.$loadingBar.error()
  notifyError(formatApiErrorFeedback(error), 'Error while uploading file', 0)
}

function showInvalidDocuments(documents: ImportDiagnostic[], count: number) {
  const result = documents
    .map((document) =>
      [diagnosticSource(document), diagnosticDocument(document), ...diagnosticDetails(document)]
        .filter(Boolean)
        .join('\n')
    )
    .join('\n\n')
  popupStore().open(
    errorText(
      `Rejected document groups (${documents.length}/${count ?? documents.length})`,
      `Aktarılamayan belge grupları (${documents.length}/${count ?? documents.length})`
    ),
    result
  )
}
