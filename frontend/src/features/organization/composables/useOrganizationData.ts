import { onMounted, ref, shallowRef } from 'vue'
import { errorText } from '@/shared/api/errorLanguage'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { useLatestRequest } from '@/shared/composables/useLatestRequest'
import { useProjectCatalogStore } from '@/features/projects/stores/projectCatalog'

/** Requests are scoped to a keyed page or dialog. Retry and navigation discard stale responses. */
export function useOrganizationData<T>(fetchData: () => Promise<T>) {
  const requests = useLatestRequest()
  const data = shallowRef<T>()
  const error = ref<ErrorFeedback>('')
  const loading = ref(true)
  async function load() {
    const current = requests.begin()
    loading.value = true
    error.value = ''
    try {
      const response = await fetchData()
      if (current()) data.value = response
    } catch (e) {
      if (current()) error.value = formatApiErrorFeedback(e)
    } finally {
      if (current()) loading.value = false
    }
  }
  onMounted(load)
  return { data, error, loading, load }
}

/** A failed catalog refresh must not cause a successful mutation to be retried. */
export function useRefreshAccess() {
  const catalog = useProjectCatalogStore()
  return () =>
    void catalog.refreshCatalog().catch(() => {
      window.$message.warning(
        errorText(
          'Saved. Reload to refresh your project access.',
          'Kaydedildi. Proje erişiminizi güncellemek için sayfayı yenileyin.'
        )
      )
    })
}
