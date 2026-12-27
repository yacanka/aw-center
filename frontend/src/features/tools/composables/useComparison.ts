import { useIdempotentAction } from '@/shared/composables/useIdempotentAction'
import { computed, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { usePageJob } from '@/features/jobs/composables/usePageJob'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import {
  comparisonFamily,
  enqueueComparison,
  fetchComparisonPresets,
  fetchInspection,
  type ComparisonOptions,
  type ComparisonPreset,
  type ComparisonInspection,
  type ExcelSelection,
  type ComparisonInput
} from '@/features/tools/api/unifiedComparison'

/** A suggested worksheet, header or row identity needs explicit review when uncertain. */
export function canSkipTableReview(data: ComparisonInspection) {
  return (
    !data.matching.requires_input &&
    !data.matching.ambiguous_count &&
    ['keys', 'content'].includes(data.matching.method) &&
    [data.first, data.second].every(
      (table) =>
        table.sheets.length === 1 &&
        table.excluded_rows === 0 &&
        table.header_confirmation_required === false
    )
  )
}

/** Keep uploads, inspected snapshots and requests tied to one visible file pair. */
export function useComparison() {
  const monitor = usePageJob('comparison_job')
  const first = ref<File | null>(null)
  const second = ref<File | null>(null)
  const presets = ref<ComparisonPreset[]>([])
  const options = ref<ComparisonOptions>({
    preset: 'balanced',
    equal_ratio: 0.92,
    weak_equal_ratio: 0.7,
    output_type: 'word'
  })
  const inspection = ref<ComparisonInspection | null>(null)
  const inspectionId = ref<string | null>(null)
  const selection = ref<ExcelSelection>({})
  const queueing = ref(false)
  const loadingInspection = ref(false)
  const error = ref<ErrorFeedback>('')
  const inspectedSignature = ref('')
  let generation = 0
  let disposed = false
  let continueInspection: string | null = null
  const submission = useIdempotentAction()
  let inspectedJobId = ''

  const family = computed(() =>
    first.value ? comparisonFamily(first.value.name) : inspectionId.value ? 'excel' : null
  )
  const fileError = computed(() => {
    if (first.value?.size === 0 || second.value?.size === 0) return 'Choose non-empty files.'
    if (
      (first.value && !comparisonFamily(first.value.name)) ||
      (second.value && !comparisonFamily(second.value.name))
    ) {
      return 'Use DOCX/DOCM, XLSX/XLSM or PDF files.'
    }
    if (
      first.value &&
      second.value &&
      comparisonFamily(first.value.name) !== comparisonFamily(second.value.name)
    ) {
      return 'Both files must be the same type: Word, Excel or PDF.'
    }
    return ''
  })
  const validOptions = computed(
    () =>
      Number.isFinite(options.value.equal_ratio) &&
      Number.isFinite(options.value.weak_equal_ratio) &&
      options.value.weak_equal_ratio > 0 &&
      options.value.weak_equal_ratio <= options.value.equal_ratio &&
      options.value.equal_ratio <= 1
  )
  const busy = computed(() => queueing.value || monitor.active.value || loadingInspection.value)
  const signature = () =>
    JSON.stringify({
      selection: selection.value,
      preset: options.value.preset,
      equal: options.value.equal_ratio,
      weak: options.value.weak_equal_ratio
    })
  const dirty = computed(() =>
    Boolean(inspection.value && inspectedSignature.value !== signature())
  )
  const hasInput = computed(() =>
    Boolean((first.value && second.value && !fileError.value) || inspectionId.value)
  )
  const canInspect = computed(
    () =>
      !busy.value &&
      hasInput.value &&
      family.value === 'excel' &&
      validOptions.value &&
      presets.value.length > 0
  )
  const canCompare = computed(
    () =>
      !busy.value &&
      hasInput.value &&
      validOptions.value &&
      presets.value.length > 0 &&
      (family.value !== 'excel' ||
        !inspection.value ||
        dirty.value ||
        (!inspection.value.matching.requires_input && !inspection.value.matching.ambiguous_count))
  )

  function setFile(side: 'first' | 'second', file: File | null) {
    generation++
    if (side === 'first') first.value = file
    else second.value = file
    inspection.value = null
    inspectionId.value = null
    selection.value = {}
    inspectedSignature.value = ''
    inspectedJobId = ''
    monitor.reset()
    error.value = ''
    continueInspection = null
    submission.reset()
    if (side === 'first') options.value.output_type = family.value === 'excel' ? 'excel' : 'word'
  }

  function setPreset(preset: string) {
    options.value.preset = preset
    const chosen = presets.value.find((item) => item.id === preset)
    if (chosen) {
      options.value.equal_ratio = chosen.equal_ratio
      options.value.weak_equal_ratio = chosen.weak_equal_ratio
    }
  }

  function updateSelection(value: ExcelSelection) {
    selection.value = value
  }

  async function start(inspecting: boolean, proceed = false) {
    if (!(inspecting ? canInspect.value : canCompare.value)) return
    const input: ComparisonInput = inspectionId.value
      ? { inspectionId: inspectionId.value }
      : { files: [first.value!, second.value!] }
    const fingerprint = JSON.stringify({
      generation,
      inspecting,
      inspection: inspectionId.value,
      options: options.value,
      selection: selection.value
    })
    const version = generation
    queueing.value = true
    error.value = ''
    try {
      const next = await submission.run(fingerprint, (key) =>
        enqueueComparison(
          inspecting,
          input,
          options.value,
          key,
          inspecting ? selection.value : undefined
        )
      )
      if (disposed || generation !== version) return
      continueInspection = inspecting && proceed ? next.id : null
      if (inspecting) inspectedJobId = ''
      monitor.setJob(next, true, !inspecting)
    } catch (caught) {
      if (!disposed && generation === version) error.value = formatApiErrorFeedback(caught)
    } finally {
      queueing.value = false
    }
  }

  async function loadInspection(id: string) {
    const version = generation
    const proceed = continueInspection === id
    continueInspection = null
    inspectedJobId = id
    loadingInspection.value = true
    try {
      const data = await fetchInspection(id)
      if (disposed || generation !== version || monitor.job.value?.id !== id) return
      inspection.value = data
      inspectionId.value = id
      selection.value = structuredClone(data.selection)
      options.value = { ...data.options }
      inspectedSignature.value = signature()
      if (proceed && canSkipTableReview(data)) {
        loadingInspection.value = false
        await start(false)
      }
    } catch (caught) {
      if (!disposed && generation === version) {
        error.value = formatApiErrorFeedback(caught)
        inspectedJobId = ''
      }
    } finally {
      loadingInspection.value = false
    }
  }

  watch(
    () => [monitor.job.value?.id, monitor.job.value?.status],
    async () => {
      const job = monitor.job.value
      if (job?.status !== 'succeeded') return
      if (job.kind === 'comparison.inspect' && inspectedJobId !== job.id)
        await loadInspection(job.id)
    }
  )
  onMounted(async () => {
    try {
      presets.value = (await fetchComparisonPresets()).presets
    } catch (caught) {
      error.value = formatApiErrorFeedback(caught)
    }
  })
  onBeforeUnmount(() => {
    disposed = true
    generation++
  })

  return {
    ...monitor,
    first,
    second,
    family,
    fileError,
    options,
    presets,
    inspection,
    selection,
    queueing,
    loadingInspection,
    error,
    dirty,
    busy,
    canInspect,
    canCompare,
    validOptions,
    setFile,
    setPreset,
    updateSelection,
    inspect: () => start(true),
    compare: () => start(family.value === 'excel' && (!inspection.value || dirty.value), true),
    retryInspection: () => monitor.job.value && loadInspection(monitor.job.value.id)
  }
}
