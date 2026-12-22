<template>
  <n-card
    :title="mode === 'cover' ? 'Cover Page breakdown' : 'Panel breakdown'"
    class="dashboard-card"
  >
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
        >Panel based</n-tab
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
    </n-tabs>
    <n-data-table
      size="small"
      striped
      :loading="loading"
      :columns="columns"
      :data="panels"
      :scroll-x="tableMinWidth"
      :max-height="250"
      :row-key="(row: DashboardPanel) => row.id"
      :row-props="rowProps"
    />
    <n-text depth="3" class="panel-hint">
      A document counts once in the project and once in each matching row. Double-click a row or
      press Enter to focus all charts and risk priorities. Repeat to show all documents.
    </n-text>
  </n-card>
</template>

<script setup lang="ts">
import { computed } from 'vue'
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
  const statuses = new Map((props.statuses || []).map((item) => [item.value, item.label]))
  props.panels.forEach((panel) =>
    Object.keys(panel.analytics.chart_status_counts).forEach((value) => {
      if (!statuses.has(value)) statuses.set(value, humanizeCompdocStatus(value))
    })
  )
  const identity: DataTableColumns<DashboardPanel> = [
    {
      title: mode.value === 'cover' ? 'Cover Page Number' : 'Panel',
      key: 'panel',
      minWidth: 140,
      ellipsis: { tooltip: true }
    }
  ]
  if (props.hasAta && mode.value !== 'cover') {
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
      render: (row) => row.analytics.total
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

function readCount(panel: DashboardPanel, status: string): number {
  const value = panel.analytics.chart_status_counts[status]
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
