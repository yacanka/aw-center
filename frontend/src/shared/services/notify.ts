import { h } from 'vue'
import type { ErrorFeedback } from '@/shared/api/apiError'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { errorText } from '@/shared/api/errorLanguage'

type NotificationLevel = 'success' | 'warning' | 'error' | 'info'

export function messageContent(message: ErrorFeedback) {
  return typeof message === 'string' ? message : () => h(ErrorMessage, { message })
}

function notify(level: NotificationLevel, message: ErrorFeedback, title: string, duration = 3000) {
  window.$notification[level]({
    title,
    content: messageContent(message),
    duration: typeof message === 'string' ? duration : 0
  })
}

export function notifySuccess(message = '', title = 'Success', duration = 3000) {
  notify('success', message, title, duration)
}

export function notifyWarning(
  message = '',
  title = errorText('Warning', 'Uyarı'),
  duration = 3000
) {
  notify('warning', message, title, duration)
}

export function notifyError(
  message: ErrorFeedback = '',
  title = errorText('Error', 'Hata'),
  duration = 3000
) {
  notify('error', message, title, duration)
}

export function showErrorMessage(message: ErrorFeedback, api = window.$message) {
  if (typeof message === 'string') api.error(message)
  else api.error(messageContent(message), { duration: 0, closable: true })
}
