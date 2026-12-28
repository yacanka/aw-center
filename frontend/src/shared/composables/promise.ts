import { AxiosError, type AxiosResponse } from 'axios'
import { formatApiErrorFeedback, RequestError, type ErrorFeedback } from '@/shared/api/apiError'
import { notifyWarning } from '@/shared/services/notify'
import { isPaginatedResponse } from '@/shared/services/pagination'
import { isAuthenticationFailure } from '@/shared/api/http'
import { errorText } from '@/shared/api/errorLanguage'

type ErrorPayload = Record<string, unknown> | string | null | undefined

type RequestOptions = {
  suppressAuthenticationWarning?: boolean
}

export { RequestError }

function handleAuthenticationFailure(error: AxiosError<ErrorPayload>, options: RequestOptions) {
  if (!isAuthenticationFailure(error)) return
  if (options.suppressAuthenticationWarning) return
  notifyWarning(
    errorText('Login required.', 'Devam etmek için tekrar giriş yapın.'),
    errorText('Authentication Required', 'Oturum açmanız gerekiyor')
  )
}

function handleSuccessfulResponse<T>(response: AxiosResponse<T>) {
  if ([200, 201, 204].includes(response.status)) return response.data

  // Adapters with a custom validateStatus may resolve a failed response.
  // Retain the body so the same field errors and guidance reach the caller.
  throw new AxiosError(
    'Unexpected response status.',
    undefined,
    response.config,
    response.request,
    response
  )
}

/**
 * Executes an HTTP request with shared response parsing, auth cleanup, and error formatting.
 */
export async function handleRequest<T>(
  request: Promise<AxiosResponse<T>>,
  onSuccess: ((data: T) => void) | undefined,
  onError: (errorMsg: ErrorFeedback) => void,
  onFinally?: () => void,
  options: RequestOptions = {}
) {
  try {
    const data = handleSuccessfulResponse(await request)
    const successData = isPaginatedResponse(data)
      ? data.results
      : (data as { message?: T })?.message || data
    onSuccess?.(successData as T)
    return data
  } catch (error) {
    const axiosError = (error ?? {}) as AxiosError<ErrorPayload>
    if (axiosError.code === 'ERR_CANCELED') {
      throw new RequestError(
        errorText('Request cancelled.', 'İstek iptal edildi.'),
        undefined,
        'REQUEST_CANCELLED'
      )
    }
    const errorMessage = formatApiErrorFeedback(error)
    const isAuthFailure = isAuthenticationFailure(axiosError)
    handleAuthenticationFailure(axiosError, options)
    if (!isAuthFailure || options.suppressAuthenticationWarning) onError(errorMessage)
    const payload =
      axiosError.response?.data && typeof axiosError.response.data === 'object'
        ? axiosError.response.data
        : {}
    throw new RequestError(
      errorMessage,
      axiosError.response?.status,
      typeof payload.code === 'string' ? payload.code : undefined,
      payload.errors
    )
  } finally {
    onFinally?.()
  }
}
