import { afterEach, describe, expect, it, vi } from 'vitest'
import { AxiosError, type AxiosAdapter } from 'axios'
import { formatApiErrorFeedback } from '@/shared/api/apiError'
import { handleRequest } from '@/shared/composables/promise'
import {
  apiClient,
  cancelSessionScopedRequests,
  registerAuthenticationFailureHandler
} from '@/shared/api/http'

afterEach(() => {
  cancelSessionScopedRequests()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('authentication errors in binary downloads', () => {
  it('retains the cause when an adapter resolves a non-success status', async () => {
    const adapter: AxiosAdapter = async (config) => ({
      config,
      headers: {},
      status: 409,
      statusText: 'Conflict',
      data: {
        code: 'VERSION_CONFLICT',
        detail: 'The document changed.',
        recovery_hint: 'Reload the document.'
      }
    })
    const notify = vi.fn()
    const request = apiClient.put('test/', {}, { adapter })
    await expect(handleRequest(request, undefined, notify)).rejects.toMatchObject({
      status: 409,
      code: 'VERSION_CONFLICT',
      message: 'The document changed.'
    })
    expect(notify).toHaveBeenCalledWith({
      detail: 'The document changed.',
      hint: 'Reload the document.'
    })
  })

  it('preserves specific non-authentication download failures across handleRequest', async () => {
    const payload = {
      detail: 'The job result has expired.',
      code: 'JOB_OUTPUT_MISSING',
      recovery_hint: 'Check the original job in Job Center.',
      request_id: 'internal-only'
    }
    const adapter: AxiosAdapter = async (config) => {
      throw new AxiosError('Not found', 'ERR_BAD_REQUEST', config, undefined, {
        data: new Blob([JSON.stringify(payload)], { type: 'application/json; charset=utf-8' }),
        status: 404,
        statusText: 'Not found',
        headers: {},
        config
      })
    }
    const notify = vi.fn()
    const request = apiClient.get('jobs/example/download/', { responseType: 'blob', adapter })
    const error = await handleRequest(request, undefined, notify).catch((reason) => reason)
    expect(error).toMatchObject({ status: 404, code: payload.code })
    expect(notify).toHaveBeenCalledWith({ detail: payload.detail, hint: payload.recovery_hint })
    expect(formatApiErrorFeedback(error)).toEqual(notify.mock.calls[0][0])
  })

  it('distinguishes an offline browser when no response exists', async () => {
    vi.stubGlobal('navigator', { onLine: false })
    const notify = vi.fn()
    const request = Promise.reject(new AxiosError('technical details', 'ERR_NETWORK'))
    await expect(handleRequest(request, undefined, notify)).rejects.toThrow(/offline/i)
    expect(notify).toHaveBeenCalledWith(
      expect.objectContaining({ hint: expect.stringMatching(/connect/i) })
    )
  })

  it.each(['NOT_AUTHENTICATED', 'PERMISSION_DENIED', 'malformed', 'html', 'oversized'])(
    'invalidates the session only for a bounded JSON NOT_AUTHENTICATED response: %s',
    async (kind) => {
      const handler = vi.fn()
      const unregister = registerAuthenticationFailureHandler(handler)
      const payload = { detail: 'Session expired.', code: kind, request_id: 'download-test' }
      const body = new Blob(
        [
          kind === 'malformed'
            ? '{'
            : kind === 'html'
              ? '<html>gateway</html>'
              : kind === 'oversized'
                ? 'x'.repeat(65537)
                : JSON.stringify(payload)
        ],
        { type: kind === 'html' ? 'text/html' : 'application/json' }
      )
      const adapter: AxiosAdapter = async (config) => {
        throw new AxiosError('Forbidden', 'ERR_BAD_REQUEST', config, undefined, {
          data: body,
          status: 403,
          statusText: 'Forbidden',
          headers: {},
          config
        })
      }
      try {
        const failure = await apiClient
          .get('management-reports/reports/example/pdf/', {
            responseType: 'blob',
            adapter
          })
          .catch((error) => error)
        expect(handler).toHaveBeenCalledTimes(kind === 'NOT_AUTHENTICATED' ? 1 : 0)
        expect(failure.response.status).toBe(403)
        if (kind === 'NOT_AUTHENTICATED' || kind === 'PERMISSION_DENIED') {
          expect(failure.response.data).toEqual(payload)
        } else {
          expect(failure.response.data).toBe(body)
        }
      } finally {
        unregister()
      }
    }
  )
})

describe('request abort ownership', () => {
  it.each([
    'success',
    'network',
    'timeout',
    'pre-aborted',
    'malformed-cookie',
    'circular-json',
    'adapter-error'
  ] as const)('releases merged listeners after %s', async (outcome) => {
    const active = new Map<AbortSignal, Set<unknown>>()
    const originalAdd = AbortSignal.prototype.addEventListener
    const originalRemove = AbortSignal.prototype.removeEventListener
    vi.spyOn(AbortSignal.prototype, 'addEventListener').mockImplementation(function (
      this: AbortSignal,
      ...args: Parameters<AbortSignal['addEventListener']>
    ) {
      if (args[0] === 'abort') {
        const listeners = active.get(this) || new Set()
        listeners.add(args[1])
        active.set(this, listeners)
      }
      return originalAdd.apply(this, args)
    })
    vi.spyOn(AbortSignal.prototype, 'removeEventListener').mockImplementation(function (
      this: AbortSignal,
      ...args: Parameters<AbortSignal['removeEventListener']>
    ) {
      if (args[0] === 'abort') active.get(this)?.delete(args[1])
      return originalRemove.apply(this, args)
    })
    const controller = new AbortController()
    if (outcome === 'pre-aborted') controller.abort()
    if (outcome === 'malformed-cookie') vi.stubGlobal('document', { cookie: 'csrftoken=%' })
    const adapter: AxiosAdapter = async (config) => {
      if (outcome === 'adapter-error') throw new Error('Adapter failed before a response.')
      if (outcome === 'network' || outcome === 'timeout') {
        throw new AxiosError(
          'Request failed',
          outcome === 'timeout' ? 'ECONNABORTED' : 'ERR_NETWORK',
          config
        )
      }
      return { data: { ok: true }, status: 200, statusText: 'OK', headers: {}, config }
    }
    const circular: unknown[] = []
    circular.push(circular)
    const request = apiClient.post('test/', outcome === 'circular-json' ? circular : {}, {
      signal: controller.signal,
      adapter
    })
    if (outcome === 'success') expect((await request).data).toEqual({ ok: true })
    else await expect(request).rejects.toBeInstanceOf(Error)

    expect([...active.values()].reduce((count, listeners) => count + listeners.size, 0)).toBe(0)
  })

  it.each(['request', 'session'] as const)(
    'still cancels a pending request from its %s',
    async (source) => {
      const controller = new AbortController()
      let combined: AbortSignal | undefined
      let finish!: () => void
      const adapter: AxiosAdapter = async (config) => {
        combined = config.signal as AbortSignal
        await new Promise<void>((resolve) => (finish = resolve))
        return { data: {}, status: 200, statusText: 'OK', headers: {}, config }
      }
      const request = apiClient.get('test/', { signal: controller.signal, adapter })
      await Promise.resolve()
      await Promise.resolve()
      if (source === 'request') controller.abort()
      else cancelSessionScopedRequests()
      expect(combined?.aborted).toBe(true)
      finish()
      await expect(request).rejects.toMatchObject({ code: 'ERR_CANCELED' })
    }
  )
})
