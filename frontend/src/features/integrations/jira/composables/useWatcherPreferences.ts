import { showErrorMessage } from '@/shared/services/notify'
import { ref } from 'vue'
import { formatApiErrorFeedback } from '@/shared/api/apiError'
import { useLatestRequest } from '@/shared/composables/useLatestRequest'
import {
  fetchWatcherPreferences,
  updateWatcherPreferences,
  type WatcherPreferences
} from '../api/watcher'

/** A save in the settings dialog supersedes earlier reads and optimistic changes. */
export function useWatcherPreferences() {
  const preferences = ref<WatcherPreferences>({ outstanding_only: false, detail_fields: {} })
  const preferencesLoading = ref(true)

  const request = useLatestRequest()

  function applyPreferences(value: WatcherPreferences) {
    if (request.isDisposed()) return
    request.invalidate()
    preferences.value = value
    preferencesLoading.value = false
  }

  async function loadPreferences() {
    const current = request.begin()
    try {
      const result = await fetchWatcherPreferences()
      if (current()) preferences.value = result
    } catch (error) {
      if (current()) showErrorMessage(formatApiErrorFeedback(error))
    } finally {
      if (current()) preferencesLoading.value = false
    }
  }

  async function saveOutstanding(value: boolean): Promise<void> {
    const current = request.begin()
    const previous = preferences.value.outstanding_only
    preferences.value.outstanding_only = value
    preferencesLoading.value = true
    try {
      const result = await updateWatcherPreferences({ outstanding_only: value })
      if (current()) preferences.value = result
    } catch (error) {
      if (current()) {
        preferences.value.outstanding_only = previous
        showErrorMessage(formatApiErrorFeedback(error))
      }
    } finally {
      if (current()) preferencesLoading.value = false
    }
  }

  return { preferences, preferencesLoading, applyPreferences, loadPreferences, saveOutstanding }
}
