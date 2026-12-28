/**
 * Opt in only at read sites without existing polling or server retries. A new
 * session must never inherit a pending delay, even between two HTTP requests.
 */
let session = new AbortController()

export function cancelPendingReads() {
  session.abort()
  session = new AbortController()
}

function backoff(error: unknown, minimum: number): number | undefined {
  if (!error || typeof error !== 'object') return
  const { code, response, config } = error as {
    code?: string
    response?: { status?: number; headers?: Record<string, unknown> }
    config?: { method?: string; responseType?: string }
  }
  if (config?.method && config.method.toLowerCase() !== 'get') return
  if (config?.responseType === 'blob' || code === 'ERR_CANCELED') return
  if (!response) return code === 'ERR_NETWORK' ? minimum : undefined
  const headers = response.headers
  const retryAfter = headers?.['retry-after'] ?? headers?.['Retry-After']
  if (
    ![502, 503, 504].includes(response.status ?? 0) &&
    !(response.status === 429 && retryAfter != null)
  )
    return
  if (retryAfter == null) return minimum
  const raw = String(retryAfter).trim()
  const wait = /^\d+$/.test(raw) ? Number(raw) * 1000 : Date.parse(raw) - Date.now()
  // Longer waits belong to the caller's visible recovery action.
  if (!Number.isFinite(wait) || wait > 5000) return
  return Math.max(minimum, wait)
}

function waitForRetry(delay: number, signal: AbortSignal) {
  return new Promise<void>((resolve, reject) => {
    signal.throwIfAborted()
    const timer = setTimeout(() => {
      signal.removeEventListener('abort', cancel)
      resolve()
    }, delay)
    function cancel() {
      clearTimeout(timer)
      reject(signal.reason)
    }
    signal.addEventListener('abort', cancel, { once: true })
  })
}

export async function readWithRetry<T>(
  read: (signal: AbortSignal) => Promise<T>,
  signal?: AbortSignal,
  onRetry?: () => void
): Promise<T> {
  const scope = signal ? AbortSignal.any([session.signal, signal]) : session.signal
  const delays = [1000, 3000]
  for (let attempt = 0; ; attempt++) {
    scope.throwIfAborted()
    try {
      const result = await read(scope)
      scope.throwIfAborted()
      return result
    } catch (error) {
      if (attempt >= delays.length) throw error
      const wait = backoff(error, delays[attempt])
      if (!wait) throw error
      onRetry?.()
      await waitForRetry(wait, scope)
    }
  }
}
