<script setup lang="ts">
import { useJiraConnectionNavigation } from '../composables/useJiraConnectionNavigation'
import type { ErrorFeedback } from '@/shared/api/apiError'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { ref, onBeforeUnmount } from 'vue'
import { documentIssueReference } from '../models/issueReference'
import {
  resolveDocumentIssue,
  documentError,
  type ResolvedDocumentIssue
} from '../api/documentTemplates'

const props = defineProps<{
  label: string
  disabled?: boolean
  initialValue?: string
  autofocus?: boolean
  library?: boolean
}>()
const emit = defineEmits<{ resolved: [value: ResolvedDocumentIssue | null] }>()
const { readJira } = useJiraConnectionNavigation()
const input = ref(props.initialValue || '')
const loading = ref(false)
const error = ref<ErrorFeedback>('')
let request: AbortController | undefined

function change(value: string) {
  request?.abort()
  loading.value = false
  input.value = value
  error.value = ''
  emit('resolved', null)
}

function pasted(event: Event) {
  if ((event as InputEvent).inputType !== 'insertFromPaste') return
  void resolve()
}

async function resolve() {
  if (!input.value.trim() || props.disabled || loading.value) return
  const reference = documentIssueReference(input.value)
  if (!reference) {
    error.value = 'Enter a JIRA issue key, issue URL or board URL with one selected issue.'
    return
  }
  input.value = reference
  request?.abort()
  const current = new AbortController()
  request = current
  error.value = ''
  loading.value = true
  emit('resolved', null)
  try {
    const read = () => resolveDocumentIssue(reference, current.signal, props.library)
    const issue = await readJira(read, () => !current.signal.aborted)
    if (current.signal.aborted) return
    input.value = issue.issue
    emit('resolved', issue)
  } catch (failure) {
    if (!current.signal.aborted) error.value = documentError(failure)
  } finally {
    if (!current.signal.aborted) loading.value = false
  }
}

onBeforeUnmount(() => {
  request?.abort()
  emit('resolved', null)
})
</script>

<template>
  <form class="issue-lookup" @submit.prevent="resolve" @input="pasted">
    <n-form-item
      :label="label"
      :show-feedback="false"
      :label-props="{ for: 'jira-document-issue' }"
    >
      <n-input
        :value="input"
        :autofocus="autofocus"
        :maxlength="2048"
        :input-props="{ id: 'jira-document-issue' }"
        :disabled="disabled"
        placeholder="Issue key or JIRA browse URL"
        @update:value="change"
      />
    </n-form-item>
    <n-flex :size="8" class="lookup-action">
      <n-button
        attr-type="submit"
        :disabled="disabled || !input.trim() || loading"
        :loading="loading"
        >Look up issue</n-button
      >
      <slot />
    </n-flex>
    <n-alert v-if="error" role="alert" type="error"><ErrorMessage :message="error" /></n-alert>
  </form>
</template>

<style scoped>
.issue-lookup {
  max-width: var(--jira-entry-width);
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 8px;
}
.issue-lookup > .n-form-item {
  flex: 1 1 200px;
  min-width: 0;
}
.issue-lookup > .n-alert {
  width: 100%;
}
</style>
