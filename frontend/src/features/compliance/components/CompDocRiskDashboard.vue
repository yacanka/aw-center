<template>
  <n-card class="risk-card" size="small">
    <template #header>
      <n-flex justify="space-between" align="center">
        <div>
          <div>Risky documents</div>
          <n-text depth="3" class="card-subtitle">
            Ranked by target dates, release age and missing metadata
          </n-text>
        </div>
        <n-select
          v-model:value="selectedLevel"
          :options="levelOptions"
          :input-props="{ 'aria-label': 'Risk level' }"
          size="small"
          style="width: 150px"
        />
      </n-flex>
    </template>

    <div class="risk-summary">
      <router-link
        v-for="item in summaryItems"
        :key="item.level"
        class="summary-item"
        :to="levelRoute(item.level)"
      >
        <span class="summary-dot" :style="{ background: item.color }" />
        <span>{{ item.label }}</span>
        <strong>{{ item.count }}</strong>
        <ChevronRight20Regular class="risk-chevron" aria-hidden="true" />
      </router-link>
      <div class="summary-item summary-item--average">
        <span>Average score</span>
        <strong>{{ risk.average_score }}</strong>
      </div>
    </div>

    <n-alert v-if="error" type="error" title="Risky documents could not be loaded">
      <ErrorMessage :message="error" />
      <n-button size="small" @click="retry++">Retry</n-button>
    </n-alert>
    <n-spin v-else-if="loading" aria-label="Loading risky documents" />
    <CertificationEmptyState v-else-if="!result?.results.length" :description="emptyDescription" />
    <n-scrollbar v-else style="max-height: 470px; height: auto">
      <n-collapse accordion>
        <n-collapse-item
          v-for="priority in result.results"
          :key="priority.document_id"
          :name="priority.document_id"
        >
          <template #header>
            <div class="priority-header">
              <n-tag :color="priorityColor(priority.level)" :bordered="false" round size="small">
                {{ priority.score }} / {{ risk.policy.max_score }}
              </n-tag>
              <div class="priority-name">
                <strong>{{ priority.document_name }}</strong>
                <n-text depth="3">
                  <template v-if="priority.company">{{ priority.company }} · </template>
                  {{ priority.panel }} · ATA {{ priority.ata || '—' }} ·
                  {{ statusLabel(priority.status) }} · {{ workflowHolder(priority.status) }}
                </n-text>
              </div>
              <n-tag
                size="small"
                :bordered="false"
                title="Workflow stage age is informational and adds no risk points."
                >Stage: {{ priority.stage_age_days }} days</n-tag
              >
            </div>
          </template>
          <div class="signal-list">
            <div v-for="signal in priority.signals" :key="signal.code" class="signal-item">
              <n-flex justify="space-between" align="center">
                <n-tag :type="levelType(signal.severity)" size="small">
                  {{ signal.label }}
                </n-tag>
                <strong>+{{ signal.points }}</strong>
              </n-flex>
              <n-text depth="3">{{ signal.detail }}</n-text>
            </div>
            <n-button text type="primary" @click="reviewDocument(priority.document_id)">
              Review document
            </n-button>
          </div>
        </n-collapse-item>
      </n-collapse>
    </n-scrollbar>

    <n-flex
      v-if="result?.count && !error"
      class="risk-pagination"
      align="center"
      justify="space-between"
    >
      <n-text depth="3" aria-live="polite">
        Showing {{ (result.page - 1) * result.page_size + 1 }}–{{
          (result.page - 1) * result.page_size + result.results.length
        }}
        of {{ result.count }}
      </n-text>
      <n-pagination
        v-if="result.count > result.page_size"
        :page="result.page"
        :page-size="result.page_size"
        :item-count="result.count"
        :page-slot="5"
        :disabled="loading"
        aria-label="Risky document pages"
        @update:page="page = $event"
      >
        <template #prev>
          <n-button
            size="small"
            quaternary
            aria-label="Previous page"
            :disabled="loading || result.page === 1"
            @click.stop="page = result.page - 1"
            >Previous</n-button
          >
        </template>
        <template #next>
          <n-button
            size="small"
            quaternary
            aria-label="Next page"
            :disabled="loading || result.page * result.page_size >= result.count"
            @click.stop="page = result.page + 1"
            >Next</n-button
          >
        </template>
      </n-pagination>
    </n-flex>

    <n-text depth="3" class="policy-note">
      Risk policy v{{ risk.policy.version }} · very high ≥ {{ risk.policy.very_high_score }} · high
      {{ risk.policy.high_score }}–{{ risk.policy.very_high_score - 1 }} · medium
      {{ risk.policy.medium_score }}–{{ risk.policy.high_score - 1 }} · low 0–{{
        risk.policy.medium_score - 1
      }}. Low risk totals include zero scores. The list includes scores above zero. Scores are
      capped at {{ risk.policy.max_score }}.
    </n-text>
  </n-card>
</template>

<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import CertificationEmptyState from './CertificationEmptyState.vue'
import { ChevronRight20Regular } from '@vicons/fluent'
import { computed, ref, shallowRef, watch } from 'vue'
import { useRouter, type RouteLocationRaw } from 'vue-router'
import { useThemeVars } from 'naive-ui'
import { accessibleTagColors } from '@/features/compliance/api/compdocStatusColors'
import type {
  DashboardRiskLevel,
  DashboardRiskLoader,
  DashboardRiskPage,
  DashboardRiskScope,
  DashboardRiskSeverity,
  DashboardRiskSummary
} from '@/features/compliance/models/compdocDashboard'
import { workflowHolder } from '../api/compdocStatus'
import { STATUS_PRESENTATION } from '@/features/compliance/api/compdocChartData'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'

const props = defineProps<{
  project: string
  risk: DashboardRiskSummary
  scope: DashboardRiskScope
  loadRisks: DashboardRiskLoader
  levelRoute: (level: DashboardRiskLevel) => RouteLocationRaw
}>()
const router = useRouter()
const themeVars = useThemeVars()
const selectedLevel = ref<DashboardRiskLevel | 'all'>('all')
const page = ref(1)
const result = shallowRef<DashboardRiskPage>()
const loading = ref(false)
const error = ref<ErrorFeedback>('')
const retry = ref(0)
const levelOptions = [
  { label: 'All priorities', value: 'all' },
  { label: 'Very high risk', value: 'very_high' },
  { label: 'High risk', value: 'high' },
  { label: 'Medium risk', value: 'medium' },
  { label: 'Low risk', value: 'low' }
]
const levelPresentation = [
  { level: 'very_high', label: 'Very high', color: '#881337' },
  { level: 'high', label: 'High', color: '#ef4444' },
  { level: 'medium', label: 'Medium', color: '#f59e0b' },
  { level: 'low', label: 'Low', color: '#3b82f6' }
] as const
const summaryItems = computed(() =>
  levelPresentation.map((item) => ({ ...item, count: props.risk.counts[item.level] || 0 }))
)
const emptyDescription = computed(() =>
  props.risk.at_risk_count ? 'No risky documents match this level.' : 'No active risk signals.'
)
const query = computed(() => ({
  ...props.scope,
  page: page.value,
  level: selectedLevel.value === 'all' ? undefined : selectedLevel.value
}))

watch([() => props.project, () => props.scope, () => props.risk, selectedLevel], () => {
  page.value = 1
  result.value = undefined
})
watch(
  [() => props.project, () => props.risk, query, retry],
  async ([project, risk, params], _, onCleanup) => {
    error.value = ''
    loading.value = risk.at_risk_count > 0
    if (!loading.value) return
    const controller = new AbortController()
    onCleanup(() => controller.abort())
    try {
      const response = await props.loadRisks(project, params, controller.signal)
      if (!controller.signal.aborted) result.value = response
    } catch (problem) {
      if (!controller.signal.aborted) error.value = formatApiErrorFeedback(problem)
    } finally {
      if (!controller.signal.aborted) loading.value = false
    }
  },
  { immediate: true }
)

function priorityColor(level: DashboardRiskLevel) {
  const color = levelPresentation.find((item) => item.level === level)!.color
  return accessibleTagColors(color, themeVars.value.cardColor)
}

function levelType(level: DashboardRiskSeverity) {
  if (level === 'high') return 'error'
  if (level === 'medium') return 'warning'
  return 'info'
}

function statusLabel(value: string) {
  return STATUS_PRESENTATION.find((status) => status.value === value)?.label || value
}

function reviewDocument(document: string) {
  void router.push({ name: 'compdocs', params: { project: props.project }, query: { document } })
}
</script>

<style scoped src="./CompDocRiskDashboard.css"></style>
<style scoped>
a.summary-item {
  min-height: 36px;
  padding: 4px 9px;
  border: 1px solid v-bind('themeVars.borderColor');
  border-radius: 8px;
  color: v-bind('themeVars.textColor1');
  text-decoration: none;
}
a.summary-item:is(:hover, :focus-visible) {
  border-color: v-bind('themeVars.primaryColor');
  background: color-mix(in srgb, v-bind('themeVars.primaryColor') 8%, transparent);
}
a.summary-item:focus-visible {
  outline: 2px solid v-bind('themeVars.primaryColor');
  outline-offset: 2px;
}
.risk-chevron {
  width: 14px;
  height: 14px;
  color: v-bind('themeVars.textColor3');
}
</style>
