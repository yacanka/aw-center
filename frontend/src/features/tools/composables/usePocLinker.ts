import { errorText } from '@/shared/api/errorLanguage'
import { doorsReadiness } from '../models/doorsReadiness'
import { useIdempotentAction } from '@/shared/composables/useIdempotentAction'
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { viewPreferences } from '@/shared/utils/viewPreferences'
import { useSessionStore } from '@/features/session/stores/session'
import { usePageJob } from '@/features/jobs/composables/usePageJob'
import {
  enqueueDoorsRequirementLink,
  fetchDoorsRequirementLinkResult,
  fetchDoorsStatus,
  type DoorsLinkDirection,
  type DoorsRequirementLinkInput,
  type DoorsRequirementLinkResult,
  type DoorsStatus
} from '@/features/integrations/api/doorsAutomation'

type LinkForm = Omit<DoorsRequirementLinkInput, 'direction'> & {
  direction: DoorsLinkDirection | null
}

function validCrop(value: unknown, min: number): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= min && value <= 1_000_000
}

export function usePocLinker() {
  const session = useSessionStore()
  const preferences = viewPreferences(session.getUser.id, 'poc-linker')
  const previous = preferences.read()
  const previousCrop =
    validCrop(previous.start_index, 0) && validCrop(previous.text_length, -1)
      ? { start_index: previous.start_index, text_length: previous.text_length }
      : undefined
  const form = reactive<LinkForm>({
    ref_module_name: '',
    target_module_name: '',
    link_module_name: '',
    ref_attr_poc: '',
    ref_attr_req: '',
    target_attr_poc: '',
    start_index: 0,
    text_length: -1,
    direction: null,
    activeness: false
  })
  const testText = ref('This is test text')
  const worker = ref<DoorsStatus | null>(null)
  const statusLoading = ref(false)
  const queueing = ref(false)
  const result = ref<DoorsRequirementLinkResult | null>(null)
  const resultLoading = ref(false)
  const resultJobId = ref('')
  const submission = useIdempotentAction()
  const pageJob = usePageJob('poc_linker_job')
  const failure = ref<ErrorFeedback>('')
  const resultError = ref<ErrorFeedback>('')
  const uncertain = computed(() => pageJob.job.value?.status === 'reconciliation_required')

  const canCreateLinks = computed(() =>
    Boolean(session.getUser.is_staff || session.getUser.is_superuser)
  )
  const inputHint = computed(() => {
    const modules = [form.ref_module_name, form.target_module_name, form.link_module_name].map(
      (value) => value.trim()
    )
    const attributes = [form.ref_attr_poc, form.ref_attr_req, form.target_attr_poc].map((value) =>
      value.trim()
    )
    if (!modules.every(Boolean))
      return errorText('Complete the three module paths.', 'Üç modülün yolunu da girin.')
    if (modules.some((value) => value.length > 1024))
      return errorText(
        'Each module path must be 1,024 characters or fewer.',
        'Her modül yolu en fazla 1.024 karakter olabilir.'
      )
    if (modules[0].toLowerCase() === modules[1].toLowerCase())
      return errorText(
        'Reference and target modules must be different.',
        'Referans ve hedef modülleri farklı seçin.'
      )
    if (!attributes.every(Boolean))
      return errorText('Complete the three attribute names.', 'Üç öznitelik adını da girin.')
    if (attributes.some((value) => value.length > 256))
      return errorText(
        'Each attribute name must be 256 characters or fewer.',
        'Her öznitelik adı en fazla 256 karakter olabilir.'
      )
    if (!validCrop(form.start_index, 0) || !validCrop(form.text_length, -1))
      return errorText(
        'Use whole numbers up to 1,000,000 for the start index and length.',
        'Başlangıç ve uzunluk için en fazla 1.000.000 olacak şekilde tam sayı girin.'
      )
    return ''
  })
  const canQueue = computed(
    () =>
      Boolean(worker.value?.available) &&
      !statusLoading.value &&
      !(uncertain.value && form.activeness) &&
      !inputHint.value &&
      !queueing.value &&
      !pageJob.active.value &&
      !resultLoading.value &&
      (!form.activeness || (canCreateLinks.value && form.direction !== null))
  )
  const cropPreview = computed(() => {
    const start = form.start_index
    return form.text_length < 0
      ? testText.value.slice(start)
      : testText.value.slice(start, start + form.text_length)
  })
  const readinessMessage = computed(() => doorsReadiness(worker.value))
  const visibleGroups = computed(() => result.value?.groups.slice(0, 200) || [])

  onMounted(loadStatus)
  watch(
    () => form.activeness,
    () => {
      form.direction = null
    },
    { flush: 'sync' }
  )
  watch(pageJob.job, (job) => {
    resultError.value = ''
    if (job?.status === 'succeeded' && job.id !== resultJobId.value) void loadResult(job)
  })

  async function loadStatus(): Promise<void> {
    if (statusLoading.value) return
    statusLoading.value = true
    failure.value = ''
    try {
      worker.value = await fetchDoorsStatus()
    } catch (error) {
      worker.value = null
      failure.value = formatApiErrorFeedback(error)
    } finally {
      statusLoading.value = false
    }
  }

  async function queue(): Promise<void> {
    if (!canQueue.value) return
    const input = normalizedInput()
    const fingerprint = JSON.stringify(input)
    queueing.value = true
    failure.value = ''
    result.value = null
    try {
      const job = await submission.run(fingerprint, (key) =>
        enqueueDoorsRequirementLink(input, key)
      )
      preferences.save({ start_index: input.start_index, text_length: input.text_length })
      form.activeness = false
      pageJob.setJob(job)
      window.$message.success(
        input.activeness ? 'Requirement linking queued.' : 'Requirement link preview queued.'
      )
    } catch (error) {
      failure.value = formatApiErrorFeedback(error)
    } finally {
      queueing.value = false
    }
  }

  async function loadResult(job: NonNullable<typeof pageJob.job.value>): Promise<void> {
    if (resultLoading.value || job.status !== 'succeeded') return
    resultLoading.value = true
    resultError.value = ''
    try {
      const next = await fetchDoorsRequirementLinkResult(job)
      if (pageJob.job.value?.id !== job.id) return
      result.value = next
      resultJobId.value = job.id
    } catch (error) {
      if (pageJob.job.value?.id === job.id) resultError.value = formatApiErrorFeedback(error)
    } finally {
      resultLoading.value = false
    }
  }

  function normalizedInput(): DoorsRequirementLinkInput {
    return {
      ...form,
      // Preview requests require a direction in the API but never create links.
      direction: form.direction ?? 'ref2tar',
      ref_module_name: form.ref_module_name.trim(),
      target_module_name: form.target_module_name.trim(),
      link_module_name: form.link_module_name.trim(),
      ref_attr_poc: form.ref_attr_poc.trim(),
      ref_attr_req: form.ref_attr_req.trim(),
      target_attr_poc: form.target_attr_poc.trim()
    }
  }

  return {
    ...pageJob,
    uncertain,
    failure,
    resultError,
    loadResult,
    inputHint,
    previousCrop,
    worker,
    canCreateLinks,
    canQueue,
    cropPreview,
    form,
    loadStatus,
    queue,
    queueing,
    readinessMessage,
    result,
    resultLoading,
    statusLoading,
    testText,
    visibleGroups
  }
}
