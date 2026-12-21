import { onScopeDispose } from 'vue'

/** Invalidate pending results on a new request, an input change or scope disposal. */
export function useLatestRequest() {
  let revision = 0
  let disposed = false

  onScopeDispose(() => {
    disposed = true
  })

  function capture() {
    const current = revision
    return () => !disposed && current === revision
  }

  function invalidate() {
    revision++
  }

  function begin() {
    invalidate()
    return capture()
  }

  return { begin, capture, invalidate, isDisposed: () => disposed }
}
