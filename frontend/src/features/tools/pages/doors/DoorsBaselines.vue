<template>
  <n-card title="Compare DOORS baselines">
    <n-space vertical>
      <n-text depth="3"
        >Use the module path above. This read compares active objects by absolute number. It does
        not change the module.</n-text
      >
      <n-space align="center">
        <n-button :loading="submitting" :disabled="!canRead" @click="submit(false)"
          >List baselines</n-button
        >
        <n-text v-if="listed" role="status"
          >{{ options.length }} baselines · {{ listed.module_path }}</n-text
        >
      </n-space>
      <template v-if="listed && options.length >= 2">
        <n-grid cols="1 700:2" responsive="self" :x-gap="12">
          <n-form-item-gi label="From baseline">
            <n-select
              v-model:value="from"
              filterable
              :disabled="busy"
              :options="options"
              aria-label="From baseline"
            />
          </n-form-item-gi>
          <n-form-item-gi label="To baseline">
            <n-select
              v-model:value="to"
              filterable
              :disabled="busy"
              :options="options"
              aria-label="To baseline"
            />
          </n-form-item-gi>
        </n-grid>
        <n-form-item label="Attributes to compare">
          <n-select
            v-model:value="attributes"
            multiple
            tag
            filterable
            :disabled="busy"
            :options="standardAttributes"
            :max="50"
            placeholder="Enter attribute names"
          />
        </n-form-item>
        <n-button type="primary" :disabled="!canCompare" @click="submit(true)"
          >Compare baselines</n-button
        >
      </template>
      <n-text v-else-if="listed">This module needs at least two baselines for a comparison.</n-text>
      <n-alert v-if="errorMessage || readError" type="error">
        <ErrorMessage :message="errorMessage || readError" />
        <n-button v-if="readError" @click="loadReport">Reload report</n-button>
      </n-alert>
      <PageJobStatus
        :job="job"
        :cancelling="cancelling"
        :downloading="downloading"
        @cancel="cancel"
        @download="download"
        @open="openJobCenter"
      />
      <n-text v-if="loading" role="status">Reading baseline report…</n-text>
      <template v-if="report">
        <n-text strong
          >{{ report.module_path }} · {{ report.from_baseline }} → {{ report.to_baseline }}</n-text
        >
        <n-space aria-live="polite">
          <n-tag type="success">Added {{ report.summary.added }}</n-tag>
          <n-tag type="warning">Changed {{ report.summary.changed }}</n-tag>
          <n-tag type="error">Deleted {{ report.summary.deleted }}</n-tag>
          <n-tag>Unchanged {{ report.summary.unchanged }}</n-tag>
        </n-space>
        <n-data-table
          v-if="rows.length"
          :columns="columns"
          :data="rows"
          :scroll-x="780"
          :row-key="rowKey"
          :pagination="{ pageSize: 10 }"
          size="small"
        />
        <n-text v-else>No differences in the selected attributes.</n-text>
      </template>
    </n-space>
  </n-card>
</template>

<script setup lang="ts">
import { computed, h, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import type { DataTableColumns } from 'naive-ui'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { useIdempotentAction } from '@/shared/composables/useIdempotentAction'
import { formatTurkishDateTime } from '@/shared/utils/time'
import PageJobStatus from '@/features/jobs/components/PageJobStatus.vue'
import { usePageJob } from '@/features/jobs/composables/usePageJob'
import {
  enqueueBaselineRead,
  fetchBaselineReport,
  type BaselineComparison,
  type BaselineReport
} from '@/features/integrations/api/doorsBaselines'

const props = defineProps<{ modulePath: string; enabled: boolean }>()
const {
  job,
  active,
  cancelling,
  downloading,
  errorMessage,
  cancel,
  download,
  openJobCenter,
  runAction
} = usePageJob('doors_baseline_job')
const action = useIdempotentAction()
const submitting = ref(false)
const loading = ref(false)
const readError = ref<ErrorFeedback>('')
const catalogue = shallowRef<Extract<BaselineReport, { type: 'doors_baselines' }>>()
const report = shallowRef<BaselineComparison>()
const listed = computed(() =>
  catalogue.value?.module_path === props.modulePath ? catalogue.value : undefined
)
const options = computed(() =>
  (listed.value?.results || []).map((item) => ({
    value: item.version,
    label: item.created_at
      ? item.version + ' · ' + formatTurkishDateTime(item.created_at)
      : item.version
  }))
)
const from = ref<string | null>(null)
const to = ref<string | null>(null)
const attributes = ref(['Object Heading', 'Object Text'])
const standardAttributes = attributes.value.map((value) => ({ value, label: value }))
const busy = computed(() => active.value || submitting.value || loading.value)
const canRead = computed(() => !!props.modulePath && props.enabled && !busy.value)
const canCompare = computed(
  () =>
    canRead.value &&
    listed.value &&
    from.value &&
    to.value &&
    from.value !== to.value &&
    attributes.value.length > 0
)

watch([() => props.modulePath, catalogue], () => {
  from.value = null
  to.value = null
})
function submit(compare: boolean) {
  if (!canRead.value || (compare && !canCompare.value)) return
  const input =
    compare && from.value && to.value
      ? {
          module_path: props.modulePath,
          from_baseline: from.value,
          to_baseline: to.value,
          attributes: [...attributes.value]
        }
      : { module_path: props.modulePath }
  return runAction(
    submitting,
    () => action.run(JSON.stringify(input), (key) => enqueueBaselineRead(input, key)),
    () => {
      if (!compare) catalogue.value = undefined
    }
  )
}

let sequence = 0
onBeforeUnmount(() => {
  sequence++
})
watch(() => [job.value?.id, job.value?.status], loadReport)
async function loadReport() {
  const id = ++sequence
  report.value = undefined
  readError.value = ''
  loading.value = false
  if (job.value?.status !== 'succeeded') return
  loading.value = true
  try {
    const result = await fetchBaselineReport(job.value)
    if (id !== sequence) return
    if (result.type === 'doors_baselines') catalogue.value = result
    else report.value = result
  } catch (error) {
    if (id === sequence) readError.value = formatApiErrorFeedback(error)
  } finally {
    if (id === sequence) loading.value = false
  }
}

type Values = Record<string, string | null>
interface Row {
  id: number
  kind: string
  before?: Values
  after?: Values
}
const rowKey = (row: Row) => row.id
const rows = computed<Row[]>(() => {
  const data = report.value
  if (!data) return []
  return [
    ...data.changed.map((item) => {
      const changes = Object.entries(item.fields)
      return {
        id: item.absolute_number,
        kind: 'Changed',
        before: Object.fromEntries(changes.map(([name, diff]) => [name, diff.before])),
        after: Object.fromEntries(changes.map(([name, diff]) => [name, diff.after]))
      }
    }),
    ...data.added.map((item) => ({
      id: item.absolute_number,
      kind: 'Added',
      after: item.attributes
    })),
    ...data.deleted.map((item) => ({
      id: item.absolute_number,
      kind: 'Deleted',
      before: item.attributes
    }))
  ]
})
function display(values?: Values) {
  if (!values) return '—'
  return Object.entries(values).map(([name, value]) =>
    h('div', { style: { whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' } }, [
      h('strong', name),
      h('div', value ?? '—')
    ])
  )
}
const columns: DataTableColumns<Row> = [
  { key: 'id', title: 'Object', width: 90, sorter: (a, b) => a.id - b.id },
  { key: 'kind', title: 'Change', width: 110 },
  { key: 'before', title: 'Before', render: (row) => display(row.before) },
  { key: 'after', title: 'After', render: (row) => display(row.after) }
]
</script>
