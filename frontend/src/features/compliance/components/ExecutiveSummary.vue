<template>
  <section class="executive">
    <n-grid responsive="self" cols="2 600:3 860:5" :x-gap="12" :y-gap="12">
      <n-gi v-for="item in metrics" :key="item.slice">
        <router-link class="metric" :to="sliceRoute({ dashboard_delivery: item.slice })">
          <span>{{ item.title }}</span>
          <strong>{{ item.count }}</strong>
        </router-link>
      </n-gi>
    </n-grid>
    <n-flex align="center" justify="space-between">
      <n-text
        >{{ t('Planned', 'Planlanan') }} <strong>{{ scope.performance.scheduled.filled }}</strong> ·
        {{ t('Issued', 'Yayınlanan') }}
        <strong>{{ scope.performance.actual.filled }}</strong></n-text
      >
      <n-tag :type="variance < 0 ? 'error' : variance > 0 ? 'success' : 'info'" :bordered="false">
        {{ varianceLabel }}
      </n-tag>
    </n-flex>
    <n-flex justify="space-between" align="center">
      <n-text strong>{{ t('Panel Health', 'Panel durumu') }}</n-text>
      <n-select
        class="scope"
        clearable
        filterable
        :value="selected?.id ?? null"
        :placeholder="t('All documents', 'Tüm belgeler')"
        :aria-label="t('Panel or ATA', 'Panel veya ATA')"
        :options="options"
        @update:value="choose"
      />
    </n-flex>
    <div class="scroll" tabindex="0" role="region" :aria-label="t('Panel Health', 'Panel durumu')">
      <n-table size="small" :single-line="false">
        <thead>
          <tr>
            <th>{{ t('Panel', 'Panel') }}</th>
            <th>{{ t('Total', 'Toplam') }}</th>
            <th>{{ t('Issued', 'Yayınlanan') }}</th>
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
      <n-empty v-if="!rows.length" :description="t('No panel data', 'Panel verisi yok')" />
    </div>
    <n-text depth="3">{{
      t(
        'On track at 0% delayed · Attention up to 10% · Critical above 10%. Select a panel to focus the charts.',
        '%0 gecikme planla uyumlu · %10 dahil dikkat · %10 üzeri kritik. Grafikleri filtrelemek için panel seçin.'
      )
    }}</n-text>
    <n-card :title="t('Top 10 risk priorities', 'Öncelikli 10 risk')" size="small">
      <router-link
        v-for="risk in scope.risk.priorities.slice(0, 10)"
        :key="risk.document_id"
        class="risk"
        :to="{
          name: 'compdocs',
          params: { project: summary.project },
          query: { document: risk.document_id }
        }"
      >
        <strong>{{ risk.score }}</strong
        ><span>{{ risk.document_name }}</span
        ><n-text depth="3">{{ risk.panel }}</n-text>
      </router-link>
      <n-empty
        v-if="!scope.risk.priorities.length"
        :description="t('No risk signals', 'Risk işareti yok')"
      />
    </n-card>
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { NTable, useThemeVars } from 'naive-ui'
import type { RouteLocationRaw } from 'vue-router'
import { errorText as t } from '@/shared/api/errorLanguage'
import type {
  CompDocDashboardSummary,
  DashboardAnalytics,
  DashboardPanel
} from '../models/compdocDashboard'
import { delayedCount, panelHealth, scheduleVariance } from '../models/executive'

const props = defineProps<{
  summary: CompDocDashboardSummary
  scope: DashboardAnalytics
  selected: DashboardPanel | null
  atas: DashboardPanel[]
  sliceRoute: (query: Record<string, string>) => RouteLocationRaw
}>()
const emit = defineEmits<{ focus: [row: DashboardPanel | null, mode: 'panel' | 'ata'] }>()
const theme = useThemeVars()
const variance = computed(() => scheduleVariance(props.scope))
const varianceLabel = computed(() => {
  const n = Math.abs(variance.value)
  if (!n) return t('On schedule', 'Plana uygun')
  return variance.value < 0
    ? t(
        `${n} ${n === 1 ? 'document' : 'documents'} behind schedule`,
        `Planın ${n} doküman gerisinde`
      )
    : t(
        `${n} ${n === 1 ? 'document' : 'documents'} ahead of schedule`,
        `Planın ${n} doküman ilerisinde`
      )
})
function panelMetrics(scope: DashboardAnalytics) {
  return [
    { slice: 'all', title: t('Total', 'Toplam'), count: scope.total },
    { slice: 'issued', title: t('Issued', 'Yayınlanan'), count: scope.publication.issued.total },
    {
      slice: 'remaining',
      title: t('Remaining', 'Kalan'),
      count: scope.publication.not_issued.total
    },
    { slice: 'delayed', title: t('Delayed', 'Geciken'), count: delayedCount(scope) }
  ]
}
const metrics = computed(() => {
  const items = panelMetrics(props.scope)
  items.splice(2, 0, {
    slice: 'approved',
    title: t('Authority approved', 'Otorite onaylı'),
    count: props.scope.performance.approved.filled
  })
  return items
})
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
const options = computed(() => [
  ...props.summary.panel_groups.map((p) => ({ value: p.id, label: p.panel })),
  ...props.atas.map((p) => ({ value: p.id, label: p.panel + ' · ATA ' + p.ata }))
])
function choose(id: string | null) {
  const panel = props.summary.panel_groups.find((p) => p.id === id)
  emit('focus', panel ?? props.atas.find((p) => p.id === id) ?? null, panel ? 'panel' : 'ata')
}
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
  display: grid;
  gap: 14px;
  margin-bottom: 16px;
  min-width: 0;
}
.metric,
.risk {
  display: flex;
  gap: 8px;
  color: v-bind('theme.textColor1');
  text-decoration: none;
}
.metric {
  flex-direction: column;
  justify-content: space-between;
  padding: 14px;
  height: 100%;
  box-sizing: border-box;
  background: v-bind('theme.cardColor');
  border: 1px solid v-bind('theme.borderColor');
  border-radius: v-bind('theme.borderRadius');
}
.metric strong {
  font-size: 26px;
  font-variant-numeric: tabular-nums;
}
.metric:hover,
.risk:hover,
.scroll a {
  color: v-bind('theme.primaryColor');
}
.scroll {
  overflow: auto;
  max-height: 340px;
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
.scope {
  width: min(100%, 320px);
}
.risk {
  align-items: baseline;
  gap: 12px;
  padding: 7px 0;
  overflow-wrap: anywhere;
}
.risk strong {
  min-width: 30px;
}
.risk span:last-child {
  margin-left: auto;
}
</style>
