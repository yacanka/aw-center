import { computed, inject, provide, reactive, type InjectionKey } from 'vue'
import * as api from '@/features/tools/api/ddf'
import { canAssess, type DdfChanges, type DdfDraft, type IDdf } from '@/features/tools/models/ddf'
import { formatApiErrorFeedback, getApiErrorCode, type ErrorFeedback } from '@/shared/api/apiError'
import { usesTurkishErrors } from '@/shared/api/errorLanguage'
import { useLatestRequest } from '@/shared/composables/useLatestRequest'
import { usePaginatedList } from '@/shared/composables/usePaginatedList'
import { notifyError, notifySuccess } from '@/shared/services/notify'
import {
  clampPage,
  compactPaginationQuery,
  type PaginationQuery
} from '@/shared/services/pagination'

type DdfResult<T> = { ok: true; data: T } | { ok: false; code?: string; feedback?: ErrorFeedback }

function importFeedback(cause: unknown): ErrorFeedback {
  const location = (cause as { response?: { data?: { errors?: { row?: number; cell?: number } } } })
    ?.response?.data?.errors
  if (!usesTurkishErrors()) return formatApiErrorFeedback(cause)
  const row = location?.row
  const cell = location?.cell
  if (!row || !Number.isSafeInteger(row) || row < 1)
    return 'Word belgesindeki DDF tablosunu ve gerekli başlıkları kontrol edin.'
  return cell && Number.isSafeInteger(cell) && cell > 0
    ? `DDF tablosunda ${row}. satırın ${cell}. hücresindeki eksik başlığı tamamlayın.`
    : `DDF tablosunun ${row}. satırındaki eksik hücreleri tamamlayın.`
}
export type DdfController = ReturnType<typeof createDdfController>
const ddfControllerKey: InjectionKey<DdfController> = Symbol('ddf-controller')

/** Table and write state belong to one assistant route visit. */
export function createDdfController() {
  let filters: PaginationQuery = {}
  const list = usePaginatedList((page, page_size) =>
    api.fetchDdfPage({ ...filters, page, page_size })
  )
  const writes = useLatestRequest()
  const pending = reactive(new Set<'edit' | number>())
  const saving = computed(() => pending.has('edit'))
  const loading = computed(() => list.loading.value || saving.value)

  function fetchDdf(query?: PaginationQuery) {
    if (query) {
      const { page = 1, page_size = list.pageSize.value, ...values } = query
      filters = compactPaginationQuery(values)
      list.currentPage.value = page
      list.pageSize.value = page_size
    }
    return list.load()
  }

  function clearList() {
    writes.invalidate()
    list.clear()
    filters = {}
    pending.clear()
  }

  /** A failed refresh has its own retry. It must never resubmit a completed write. */
  async function runWrite<T>(
    send: () => Promise<T>,
    onSaved?: (data: T) => void,
    key: 'edit' | number = 'edit'
  ): Promise<DdfResult<T>> {
    const current = writes.capture()
    if (!current() || pending.has(key)) return { ok: false }
    pending.add(key)
    try {
      const data = await send()
      if (!current()) return { ok: false }
      onSaved?.(data)
      await list.load()
      return current() ? { ok: true, data } : { ok: false }
    } catch (error) {
      if (!current()) return { ok: false }
      const code = getApiErrorCode(error)
      if (code === 'DDF_IMPORT_INVALID') return { ok: false, code, feedback: importFeedback(error) }
      if (code !== 'DDF_ASSESSMENT_CONFLICT') notifyError(formatApiErrorFeedback(error))
      if (code === 'DDF_COMMENTS_CONFLICT' || code === 'DDF_ASSESSMENT_CONFLICT') {
        await list.load()
      }
      return { ok: false, code }
    } finally {
      if (current()) pending.delete(key)
    }
  }

  function afterDelete(id: number) {
    if (!list.loading.value && list.items.value.some((row) => row.id === id)) {
      list.currentPage.value = clampPage(
        list.currentPage.value,
        list.total.value - 1,
        list.pageSize.value
      )
    }
    notifySuccess('Deleted successfully.')
  }

  return reactive({
    ddfList: list.items,
    getList: list.items,
    pagination: list.pagination,
    currentPage: list.currentPage,
    pageSize: list.pageSize,
    listError: list.errorMessage,
    loading,
    isLoading: loading,
    saving,
    isAssessing: (id: number) => pending.has(id),
    clearList,
    fetchDdf,
    uploadDdf(body: FormData) {
      return runWrite(
        () => api.uploadDdf(body),
        () => notifySuccess('DDF content successfully read.')
      )
    },
    createDdf(draft: DdfDraft) {
      return runWrite(
        () => api.createDdf(draft),
        () => notifySuccess('New document added successfully.')
      )
    },
    updateDdf(id: number, changes: DdfChanges) {
      return runWrite(
        () => api.updateDdf(id, changes),
        () => notifySuccess('Updated successfully.')
      )
    },
    deleteDdf(id: number) {
      return runWrite(
        () => api.deleteDdf(id),
        () => afterDelete(id)
      )
    },
    deleteDdfs() {
      return runWrite(api.deleteDdfs, ({ message }) => {
        list.clear()
        notifySuccess(message)
      })
    },
    async assessment(record: IDdf): Promise<DdfResult<string[]>> {
      if (!canAssess(record)) return { ok: false }
      return runWrite(() => api.assessDdf(record), undefined, record.id)
    }
  })
}

export function provideDdfController(controller = createDdfController()) {
  provide(ddfControllerKey, controller)
  return controller
}

export function useDdfController(): DdfController {
  const controller = inject(ddfControllerKey)
  if (!controller) throw new Error('DDF controller is outside its route boundary.')
  return controller
}
