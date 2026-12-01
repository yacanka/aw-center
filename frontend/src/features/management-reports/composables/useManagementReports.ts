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
import { formatApiError } from '@/shared/api/apiError'
import { saveBlobAsFile } from '@/shared/services/download'

export function useManagementReports(userId?: number) {
  const scopeStorage = userId ? 'management-reports.scope:' + userId : null
  let pendingCapture: { input: string; key: string } | null = null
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
  const note = ref('')
  const baseline = ref<string | null>(null)
  const loading = ref(false)
  const downloading = ref(false)
  const error = ref('')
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
      if (request.isCurrent()) error.value = formatApiError(cause)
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
      if (request.isCurrent()) error.value = formatApiError(cause)
    }
  }

  async function loadReport(mode: 'live' | 'save' | 'saved', id?: string) {
    const request = guard.begin()
    pdfGuard.cancel()
    downloading.value = false
    loading.value = true
    error.value = ''
    // Do not retain old report data while another selection is loading or denied.
    envelope.value = null
    try {
      let result: ReportEnvelope
      if (mode === 'saved' && id) {
        result = await fetchSavedReport(id, baseline.value || undefined, request.signal)
      } else if (mode === 'save') {
        const input = JSON.stringify([scope(), title.value.trim(), note.value])
        if (pendingCapture?.input !== input) pendingCapture = { input, key: crypto.randomUUID() }
        result = await captureReport(
          scope(),
          title.value.trim(),
          note.value,
          request.signal,
          pendingCapture.key
        )
      } else {
        result = await fetchReportOverview(scope(), request.signal)
      }
      if (!request.isCurrent()) return
      envelope.value = result
      if (mode === 'save') {
        pendingCapture = null
        title.value = ''
        note.value = ''
        await Promise.all([loadHistory(), findBaselines()])
      }
    } catch (cause) {
      if (request.isCurrent()) error.value = formatApiError(cause)
    } finally {
      if (request.isCurrent()) loading.value = false
    }
  }

  async function changeScope(value: string[]) {
    guard.cancel()
    historyGuard.cancel()
    pdfGuard.cancel()
    loading.value = false
    downloading.value = false
    baselineGuard.cancel()
    moreBaselines.value = false
    baselineResults.value = null
    if (scopeStorage) writeJson(scopeStorage, value)
    selected.value = value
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
      if (request.isCurrent()) error.value = formatApiError(cause)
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
      const saved = scopeStorage ? readJson<unknown>(scopeStorage, null) : null
      await changeScope(
        Array.isArray(saved) ? allowed.filter((slug) => saved.includes(slug)) : allowed
      )
    } catch (cause) {
      if (request.isCurrent()) error.value = formatApiError(cause)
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
