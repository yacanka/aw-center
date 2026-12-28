import { computed, onScopeDispose, ref, shallowRef, watch } from 'vue'
import { fetchSubtaskFields } from '../api/jiraSubtasks'
import type { IJiraField } from '../models/jira'
import { useJiraStore } from '../stores/jira'
import { useJiraConnectionNavigation } from './useJiraConnectionNavigation'
import { parentIssueUrl } from '../models/issueReference'

export function useSubtaskFields(input: () => string, includeSummary = false) {
  const jira = useJiraStore()
  const { readJira } = useJiraConnectionNavigation()
  const fields = ref<IJiraField[]>([])
  const loadedIssue = ref('')
  const fieldError = shallowRef<unknown>()
  const fieldLoading = ref(false)
  const invalidUrl = computed(() => !!input().trim() && !parentIssueUrl(input().trim()))
  let request: AbortController | undefined
  const fieldsReady = computed(
    () => !!loadedIssue.value && !fieldLoading.value && jira.isJiraConnected
  )
  watch(
    () => input().trim(),
    () => {
      request?.abort()
      fields.value = []
      loadedIssue.value = ''
      fieldError.value = undefined
      fieldLoading.value = false
    },
    { flush: 'sync' }
  )
  onScopeDispose(() => request?.abort())

  function retry() {
    const url = parentIssueUrl(input().trim())
    if (!url || fieldLoading.value || fieldsReady.value) return
    request?.abort()
    request = new AbortController()
    fieldError.value = undefined
    void load(url, request.signal)
  }

  // This listener runs on the form item after NInput has applied the pasted text.
  function pasted(event: Event) {
    if ((event as InputEvent).inputType === 'insertFromPaste') retry()
  }

  async function load(url: string, signal: AbortSignal) {
    fieldLoading.value = true
    try {
      const read = () => fetchSubtaskFields(url, includeSummary, signal)
      const result = await readJira(read, () => !signal.aborted)
      if (signal.aborted) return
      if (
        includeSummary &&
        !result.fields.some((field) => field.id === 'summary' && field.supported !== false)
      ) {
        fieldError.value = {
          code: 'JIRA_SUBTASK_SUMMARY_UNAVAILABLE',
          detail: 'Summary is unavailable on the JIRA subtask create screen.',
          recovery_hint: 'Ask a JIRA administrator to enable Summary, then reload the fields.'
        }
        return
      }
      fields.value = result.fields
      loadedIssue.value = result.issue
    } catch (error) {
      if (!signal.aborted) fieldError.value = error
    } finally {
      if (!signal.aborted) fieldLoading.value = false
    }
  }
  return {
    fields,
    loadedIssue,
    fieldError,
    fieldLoading,
    fieldsReady,
    invalidUrl,
    pasted,
    retry
  }
}
