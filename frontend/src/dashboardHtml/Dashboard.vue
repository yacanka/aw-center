<script setup lang="ts">
import { computed, ref, shallowRef, useTemplateRef, watch } from 'vue'
import { dashboardAtas } from '@/features/compliance/models/dashboardAta'
import DashboardSummary from '@/features/compliance/components/DashboardSummary.vue'
import DashboardCharts from '@/features/compliance/components/DashboardCharts.vue'
import DashboardPngButton from '@/features/compliance/components/DashboardPngButton.vue'
import DashboardPngExport from '@/features/compliance/components/DashboardPngExport.vue'
import CompDocPanelDashboard from '@/features/compliance/components/CompDocPanelDashboard.vue'
import type { ThemeName } from '@/app/services/theme'
import type { TimelineDisplay } from '@/features/compliance/composables/dashboardSettings'
import type {
  ChartSummary,
  DashboardBreakdownMode,
  ChartPanel,
  DashboardCategoryFilter
} from '@/features/compliance/models/compdocDashboard'

const { summary } = defineProps<{
  summary: ChartSummary
  themeName: ThemeName
  updated: string
  settings: TimelineDisplay & { showSliceLabels: boolean }
}>()
const categoryFilter = ref<DashboardCategoryFilter>('all')
const mode = ref<DashboardBreakdownMode>('panel')
const selected = shallowRef<ChartPanel | null>(null)
const scope = computed(() => selected.value?.analytics ?? summary)
const png = useTemplateRef<InstanceType<typeof DashboardPngExport>>('png')
const atas = computed(() => dashboardAtas(summary))
watch(
  mode,
  () => {
    selected.value = null
  },
  { flush: 'sync' }
)
function focus(row: ChartPanel | null, next: 'panel' | 'ata') {
  if (row) mode.value = next
  selected.value = row
}
function toggle(row: ChartPanel) {
  selected.value = selected.value?.id === row.id ? null : row
}
</script>
<template>
  <section class="dashboard">
    <DashboardSummary
      :scope="scope"
      :panels="summary.panel_groups"
      :atas="atas"
      :selected="selected"
      :updated="updated"
      @focus="focus"
    >
      <template #actions><DashboardPngButton @open="png?.open($event)" /></template>
    </DashboardSummary>
    <DashboardPngExport
      ref="png"
      :theme-name="themeName"
      :scope="scope"
      v-slot="{ theme, capture }"
    >
      <DashboardCharts
        v-model:category-filter="categoryFilter"
        :theme-name="theme"
        :capture="capture"
        :focused-analytics="scope"
        :summary="summary"
        :show-slice-labels="settings.showSliceLabels"
        :timeline-display="settings"
      />
    </DashboardPngExport>
    <CompDocPanelDashboard
      v-model:mode="mode"
      :has-ata="atas.length > 0"
      :has-cover="summary.panel_groups.length > 0"
      :statuses="summary.statuses"
      :loading="false"
      :panels="mode === 'ata' ? atas : summary.panel_groups"
      :selected-panel="selected?.id"
      @select="toggle"
    />
  </section>
</template>
<style scoped>
.dashboard {
  container: certification-dashboard / inline-size;
}
</style>
