<template>
  <n-card class="executive" size="small" :title="t('Panel Health', 'Panel durumu')">
    <div
      v-if="rows.length"
      class="scroll"
      tabindex="0"
      role="region"
      :aria-label="t('Panel Health', 'Panel durumu')"
    >
      <n-table size="small" :single-line="false">
        <thead>
          <tr>
            <th>{{ t('Panel', 'Panel') }}</th>
            <th>{{ t('Total', 'Toplam') }}</th>
            <th>{{ t('Actual', 'Gerçekleşen') }}</th>
            <th>{{ t('Remaining', 'Kalan') }}</th>
            <th>{{ t('Delayed', 'Geciken') }}</th>
            <th>{{ t('Delay %', 'Gecikme %') }}</th>
            <th>{{ t('High / Very high risk', 'Yüksek / Çok yüksek risk') }}</th>
            <th>{{ t('Health', 'Durum') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="{ row, health, rate } in rows"
            :key="row.id"
            :class="{ focused: selected?.id === row.id }"
          >
            <td>
              <n-button text type="primary" @click="emit('focus', row, 'panel')">{{
                row.panel
              }}</n-button>
            </td>
            <td v-for="cell in panelMetrics(row.analytics)" :key="cell.slice">
              <router-link :to="panelLink(row, cell.slice)">{{ cell.count }}</router-link>
            </td>
            <td>{{ rate }}</td>
            <td>
              {{ row.analytics.risk.counts.high }} / {{ row.analytics.risk.counts.very_high }}
            </td>
            <td>
              <n-tag :type="health.type" :bordered="false" size="small">{{ health.label }}</n-tag>
            </td>
          </tr>
        </tbody>
      </n-table>
    </div>
    <CertificationEmptyState v-else :description="t('No panel data', 'Panel verisi yok')" />
    <n-text v-if="rows.length" depth="3">{{
      t(
        'On track at 0% delayed · Attention up to 10% · Critical above 10%. Select a panel to filter metrics and risks.',
        '%0 gecikme planla uyumlu · %10 dahil dikkat · %10 üzeri kritik. Ölçümleri ve riskleri filtrelemek için panel seçin.'
      )
    }}</n-text>
  </n-card>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { NTable, useThemeVars } from 'naive-ui'
import CertificationEmptyState from './CertificationEmptyState.vue'
import { errorText as t } from '@/shared/api/errorLanguage'
import type { CompDocDashboardSummary, DashboardPanel } from '../models/compdocDashboard'
import { delayedCount, panelHealth } from '../models/executive'

const props = defineProps<{
  summary: CompDocDashboardSummary
  selected: DashboardPanel | null
}>()
const emit = defineEmits<{ focus: [row: DashboardPanel | null, mode: 'panel' | 'ata'] }>()
const theme = useThemeVars()
function panelMetrics(scope: DashboardPanel['analytics']) {
  return [
    { slice: 'all', count: scope.total },
    { slice: 'issued', count: scope.publication.issued.total },
    { slice: 'remaining', count: scope.publication.not_issued.total },
    { slice: 'delayed', count: delayedCount(scope) }
  ]
}
const rows = computed(() => {
  const labels = {
    green: { type: 'success', label: t('On track', 'Plana uygun') },
    yellow: { type: 'warning', label: t('Attention', 'Dikkat') },
    red: { type: 'error', label: t('Critical', 'Kritik') },
    empty: { type: 'default', label: t('No data', 'Veri yok') }
  } as const
  return props.summary.panel_groups.map((row) => {
    const a = row.analytics
    return {
      row,
      health: labels[panelHealth(a)],
      rate: a.total ? ((100 * delayedCount(a)) / a.total).toFixed(1) + '%' : '—'
    }
  })
})
function panelLink(row: DashboardPanel, slice: string) {
  const scope = row.panel_id ? { dashboard_panel_id: row.panel_id } : { dashboard_panel: row.panel }
  return {
    name: 'compdocs',
    params: { project: props.summary.project },
    query: { dashboard_delivery: slice, ...scope }
  }
}
</script>

<style scoped>
.executive {
  margin-bottom: 16px;
  min-width: 0;
}
.scroll a {
  color: v-bind('theme.primaryColor');
}
.scroll {
  overflow: auto;
  max-height: 340px;
  margin-block-end: 12px;
}
.scroll table {
  min-width: 780px;
  white-space: nowrap;
}
.scroll td:not(:first-child),
.scroll th:not(:first-child) {
  text-align: right;
  font-variant-numeric: tabular-nums;
}
.focused td {
  background: v-bind('theme.hoverColor');
}
</style>
