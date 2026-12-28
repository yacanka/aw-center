import { useIdempotentAction } from '@/shared/composables/useIdempotentAction'
import { getTodayEUFormat } from '@/shared/utils/time'
import { readJson, writeJson } from '@/shared/services/storage'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import type {
  ReportEnvelope,
  ReportPage,
  ReportProjectOption
} from '@/features/management-reports/models/managementReports'
import {
  captureReport,
  downloadReportPdf,
  fetchReportHistory,
  fetchReportOptions,
  fetchReportOverview,
  fetchSavedReport
} from '@/features/management-reports/api/managementReports'
import {
  compatibleBaselines,
  createReportRequestGuard,
  normalizeReportScope
} from '@/features/management-reports/services/managementReportHelpers'
import {
  formatApiErrorFeedback,
  getApiErrorCode,
  RequestError,
  type ErrorFeedback
} from '@/shared/api/apiError'
import { errorText } from '@/shared/api/errorLanguage'
import { saveBlobAsFile } from '@/shared/services/download'

export function useManagementReports(userId?: number) {
  const scopeStorage = userId ? 'management-reports.scope:' + userId : null
  const capture = useIdempotentAction()
  const baselineGuard = createReportRequestGuard()
  const baselineSearch = ref('')
  const baselinePage = ref(1)
  const moreBaselines = ref(false)
  const baselineResults = ref<ReportPage['results'] | null>(null)
  const options = ref<ReportProjectOption[]>([])
  const selected = ref<string[]>([])
  const envelope = ref<ReportEnvelope | null>(null)
  const history = ref<ReportPage>({ count: 0, next: null, previous: null, results: [] })
  const page = ref(1)
  const title = ref('')
  let previousTitle = ''
  function suggestTitle() {
    const names = options.value
      .filter((item) => selected.value.includes(item.slug))
      .map((item) => item.display_name)
    const scopeName =
      names.length === options.value.length && names.length > 1 ? 'All projects' : names.join(', ')
    const generated = scopeName ? scopeName.slice(0, 100) + ' · ' + getTodayEUFormat() : ''
    if (title.value === previousTitle) title.value = generated
    previousTitle = generated
  }
  const note = ref('')
  const baseline = ref<string | null>(null)
  const loading = ref(false)
  const downloading = ref(false)
  const error = ref<ErrorFeedback>('')
  const checkHistory = ref(false)
  const initialized = ref(false)
  const guard = createReportRequestGuard()
  const historyGuard = createReportRequestGuard()
  const pdfGuard = createReportRequestGuard()
  const report = computed(() => envelope.value?.report || null)
  const baselines = computed(() =>
    report.value
      ? compatibleBaselines(baselineResults.value ?? history.value.results, report.value)
      : []
  )

  function scope() {
    return normalizeReportScope(
      selected.value,
      options.value.map((option) => option.slug)
    )
  }

  async function loadHistory(nextPage = 1) {
    const request = historyGuard.begin()
    try {
      const result = await fetchReportHistory(scope(), nextPage, request.signal)
      if (!request.isCurrent()) return
      history.value = result
      page.value = nextPage
    } catch (cause) {
      if (request.isCurrent()) error.value = formatApiErrorFeedback(cause)
    }
  }

  async function findBaselines(search = '', nextPage = 1) {
    const current = report.value
    if (!current?.id) return
    const request = baselineGuard.begin()
    baselineSearch.value = search
    moreBaselines.value = false
    if (nextPage === 1) baselineResults.value = []
    try {
      const result = await fetchReportHistory(current.project_slugs, nextPage, request.signal, {
        compatible_with: current.id,
        search
      })
      if (!request.isCurrent() || report.value?.id !== current.id) return
      baselineResults.value =
        nextPage === 1 ? result.results : [...(baselineResults.value ?? []), ...result.results]
      baselinePage.value = nextPage
      moreBaselines.value = Boolean(result.next)
    } catch (cause) {
      if (request.isCurrent()) error.value = formatApiErrorFeedback(cause)
    }
  }

  async function loadReport(mode: 'live' | 'save' | 'saved', id?: string) {
    const request = guard.begin()
    pdfGuard.cancel()
    downloading.value = false
    loading.value = true
    checkHistory.value = false
    error.value = ''
    // Do not retain old report data while another selection is loading or denied.
    envelope.value = null
    try {
      let result: ReportEnvelope
      if (mode === 'saved' && id) {
        result = await fetchSavedReport(id, baseline.value || undefined, request.signal)
      } else if (mode === 'save') {
        const input = JSON.stringify([scope(), title.value.trim(), note.value])
        result = await capture.run(input, (key) =>
          captureReport(scope(), title.value.trim(), note.value, request.signal, key)
        )
      } else {
        result = await fetchReportOverview(scope(), request.signal)
      }
      if (!request.isCurrent()) return
      envelope.value = result
      if (mode === 'save') {
        title.value = ''
        previousTitle = ''
        suggestTitle()
        note.value = ''
        await Promise.all([loadHistory(), findBaselines()])
      }
    } catch (cause) {
      if (!request.isCurrent()) return
      const status =
        cause instanceof RequestError
          ? cause.status
          : (cause as { response?: { status?: number } } | null)?.response?.status
      if (
        mode === 'save' &&
        (!status ||
          status >= 500 ||
          status === 408 ||
          getApiErrorCode(cause) === 'REPORT_CAPTURE_CONFLICT')
      ) {
        checkHistory.value = true
        error.value = errorText(
          'Saving could not be confirmed. Check the saved reports before saving again.',
          'Kayıt doğrulanamadı. Tekrar kaydetmeden önce kayıtlı raporları kontrol edin.'
        )
        await loadHistory()
      } else error.value = formatApiErrorFeedback(cause)
    } finally {
      if (request.isCurrent()) loading.value = false
    }
  }

  async function changeScope(value: string[]) {
    checkHistory.value = false
    guard.cancel()
    historyGuard.cancel()
    pdfGuard.cancel()
    loading.value = false
    downloading.value = false
    baselineGuard.cancel()
    moreBaselines.value = false
    baselineResults.value = null
    if (scopeStorage) {
      try {
        writeJson(scopeStorage, value)
      } catch {
        /* Optional when browser storage is unavailable. */
      }
    }
    selected.value = value
    suggestTitle()
    envelope.value = null
    baseline.value = null
    error.value = ''
    history.value = { count: 0, next: null, previous: null, results: [] }
    page.value = 1
    if (value.length) await Promise.all([loadReport('live'), loadHistory()])
  }

  async function openSaved(id: string) {
    baseline.value = null
    baselineResults.value = null
    await loadReport('saved', id)
    await findBaselines()
  }

  async function compare(value: string | null) {
    const id = report.value?.id
    baseline.value = value
    if (id) await loadReport('saved', id)
  }

  async function download(risks: string[] = []) {
    const id = report.value?.id
    if (!id) return
    const request = pdfGuard.begin()
    downloading.value = true
    error.value = ''
    try {
      const blob = await downloadReportPdf(id, baseline.value || undefined, request.signal, risks)
      if (!request.isCurrent()) return
      saveBlobAsFile(blob, `Management Report ${id}.pdf`)
    } catch (cause) {
      if (request.isCurrent()) error.value = formatApiErrorFeedback(cause)
    } finally {
      if (request.isCurrent()) downloading.value = false
    }
  }

  onMounted(async () => {
    const request = guard.begin()
    loading.value = true
    try {
      const projects = await fetchReportOptions(request.signal)
      if (!request.isCurrent()) return
      options.value = projects
      initialized.value = true
      const allowed = projects.map((option) => option.slug)
      let saved: unknown
      try {
        saved = scopeStorage ? readJson<unknown>(scopeStorage, null) : null
      } catch {
        saved = null
      }
      const restored = Array.isArray(saved) ? allowed.filter((slug) => saved.includes(slug)) : []
      await changeScope(allowed.length > 1 && Array.isArray(saved) ? restored : allowed)
    } catch (cause) {
      if (request.isCurrent()) error.value = formatApiErrorFeedback(cause)
    } finally {
      if (request.isCurrent()) loading.value = false
    }
  })
  onBeforeUnmount(() => {
    baselineGuard.cancel()
    guard.cancel()
    historyGuard.cancel()
    pdfGuard.cancel()
  })

  return {
    options,
    selected,
    envelope,
    report,
    history,
    page,
    title,
    note,
    baseline,
    baselines,
    findBaselines,
    moreBaselines,
    nextBaselines: () => findBaselines(baselineSearch.value, baselinePage.value + 1),
    loading,
    downloading,
    error,
    checkHistory,
    initialized,
    changeScope,
    loadHistory,
    openSaved,
    compare,
    refresh: () => {
      baseline.value = null
      return loadReport('live')
    },
    save: () => {
      baseline.value = null
      return loadReport('save')
    },
    download
  }
}
