import { computed, ref, shallowRef, type Ref } from 'vue'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { useLatestRequest } from '@/shared/composables/useLatestRequest'
import { clampPage, isInvalidPage, type PaginationMeta } from '@/shared/services/pagination'

type Page<T> = { results: T[]; count: number; next?: string | null; previous?: string | null }
type ListOptions = {
  pageSize?: number
  errorMessage?: Ref<ErrorFeedback>
  onError?: (message: ErrorFeedback) => void
}

const emptyPage = (): PaginationMeta => ({ count: 0, next: null, previous: null })

/** Only the latest read may publish a page, its metadata, or an error. */
export function usePaginatedList<T>(
  fetchPage: (page: number, size: number) => Promise<Page<T>>,
  options: ListOptions = {}
) {
  const request = useLatestRequest()
  const items = shallowRef<T[]>([])
  const pagination = ref(emptyPage())
  const total = computed(() => pagination.value.count)
  const currentPage = ref(1)
  const pageSize = ref(options.pageSize ?? 10)
  const loading = ref(false)
  const errorMessage = options.errorMessage ?? ref<ErrorFeedback>('')

  async function load() {
    if (request.isDisposed()) return
    const current = request.begin()
    const page = currentPage.value
    const size = pageSize.value
    loading.value = true
    try {
      // After a deletion DRF can return 404 before it can provide a new count.
      // Bound recovery to a single retry under the same request owner.
      const first = await fetchPage(page, size).catch((error) => {
        if (page <= 1 || !isInvalidPage(error)) throw error
        return null
      })
      if (!current()) return
      const target = first ? clampPage(page, first.count, size) : 1
      const data = first && target === page ? first : await fetchPage(target, size)
      if (!current()) return
      if (clampPage(target, data.count, size) !== target) throw new Error('Invalid page.')
      currentPage.value = target
      items.value = data.results
      pagination.value = {
        count: data.count,
        next: data.next ?? null,
        previous: data.previous ?? null
      }
      errorMessage.value = ''
    } catch (error) {
      if (!current()) return
      errorMessage.value = formatApiErrorFeedback(error)
      options.onError?.(errorMessage.value)
    } finally {
      if (current()) loading.value = false
    }
  }

  function clear() {
    request.invalidate()
    currentPage.value = 1
    items.value = []
    pagination.value = emptyPage()
    errorMessage.value = ''
    loading.value = false
  }

  return { items, total, currentPage, pageSize, pagination, loading, errorMessage, load, clear }
}
