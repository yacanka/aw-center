<template>
  <n-card title="Panel breakdown" class="dashboard-card" size="small">
    <n-tabs
      v-model:value="mode"
      type="line"
      size="small"
      class="panel-tabs"
      role="tablist"
      aria-label="Panel breakdown mode"
    >
      <n-tab
        name="panel"
        role="tab"
        tabindex="0"
        :aria-selected="mode === 'panel'"
        @keydown.enter.prevent="mode = 'panel'"
        @keydown.space.prevent="mode = 'panel'"
        >Document Name</n-tab
      >
      <n-tab
        v-if="hasCover"
        name="cover"
        role="tab"
        tabindex="0"
        :aria-selected="mode === 'cover'"
        @keydown.enter.prevent="mode = 'cover'"
        @keydown.space.prevent="mode = 'cover'"
        >Cover Page Number</n-tab
      >
      <n-tab
        v-if="hasAta"
        name="ata"
        role="tab"
        tabindex="0"
        :aria-selected="mode === 'ata'"
        @keydown.enter.prevent="mode = 'ata'"
        @keydown.space.prevent="mode = 'ata'"
        >ATA based</n-tab
      >
    </n-tabs>
    <n-data-table
      size="small"
      :theme-overrides="{ emptyPadding: '0' }"
      striped
      :loading="loading"
      :columns="columns"
      :data="panels"
      :scroll-x="tableMinWidth"
      :max-height="250"
      :row-key="(row: DashboardPanel) => row.id"
      :row-props="rowProps"
    >
      <template #empty>
        <CertificationEmptyState v-if="!loading" description="No panel data" />
      </template>
    </n-data-table>
    <n-text v-if="panels.length" depth="3" class="panel-hint">
      <template v-if="mode !== 'ata'">
        Each {{ mode === 'cover' ? 'cover page number' : 'document name' }} counts once per panel.
        Blank values count separately. Each group uses its least advanced status.
      </template>
      Double-click a row or press Enter to focus charts and risks on all matching records. Repeat to
      show all documents.
    </n-text>
  </n-card>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import CertificationEmptyState from './CertificationEmptyState.vue'
import { humanizeCompdocStatus } from '@/features/compliance/api/compdocWorkspace'
import type { CompdocOption } from '@/features/compliance/api/compdocCatalog'
import type { DataTableColumns } from 'naive-ui'
import type {
  DashboardBreakdownMode,
  DashboardPanel
} from '@/features/compliance/models/compdocDashboard'

const props = defineProps<{
  statuses?: CompdocOption[]
  loading: boolean
  hasAta: boolean
  hasCover: boolean
  panels: DashboardPanel[]
  selectedPanel?: string
}>()
const emit = defineEmits<{ select: [panel: DashboardPanel] }>()

const mode = defineModel<DashboardBreakdownMode>('mode', { default: 'panel' })

const columns = computed<DataTableColumns<DashboardPanel>>(() => {
  const statuses = new Map(
    (props.statuses || []).map((item) => [
      item.value,
      humanizeCompdocStatus(item.value, item.label)
    ])
  )
  props.panels.forEach((panel) =>
    Object.keys(counts(panel)).forEach((value) => {
      if (!statuses.has(value)) statuses.set(value, humanizeCompdocStatus(value))
    })
  )
  const identity: DataTableColumns<DashboardPanel> = [
    {
      title: 'Panel',
      key: 'panel',
      minWidth: 140,
      ellipsis: { tooltip: true }
    }
  ]
  if (props.hasAta) {
    identity.push({
      title: 'ATA',
      key: 'ata',
      width: mode.value === 'ata' ? 80 : 160,
      ellipsis: { tooltip: true }
    })
  }
  return [
    ...identity,
    ...[...statuses].map(([value, label]) => statusColumn(label, value)),
    {
      title: 'Total',
      key: 'total',
      width: 64,
      align: 'center',
      render: (row) => Object.values(counts(row)).reduce((sum, count) => sum + count, 0)
    }
  ]
})

const tableMinWidth = computed(() =>
  columns.value.reduce((total, column) => total + Number(column.width ?? column.minWidth), 0)
)

function statusColumn(
  title: string,
  key: string,
  includeDelayed = false
): DataTableColumns<DashboardPanel>[number] {
  return {
    title,
    key,
    width: key === 'airworthiness_review' ? 120 : 88,
    align: 'center',
    render(row) {
      const count = readCount(row, key) + (includeDelayed ? readCount(row, 'delayed') : 0)
      return count || null
    }
  }
}

function counts(panel: DashboardPanel) {
  if (mode.value === 'ata' || !panel.breakdown_counts) return panel.analytics.chart_status_counts
  return panel.breakdown_counts[mode.value === 'cover' ? 'cover_page_no' : 'document_name']
}

function readCount(panel: DashboardPanel, status: string): number {
  const value = counts(panel)[status]
  return typeof value === 'number' ? value : 0
}

function rowProps(panel: DashboardPanel) {
  return {
    class: props.selectedPanel === panel.id ? 'selected-panel' : '',
    tabindex: 0,
    'aria-label': `Focus ${panel.panel}${panel.ata ? ` · ${panel.ata}` : ''}`,
    'aria-selected': props.selectedPanel === panel.id,
    onDblclick: () => emit('select', panel),
    onKeydown: (event: KeyboardEvent) => {
      if (event.key !== 'Enter' && event.key !== ' ') return
      event.preventDefault()
      emit('select', panel)
    }
  }
}
</script>

<style scoped>
.dashboard-card {
  width: 100%;
  min-width: 0;
}

.panel-hint {
  display: block;
  margin-top: 12px;
  font-size: 12px;
}

.panel-tabs {
  margin-bottom: 12px;
}

:deep(tbody tr[tabindex]) {
  cursor: pointer;
}

:deep(tbody tr:focus-visible) {
  outline: 2px solid currentColor;
  outline-offset: -2px;
}

:deep(.selected-panel td) {
  background: rgba(24, 160, 88, 0.12) !important;
}
</style>
