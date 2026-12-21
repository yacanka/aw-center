import { onScopeDispose } from 'vue'

/** Schedule one read at a time. The caller decides whether to rearm after a result. */
export function usePolling(refresh: () => Promise<unknown>, intervalMs = 2000) {
  let timer: ReturnType<typeof setTimeout> | undefined
  let disposed = false

  function stop() {
    clearTimeout(timer)
    timer = undefined
  }

  function schedule(active: boolean) {
    stop()
    if (active && !disposed) timer = setTimeout(refresh, intervalMs)
  }

  onScopeDispose(() => {
    disposed = true
    stop()
  })
  return { schedule, stop }
}
