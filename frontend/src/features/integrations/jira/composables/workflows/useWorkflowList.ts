import type { ErrorFeedback } from '@/shared/api/apiError'
import type { Ref } from 'vue'
import { usePaginatedList } from '@/shared/composables/usePaginatedList'

/** Only the latest page may update the list, including its error and loading state. */
export function useWorkflowList<T>(
  fetchPage: (page: number, size: number) => Promise<{ results: T[]; count: number }>,
  errorMessage: Ref<ErrorFeedback>,
  pageSize = 10
) {
  const list = usePaginatedList(fetchPage, { pageSize, errorMessage })
  return {
    workflows: list.items,
    totalWorkflows: list.total,
    currentPage: list.currentPage,
    pageSize,
    loadingList: list.loading,
    loadWorkflows: list.load
  }
}
