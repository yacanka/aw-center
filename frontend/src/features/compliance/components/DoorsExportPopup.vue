<script setup lang="ts">
import { computed, h, onScopeDispose, ref, watch } from 'vue'
import TransferSteps from './TransferSteps.vue'
import { NTag, NSelect, NStatistic, NFlex, type DataTableColumns } from 'naive-ui'
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import { fetchJob, isActiveJobStatus, type Job } from '@/features/jobs/api/jobs'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { errorText } from '@/shared/api/errorLanguage'
import {
  errorFeedback,
  formatApiErrorFeedback,
  getApiErrorCode,
  type ErrorFeedback
} from '@/shared/api/apiError'
import { useIdempotentAction } from '@/shared/composables/useIdempotentAction'
import { usePolling } from '@/shared/composables/usePolling'
import { formatTurkishDate } from '@/shared/utils/time'
import {
  checkDoorsExportSubmission,
  doorsExportActions,
  queueDoorsExportApply,
  queueDoorsExportPreview,
  readDoorsExportPreview,
  readDoorsExportResult,
  type DoorsExportAction,
  type DoorsExportChange,
  type DoorsExportPreview,
  type DoorsExportResult,
  type DoorsExportRow
} from '../api/compdocDoorsExport'

const props = defineProps<{
  project: string
  available: boolean
  defaultPath?: string
  lockDefault?: boolean
  unavailableReason?: 'target' | 'worker'
}>()
const t = useInterfaceText()
const labels = {
  unchanged: 'Unchanged',
  update: 'Update',
  remove: 'Remove',
  create: 'Create',
  protected: 'Protected',
  conflict: 'Conflict'
} as const satisfies Record<DoorsExportAction, Parameters<typeof t>[0]>

const actionTypes = {
  unchanged: 'default',
  update: 'info',
  remove: 'error',
  create: 'success',
  protected: 'default',
  conflict: 'warning'
} as const
const resultLabels = computed(() => ({
  unchanged: errorText('Unchanged', 'Değişmedi'),
  update: errorText('Updated', 'Güncellendi'),
  remove: errorText('Removed', 'Silindi'),
  create: errorText('Created', 'Oluşturuldu'),
  protected: errorText('Protected', 'Korundu'),
  conflict: t('Conflict')
}))
const show = ref(false)
const path = ref('')
const preview = ref<DoorsExportPreview>()
const previewJobId = ref('')
const result = ref<DoorsExportResult>()
const job = ref<Job>()
const step = ref<'preview' | 'apply'>('preview')
const loading = ref(false)
const monitorFailed = ref(false)
const submissionUnconfirmed = ref(false)
const acknowledgedRemovals = ref(false)
const selectedMatches = ref<Record<string, number>>({})
const error = ref<ErrorFeedback>()
const filter = ref<'all' | DoorsExportAction>('all')
const submission = useIdempotentAction()
const polling = usePolling(refreshJob)
let generation = 0

const busy = computed(
  () => loading.value || (!monitorFailed.value && isActiveJobStatus(job.value?.status))
)
const writeAccepted = computed(() => step.value === 'apply' && Boolean(job.value))
const requiresReconciliation = computed(() => job.value?.status === 'reconciliation_required')
const pathLocked = computed(() =>
  Boolean(
    props.lockDefault ||
    preview.value ||
    busy.value ||
    monitorFailed.value ||
    requiresReconciliation.value ||
    submissionUnconfirmed.value
  )
)
const canApply = computed(
  () =>
    preview.value?.can_apply === true &&
    !writeAccepted.value &&
    !monitorFailed.value &&
    (!preview.value.counts.remove || acknowledgedRemovals.value)
)
const counts = computed(() => result.value?.counts ?? preview.value?.counts)
const canReviewMatches = computed(() =>
  preview.value?.rows.some(
    ({ document_id, candidates }) =>
      document_id &&
      candidates?.some(
        (candidate) => candidate.object_number === selectedMatches.value[document_id]
      )
  )
)
const filterOptions = computed(() => [
  { label: t('All actions'), value: 'all' },
  ...doorsExportActions.map((action) => ({ label: t(labels[action]), value: action }))
])
const rows = computed(() =>
  (preview.value?.rows ?? [])
    .map((row, index) => ({ ...row, displayKey: index }))
    .filter((row) => filter.value === 'all' || filter.value === row.action)
)
const rowKey = (row: DoorsExportRow & { displayKey: number }) => row.displayKey

function displayValue(field: string, value: DoorsExportChange['before']) {
  if (value == null || value === '') return '—'
  if (
    /\bdate\b/i.test(field.replaceAll('_', ' ')) &&
    typeof value === 'string' &&
    /^\d{4}-\d{2}-\d{2}$/.test(value)
  ) {
    const date = formatTurkishDate(value)
    if (date !== '-') return date
  }
  return String(value)
}

function matchSelector(row: DoorsExportRow) {
  const document = row.document_id
  if (!document || !row.candidates?.length) return null
  return h(NSelect, {
    value: selectedMatches.value[document] ?? null,
    placeholder: t('Select matching DOORS object'),
    consistentMenuWidth: false,
    clearable: true,
    disabled: busy.value || writeAccepted.value,
    options: row.candidates.map((candidate) => ({
      label: `#${candidate.object_number} · ${candidate.document}`,
      value: candidate.object_number,
      disabled: Object.entries(selectedMatches.value).some(
        ([id, number]) => id !== document && number === candidate.object_number
      )
    })),
    'aria-label': `${t('Select matching DOORS object')} · ${row.document}`,
    'onUpdate:value': (value: number | null) => {
      if (value === null) delete selectedMatches.value[document]
      else selectedMatches.value[document] = value
    }
  })
}

const columns = computed<DataTableColumns<DoorsExportRow>>(() => [
  {
    title: t('Action'),
    key: 'action',
    width: 152,
    render: (row) =>
      h(NTag, { type: actionTypes[row.action], size: 'small', bordered: false }, () =>
        t(labels[row.action])
      )
  },
  { title: t('Document'), key: 'document', width: 220 },
  {
    title: t('DOORS object'),
    key: 'object_number',
    width: 125,
    render: (row) => (row.object_number == null ? '—' : `#${row.object_number}`)
  },
  {
    title: t('Details'),
    key: 'changes',
    render: (row) =>
      h('div', { class: 'doors-export-differences' }, [
        row.reason ? h('div', row.reason) : null,
        row.link_existing ? h('div', t('Link the existing object to this document')) : null,
        ...(row.changes ?? []).map(({ field, before, after }) =>
          h('div', [
            h('strong', field),
            ' · ',
            t('DOORS value'),
            ' ',
            displayValue(field, before),
            ' → ',
            t('Export value'),
            ' ',
            displayValue(field, after)
          ])
        ),
        matchSelector(row)
      ])
  }
])

function clearReview(keepMatches = false) {
  generation++
  polling.stop()
  submission.reset()
  loading.value = false
  preview.value = undefined
  previewJobId.value = ''
  result.value = undefined
  job.value = undefined
  error.value = undefined
  step.value = 'preview'
  monitorFailed.value = false
  submissionUnconfirmed.value = false
  acknowledgedRemovals.value = false
  if (!keepMatches) selectedMatches.value = {}
  filter.value = 'all'
}

function setActive(active: boolean) {
  if (!active && busy.value) return
  clearReview()
  path.value = active ? (props.defaultPath ?? '') : ''
  show.value = active
}

function updatePath(value: string) {
  if (props.lockDefault) return
  clearReview()
  path.value = value
}

watch([() => props.defaultPath, () => props.lockDefault], () => {
  if (show.value && props.lockDefault && !busy.value && !writeAccepted.value) {
    clearReview()
    path.value = props.defaultPath ?? ''
  }
})

watch(
  () => props.project,
  () => {
    clearReview()
    path.value = ''
    show.value = false
  },
  { flush: 'sync' }
)

onScopeDispose(() => {
  generation++
})
defineExpose({ setActive })

async function submit(operation: 'preview' | 'apply') {
  if (busy.value || !props.available || requiresReconciliation.value || submissionUnconfirmed.value)
    return
  if (operation === 'apply' && !canApply.value) return
  const input = operation === 'preview' ? path.value.trim() : previewJobId.value
  if (!input) return

  const matches = Object.entries(selectedMatches.value)
    .sort(([first], [second]) => first.localeCompare(second))
    .map(([document_id, object_number]) => ({ document_id, object_number }))
  if (operation === 'preview' && (job.value || preview.value)) clearReview(true)
  const request = ++generation
  step.value = operation
  job.value = undefined
  loading.value = true
  error.value = undefined
  try {
    const next = await submission.run(
      JSON.stringify([operation, input, operation === 'preview' ? matches : null]),
      (key) =>
        operation === 'preview'
          ? queueDoorsExportPreview(props.project, input, key, matches)
          : queueDoorsExportApply(props.project, input, key)
    )
    if (request !== generation) return
    submissionUnconfirmed.value = false
    await acceptJob(next, request)
  } catch (failure) {
    if (request !== generation) return
    if (getApiErrorCode(failure) === 'COMPDOC_DOORS_PREVIEW_STALE') {
      clearReview()
      error.value = t('The reviewed data changed. Create a new preview.')
    } else {
      const status = (failure as { response?: { status?: number } } | null)?.response?.status
      submissionUnconfirmed.value =
        operation === 'apply' && (!status || status === 408 || status >= 500)
      error.value = formatApiErrorFeedback(failure)
    }
  } finally {
    if (request === generation) loading.value = false
  }
}

async function refreshJob() {
  const activeJob = job.value
  if (loading.value || (!activeJob && !submissionUnconfirmed.value)) return
  const request = generation
  loading.value = true
  error.value = undefined
  try {
    const next = activeJob
      ? await fetchJob(activeJob.id)
      : await checkDoorsExportSubmission(props.project, previewJobId.value)
    if (request !== generation) return
    if (!next) {
      error.value = errorText(
        'No export was found yet. Check again before submitting another export.',
        'Aktarım henüz bulunamadı. Yeni bir aktarım başlatmadan önce tekrar kontrol edin.'
      )
      return
    }
    submissionUnconfirmed.value = false
    await acceptJob(next, request)
  } catch (failure) {
    if (request === generation) {
      monitorFailed.value = Boolean(activeJob)
      error.value = formatApiErrorFeedback(failure)
    }
  } finally {
    if (request === generation) loading.value = false
  }
}

async function acceptJob(next: Job, request: number) {
  job.value = next
  monitorFailed.value = false
  if (isActiveJobStatus(next.status)) {
    polling.schedule(true)
    return
  }
  if (next.status !== 'succeeded') {
    if (next.error_code === 'COMPDOC_DOORS_PREVIEW_STALE') {
      clearReview()
      error.value = t('The reviewed data changed. Create a new preview.')
    } else if (next.error_code === 'COMPDOC_DOORS_TARGET_OPEN') {
      error.value = errorText(
        'Close the target module in DOORS, then create a new preview.',
        'DOORS’ta hedef modülü kapatıp yeni bir önizleme oluşturun.'
      )
    } else if (next.error_code === 'COMPDOC_DOORS_SCHEMA_CONFLICT') {
      error.value = errorText(
        'Check the DOORS attribute names and types, then create a new preview.',
        'DOORS alan adlarını ve türlerini kontrol edip yeni bir önizleme oluşturun.'
      )
    } else {
      error.value = errorFeedback(
        next.message || t('The DOORS export job did not finish.'),
        next.recovery_hint
      )
    }
    return
  }
  try {
    if (step.value === 'preview') {
      const reviewed = await readDoorsExportPreview(next)
      if (request !== generation) return
      preview.value = reviewed
      previewJobId.value = next.id
    } else {
      const applied = await readDoorsExportResult(next)
      if (request !== generation) return
      result.value = applied
    }
  } catch (failure) {
    if (request !== generation) return
    monitorFailed.value = true
    error.value = formatApiErrorFeedback(failure)
  }
}
</script>

<template>
  <n-modal
    :show="show"
    preset="card"
    :title="t('Export to DOORS')"
    class="app-modal"
    :class="{ 'app-modal--large': preview && !result }"
    :closable="!busy"
    :mask-closable="false"
    :close-on-esc="!busy"
    @update:show="setActive"
  >
    <n-space vertical size="large">
      <TransferSteps
        kind="export"
        :current="result ? 3 : preview ? 2 : 1"
        :source="!result ? preview?.module_path : undefined"
      />
      <n-alert v-if="!available" type="warning">{{
        unavailableReason === 'target'
          ? errorText(
              'Ask a project administrator to verify the DOORS module and approve its export folder.',
              'Proje yöneticisinden DOORS modülünü doğrulayıp dışa aktarma klasörünü onaylamasını isteyin.'
            )
          : unavailableReason === 'worker'
            ? errorText(
                'The DOORS worker is unavailable. Check its status in Job Center.',
                'DOORS worker kullanılamıyor. İş Merkezi’nden durumunu kontrol edin.'
              )
            : t('DOORS export requires an approved destination and an available worker.')
      }}</n-alert>
      <template v-if="!result && !preview">
        <n-form-item :label="t('DOORS module path')" :show-feedback="false">
          <n-input
            :value="path"
            :disabled="pathLocked"
            placeholder="/Project/Folder/Module"
            @update:value="updatePath"
          />
        </n-form-item>
        <n-text v-if="lockDefault" depth="3">{{
          errorText(
            'The project administrator has fixed the module path.',
            'Modül yolunu proje yöneticisi sabitledi.'
          )
        }}</n-text>
        <n-alert type="info" :bordered="false"
          >{{ t('Export includes all active documents in this project.') }}
          {{
            errorText('Previewing leaves the module unchanged.', 'Önizleme modülü değiştirmez.')
          }}</n-alert
        >
      </template>

      <n-alert v-if="error" type="error" role="alert"><ErrorMessage :message="error" /></n-alert>
      <n-alert v-if="requiresReconciliation" type="warning">
        {{ t('Verify the module in DOORS before starting another export.') }}
      </n-alert>
      <n-alert v-if="result" type="success" :title="t('DOORS export completed')">
        {{ result.module_path }}
      </n-alert>
      <n-space v-if="busy" vertical size="small">
        <n-text role="status">{{
          submissionUnconfirmed || monitorFailed
            ? errorText('Checking export status…', 'Aktarım durumu kontrol ediliyor…')
            : step === 'preview'
              ? t('Preparing DOORS preview…')
              : t('Applying changes to DOORS…')
        }}</n-text>
        <n-progress type="line" :percentage="job?.progress ?? 0" processing />
      </n-space>

      <n-space v-if="counts && !result" align="center" size="small">
        <n-tag
          v-for="action in doorsExportActions"
          :key="action"
          size="small"
          :type="counts[action] ? actionTypes[action] : 'default'"
          >{{ t(labels[action]) }} · {{ counts[action] }}</n-tag
        >
      </n-space>
      <template v-if="preview && !result">
        <n-alert
          v-if="preview.create_module"
          type="info"
          :title="t('A new module will be created')"
        >
          {{ preview.module_path }}
        </n-alert>

        <n-alert
          v-if="preview.attributes_to_create?.length"
          type="info"
          :title="t('Attributes to create')"
        >
          <ul>
            <li v-for="attribute in preview.attributes_to_create" :key="attribute.name">
              {{ attribute.name }} ({{ attribute.type }})
            </li>
          </ul>
        </n-alert>
        <n-alert v-if="!preview.can_apply" :type="preview.counts.conflict ? 'warning' : 'info'">
          {{
            preview.counts.conflict
              ? t('Resolve the conflicts before applying this export.')
              : t('There are no changes to apply.')
          }}
        </n-alert>
        <n-flex justify="space-between" align="center">
          <n-text strong>{{ errorText('Changes', 'Değişiklikler') }}</n-text>
          <n-select
            style="width: min(180px, 100%)"
            :aria-label="t('Action')"
            v-model:value="filter"
            :options="filterOptions"
            size="small"
          />
        </n-flex>
        <n-data-table
          :columns="columns"
          :data="rows"
          :row-key="rowKey"
          :pagination="rows.length > 15 ? { pageSize: 15 } : false"
          :scroll-x="845"
          size="small"
          max-height="34vh"
        />
        <n-alert
          v-if="preview.can_apply && preview.counts.remove && !writeAccepted"
          type="warning"
          :title="t('Remove') + ' · ' + preview.counts.remove"
        >
          <n-checkbox
            v-model:checked="acknowledgedRemovals"
            :disabled="busy || submissionUnconfirmed"
          >
            {{ t('I reviewed and approve the removals shown above.') }}
          </n-checkbox>
        </n-alert>
      </template>

      <div v-if="result" class="export-summary">
        <n-statistic
          v-for="action in doorsExportActions"
          :key="action"
          :label="resultLabels[action]"
          :value="result.counts[action]"
        />
      </div>
      <n-flex justify="space-between">
        <n-button :disabled="busy" @click="setActive(false)">{{ t('Close') }}</n-button>
        <n-space justify="end">
          <n-button v-if="monitorFailed" type="primary" :disabled="busy" @click="refreshJob">
            {{ t('Check job status') }}
          </n-button>
          <n-button
            v-else-if="submissionUnconfirmed"
            type="primary"
            :disabled="busy"
            @click="refreshJob"
          >
            {{ t('Check export submission') }}
          </n-button>
          <template v-else-if="!result && !requiresReconciliation">
            <n-button
              v-if="preview && !submissionUnconfirmed"
              :disabled="busy"
              @click="clearReview()"
            >
              {{ t('Create a new preview') }}
            </n-button>
            <n-button
              v-if="canReviewMatches && !writeAccepted"
              type="primary"
              :disabled="busy || !available"
              @click="submit('preview')"
            >
              {{ t('Preview selected matches') }}
            </n-button>
            <n-button
              v-if="!preview"
              type="primary"
              :disabled="busy || !available || !path.trim()"
              @click="submit('preview')"
            >
              {{ t('Preview export') }}
            </n-button>
            <n-button
              v-else-if="!writeAccepted && !canReviewMatches"
              type="primary"
              :disabled="busy || !available || !canApply"
              @click="submit('apply')"
            >
              {{ t('Apply to DOORS') }}
            </n-button>
          </template>
        </n-space>
      </n-flex>
    </n-space>
  </n-modal>
</template>

<style scoped>
.export-summary {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(92px, 1fr));
  gap: 12px;
  text-align: center;
  overflow-wrap: anywhere;
}
:deep(.doors-export-differences) {
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
</style>
