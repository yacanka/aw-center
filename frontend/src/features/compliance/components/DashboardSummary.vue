<script setup lang="ts">
import { computed } from 'vue'
import { useThemeVars } from 'naive-ui'
import type { RouteLocationRaw } from 'vue-router'
import { errorText as t } from '@/shared/api/errorLanguage'
import type { ChartAnalytics, ChartPanel } from '../models/compdocDashboard'
import { delayedCount, scheduleVariance } from '../models/executive'

const props = defineProps<{
  scope: ChartAnalytics
  panels: ChartPanel[]
  atas: ChartPanel[]
  selected: ChartPanel | null
  updated: string
  sliceRoute?: (query: Record<string, string>) => RouteLocationRaw
}>()
const emit = defineEmits<{ focus: [row: ChartPanel | null, mode: 'panel' | 'ata'] }>()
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
const metrics = computed(() => [
  { slice: 'all', title: t('Total documents', 'Toplam doküman'), count: props.scope.total },
  {
    slice: 'issued',
    title: t('Actual', 'Gerçekleşen'),
    count: props.scope.publication.issued.total
  },
  {
    slice: 'approved',
    title: t('Authority approved', 'Otorite onaylı'),
    count: props.scope.performance.approved.filled
  },
  {
    slice: 'remaining',
    title: t('Remaining', 'Kalan'),
    count: props.scope.publication.not_issued.total
  },
  { slice: 'delayed', title: t('Delayed', 'Geciken'), count: delayedCount(props.scope) }
])
const options = computed(() => [
  ...props.panels.map((p) => ({ value: p.id, label: p.panel })),
  ...props.atas.map((p) => ({ value: p.id, label: p.panel + ' · ATA ' + p.ata }))
])
function choose(id: string | null) {
  const panel = props.panels.find((p) => p.id === id)
  emit('focus', panel ?? props.atas.find((p) => p.id === id) ?? null, panel ? 'panel' : 'ata')
}
</script>

<template>
  <section class="summary">
    <n-card size="small" class="dashboard-toolbar" :content-style="{ padding: '12px' }">
      <n-flex vertical :size="12">
        <slot />
        <n-flex align="center" justify="space-between" :size="8">
          <n-select
            class="scope"
            size="small"
            clearable
            filterable
            :value="selected?.id ?? null"
            :placeholder="t('All panels', 'Tüm paneller')"
            :input-props="{ 'aria-label': t('Panel or ATA', 'Panel veya ATA') }"
            :options="options"
            @update:value="choose"
          />
          <n-flex align="center" :size="8">
            <n-text
              >{{ t('Planned', 'Planlanan') }}
              <strong>{{ scope.performance.scheduled.filled }}</strong></n-text
            >
            <n-tag
              size="small"
              :type="variance < 0 ? 'error' : variance > 0 ? 'success' : 'info'"
              :bordered="false"
            >
              {{ varianceLabel }}
            </n-tag>
            <n-flex align="center" :size="8" :wrap="false">
              <n-text depth="3" class="updated"
                >{{ t('Updated', 'Güncellendi') }} {{ updated }}</n-text
              >
              <slot name="actions" />
            </n-flex>
          </n-flex>
        </n-flex>
      </n-flex>
    </n-card>
    <div class="metrics">
      <component
        :is="sliceRoute ? 'router-link' : 'div'"
        v-for="item in metrics"
        :key="item.slice"
        class="metric"
        :to="sliceRoute?.({ dashboard_delivery: item.slice })"
      >
        <span>{{ item.title }}</span>
        <strong>{{ item.count }}</strong>
      </component>
    </div>
  </section>
</template>

<style scoped>
.summary {
  margin-bottom: 12px;
}
.dashboard-toolbar {
  margin-block-end: 12px;
}
.scope {
  width: min(100%, 300px);
}
.updated {
  font-size: 12px;
}
.metrics {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 8px;
}
.metric {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  background: v-bind('theme.cardColor');
  color: v-bind('theme.textColor1');
  border: 1px solid v-bind('theme.borderColor');
  border-radius: v-bind('theme.borderRadius');
  text-decoration: none;
}
.metric strong {
  font-size: 20px;
  font-variant-numeric: tabular-nums;
}
a.metric:is(:hover, :focus-visible) {
  color: v-bind('theme.primaryColor');
  border-color: currentColor;
}
@container certification-dashboard (max-width: 900px) {
  .metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .metric:first-child {
    grid-column: 1 / -1;
  }
  .metric {
    font-size: 13px;
    padding: 4px 8px;
    overflow-wrap: anywhere;
  }
}
</style>
