import { usesTurkishErrors } from './errorLanguage.ts'
import { turkishFeedback } from './turkishErrors.ts'

export const FALLBACK_ERROR_MESSAGE =
  'AW Center received no usable information about the result of this action.'

const verifyResult =
  'Check whether the action completed before submitting it again. If the result is unclear, tell support the page, action and time.'
const sessionStep =
  'Copy any unsaved edits. Reload the page, sign in again and check your access to the selected project.'
const httpFailures: Record<number, [string, string?]> = {
  202: [
    'AW Center accepted the request but has not returned a final result yet.',
    'Wait for processing to finish, then refresh the list. Do not submit the same request again.'
  ],
  400: [
    'AW Center could not read the submitted form.',
    'Check the required fields and file formats. Copy your entries before reloading the form.'
  ],
  401: ['AW Center requires a signed-in session for this action.', sessionStep],
  403: ['AW Center could not verify your session or permission for this action.', sessionStep],
  404: [
    'The requested item or download is no longer available at this address.',
    'Refresh the list and reopen the item. For downloads, check that the result has not expired.'
  ],
  405: [
    'This action is unavailable for the selected item.',
    'Reload the item and use the actions offered for its current state.'
  ],
  408: [
    'The server did not receive the full request in time.',
    'Check your network connection and try a smaller upload if possible.'
  ],
  409: [
    'The change conflicts with the current version of the item.',
    'Copy your edits, reload the item and compare the latest values before saving.'
  ],
  413: [
    'The submission exceeds the server size limit.',
    'Use a smaller file or split the submission into separate batches.'
  ],
  415: [
    'The server does not accept this file or data format.',
    'Export the original in a supported format and select the new copy.'
  ],
  422: [
    'The server could not validate the submitted values.',
    'Review the required fields and check the formats shown on the form.'
  ],
  429: [
    'Too many requests were sent in a short time.',
    'Wait a minute before trying again. Avoid repeated clicks.'
  ],
  500: ['The server stopped processing the request without confirming its result.'],
  502: ['The gateway could not obtain a valid response from the service.'],
  503: [
    'The requested service is temporarily unavailable.',
    'Wait for the service to recover and check whether your last action completed before repeating it.'
  ],
  504: ['The gateway timed out while waiting for the service.']
}

export type ApiErrorPayload = {
  detail: string
  code: string
  errors?: Record<string, unknown>
  retryable?: boolean
  recovery_hint?: string
  request_id?: string
  reason?: string
}

/** Only user-facing fields may reach a message, never the request identifier. */
export type ErrorFeedback = string | { detail: string; hint: string }

/** Retain public recovery guidance when handleRequest rethrows a failure for a page. */
export class RequestError extends Error {
  readonly feedback: ErrorFeedback
  readonly status?: number
  readonly code?: string
  readonly errors?: unknown

  constructor(feedback: ErrorFeedback, status?: number, code?: string, errors?: unknown) {
    super(typeof feedback === 'string' ? feedback : feedback.detail)
    this.name = 'RequestError'
    this.feedback = feedback
    this.status = status
    this.code = code
    this.errors = errors
  }
}

export function errorFeedback(detail: string, hint?: string): ErrorFeedback {
  const nextStep = hint?.trim()
  return nextStep && nextStep !== detail.trim() ? { detail, hint: nextStep } : detail
}

/**
 * Returns true when a payload follows the shared AW Center API error contract.
 */
export function isApiErrorPayload(data: unknown): data is ApiErrorPayload {
  if (!isRecord(data)) return false
  if (typeof data.detail !== 'string' || typeof data.code !== 'string') return false
  if (data.retryable !== undefined && typeof data.retryable !== 'boolean') return false
  return data.recovery_hint === undefined || typeof data.recovery_hint === 'string'
}

/**
 * Keep plain-text consumers separate from interactive recovery guidance.
 */
export function formatApiError(data: unknown): string {
  const feedback = formatApiErrorFeedback(data)
  return typeof feedback === 'string' ? feedback : feedback.detail
}

function resultCheck(data: unknown): string {
  const config = isObjectLike(data) && Reflect.get(data, 'config')
  if (!isRecord(config)) return verifyResult
  if (config.url === 'session/' && config.method === 'post') {
    return 'Reload AW Center to check whether you are signed in. Enter your credentials again only if the login form reappears.'
  }
  if (config.url === 'tools/outlook/msg/download/') {
    return 'Check your browser downloads first. If the attachment is missing, open the original MSG file again to get a new download link.'
  }
  if (config.method === 'get') {
    return config.responseType === 'blob'
      ? 'Check your browser downloads. If the file is missing, reopen the original result and download it again.'
      : 'Check that AW Center opens in another tab. When it responds, refresh this list or reopen the selected item.'
  }
  return verifyResult
}

/** Keep the hint paired with this particular failure, even for identical messages. */
export function formatApiErrorFeedback(data: unknown, detail?: string): ErrorFeedback {
  const turkish = usesTurkishErrors()
  const feedback = turkish ? localizedFailure(data) : englishFeedback(data, detail)
  const text = typeof feedback === 'string' ? feedback : feedback.detail + ' ' + feedback.hint
  if (text.length <= 4096 && !diagnostic.test(text)) return feedback
  return turkish ? turkishFeedback('') : errorFeedback(FALLBACK_ERROR_MESSAGE, verifyResult)
}

function localizedFailure(data: unknown): ErrorFeedback {
  if (data instanceof RequestError) return data.feedback
  const response = getResponse(data)
  const payload = response ? response.data : data
  const status = typeof response?.status === 'number' ? response.status : undefined
  if (isApiErrorPayload(payload)) return turkishFeedback(payload.code, status, payload.reason)
  const code = isObjectLike(data) ? Reflect.get(data, 'code') : ''
  const feedback = turkishFeedback(typeof code === 'string' ? code : '', status)
  const config = isObjectLike(data) && Reflect.get(data, 'config')
  if (
    !isRecord(config) ||
    typeof feedback === 'string' ||
    !(['ECONNABORTED', 'ETIMEDOUT', 'ERR_NETWORK'].includes(code) || (status && status >= 500))
  )
    return feedback
  if (config.url === 'session/' && config.method === 'post')
    return {
      ...feedback,
      hint: 'Oturumu kontrol etmek için AW Center’ı yenileyin. Yalnızca giriş formu tekrar açılırsa bilgilerinizi girin.'
    }
  if (config.url === 'tools/outlook/msg/download/')
    return {
      ...feedback,
      hint: 'Önce tarayıcının indirilenler listesini kontrol edin. Ek yoksa özgün MSG dosyasını yeniden okuyun.'
    }
  if (config.method === 'get')
    return {
      ...feedback,
      hint:
        config.responseType === 'blob'
          ? 'İndirilenler listesini kontrol edin. Dosya eksikse sonucu tekrar açıp indirin.'
          : 'Bağlantıyı kontrol edip listeyi veya kaydı tekrar açın.'
    }
  return feedback
}

// Plain text rendering prevents markup execution. Do not display diagnostic bodies either.
const diagnostic =
  /<\/?[a-z][^>]*>|traceback \(most recent|\b(?:authorization|set-cookie|cookie|password|secret|token|api[_-]?key)\s*[:=]|\bbearer\s+\S+|[a-z]:[\\/]|\\\\[^\\]+\\|\/(?:home|etc|srv|var|tmp|usr|opt|users)\/|\n\s*at\s.+:\d+/i

function englishFeedback(data: unknown, detail?: string): ErrorFeedback {
  if (data instanceof RequestError) {
    const hint = typeof data.feedback === 'string' ? undefined : data.feedback.hint
    return errorFeedback(detail ?? data.message, hint)
  }
  const response = getResponse(data)
  const payload = response ? response.data : data
  if (isApiErrorPayload(payload) && payload.detail.trim()) {
    return errorFeedback(detail ?? payload.detail, payload.recovery_hint)
  }
  // A proxy may return HTML or a raw diagnostic. Only trust the standard API body above.
  if (response && typeof response.status === 'number') {
    const [message, hint] = httpFailures[response.status] ?? [
      `The server returned HTTP ${response.status} without an explanation.`
    ]
    return errorFeedback(detail ?? message, hint ?? resultCheck(data))
  }
  if (isObjectLike(data)) {
    const code = Reflect.get(data, 'code')
    if (code === 'ECONNABORTED' || code === 'ETIMEDOUT') {
      return errorFeedback(
        detail ?? 'The request reached its time limit before AW Center confirmed the result.',
        resultCheck(data)
      )
    }
    if (code === 'ERR_NETWORK') {
      return globalThis.navigator?.onLine === false
        ? errorFeedback(
            detail ?? 'Your browser is offline.',
            'Reconnect to the network. Check whether your last change was saved before sending it again.'
          )
        : errorFeedback(
            detail ?? 'Your browser could not reach AW Center.',
            'Check the network connection and whether AW Center opens in another tab. Verify saved changes before resubmitting.'
          )
    }
    if (code === 'ERR_CANCELED') return 'The request was cancelled before a result was received.'
    if (response || Reflect.get(data, 'isAxiosError')) {
      return errorFeedback(
        detail ?? 'The browser did not receive a usable response from AW Center.',
        resultCheck(data)
      )
    }
  }
  if (data instanceof SyntaxError)
    return errorFeedback(
      detail ?? 'The browser could not read the data format.',
      'Check the data format. If the data came from AW Center, reopen the page and report the action that triggered this message.'
    )
  if (data instanceof TypeError || data instanceof ReferenceError || data instanceof RangeError) {
    return errorFeedback(
      detail ?? 'The page could not process the data for this action.',
      'Copy your unsaved edits and reopen the page. If this happens again, tell support which field or action triggered it.'
    )
  }
  if (data instanceof Error && data.message.trim()) return detail ?? data.message
  if (typeof data === 'string' && data.trim() && !data.trimStart().startsWith('<'))
    return detail ?? data
  return errorFeedback(detail ?? FALLBACK_ERROR_MESSAGE, verifyResult)
}

/** Returns the stable API error code from either a payload or an HTTP client error. */
export function getApiErrorCode(data: unknown): string | undefined {
  if (data instanceof RequestError) return data.code
  const payload = getResponse(data)?.data ?? data
  return isApiErrorPayload(payload) ? payload.code : undefined
}

function getResponse(data: unknown): Record<string, unknown> | undefined {
  if (!isObjectLike(data)) return undefined
  const response = Reflect.get(data, 'response')
  return isRecord(response) ? response : undefined
}

function isRecord(data: unknown): data is Record<string, unknown> {
  return Object.prototype.toString.call(data) === '[object Object]'
}

function isObjectLike(data: unknown): data is object {
  return typeof data === 'object' && data !== null
}
