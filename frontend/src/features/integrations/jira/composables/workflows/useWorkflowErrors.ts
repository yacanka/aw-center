import type { ErrorFeedback } from '@/shared/api/apiError'
import { computed, ref } from 'vue'

/** Independent requests clear only their own errors. The existing alert can dismiss them together. */
export function useWorkflowErrors() {
  const list = ref<ErrorFeedback>('')
  const detail = ref<ErrorFeedback>('')
  const action = ref<ErrorFeedback>('')
  const creation = ref<ErrorFeedback>('')
  const sources = [action, detail, creation, list]
  const errorMessages = computed(() => {
    const messages = sources.map((source) => source.value).filter(Boolean)
    return [...new Map(messages.map((message) => [JSON.stringify(message), message])).values()]
  })

  function dismissError() {
    for (const source of sources) source.value = ''
  }

  return { list, detail, action, creation, errorMessages, dismissError }
}
