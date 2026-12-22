<script setup lang="ts">
import { ref } from 'vue'
import type { DataTableColumns } from 'naive-ui'
import { formatApiError, getApiErrorCode } from '@/shared/api/apiError'
import { useLatestRequest } from '@/shared/composables/useLatestRequest'
import { findDocumentIssues, type DocumentIssue } from '../api/teamcenter'

const emit = defineEmits<{ reconnect: [] }>()
const request = useLatestRequest()
const number = ref('')
const searched = ref('')
const busy = ref(false)
const error = ref('')
const results = ref<DocumentIssue[]>([])
const offsets = ref<number[]>([])
const next = ref<number | null>(null)
const columns: DataTableColumns<DocumentIssue> = [
  { title: 'Document number', key: 'document_number', render: (row) => row.document_number || '—' },
  { title: 'Name', key: 'name', render: (row) => row.name || '—' },
  { title: 'Issue', key: 'issue', width: 95 },
  { title: 'Release status', key: 'statuses', render: (row) => row.statuses.join(', ') || '—' }
]

async function search(history: number[] = [0]) {
  const query = number.value.trim()
  if (busy.value || !query) return
  const current = request.begin()
  busy.value = true
  error.value = ''
  try {
    const page = await findDocumentIssues(query, history[history.length - 1])
    if (!current()) return
    results.value = page.results
    searched.value = query
    offsets.value = history
    next.value = page.next_start
  } catch (cause) {
    if (!current()) return
    error.value = formatApiError(cause)
    if (
      ['INTEGRATION_CONNECTION_REQUIRED', 'TEAMCENTER_AUTH_FAILED'].includes(
        getApiErrorCode(cause) ?? ''
      )
    )
      emit('reconnect')
  } finally {
    if (current()) busy.value = false
  }
}

function clearResults() {
  searched.value = ''
  error.value = ''
  results.value = []
  offsets.value = []
  next.value = null
}
</script>

<template>
  <n-space vertical size="large">
    <n-card title="Teamcenter">
      <n-form @submit.prevent="search()">
        <n-form-item
          label="Document number"
          :label-props="{ for: 'document-number' }"
          :show-feedback="false"
        >
          <n-flex class="lookup" align="center">
            <n-input
              v-model:value="number"
              class="document-input"
              :input-props="{ id: 'document-number' }"
              placeholder="Enter a document number"
              clearable
              :maxlength="128"
              :disabled="busy"
              @update:value="clearResults"
            />
            <n-button type="primary" attr-type="submit" :disabled="!number.trim()" :loading="busy">
              Find issues
            </n-button>
          </n-flex>
        </n-form-item>
      </n-form>
    </n-card>
    <n-alert v-if="error" type="error" role="alert">{{ error }}</n-alert>
    <n-card v-if="searched" title="Document issues">
      <n-space vertical>
        <n-text depth="2" aria-live="polite"
          >Teamcenter results for {{ searched }} · Page {{ offsets.length }}</n-text
        >
        <n-data-table
          v-if="results.length"
          :columns="columns"
          :data="results"
          :scroll-x="640"
          :loading="busy"
        />
        <n-empty
          v-else
          :description="
            next !== null || offsets.length > 1
              ? 'No revisions on this page.'
              : 'No revisions found for this document number.'
          "
        />
        <n-flex v-if="offsets.length > 1 || next !== null" justify="end">
          <n-button :disabled="busy || offsets.length < 2" @click="search(offsets.slice(0, -1))"
            >Previous</n-button
          >
          <n-button
            :disabled="busy || next === null"
            @click="next !== null && search([...offsets, next])"
            >Next</n-button
          >
        </n-flex>
      </n-space>
    </n-card>
  </n-space>
</template>

<style scoped>
.lookup {
  width: 100%;
}
.document-input {
  flex: 1 1 16rem;
  max-width: 32rem;
  min-width: 0;
}
</style>
