import { onScopeDispose, watch, type WatchSource } from 'vue'

/** Invalidate stale reads immediately, then run one search after typing stops.
 * Cancel the timer when the user explicitly submits or clears the form.
 */
export function useDebouncedSearch(
  sources: WatchSource<string>[],
  search: () => void,
  { delayMs = 250, invalidate }: { delayMs?: number; invalidate?: () => void } = {}
) {
  let timer: ReturnType<typeof setTimeout> | undefined
  function cancel() {
    clearTimeout(timer)
    timer = undefined
  }
  watch(
    sources,
    () => {
      cancel()
      invalidate?.()
      timer = setTimeout(search, delayMs)
    },
    { flush: 'sync' }
  )
  onScopeDispose(cancel)
  return cancel
}
