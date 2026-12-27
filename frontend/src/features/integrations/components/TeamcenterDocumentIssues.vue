<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useConnectionPrompt } from '@/features/integrations/composables/useConnectionPrompt'
import type { DataTableColumns } from 'naive-ui'
import { mapWithConcurrencyLimit } from '@/shared/utils/concurrency'
import { formatTurkishDateTime } from '@/shared/utils/time'
import { fetchPersonalConnection } from '../api/personalConnection'
import type { IssueProvider } from '../api/issueLookup'
import type { DocumentIssue } from '../api/teamcenter'
import {
  checkRevisions,
  isDocumentNumber,
  parseDocuments,
  type ConnectionProblem,
  type RevisionRow
} from '../models/revisionLookup'

const promptConnection = useConnectionPrompt()
const input = ref('')
const parsed = computed(() => parseDocuments(input.value))
const rows = ref<RevisionRow[]>([])
const busy = ref(false)
const cancelled = ref(false)
const providers = { teamcenter: 'Teamcenter', docproof: 'DocProof' }
const connecting = ref(false)
const blocked = ref(new Map<IssueProvider, ConnectionProblem>())
const details = ref<RevisionRow>()
const columns: DataTableColumns<DocumentIssue> = [
  { title: 'Document number', key: 'document_number', render: (row) => row.document_number || '—' },
  { title: 'Name', key: 'name', render: (row) => row.name || '—' },
  { title: 'Issue', key: 'issue', width: 95 },
  { title: 'Release status', key: 'statuses', render: (row) => row.statuses.join(', ') || '—' },
  {
    title: 'Release date (TR)',
    key: 'released_at',
    width: 170,
    render: (row) => (row.released_at ? formatTurkishDateTime(row.released_at) : '—')
  }
]
let statusRequest: AbortController | undefined
let batch: AbortController | undefined
let statusPending: Promise<unknown> | undefined
let waitingForConnection = false

async function refreshConnections() {
  statusRequest?.abort()
  const current = new AbortController()
  statusRequest = current
  const keys: IssueProvider[] = ['teamcenter', 'docproof']
  const states = await Promise.allSettled(
    keys.map((key) => fetchPersonalConnection(key, current.signal))
  )
  if (current.signal.aborted) return
  // A failed status request must not prevent trying the lookup itself.
  const problems = new Map<IssueProvider, ConnectionProblem>()
  states.forEach((status, index) => {
    if (status.status !== 'fulfilled') return
    const key = keys[index]
    const { configured, can_connect, state } = status.value
    if (configured === false) problems.set(key, 'Setup required')
    else if (can_connect === false) problems.set(key, 'Access required')
    else if (state === 'disconnected' || state === 'checking')
      problems.set(key, 'Connection required')
  })
  blocked.value = problems
  return problems
}

function promptIfBlocked() {
  if (blocked.value.size !== 2) return
  const provider = (['docproof', 'teamcenter'] as const).find(
    (key) => blocked.value.get(key) === 'Connection required'
  )
  if (provider) void connect(provider)
}

async function connect(provider: IssueProvider) {
  if (busy.value || connecting.value) return
  const current = statusRequest
  connecting.value = true
  try {
    if (!(await promptConnection(provider)) || current?.signal.aborted) return
    blocked.value.delete(provider)
    if (waitingForConnection) await search(undefined, true)
    else if (rows.value.some((row) => row[provider]?.error === 'Connection required'))
      await search(provider)
  } finally {
    connecting.value = false
  }
}

function stop() {
  waitingForConnection = false
  batch?.abort()
  batch = undefined
  cancelled.value = busy.value
  busy.value = false
}

async function search(resume?: IssueProvider, keepResults = false) {
  const { documents, error } = parsed.value
  if (busy.value || (connecting.value && !resume && !keepResults) || !documents.length || error)
    return
  const current = new AbortController()
  batch = current
  busy.value = true
  cancelled.value = false
  if (!resume && !keepResults) rows.value = []
  const results = new Map(rows.value.map((row) => [row.query, row]))
  try {
    await statusPending
    if (current.signal.aborted) return
    waitingForConnection = blocked.value.size === 2
    if (waitingForConnection) return
    await mapWithConcurrencyLimit(documents, 2, async (query) => {
      current.signal.throwIfAborted()
      const previous = results.get(query)
      if (keepResults && previous) return
      if (resume && previous?.[resume]?.error !== 'Connection required') return
      const row = await checkRevisions(query, current.signal, blocked.value, previous)
      if (current.signal.aborted) return
      for (const provider of ['teamcenter', 'docproof'] as const) {
        if (row[provider]?.error === 'Connection required')
          blocked.value.set(provider, 'Connection required')
      }
      results.set(query, row)
      rows.value = documents.flatMap((value) => results.get(value) ?? [])
    })
  } catch (cause) {
    if (!current.signal.aborted) throw cause
  } finally {
    if (batch === current) {
      busy.value = false
      batch = undefined
      if (!resume) promptIfBlocked()
    }
  }
}

function pasteNumber(event: ClipboardEvent) {
  const target = event.target
  if (!(target instanceof HTMLTextAreaElement) || busy.value || connecting.value) return
  if (target.selectionStart !== 0 || target.selectionEnd !== target.value.length) return
  const value = event.clipboardData?.getData('text/plain')?.trim()
  if (!value || !isDocumentNumber(value)) return
  event.preventDefault()
  input.value = value
  void search()
}

function handleEnter(event: KeyboardEvent) {
  if (event.isComposing || event.shiftKey || event.altKey) return
  if (
    !event.ctrlKey &&
    !event.metaKey &&
    (!isDocumentNumber(input.value) || /[\r\n]/.test(input.value))
  )
    return
  event.preventDefault()
  if (!event.repeat) void search()
}

function selectNumber(row: RevisionRow, number: string) {
  if (busy.value || connecting.value || !row.candidates?.includes(number)) return
  const existing = new Map(
    rows.value.filter((item) => item.query !== row.query).map((item) => [item.query, item])
  )
  const queries = parsed.value.documents.map((query) => (query === row.query ? number : query))
  input.value = [...new Set(queries)].join('\n')
  rows.value = parsed.value.documents.flatMap((query) => existing.get(query) ?? [])
  void search(undefined, true)
}

watch(
  input,
  () => {
    stop()
    rows.value = []
    cancelled.value = false
  },
  { flush: 'sync' }
)
function refreshOnFocus() {
  if (!busy.value && !connecting.value) statusPending = refreshConnections()
}
onMounted(() => {
  statusPending = refreshConnections().then((states) => {
    if (states) promptIfBlocked()
  })
  window.addEventListener('focus', refreshOnFocus)
})
onBeforeUnmount(() => {
  stop()
  statusRequest?.abort()
  window.removeEventListener('focus', refreshOnFocus)
})
</script>

<template>
  <n-space vertical size="large">
    <n-card title="Revision Lookup">
      <n-space vertical>
        <n-text
          >Check Teamcenter and DocProof together. For automatic alerts, follow a document in
          Compliance Docs.</n-text
        >
        <n-alert v-if="blocked.size" type="warning">
          <n-flex align="center">
            <span>{{
              blocked.size === 2
                ? 'No services connected.'
                : providers[blocked.has('teamcenter') ? 'docproof' : 'teamcenter'] + ' only.'
            }}</span>
            <template v-for="[key, reason] in blocked" :key="key">
              <n-button
                v-if="reason === 'Connection required'"
                size="small"
                :disabled="busy || connecting"
                @click="connect(key)"
                >Connect {{ providers[key] }}</n-button
              >
              <span v-else-if="reason === 'Setup required'"
                >Ask an administrator to set up {{ providers[key] }}.</span
              >
              <span v-else-if="key === 'docproof'"
                >DocProof requires Compliance editor access on a project.</span
              >
              <span v-else>Ask an administrator for {{ providers[key] }} access.</span>
            </template>
          </n-flex>
        </n-alert>
        <n-form @submit.prevent="search()">
          <n-form-item
            label="Document names or numbers"
            :label-props="{ for: 'document-number' }"
            :show-feedback="!!parsed.error"
            :feedback="parsed.error"
            :validation-status="parsed.error ? 'error' : undefined"
          >
            <n-input
              v-model:value="input"
              type="textarea"
              :autosize="{ minRows: 3, maxRows: 8 }"
              :input-props="{ id: 'document-number' }"
              placeholder="Enter one per line or paste a column from Excel"
              clearable
              :disabled="busy"
              @paste="pasteNumber"
              @keydown.enter="handleEnter"
            />
          </n-form-item>
          <n-flex class="actions" align="center">
            <n-button
              type="primary"
              attr-type="submit"
              :loading="busy"
              :disabled="
                connecting || !parsed.documents.length || !!parsed.error || blocked.size === 2
              "
              >Check revisions</n-button
            >
            <n-button v-if="busy" @click="stop">Cancel</n-button>
            <n-text depth="2" role="status">
              <template v-if="busy || rows.length || cancelled"
                >{{ cancelled ? 'Cancelled · ' : '' }}{{ rows.length }} of
                {{ parsed.documents.length }} checked</template
              >
              <template v-else-if="parsed.documents.length"
                >{{ parsed.documents.length }} unique
                {{ parsed.documents.length === 1 ? 'document' : 'documents' }}</template
              >
              <template v-else
                >Paste a number to check it immediately. Enter checks a number, Shift + Enter adds a
                line, Ctrl + Enter checks the list.</template
              >
            </n-text>
          </n-flex>
        </n-form>
      </n-space>
    </n-card>
    <div v-if="rows.length" class="results">
      <n-table striped size="small">
        <thead>
          <tr>
            <th>Document</th>
            <th>DocProof</th>
            <th>Teamcenter · Released</th>
            <th>Release date (TR)</th>
            <th>In work</th>
            <th>Comparison</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="row.query">
            <td>
              <n-button v-if="row.details.length" text type="primary" @click="details = row">{{
                row.number || row.query
              }}</n-button>
              <strong v-else>{{ row.number || row.query }}</strong>
              <div v-if="row.name || (row.number && row.number !== row.query)">
                {{ row.name || row.query }}
              </div>
            </td>
            <td v-if="row.candidates" colspan="5">
              <n-flex align="center">
                <span>Multiple matches. Choose a document number.</span>
                <n-button
                  v-for="number in row.candidates"
                  :key="number"
                  size="small"
                  :disabled="busy || connecting"
                  @click="selectNumber(row, number)"
                >
                  {{ number }}
                </n-button>
              </n-flex>
            </td>
            <template v-else>
              <td>{{ row.docproof?.error ?? row.docproof?.issue ?? '—' }}</td>
              <td>{{ row.teamcenter?.error ?? row.teamcenter?.issue ?? 'No release' }}</td>
              <td>
                {{
                  row.teamcenter?.releasedAt
                    ? formatTurkishDateTime(row.teamcenter.releasedAt)
                    : '—'
                }}
              </td>
              <td>{{ row.teamcenter?.inWork.join(', ') || '—' }}</td>
              <td>
                <n-tag
                  v-if="row.docproof?.issue && row.teamcenter?.issue"
                  :type="row.docproof.issue === row.teamcenter.issue ? 'success' : 'warning'"
                  size="small"
                  >{{ row.docproof.issue === row.teamcenter.issue ? 'Match' : 'Different' }}</n-tag
                >
                <n-text v-else depth="3">Unavailable</n-text>
              </td>
            </template>
          </tr>
        </tbody>
      </n-table>
    </div>
    <n-modal
      :show="!!details"
      preset="card"
      :style="{ width: 'min(860px, 95vw)' }"
      title="Teamcenter search results"
      @update:show="details = undefined"
    >
      <n-data-table
        :columns="columns"
        :data="details?.details"
        :scroll-x="810"
        :max-height="'60vh'"
      />
    </n-modal>
  </n-space>
</template>

<style scoped>
.actions {
  margin-top: 12px;
}
.results {
  overflow-x: auto;
}
.results table {
  min-width: 860px;
}
.results td {
  overflow-wrap: anywhere;
}
.results :deep(.n-button__content) {
  white-space: normal;
  text-align: left;
}
</style>
