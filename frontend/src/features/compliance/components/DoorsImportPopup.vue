<template>
  <n-modal
    :show="show"
    @update:show="setActive"
    preset="card"
    :title="errorText('Import from DOORS', 'DOORS’tan içe aktar')"
    :mask-closable="!busy"
    :close-on-esc="!busy"
    :closable="!busy"
    class="app-modal"
    :class="{ 'app-modal--large': source }"
  >
    <n-space vertical size="large">
      <TransferSteps
        kind="doors"
        :current="preview ? 3 : source ? 2 : 1"
        :source="
          source
            ? source.module_path + ' · ' + source.row_count + errorText(' objects', ' obje')
            : undefined
        "
      />
      <template v-if="!source">
        <n-form-item
          :label="errorText('DOORS module path', 'DOORS modül yolu')"
          :show-feedback="false"
        >
          <n-input
            v-model:value="modulePath"
            :disabled="busy || !settingsReady || lockDefault"
            placeholder="/Project/Folder/Module"
            @update:value="clearLoadedSource"
          />
        </n-form-item>
        <n-text v-if="lockDefault" depth="3">{{
          modulePath
            ? errorText(
                'The project administrator has fixed the module path.',
                'Modül yolunu proje yöneticisi sabitledi.'
              )
            : errorText(
                'The default module is not mapped for this account.',
                'Varsayılan modül bu hesap için eşleştirilmemiş.'
              )
        }}</n-text>
        <n-button
          v-if="!lockDefault && suggestedPath && !modulePath"
          :disabled="busy"
          @click="modulePath = suggestedPath"
          >{{ errorText('Use last module', 'Son modülü kullan') }} · {{ suggestedPath }}</n-button
        >
        <n-alert type="info" :bordered="false">{{
          errorText(
            'This step only reads the module. Use one company per object and list all panels for a document in the same field.',
            'Bu adımda modül yalnızca okunur. Her obje için tek şirket belirtin. Belgenin tüm panellerini aynı alana yazın.'
          )
        }}</n-alert>
        <ImportProgressIndicator v-if="loadingSource" :progress="sourceProgress" />
        <!-- NSpace flattens conditional fragments. Keep each step’s button handlers separate. -->
        <n-space key="module-actions" justify="space-between">
          <n-button :disabled="busy" @click="setActive(false)">{{
            errorText('Cancel', 'Vazgeç')
          }}</n-button>
          <n-button
            type="primary"
            :loading="loadingSource"
            :disabled="!settingsReady || !modulePath.trim() || busy"
            @click="loadModule"
            >{{ errorText('Load module fields', 'Modül alanlarını yükle') }}</n-button
          >
        </n-space>
      </template>
      <template v-else-if="!preview">
        <ImportFieldMapping
          v-model:mapping="mapping"
          :doors="source"
          :columns="source.columns"
          :fields="source.target_fields"
          :disabled="busy || !!pendingReceipt"
        />
        <n-alert v-if="mappingProblem" type="warning">{{ mappingProblem }}</n-alert>
        <ImportProgressIndicator v-if="previewing" :progress="progress" />
        <n-space key="mapping-actions" justify="space-between">
          <n-button :disabled="busy || !!pendingReceipt" @click="clearLoadedSource">{{
            errorText('Back to module', 'Modüle dön')
          }}</n-button>
          <n-button
            type="primary"
            :loading="previewing"
            :disabled="Boolean(mappingProblem) || busy"
            @click="loadPreview()"
            >{{ errorText('Validate import', 'Doğrula ve önizle') }}</n-button
          >
        </n-space>
      </template>
      <template v-else>
        <n-alert v-if="previewNotice" type="warning">{{ previewNotice }}</n-alert>
        <ImportPreviewNotices :preview="preview" />
        <ImportValidationErrors
          :errors="preview.invalid_documents"
          :total="preview.rejected_count"
        />
        <ImportProgressIndicator v-if="confirming" :progress="progress" />
        <n-space key="preview-actions" justify="space-between">
          <n-button
            v-if="pendingReceipt && canViewAudits"
            :disabled="busy"
            @click="emit('history')"
            >{{ errorText('Open import history', 'Aktarım geçmişini aç') }}</n-button
          >
          <n-button v-if="!pendingReceipt" :disabled="busy" @click="preview = null">{{
            errorText('Back to mapping', 'Eşleştirmeye dön')
          }}</n-button>
          <n-button
            type="primary"
            :loading="confirming"
            :disabled="busy || !preview.confirmation_token"
            @click="confirmImport"
            >{{
              pendingReceipt
                ? errorText('Check import status', 'Aktarım durumunu kontrol et')
                : errorText(
                    'Confirm import',
                    preview.created_count + preview.updated_count + ' belgeyi içe aktar'
                  )
            }}</n-button
          >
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
import { computed, ref } from 'vue'
import ImportFieldMapping from './ImportFieldMapping.vue'
import TransferSteps from './TransferSteps.vue'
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

const props = defineProps<{ collectionPath: string; project: string; canViewAudits?: boolean }>()
const emit = defineEmits<{ history: [] }>()
const store = useCompdocController()
const show = ref(false)
const modulePath = ref('')
const suggestedPath = ref('')
const settingsReady = ref(false)
const lockDefault = ref(false)
const moduleExport = useIdempotentAction()
const job = ref<Job | null>(null)
const source = ref<DoorsImportSource | null>(null)
const mapping = ref<Record<string, string>>({})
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

const mappingProblem = computed(() => {
  const selected = new Set(Object.values(mapping.value))
  const missing = source.value?.target_fields.filter(
    (field) => field.required && !selected.has(field.key)
  )
  return missing?.length
    ? errorText('Link required fields: ', 'Zorunlu alanları eşleştirin: ') +
        missing.map((field) => field.label).join(', ')
    : ''
})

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
    lockDefault.value = settings.module_path_editable === false
    suggestedPath.value = settings.module_path
    modulePath.value = settings.default_module_path ?? ''
    settingsReady.value = true
  } catch (error) {
    if (!signal.aborted)
      notifyError(formatApiErrorFeedback(error), 'DOORS import settings could not be loaded', 0)
  }
}

function clearLoadedSource() {
  requests.cancel()
  pendingReceipt.value = undefined
  source.value = null
  previewNotice.value = ''
  mapping.value = {}
  preview.value = null
  job.value = null
}

async function loadModule() {
  const path = modulePath.value.trim()
  if (!settingsReady.value || !path || busy.value) return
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
    mapping.value = Object.fromEntries(
      matches.flatMap(({ source, value }) => (value ? [[source, value]] : []))
    )
    if (!mappingProblem.value && loaded.columns.length === Object.keys(mapping.value).length) {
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
      { ...mapping.value },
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
      () =>
        confirmDoorsImport(props.collectionPath, id, { ...mapping.value }, token, report, signal),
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

function reset() {
  show.value = false
  loadingSource.value = false
  previewing.value = false
  confirming.value = false
  modulePath.value = ''
  suggestedPath.value = ''
  settingsReady.value = false
  lockDefault.value = false
  clearLoadedSource()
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
