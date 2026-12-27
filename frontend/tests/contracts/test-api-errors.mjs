import assert from 'node:assert/strict'
import test from 'node:test'
import {
  formatApiError,
  formatApiErrorFeedback,
  getApiErrorCode,
  RequestError
} from '../../src/shared/api/apiError.ts'
import { FALLBACK_ERROR_MESSAGE } from '../../src/shared/api/apiError.ts'

test('reads the standard payload from an Axios-style Error object', () => {
  const error = new Error('Request failed with status code 404')
  error.response = {
    data: {
      detail: 'This invitation link is invalid.',
      code: 'INVITATION_INVALID',
      recovery_hint: 'Request a new invitation.',
      request_id: 'private-reference'
    }
  }

  assert.equal(formatApiError(error), 'This invitation link is invalid.')
  assert.deepEqual(formatApiErrorFeedback(error), {
    detail: 'This invitation link is invalid.',
    hint: 'Request a new invitation.'
  })
  assert.equal(error.response.data.request_id, 'private-reference')
})

test('retains help after a request is rethrown without putting it into plain text', () => {
  const feedback = { detail: 'Cannot save.', hint: 'Reload the latest version.' }
  const error = new RequestError(feedback, 409, 'VERSION_CONFLICT')
  assert.equal(formatApiError(error), feedback.detail)
  assert.deepEqual(formatApiErrorFeedback(error), feedback)
  assert.equal(getApiErrorCode(error), 'VERSION_CONFLICT')
})

test('does not offer blank, missing or redundant guidance', () => {
  for (const recovery_hint of [undefined, '   ', 'Already used.']) {
    const error = {
      code: 'INVITATION_USED',
      detail: 'Already used.',
      request_id: 'hidden',
      recovery_hint
    }
    assert.equal(formatApiErrorFeedback(error), 'Already used.')
  }
})

test('keeps the original message for ordinary Error objects', () => {
  assert.equal(formatApiError(new Error('Network unavailable.')), 'Network unavailable.')
})

test('extracts a stable code from an Axios-style Error object', () => {
  const error = new Error('Conflict')
  error.response = {
    data: { detail: 'The reviewed records changed.', code: 'VERSION_CONFLICT' }
  }

  assert.equal(getApiErrorCode(error), 'VERSION_CONFLICT')
  assert.equal(getApiErrorCode(new Error('Network unavailable.')), undefined)
})

test('rejects retired error payload shapes instead of adapting them', () => {
  assert.equal(formatApiError({ message: 'retired payload' }), FALLBACK_ERROR_MESSAGE)
  assert.equal(formatApiError({ detail: 'missing stable code' }), FALLBACK_ERROR_MESSAGE)
})

test('distinguishes lost connections, timeouts and opaque HTTP responses without leaking bodies', () => {
  for (const [failure, summary, remedy] of [
    [{ code: 'ECONNABORTED' }, /time limit/i, /completed/i],
    [{ code: 'ERR_NETWORK' }, /reach AW Center/i, /network/i],
    [{ response: { status: 413 } }, /size/i, /smaller/i],
    [{ response: { status: 429 } }, /too many/i, /wait/i],
    [{ response: { status: 403 } }, /verify|permission/i, /sign in/i],
    [{ response: { status: 502 } }, /gateway/i, /completed/i],
    [{ response: { status: 504 } }, /time/i, /completed/i]
  ]) {
    const error = Object.assign(new Error('private-diagnostic'), { isAxiosError: true, ...failure })
    if (error.response) error.response.data = '<html>private-diagnostic</html>'
    const feedback = formatApiErrorFeedback(error)
    assert.match(feedback.detail, summary)
    assert.match(feedback.hint, remedy)
    assert.equal(formatApiError(error), feedback.detail)
    assert.doesNotMatch(JSON.stringify(feedback), /private-diagnostic/)
  }
})

test('empty and malformed gateway responses retain the HTTP context', () => {
  for (const data of [undefined, null, '', { detail: '', code: 'ERROR' }, 'raw upstream error']) {
    const error = { response: { status: 503, data } }
    assert.match(formatApiError(error), /temporarily unavailable/i)
  }
})

test('a timeout gives different guidance for downloads, one-use attachments and writes', () => {
  for (const [config, hint] of [
    [{ method: 'get', responseType: 'blob' }, /browser downloads/],
    [{ method: 'post', url: 'tools/outlook/msg/download/' }, /new download link/],
    [{ method: 'post' }, /action completed/]
  ]) {
    assert.match(formatApiErrorFeedback({ config, code: 'ETIMEDOUT' }).hint, hint)
  }
})
