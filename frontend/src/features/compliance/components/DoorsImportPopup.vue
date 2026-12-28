<template>
  <n-modal
    :show="show"
    @update:show="setActive"
    preset="card"
    title="Import from DOORS"
    :mask-closable="!busy"
    :close-on-esc="!busy"
    :closable="!busy"
    class="app-modal app-modal--xlarge"
  >
    <n-space vertical size="large">
      <n-alert type="info" :bordered="false">
        The module is read by the Windows DOORS worker. Data is validated with the same identity,
        required-field, project, version, and concurrency checks as Excel imports. Use one company
        per object. All documents in that object share the same company. List all panels for one
        document in the same field. Different panel sets distinguish documents that share a number
        or, for unnumbered documents, a name.
      </n-alert>

      <n-form-item label="DOORS module path">
        <n-input
          v-model:value="modulePath"
          :disabled="busy || !!pendingReceipt"
          placeholder="/Project/Folder/Module"
          @update:value="clearLoadedSource"
        />
      </n-form-item>
      <n-space>
        <n-button
          v-if="suggestedPath && !modulePath"
          :disabled="busy"
          @click="modulePath = suggestedPath"
          >Use last module · {{ suggestedPath }}</n-button
        >
        <n-button
          type="primary"
          :loading="loadingSource"
          :disabled="!modulePath.trim() || busy || !!pendingReceipt"
          @click="loadModule"
        >
          Load module fields
        </n-button>
      </n-space>
      <ImportProgressIndicator v-if="loadingSource" :progress="sourceProgress" />

      <template v-if="source">
        <n-alert type="success" :bordered="false">
          {{ source.row_count }} objects and {{ source.columns.length }} fields loaded from
          {{ source.module_path }}. {{ selectedTargets.length }} fields linked. Populated counts and
          examples reflect this export; a linked field may still be empty on individual objects.
        </n-alert>

        <n-flex>
          <n-button
            v-if="hasSuggestions"
            :disabled="busy || !!pendingReceipt"
            @click="applySuggestions"
            >Apply suggested links</n-button
          >
          <n-button v-if="selectedTargets.length" @click="showAll = !showAll">{{
            showAll ? 'Show unlinked fields' : 'Review all fields'
          }}</n-button>
        </n-flex>
        <n-data-table
          v-if="visibleRows.length"
          class="doors-link-table"
          :columns="linkColumns"
          :data="visibleRows"
          :pagination="false"
          :scroll-x="1060"
          table-layout="fixed"
          size="small"
        />
        <n-alert v-if="mappingProblem" type="warning">{{ mappingProblem }}</n-alert>

        <ImportProgressIndicator v-if="previewing" :progress="progress" />
        <n-space justify="end">
          <n-button
            type="primary"
            v-if="!preview"
            :loading="previewing"
            :disabled="Boolean(mappingProblem) || busy"
            @click="loadPreview()"
          >
            Validate import
          </n-button>
        </n-space>
      </template>

      <template v-if="preview">
        <n-divider />
        <n-alert type="info" :bordered="false">
          Review the shared compliance validation result. Confirmation is bound to this DOORS
          artifact, field mapping, user, project, and current database state.
        </n-alert>
        <n-alert v-if="previewNotice" type="warning" style="margin-top: 12px">
          {{ previewNotice }}
        </n-alert>
        <ImportPreviewNotices :preview="preview" />
        <n-alert v-if="preview.unknown_status_rows?.length" type="info" title="Unknown status">
          Rows {{ preview.unknown_status_rows.join(', ') }} will use Unknown, including existing
          documents.
        </n-alert>

        <ImportValidationErrors
          :errors="preview.invalid_documents"
          :total="preview.rejected_count"
        />
        <ImportProgressIndicator v-if="confirming && !previewing" :progress="progress" />
        <n-space justify="end" style="margin-top: 16px">
          <n-button
            v-if="pendingReceipt && canViewAudits"
            :disabled="busy"
            @click="emit('history')"
          >
            {{ errorText('Open import history', 'Aktarım geçmişini aç') }}
          </n-button>
          <n-button v-if="!pendingReceipt" :disabled="busy" @click="preview = null"
            >Back to mapping</n-button
          >
          <n-button
            type="primary"
            :loading="confirming"
            :disabled="busy || !preview.confirmation_token"
            @click="confirmImport"
          >
            {{
              pendingReceipt
                ? errorText('Check import status', 'Aktarım durumunu kontrol et')
                : 'Confirm import'
            }}
          </n-button>
        </n-space>
      </template>
    </n-space>
  </n-modal>
</template>

<script setup lang="ts">
import { matchFields } from '@/shared/utils/matchFields'
import { errorText } from '@/shared/api/errorLanguage'
import { useIdempotentAction } from '@/shared/composables/useIdempotentAction'
import ImportPreviewNotices from './ImportPreviewNotices.vue'
import ImportProgressIndicator from './ImportProgressIndicator.vue'
import ImportValidationErrors from './ImportValidationErrors.vue'
import { notifyImportResult } from '../composables/importNotification'
import { computed, h, ref } from 'vue'
import { NSelect, type DataTableColumns } from 'naive-ui'
import { notifyError } from '@/shared/services/notify'
import { errorFeedback, formatApiErrorFeedback } from '@/shared/api/apiError'
import {
  REFRESHED_IMPORT_NOTICE,
  shouldRefreshImportPreview,
  useImportRequests
} from '../composables/useCompdocImport'
import { enqueueDoorsModuleExport } from '@/features/integrations/api/doorsAutomation'
import { fetchJob, isActiveJobStatus, type Job } from '@/features/jobs/api/jobs'
import {
  confirmDoorsImport,
  fetchDoorsImportSource,
  fetchDoorsImportSettings,
  previewDoorsImport,
  type DoorsImportPreview,
  type DoorsImportSource,
  type ImportProgress
} from '@/features/compliance/api/compdocImports'
import { useCompdocController } from '@/features/compliance/composables/compdocController'

interface LinkRow {
  source: string
  target: string | null
}

const props = defineProps<{ collectionPath: string; project: string; canViewAudits?: boolean }>()
const emit = defineEmits<{ history: [] }>()
const store = useCompdocController()
const show = ref(false)
const modulePath = ref('')
const suggestedPath = ref('')
const showAll = ref(false)
const moduleExport = useIdempotentAction()
const job = ref<Job | null>(null)
const source = ref<DoorsImportSource | null>(null)
const mapping = ref<Record<string, string | null>>({})
const preview = ref<DoorsImportPreview | null>(null)
const previewNotice = ref('')
const loadingSource = ref(false)
const previewing = ref(false)
const confirming = ref(false)
const busy = computed(() => loadingSource.value || previewing.value || confirming.value)
const sourceProgress = computed<ImportProgress>(() => {
  if (!job.value || job.value.status === 'queued') return { phase: 'doors_queued', percentage: 0 }
  if (job.value.status === 'succeeded') return { phase: 'doors_fields', percentage: 98 }
  return { phase: 'doors_export', percentage: Math.floor(job.value.progress * 0.95) }
})
const linkRows = computed<LinkRow[]>(() =>
  (source.value?.columns || []).map((column) => ({
    source: column,
    target: mapping.value[column] || null
  }))
)
const selectedTargets = computed(() => Object.values(mapping.value).filter(Boolean))
const visibleRows = computed(() =>
  showAll.value ? linkRows.value : linkRows.value.filter((row) => !row.target)
)
function suggestion(row: LinkRow) {
  if (row.target || !source.value) return
  const key = source.value.default_mapping[row.source]
  return source.value.target_fields.find(
    (field) => field.key === key && !selectedTargets.value.includes(key)
  )
}
const hasSuggestions = computed(() => linkRows.value.some((row) => suggestion(row)))
function applySuggestions() {
  if (busy.value) return
  for (const row of linkRows.value) {
    const next = suggestion(row)
    if (next) mapping.value[row.source] = next.key
  }
  showAll.value = true
  preview.value = null
}
const mappingProblem = computed(() => {
  if (!source.value) return ''
  const duplicates = selectedTargets.value.filter(
    (target, index, values) => values.indexOf(target) !== index
  )
  if (duplicates.length) return 'Each compliance field can be linked only once.'
  const required = source.value.target_fields
    .filter((field) => field.required)
    .map((field) => field.key)
  const missing = required.filter((field) => !selectedTargets.value.includes(field))
  return missing.length ? `Link required fields: ${missing.join(', ')}` : ''
})

const linkColumns: DataTableColumns<LinkRow> = [
  { title: 'DOORS field', key: 'source', width: 240 },
  {
    title: 'Compliance field',
    key: 'target',
    width: 320,
    render(row) {
      return h(NSelect, {
        value: row.target,
        clearable: true,
        filterable: true,
        placeholder: suggestion(row)
          ? 'Suggested · ' + suggestion(row)?.label
          : 'Ignore this field',
        options: (source.value?.target_fields || []).map((field) => ({
          label: `${field.label}${field.required ? ' (required)' : ''}`,
          value: field.key,
          disabled: field.key !== row.target && selectedTargets.value.includes(field.key)
        })),
        disabled: busy.value || !!pendingReceipt.value,
        'onUpdate:value': (value: string | null) => {
          mapping.value[row.source] = value
          preview.value = null
        }
      })
    }
  },
  {
    title: 'Populated objects',
    key: 'populated',
    width: 180,
    align: 'center',
    render: (row) => {
      const summary = source.value?.column_summaries?.[row.source]
      return h(
        'span',
        { class: 'doors-object-count' },
        summary ? `${summary.populated_count} / ${source.value?.row_count}` : '—'
      )
    }
  },
  {
    title: 'Exported examples',
    key: 'examples',
    width: 320,
    render: (row) => source.value?.column_summaries?.[row.source]?.examples.join(' · ') || '—'
  }
]

const requests = useImportRequests(() => props.collectionPath, reset)
const { progress, pendingReceipt } = requests

async function setActive(active: boolean) {
  if (busy.value) return
  if (!active) return reset()
  show.value = true
  const { signal } = requests.start()
  try {
    const settings = await fetchDoorsImportSettings(props.collectionPath, signal)
    if (signal.aborted) return
    suggestedPath.value = settings.module_path
    if (!modulePath.value && settings.default_module_path)
      modulePath.value = settings.default_module_path
  } catch (error) {
    if (!signal.aborted)
      notifyError(formatApiErrorFeedback(error), 'DOORS import settings could not be loaded', 0)
  }
}

function clearLoadedSource() {
  requests.cancel()
  pendingReceipt.value = undefined
  source.value = null
  showAll.value = false
  mapping.value = {}
  preview.value = null
  job.value = null
}

async function loadModule() {
  const path = modulePath.value.trim()
  if (!path || busy.value) return
  clearLoadedSource()
  const { signal } = requests.start()
  const collection = props.collectionPath
  loadingSource.value = true
  try {
    const queued = await moduleExport.run(JSON.stringify([collection, path]), (key) =>
      enqueueDoorsModuleExport(path, 10000, key, props.project)
    )
    if (signal.aborted) return
    const exported = await waitForJob(queued, signal)
    if (signal.aborted) return
    if (exported.status !== 'succeeded') {
      notifyError(
        errorFeedback(exported.message || 'DOORS export failed.', exported.recovery_hint),
        'DOORS module could not be loaded',
        0
      )
      return
    }
    const loaded = await fetchDoorsImportSource(collection, exported.id, signal)
    if (signal.aborted) return
    source.value = loaded
    const fields = loaded.target_fields.map((field) => ({ label: field.label, value: field.key }))
    const matches = matchFields(loaded.columns, fields)
    mapping.value = Object.fromEntries(matches.map((item) => [item.source, item.value ?? null]))
    if (!mappingProblem.value && !visibleRows.value.length) {
      loadingSource.value = false
      await loadPreview()
    }
  } catch (error) {
    if (signal.aborted) return
    notifyError(formatApiErrorFeedback(error), 'DOORS module could not be loaded', 0)
  } finally {
    if (!signal.aborted) loadingSource.value = false
  }
}

async function waitForJob(initial: Job, signal: AbortSignal) {
  let current = initial
  job.value = current
  for (let attempt = 0; attempt < 240 && isActiveJobStatus(current.status); attempt++) {
    await delay(1500, signal)
    signal.throwIfAborted()
    current = await fetchJob(current.id)
    signal.throwIfAborted()
    job.value = current
  }
  return current
}

async function loadPreview(refreshed = false) {
  if (!source.value || !job.value || mappingProblem.value || previewing.value) return
  const { signal, report } = requests.start()
  preview.value = null
  previewing.value = true
  try {
    const result = await previewDoorsImport(
      props.collectionPath,
      job.value.id,
      activeMapping(),
      report,
      signal
    )
    if (signal.aborted) return
    preview.value = result
    previewNotice.value = refreshed ? REFRESHED_IMPORT_NOTICE : ''
  } catch (error) {
    if (signal.aborted) return
    notifyError(formatApiErrorFeedback(error), 'DOORS import validation failed', 0)
  } finally {
    if (!signal.aborted) {
      previewing.value = false
      requests.cancel()
    }
  }
}

async function confirmImport() {
  if (!job.value || !preview.value?.confirmation_token || busy.value) return
  const { signal, report } = requests.start()
  confirming.value = true
  try {
    const id = job.value.id
    const token = preview.value.confirmation_token
    const result = await requests.confirm(
      () => confirmDoorsImport(props.collectionPath, id, activeMapping(), token, report, signal),
      signal
    )
    if (signal.aborted) return
    notifyImportResult(result)
    await Promise.allSettled([
      store.fetchCompdocs(),
      store.fetchReferencePanels(),
      store.fetchCompDocFields()
    ])
    if (!signal.aborted) reset()
  } catch (error) {
    if (signal.aborted) return
    if (pendingReceipt.value) {
      previewNotice.value = pendingReceipt.value.message
    } else if (shouldRefreshImportPreview(error)) {
      confirming.value = false
      await loadPreview(true)
    } else {
      preview.value = null
      notifyError(formatApiErrorFeedback(error), 'DOORS import failed', 0)
    }
  } finally {
    if (!signal.aborted) {
      confirming.value = false
      requests.cancel()
    }
  }
}

function activeMapping(): Record<string, string> {
  return Object.fromEntries(
    Object.entries(mapping.value).filter((entry): entry is [string, string] => Boolean(entry[1]))
  )
}

function reset() {
  show.value = false
  loadingSource.value = false
  previewing.value = false
  confirming.value = false
  modulePath.value = ''
  suggestedPath.value = ''
  clearLoadedSource()
  previewNotice.value = ''
}

function delay(milliseconds: number, signal: AbortSignal) {
  return new Promise<void>((resolve) => {
    const timer = window.setTimeout(done, milliseconds)
    function done() {
      window.clearTimeout(timer)
      signal.removeEventListener('abort', done)
      resolve()
    }
    signal.addEventListener('abort', done, { once: true })
  })
}

defineExpose({ setActive })
</script>

<style scoped>
.doors-link-table :deep(.n-data-table-td) {
  overflow-wrap: anywhere;
  word-break: normal;
  vertical-align: top;
}

.doors-link-table :deep(.doors-object-count) {
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
</style>
