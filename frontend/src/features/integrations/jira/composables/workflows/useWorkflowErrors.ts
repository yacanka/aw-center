import { computed, ref } from 'vue'

/** Independent requests clear only their own errors. The existing alert can dismiss them together. */
export function useWorkflowErrors() {
  const list = ref('')
  const detail = ref('')
  const action = ref('')
  const creation = ref('')
  const sources = [action, detail, creation, list]
  const errorMessage = computed(() =>
    [...new Set(sources.map((source) => source.value).filter(Boolean))].join('\n')
  )

  function dismissError() {
    for (const source of sources) source.value = ''
  }

  return { list, detail, action, creation, errorMessage, dismissError }
}
