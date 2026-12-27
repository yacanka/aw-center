import { getApiErrorCode, formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { readWithConnection, useConnectionPrompt } from '../../composables/useConnectionPrompt'

export function isJiraConnectionError(error: unknown) {
  return [
    'JIRA_SESSION_REQUIRED',
    'JIRA_SESSION_INVALID',
    'JIRA_SAVED_TOKEN_INVALID',
    'JIRA_RECONNECT_REQUIRED',
    'DCC_SESSION_INVALID'
  ].includes(getApiErrorCode(error) || '')
}

export function useJiraConnectionNavigation() {
  const connect = useConnectionPrompt()
  function openJiraConnection(savedTokenInvalid = false, warning: ErrorFeedback = '') {
    return connect('jira', { savedTokenInvalid, warning })
  }
  function reconnectJira(error: unknown) {
    if (!isJiraConnectionError(error)) return Promise.resolve(false)
    return openJiraConnection(
      getApiErrorCode(error) === 'JIRA_SAVED_TOKEN_INVALID',
      formatApiErrorFeedback(error)
    )
  }
  function readJira<T>(read: () => Promise<T>, current: () => boolean) {
    return readWithConnection(read, reconnectJira, current)
  }
  return { openJiraConnection, reconnectJira, readJira }
}
