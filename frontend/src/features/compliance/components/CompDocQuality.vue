<script setup lang="ts">
import { computed, h, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { NButton, NTag, type DataTableColumns } from 'naive-ui'
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import { useSessionStore } from '@/features/session/stores/session'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import { saveBlobAsFile } from '@/shared/services/download'
import type { PaginationQuery } from '@/shared/services/pagination'
import {
  checkQuality,
  exportQuality,
  qualityFilters,
  type QualityScope
} from '../api/compdocQuality'
import {
  qualityRules,
  type QualityFinding,
  type QualityReport,
  type QualityRule,
  type QualitySeverity
} from '../models/qualityRules'

const props = defineProps<{
  canExport: boolean
  project: string
  query: PaginationQuery
  selection: string[]
}>()
const emit = defineEmits<{ close: []; open: [id: string] }>()
const t = useInterfaceText()
const session = useSessionStore()
const scope = ref<QualityScope['scope']>('project')
const filters = computed(() => qualityFilters(props.query))
const scopes = computed(() => [
  { value: 'project', label: t('Entire project') },
  {
    value: 'filtered',
    label: t('Filtered documents'),
    disabled: !Object.keys(filters.value).length
  },
  {
    value: 'selected',
    label: t('Selected documents') + ' · ' + props.selection.length,
    disabled: !props.selection.length
  }
])
const request = computed<QualityScope>(() => {
  if (scope.value === 'filtered') return { scope: 'filtered', filters: filters.value }
  if (scope.value === 'selected') return { scope: 'selected', ids: props.selection }
  return { scope: 'project' }
})
const report = shallowRef<QualityReport>()
const busy = ref<'check' | 'export'>()
const error = ref<ErrorFeedback>('')
let pending: AbortController | undefined

async function run(action: 'check' | 'export') {
  if (action === 'export' && !props.canExport) return
  pending?.abort()
  pending = new AbortController()
  const { signal } = pending
  busy.value = action
  error.value = ''
  try {
    if (action === 'check') {
      report.value = undefined
      const result = await checkQuality(props.project, request.value, signal)
      if (!signal.aborted) report.value = result
    } else {
      const file = await exportQuality(props.project, request.value, signal)
      if (!signal.aborted) saveBlobAsFile(file, props.project + ' Quality.xlsx')
    }
  } catch (failure) {
    if (!signal.aborted) error.value = formatApiErrorFeedback(failure)
  } finally {
    if (!signal.aborted) busy.value = undefined
  }
}
onBeforeUnmount(() => pending?.abort())

const tab = ref('summary')
const panel = ref<string | null>(null)
const ata = ref<string | null>(null)
const severity = ref<QualitySeverity | null>(null)
const rule = ref<string | null>(null)
const page = ref(1)
watch(
  [scope, () => props.project],
  () => {
    tab.value = 'summary'
    panel.value = ata.value = severity.value = rule.value = null
    void run('check')
  },
  { immediate: true }
)
watch([panel, ata, severity, rule, report], () => {
  page.value = 1
})

const rules = new Map(qualityRules.map((item) => [item.key, item]))
const levels = ['critical', 'warning', 'information', 'unchecked'] as const
const colors = {
  critical: 'error',
  warning: 'warning',
  information: 'info',
  unchecked: 'default'
} as const
const labels = computed(() => ({
  critical: t('Critical'),
  warning: t('Warning'),
  information: t('Information'),
  unchecked: t('Unable to check')
}))
const title = (item: QualityRule) =>
  item.code + ' · ' + (session.getPreferences.language === 'tr' ? item.tr : item.en)
const levelTag = (value: QualitySeverity) =>
  h(NTag, { size: 'small', type: colors[value], bordered: false }, () => labels.value[value])
const summary = computed(() => {
  const counts = new Map<string, number>()
  const totals = { critical: 0, warning: 0, information: 0, unchecked: 0 }
  for (const row of report.value?.results ?? []) {
    counts.set(row.rule, (counts.get(row.rule) ?? 0) + 1)
    const level = rules.get(row.rule)?.severity ?? 'unchecked'
    totals[level]++
  }
  return { counts, totals, findings: totals.critical + totals.warning + totals.information }
})
function details(key: string) {
  panel.value = ata.value = severity.value = null
  rule.value = key
  tab.value = 'details'
}
function open(id: string) {
  emit('close')
  emit('open', id)
}
function options(field: 'panel' | 'ata') {
  return computed(() => {
    const items = new Set<string>()
    for (const row of report.value?.results ?? []) {
      for (const value of row[field].split(', ')) if (value) items.add(value)
    }
    return [...items].sort().map((value) => ({ label: value, value }))
  })
}
const panelOptions = options('panel')
const ataOptions = options('ata')
const rows = computed(() =>
  (report.value?.results ?? []).filter(
    (row) =>
      (!panel.value || row.panel.split(', ').includes(panel.value)) &&
      (!ata.value || row.ata.split(', ').includes(ata.value)) &&
      (!rule.value || row.rule === rule.value) &&
      (!severity.value || (rules.get(row.rule)?.severity ?? 'unchecked') === severity.value)
  )
)
const columns = computed<DataTableColumns<QualityFinding>>(() => [
  {
    key: 'document_name',
    title: t('Document'),
    sorter: 'default',
    width: 240,
    render: (row) =>
      h(
        NButton,
        {
          text: true,
          type: 'primary',
          class: 'quality-document',
          onClick: () => open(row.document_id)
        },
        () => row.document_name
      )
  },
  {
    key: 'document_no',
    title: t('Document No'),
    sorter: 'default',
    width: 135,
    render: (row) => row.document_no || '—'
  },
  { key: 'panel', title: 'Panel', sorter: 'default', width: 130 },
  { key: 'ata', title: 'ATA', sorter: 'default', width: 90 },
  {
    key: 'rule',
    title: t('Quality rule'),
    sorter: 'default',
    width: 255,
    render: (row) => {
      const item = rules.get(row.rule)
      return item ? title(item) : row.rule
    }
  },
  {
    key: 'severity',
    title: t('Severity'),
    width: 150,
    render: (row) => levelTag(rules.get(row.rule)?.severity ?? 'unchecked')
  }
])
</script>

<template>
  <n-modal
    :show="true"
    preset="card"
    :title="t('Check Quality')"
    class="compdoc-quality"
    @update:show="!$event && emit('close')"
  >
    <n-space vertical :size="16">
      <n-flex align="center">
        <n-text>{{ t('Scope') }}</n-text>
        <n-select
          v-model:value="scope"
          :aria-label="t('Scope')"
          :options="scopes"
          style="width: min(100%, 240px)"
        />
        <n-button :loading="busy === 'check'" :disabled="!!busy" @click="run('check')">{{
          t('Recheck')
        }}</n-button>
        <n-button
          v-if="canExport"
          :title="t('Export all results in this scope')"
          :loading="busy === 'export'"
          :disabled="!!busy || !report"
          @click="run('export')"
          >{{ t('Export Excel') }}</n-button
        >
      </n-flex>
      <RecoveryAlert v-if="error" :message="error" />
      <n-text v-if="busy === 'check'" role="status">{{ t('Checking') }}…</n-text>
      <template v-if="report">
        <n-flex align="center" :size="[20, 8]" role="status">
          <n-statistic :label="t('Checked')" :value="report.checked" />
          <n-statistic :label="t('Documents with issues')" :value="report.affected" />
          <n-statistic :label="t('Findings')" :value="summary.findings" />
          <n-tag v-for="level in levels" :key="level" :type="colors[level]" :bordered="false">
            {{ labels[level] }} · {{ summary.totals[level] }}
          </n-tag>
        </n-flex>
        <n-tabs v-model:value="tab" type="segment" :animated="false">
          <n-tab-pane name="summary" :tab="t('Summary')">
            <div class="quality-summary">
              <n-table size="small" :single-line="true">
                <thead>
                  <tr>
                    <th>{{ t('Quality rule') }}</th>
                    <th>{{ t('Severity') }}</th>
                    <th>{{ t('Total') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in qualityRules" :key="item.key">
                    <td>
                      <n-button
                        v-if="summary.counts.has(item.key)"
                        class="quality-document"
                        text
                        type="primary"
                        @click="details(item.key)"
                        >{{ title(item) }}</n-button
                      >
                      <template v-else>{{ title(item) }}</template>
                    </td>
                    <td>
                      <n-tag :type="colors[item.severity]" :bordered="false" size="small">{{
                        labels[item.severity]
                      }}</n-tag>
                    </td>
                    <td>{{ summary.counts.get(item.key) ?? 0 }}</td>
                  </tr>
                </tbody>
              </n-table>
            </div>
          </n-tab-pane>
          <n-tab-pane name="details" :tab="t('Details')">
            <n-space vertical>
              <div class="quality-filters">
                <n-select
                  v-model:value="severity"
                  clearable
                  :aria-label="t('Severity')"
                  :placeholder="t('Severity')"
                  :options="levels.map((value) => ({ value, label: labels[value] }))"
                />
                <n-select
                  v-model:value="rule"
                  clearable
                  filterable
                  :aria-label="t('Quality rule')"
                  :placeholder="t('Quality rule')"
                  :options="qualityRules.map((item) => ({ value: item.key, label: title(item) }))"
                />
                <n-select
                  v-model:value="panel"
                  clearable
                  filterable
                  aria-label="Panel"
                  placeholder="Panel"
                  :options="panelOptions"
                />
                <n-select
                  v-model:value="ata"
                  clearable
                  filterable
                  aria-label="ATA"
                  placeholder="ATA"
                  :options="ataOptions"
                />
              </div>
              <n-data-table
                size="small"
                :columns="columns"
                :data="rows"
                :scroll-x="1000"
                max-height="42vh"
                :row-key="(row: QualityFinding) => row.document_id + ':' + row.rule"
                :pagination="{ page, pageSize: 20, pageSlot: 5 }"
                @update:page="page = $event"
              >
                <template #empty>{{ t('No matching results') }}</template>
              </n-data-table>
            </n-space>
          </n-tab-pane>
        </n-tabs>
      </template>
    </n-space>
  </n-modal>
</template>

<style>
.compdoc-quality.n-card {
  width: min(1140px, 96vw);
  max-height: 94dvh;
  overflow: auto;
}
.compdoc-quality .quality-summary {
  max-height: 50vh;
  overflow: auto;
}
.compdoc-quality .quality-filters {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 2fr) minmax(0, 1fr) minmax(0, 1fr);
  gap: 8px;
}
.compdoc-quality .quality-document {
  white-space: normal;
  overflow-wrap: anywhere;
  text-align: left;
}
@media (max-width: 760px) {
  .compdoc-quality .quality-filters {
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  }
}
</style>
