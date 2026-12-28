import { showErrorMessage } from '@/shared/services/notify'
import { errorText } from '@/shared/api/errorLanguage'
import { createUuid } from '@/shared/utils/uuid'
import { computed, onBeforeUnmount, reactive, ref, toRefs, type Ref } from 'vue'
import { isFailedJobStatus } from '@/features/jobs/api/jobs'
import type { FormInst, FormRules } from 'naive-ui'
import type { ICompDoc, IHistory } from '@/features/compliance/models/compdocs'
import { validateForm } from '@/shared/composables/forms'
import { RequestError } from '@/shared/composables/promise'
import { shouldLoadCompdocHistory } from '@/features/compliance/api/compdocHistory'
import {
  buildCompdocCreatePayload,
  buildCompdocUpdatePayload
} from '@/features/compliance/api/compdocPayload'
import {
  createCoverPageAllocation,
  fetchExistingCoverPageAllocation,
  fetchNumberingOptions,
  resumeCoverPageAllocation
} from '@/features/compliance/api/compdocNumbering'
import { errorFeedback, formatApiErrorFeedback, getApiErrorCode } from '@/shared/api/apiError'
import { isoToTurkishDateTime } from '@/shared/utils/time'
import { numberingDocument, useNumberingContext } from './numberingContext'
import {
  isAllocationActive,
  useAllocationMonitor,
  type AllocationState
} from './useAllocationMonitor'
import { documentPanels, resolvedChapters } from '../models/documentPanels'
import { useCompdocController } from '@/features/compliance/composables/compdocController'

export function useCompDocEditor(canEdit: Ref<boolean>, canAdd = canEdit, canIntegrate = canEdit) {
  const compdocStore = useCompdocController()
  type ComparedFields = Pick<ICompDoc, 'document_name' | 'company' | 'target_date' | 'version'>
  const conflict = ref<{ opened: ComparedFields; attempted: ComparedFields } | null>(null)
  const comparedFields = ({
    document_name,
    company,
    target_date,
    version
  }: ICompDoc): ComparedFields => ({
    document_name,
    company,
    target_date,
    version
  })
  const formRef = ref<FormInst | null>(null)
  const showModal = ref(false)
  const compdoc = ref<ICompDoc>({} as ICompDoc)
  const originalCompdoc = ref<ICompDoc>({} as ICompDoc)
  let disposed = false
  let editorRevision = 0
  let openedProject = ''
  const saving = ref(false)
  const popupMode = ref<string | null>(null)
  const numberingConfigured = ref(false)
  const numberingAvailable = ref(false)
  const numberingFormats = ref<string[]>([])
  const numberingFormat = ref<string | null>(null)
  const numberSource = ref<'manual' | 'numarator'>('manual')
  const allocationState = reactive<AllocationState>({ allocation: null, error: '' })
  const { allocation, error: allocationPollError } = toRefs(allocationState)
  const checkedVersion = ref<number>()
  const needsCheck = computed(
    () =>
      Boolean(allocationPollError.value) ||
      (allocation.value?.job?.status === 'reconciliation_required' &&
        checkedVersion.value !== allocation.value.version)
  )
  const canResume = computed(() => allocation.value?.can_resume !== false)
  const monitor = useAllocationMonitor({
    project: () => openedProject,
    enabled: () => isCurrentEditor(editorRevision),
    rows: () => [allocationState],
    intervalMs: 1500,
    accept(row, result) {
      row.allocation = result
      if (result.job?.error_code === 'INTEGRATION_CONNECTION_REQUIRED') {
        numberingAvailable.value = false
      }
      handleAllocationState()
    },
    onError: (message) => showErrorMessage(message)
  })
  const selectedChapter = ref<string | null>(null)
  const chapters = computed(() => resolvedChapters(compdoc.value))
  const numberingIdentity = computed(() => numberingDocument(compdoc.value, selectedChapter.value))
  const numberingContext = useNumberingContext(
    computed(() => compdocStore.getProjectName),
    numberingFormat,
    computed(
      () => showModal.value && numberingAvailable.value && numberSource.value === 'numarator'
    ),
    computed(() => allocation.value?.context_data),
    computed(() => [numberingIdentity.value])
  )
  const chooseChapter = computed(
    () =>
      chapters.value.length > 1 &&
      numberingContext.fields.value.some((field) => field.key === 'ata')
  )
  const allocationOperationId = ref('')
  const allocationSubmitting = ref(false)
  const canWrite = computed(() => (popupMode.value === 'new' ? canAdd.value : canEdit.value))
  const readonly = computed(() => popupMode.value === 'view')
  const formReadonly = computed(
    () => readonly.value || allocationSubmitting.value || Boolean(allocation.value)
  )
  const allocationActive = computed(
    () =>
      allocationSubmitting.value ||
      (!allocationPollError.value && isAllocationActive(allocation.value))
  )
  const allocationFailed = computed(() => {
    const status = allocation.value?.job?.status
    return (
      Boolean(allocationPollError.value) ||
      Boolean(status && (isFailedJobStatus(status) || status === 'cancelled'))
    )
  })
  const allocationMessage = computed(() => {
    if (!allocation.value) return ''
    if (allocationPollError.value && typeof allocationPollError.value !== 'string')
      return allocationPollError.value
    if (allocationPollError.value)
      return `${allocationPollError.value} Retry to reload the allocation status.`
    if (allocation.value.status === 'completed') return 'Cover page number assigned.'
    if (!canResume.value)
      return errorText(
        'Only the person who requested the number can resume.',
        'Yalnızca numarayı talep eden kişi devam edebilir.'
      )
    if (allocation.value.job?.status === 'reconciliation_required')
      return errorText(
        'We could not verify that a number was assigned. Check the existing request before continuing.',
        'Numaranın alındığını doğrulayamadık. Devam etmeden önce mevcut talebi kontrol edin.'
      )
    if (allocationFailed.value) {
      return errorFeedback(
        allocation.value.error_detail ||
          allocation.value.job?.message ||
          'Allocation needs attention.',
        allocation.value.job?.recovery_hint
      )
    }
    return allocation.value.job?.message || 'Cover page number allocation queued.'
  })
  const rules = computed<FormRules>(() => ({
    document_name: [
      {
        required: true,
        whitespace: true,
        message: 'Document name is required.',
        trigger: ['blur', 'input']
      }
    ]
  }))
  const isDirty = computed(
    () => !readonly.value && JSON.stringify(compdoc.value) !== JSON.stringify(originalCompdoc.value)
  )

  function openModal(value: ICompDoc, mode: string): void {
    editorRevision += 1
    monitor.stop()
    openedProject = compdocStore.getProjectName
    saving.value = false
    conflict.value = null
    popupMode.value = mode
    const draft = JSON.parse(JSON.stringify(value)) as ICompDoc
    draft.panel_assignments = documentPanels(draft)
    draft.unassigned_ata_chapters ??= []
    selectedChapter.value = null
    originalCompdoc.value = JSON.parse(JSON.stringify(draft)) as ICompDoc
    compdoc.value = { ...draft }
    allocation.value = null
    checkedVersion.value = undefined
    allocationPollError.value = ''
    allocationSubmitting.value = false
    allocationOperationId.value = createUuid()
    numberSource.value = 'manual'
    numberingConfigured.value = false
    numberingAvailable.value = false
    numberingFormats.value = []
    numberingFormat.value = null
    showModal.value = true
    if (canIntegrate.value && canWrite.value) void loadNumberingOptions()
  }

  function closeModal(): void {
    editorRevision += 1
    monitor.stop()
    showModal.value = false
  }

  function isCurrentEditor(revision: number): boolean {
    return (
      !disposed &&
      showModal.value &&
      revision === editorRevision &&
      openedProject === compdocStore.getProjectName
    )
  }

  function handleVisibilityChange(visible: boolean): void {
    if (!visible && saving.value) return
    if (!visible && allocationActive.value) {
      window.$message.info('Wait for the current numbering request to finish before closing.')
      return
    }
    if (visible || allocation.value || !isDirty.value) {
      if (visible) showModal.value = true
      else closeModal()
      return
    }
    const revision = editorRevision
    void confirmLeave().then((confirmed) => {
      if (confirmed && isCurrentEditor(revision)) closeModal()
    })
  }

  async function confirmLeave(): Promise<boolean> {
    if (!showModal.value) return true
    if (saving.value || allocationActive.value) return false
    if (allocation.value || !isDirty.value) return true
    return new Promise((resolve) =>
      window.$dialog.warning({
        title: 'Discard unsaved changes?',
        content: 'Your edits have not been saved.',
        positiveText: 'Discard',
        negativeText: 'Keep editing',
        onPositiveClick: () => resolve(true),
        onNegativeClick: () => resolve(false),
        onAfterLeave: () => resolve(false)
      })
    )
  }

  async function save(): Promise<void> {
    if (readonly.value || !canWrite.value || allocationActive.value || allocation.value) return
    const revision = editorRevision
    if (saving.value || !isCurrentEditor(revision)) return
    saving.value = true
    try {
      if (!(await validateForm(formRef.value))) return
      if (isCurrentEditor(revision) && canWrite.value) await submit(revision)
    } finally {
      if (revision === editorRevision || !showModal.value) saving.value = false
    }
  }

  async function submit(revision: number): Promise<void> {
    if (numberSource.value === 'numarator') {
      if (!canIntegrate.value) return
      if (!numberingFormat.value || !numberingFormats.value.includes(numberingFormat.value)) {
        window.$message.error(
          errorText('Select a cover page number format.', 'Kapak için bir numara biçimi seçin.')
        )
        return
      }
      if (!numberingContext.valid.value) {
        window.$message.error(
          errorText(
            'Load and complete the number format fields.',
            'Numara biçimi alanlarını yükleyip doldurun.'
          )
        )
        return
      }
      await startAllocation()
      return
    }
    if (popupMode.value === 'new') {
      await compdocStore.createCompdoc(compdoc.value)
      if (isCurrentEditor(revision)) closeModal()
      return
    }
    await update()
  }

  async function loadNumberingOptions(afterConnection = false): Promise<void> {
    const revision = editorRevision
    if (allocationSubmitting.value || !canIntegrate.value || !canWrite.value) return
    const documentId = popupMode.value !== 'new' && canEdit.value ? compdoc.value.id : undefined
    allocationSubmitting.value = true
    try {
      const [options, pending] = await Promise.all([
        fetchNumberingOptions(compdocStore.getProjectName),
        documentId
          ? fetchExistingCoverPageAllocation(compdocStore.getProjectName, documentId)
          : Promise.resolve(null)
      ])
      if (!isCurrentEditor(revision)) return
      numberingConfigured.value = options.configured === true
      numberingAvailable.value = options.available
      numberingFormats.value = options.formats
      if (
        !afterConnection ||
        !numberingFormat.value ||
        !options.formats.includes(numberingFormat.value)
      )
        numberingFormat.value = options.formats.length === 1 ? options.formats[0] : null
      if (afterConnection && options.available && !compdoc.value.cover_page_no)
        numberSource.value = 'numarator'
      if (pending) {
        allocation.value = pending
        selectedChapter.value =
          pending.ata_chapter ??
          chapters.value.find((code) => code.replaceAll('-', '') === pending.context_data?.ata) ??
          null
        numberSource.value = 'numarator'
        numberingFormat.value = pending.format_code
        handleAllocationState()
      } else if (!options.available && !allocation.value) {
        numberSource.value = 'manual'
      }
    } catch (error) {
      if (!isCurrentEditor(revision)) return
      numberingAvailable.value = false
      showErrorMessage(formatApiErrorFeedback(error))
    } finally {
      if (isCurrentEditor(revision)) allocationSubmitting.value = false
    }
  }

  async function startAllocation(): Promise<void> {
    if (allocationSubmitting.value) return
    const revision = editorRevision
    allocationSubmitting.value = true
    try {
      const created = await createCoverPageAllocation(
        compdocStore.getProjectName,
        allocationOperationId.value,
        popupMode.value === 'new'
          ? buildCompdocCreatePayload(compdoc.value)
          : buildCompdocUpdatePayload(compdoc.value),
        popupMode.value === 'new' ? undefined : compdoc.value.id,
        numberingFormat.value || undefined,
        numberingContext.payload.value,
        chooseChapter.value ? (numberingIdentity.value.ata ?? undefined) : undefined
      )
      if (!isCurrentEditor(revision)) return
      allocation.value = created
      handleAllocationState()
    } catch (error) {
      if (!isCurrentEditor(revision)) return
      if (getApiErrorCode(error) === 'INTEGRATION_CONNECTION_REQUIRED') {
        numberingAvailable.value = false
      }
      showErrorMessage(formatApiErrorFeedback(error))
    } finally {
      if (isCurrentEditor(revision)) allocationSubmitting.value = false
    }
  }

  async function retryAllocation(): Promise<void> {
    if (
      !allocation.value ||
      !canResume.value ||
      allocationActive.value ||
      !isCurrentEditor(editorRevision)
    )
      return
    const revision = editorRevision
    allocationSubmitting.value = true
    try {
      if (needsCheck.value) {
        await monitor.refresh()
        if (isCurrentEditor(revision) && !allocationPollError.value)
          checkedVersion.value = allocation.value?.version
        return
      }
      const resumed = await resumeCoverPageAllocation(compdocStore.getProjectName, allocation.value)
      if (!isCurrentEditor(revision)) return
      allocation.value = resumed
      handleAllocationState()
    } catch (error) {
      if (!isCurrentEditor(revision)) return
      if (getApiErrorCode(error) === 'INTEGRATION_CONNECTION_REQUIRED') {
        numberingAvailable.value = false
        showErrorMessage(formatApiErrorFeedback(error))
        return
      }
      // A lost response may hide a resumed attempt with a newer version.
      allocationPollError.value = formatApiErrorFeedback(error)
      showErrorMessage(allocationPollError.value)
    } finally {
      if (isCurrentEditor(revision)) allocationSubmitting.value = false
    }
  }

  function handleAllocationState(): void {
    if (allocation.value?.status === 'completed' && allocation.value.document) {
      if (popupMode.value === 'new') compdocStore.acceptCreatedCompdoc(allocation.value.document)
      else compdocStore.acceptUpdatedCompdoc(allocation.value.document)
      window.$message.success(`Cover page ${allocation.value.number} assigned.`)
      closeModal()
      return
    }
    monitor.schedule()
  }

  onBeforeUnmount(() => {
    disposed = true
    editorRevision += 1
    monitor.stop()
  })

  async function update(): Promise<void> {
    const revision = editorRevision
    const documentId = compdoc.value.id
    if (!documentId) {
      window.$message.error(
        errorText(
          'The document identifier is missing. Reopen the document from the list.',
          'Belge kimliği eksik. Belgeyi listeden tekrar açın.'
        )
      )
      return
    }
    try {
      await compdocStore.updateCompdoc(
        documentId,
        buildCompdocUpdatePayload(compdoc.value, originalCompdoc.value)
      )
      if (isCurrentEditor(revision)) closeModal()
    } catch (error) {
      if (isCurrentEditor(revision)) handleUpdateError(error, documentId)
    }
  }

  function handleUpdateError(error: unknown, documentId: string): void {
    if (error instanceof RequestError && error.status === 409) {
      showConflictDialog(documentId)
    }
  }

  function showConflictDialog(documentId: string): void {
    const draft = compdoc.value
    window.$dialog.warning({
      title: errorText('Document changed', 'Belge değişti'),
      content: errorText(
        'Reload the latest version as a comparison baseline while keeping your draft.',
        'Taslağınız korunacak. Kaydetmeden önce güncel sürümle karşılaştırın.'
      ),
      positiveText: errorText('Reload and compare', 'Güncel sürümle karşılaştır'),
      negativeText: errorText('Keep current draft', 'Taslağı koru'),
      onPositiveClick: () => reloadBaseline(documentId, draft)
    })
  }

  async function reloadBaseline(documentId: string, draft: ICompDoc): Promise<void> {
    const isCurrent = () =>
      !disposed && showModal.value && compdoc.value === draft && draft.id === documentId
    if (!isCurrent()) return
    const latest = await compdocStore.fetchCompdoc(documentId)
    if (!isCurrent()) return
    const baseline = originalCompdoc.value
    conflict.value = {
      opened: comparedFields(baseline),
      attempted: comparedFields(draft)
    }
    // Method details and their numbering token are a single edit across a CAS retry.
    const methodsChanged =
      draft.moc !== baseline.moc ||
      JSON.stringify(draft.moc_values) !== JSON.stringify(baseline.moc_values)
    // Refresh fields the user left alone, preserving intentional edits across the CAS retry.
    for (const key of Object.keys(latest) as Array<keyof ICompDoc>) {
      if (methodsChanged && (key === 'moc' || key === 'moc_values')) continue
      if (JSON.stringify(draft[key]) === JSON.stringify(baseline[key])) {
        Object.assign(draft, { [key]: latest[key] })
      }
    }
    originalCompdoc.value = JSON.parse(JSON.stringify(latest)) as ICompDoc
    compdoc.value.version = latest.version
    // A cover has its own CAS version; never apply it to another number in the user's draft.
    compdoc.value.cover_page_version =
      compdoc.value.cover_page_no.trim() === latest.cover_page_no.trim()
        ? latest.cover_page_version
        : undefined
    window.$message.info('Latest values loaded as the comparison baseline.')
  }

  function setUpdateMode(): void {
    if (canEdit.value) popupMode.value = 'update'
  }

  async function loadHistory(value: { expanded?: boolean }): Promise<void> {
    if (!shouldLoadCompdocHistory(compdoc.value, value.expanded) || !compdoc.value.id) return
    const revision = editorRevision
    const id = compdoc.value.id
    const history = await compdocStore.fetchHistory(id)
    if (!isCurrentEditor(revision) || id !== compdoc.value.id) return
    compdoc.value.history = history.map(formatHistoryDate)
  }

  return {
    compdoc,
    conflict,
    allocationActive,
    canResume,
    needsCheck,
    allocationFailed,
    allocationMessage,
    formRef,
    saving,
    confirmLeave,
    formReadonly,
    handleVisibilityChange,
    loadHistory,
    loadNumberingOptions,
    openModal,
    originalCompdoc,
    numberingContext,
    selectedChapter,
    chooseChapter,
    chapters,
    numberingAvailable,
    numberingConfigured,
    numberingFormats,
    numberingFormat,
    numberSource,
    popupMode,
    rules,
    retryAllocation,
    save,
    setUpdateMode,
    showModal
  }
}

function formatHistoryDate(item: IHistory): IHistory {
  return { ...item, history_date: isoToTurkishDateTime(item.history_date) }
}
