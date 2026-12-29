<template>
  <div class="jobs-page">
    <header class="jobs-header">
      <div>
        <n-h1 class="jobs-title">{{ errorText('My Jobs', 'İşlerim') }}</n-h1>
        <n-text depth="2">{{
          errorText(
            'Track your jobs and download files when they are ready.',
            'İşlerinizin durumunu takip edin ve hazır dosyaları indirin.'
          )
        }}</n-text>
      </div>
      <n-button-group :aria-label="errorText('Refresh jobs', 'İşleri yenile')">
        <n-button
          class="jobs-refresh-button"
          :loading="pendingLoad === 'manual'"
          :aria-description="autoRefreshLabel"
          @click="loadJobs('manual')"
        >
          <template #icon><ArrowClockwise16Regular aria-hidden="true" /></template>
          <span
            v-if="autoRefresh && refreshCycle > 0 && pendingLoad !== 'manual'"
            :key="refreshCycle"
            class="jobs-refresh-fill"
            :class="{ 'jobs-refresh-fill--counting': pendingLoad === null }"
            aria-hidden="true"
          />
          {{ errorText('Refresh', 'Yenile') }}
        </n-button>
        <n-dropdown
          v-model:show="refreshOptionsOpen"
          trigger="click"
          placement="bottom-end"
          size="small"
          :options="refreshOptions"
          @select="toggleAutoRefresh"
        >
          <n-button
            :aria-label="errorText('Refresh options', 'Yenileme seçenekleri')"
            :aria-description="autoRefreshLabel"
            :title="autoRefreshLabel"
            :aria-expanded="refreshOptionsOpen"
            aria-haspopup="menu"
          >
            <template #icon><ChevronDown16Regular aria-hidden="true" /></template>
          </n-button>
        </n-dropdown>
      </n-button-group>
    </header>

    <n-flex justify="space-between" align="start">
      <n-radio-group
        class="job-status-filters"
        name="jobs-status"
        role="radiogroup"
        :aria-label="errorText('Filter by job status', 'İş durumuna göre filtrele')"
        :value="quickStatus"
        @update:value="showWork"
      >
        <n-radio-button v-for="metric in metrics" :key="metric.status" :value="metric.status">
          <span class="job-status-label">
            {{ errorText(metric.label, metric.turkishLabel) }}
            <n-badge
              v-if="'value' in metric && metric.value"
              :type="metric.badge"
              :value="metric.value"
              :max="99"
            />
          </span>
        </n-radio-button>
      </n-radio-group>
      <n-button
        :type="advancedFiltersActive ? 'primary' : 'default'"
        :secondary="advancedFiltersActive"
        :aria-expanded="filtersVisible"
        aria-controls="advanced-job-filters"
        @click="filtersVisible = !filtersVisible"
      >
        <template #icon><Options20Regular aria-hidden="true" /></template>
        {{ errorText('Filters', 'Filtreler') }}
      </n-button>
    </n-flex>

    <n-card
      v-show="filtersVisible"
      id="advanced-job-filters"
      class="jobs-filter-panel"
      size="small"
    >
      <div class="jobs-filter-fields">
        <n-select
          v-model:value="filterStatus"
          clearable
          :placeholder="errorText('All statuses', 'Tüm durumlar')"
          :aria-label="errorText('Status', 'Durum')"
          :options="statusOptions"
        />
        <n-input
          v-model:value="filterKind"
          clearable
          :placeholder="errorText('Job kind', 'İş türü')"
          :aria-label="errorText('Job kind', 'İş türü')"
        />
        <n-input
          v-model:value="filterReference"
          clearable
          :placeholder="errorText('Request or job ID', 'İstek veya iş kimliği')"
          :aria-label="errorText('Request or job ID', 'İstek veya iş kimliği')"
        />
        <n-date-picker
          v-model:formatted-value="dateFrom"
          type="date"
          clearable
          value-format="yyyy-MM-dd"
          format="dd.MM.yyyy"
          :placeholder="errorText('Created from', 'Başlangıç tarihi')"
          :aria-label="errorText('Created from', 'Başlangıç tarihi')"
        />
        <n-date-picker
          v-model:formatted-value="dateTo"
          type="date"
          clearable
          value-format="yyyy-MM-dd"
          format="dd.MM.yyyy"
          :placeholder="errorText('Created through', 'Bitiş tarihi')"
          :aria-label="errorText('Created through', 'Bitiş tarihi')"
        />
        <n-button
          class="jobs-clear-filters"
          :aria-label="clearFiltersLabel"
          :title="clearFiltersLabel"
          @click="clearFilters"
        >
          <template #icon><FilterDismiss20Regular aria-hidden="true" /></template>
        </n-button>
        <n-text v-if="invalidDates" class="jobs-filter-error" type="error" role="alert">{{
          errorText(
            'End date must be on or after the start date.',
            'Bitiş tarihi için başlangıç gününü veya sonrasını seçin.'
          )
        }}</n-text>
      </div>
    </n-card>

    <n-alert v-if="errorMessage" type="error" closable @close="errorMessage = ''">
      <ErrorMessage :message="errorMessage" />
    </n-alert>
    <n-alert v-if="waitingForWorker" type="warning" :bordered="false">
      {{
        errorText(
          'Queued jobs will start when a worker becomes available.',
          'Sıradaki işler bir işleyici hazır olduğunda başlayacak.'
        )
      }}
    </n-alert>
    <n-card v-if="jobResult && !jobs.length" embedded>
      <n-empty class="jobs-empty" size="large">
        <template v-if="emptyAttention" #icon>
          <n-icon
            :component="CheckmarkCircle32Regular"
            :color="themeVars.successColor"
            :size="44"
            aria-hidden="true"
          />
        </template>
        <n-h2 class="jobs-empty-title">{{ emptyTitle }}</n-h2>
        <n-text v-if="emptyAttention" depth="2">
          {{
            errorText(
              'There is nothing you need to act on right now.',
              'Şu anda işlem yapmanız gereken bir iş bulunmuyor.'
            )
          }}
        </n-text>
        <template v-if="emptyFiltered" #extra>
          <n-button @click="clearFilters">
            {{ errorText('Show all jobs', 'Tüm işleri göster') }}
          </n-button>
        </template>
      </n-empty>
    </n-card>

    <n-list v-else-if="jobs.length" class="jobs-list" bordered>
      <JobListItem
        v-for="job in jobs"
        :key="job.id"
        :job="job"
        :active="activeJobId === job.id"
        @details="showDetails"
        @cancel="cancel"
        @download="download"
      />
    </n-list>
    <n-card v-else-if="pendingLoad && !errorMessage" embedded>
      <n-skeleton text :repeat="3" />
    </n-card>
    <footer v-if="jobs.length || systemStatus" class="jobs-footer">
      <n-text v-if="jobs.length" class="jobs-count" depth="3">{{ jobCountText }}</n-text>
      <n-button
        v-if="systemStatus"
        class="jobs-queue-toggle"
        text
        :aria-expanded="queueVisible"
        aria-controls="jobs-queue-details"
        @click="queueVisible = !queueVisible"
      >
        {{ errorText('Queue details', 'Kuyruk ayrıntıları') }}
        <n-icon
          class="jobs-queue-chevron"
          :class="{ 'jobs-queue-chevron--open': queueVisible }"
          :component="ChevronDown16Regular"
          aria-hidden="true"
        />
      </n-button>
      <n-pagination
        v-if="totalJobs > pageSize"
        v-model:page="currentPage"
        class="jobs-pagination"
        :page-size="pageSize"
        :item-count="totalJobs"
        :page-slot="5"
        @update:page="loadJobs()"
      />
      <n-card
        v-if="systemStatus"
        v-show="queueVisible"
        id="jobs-queue-details"
        class="jobs-queue-details"
        size="small"
        embedded
      >
        <n-space vertical size="small">
          <n-text depth="2">{{ workerStatusText }}</n-text>
          <n-text v-for="(queue, name) in systemStatus.queues" :key="name" depth="3">
            {{ name }} · {{ errorText('Oldest queued', 'Sıradaki en eski iş') }}
            {{ queueTime(queue.oldest_queued_at) }} ·
            {{ errorText('Last completion', 'Son tamamlanma') }}
            {{ queueTime(queue.last_completed_at) }}
          </n-text>
        </n-space>
      </n-card>
    </footer>
    <JobDetailDrawer
      v-model:show="detailsVisible"
      :job="selectedJob"
      :loading="detailsLoading"
      @open-job="showJobDetails"
      @download="download"
    />
  </div>
</template>

<script setup lang="ts">
import {
  ArrowClockwise16Regular,
  CheckmarkCircle32Regular,
  ChevronDown16Regular,
  FilterDismiss20Regular,
  Options20Regular
} from '@vicons/fluent'
import { useThemeVars } from 'naive-ui'
import { showErrorMessage } from '@/shared/services/notify'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { computed, onMounted, ref, shallowRef, watch } from 'vue'
import { formatTurkishDateTime } from '@/shared/utils/time'
import { errorText } from '@/shared/api/errorLanguage'
import { jobAccessLost, jobStatusLabel } from '@/features/jobs/jobFeedback'
import { buildWorkMetrics } from '@/features/jobs/jobMetrics'
import { useSessionStore } from '@/features/session/stores/session'
import { viewPreferences } from '@/shared/utils/viewPreferences'
import { useDebouncedSearch } from '@/shared/composables/useDebouncedSearch'
import { useRoute, useRouter } from 'vue-router'
import { useLatestRequest } from '@/shared/composables/useLatestRequest'
import { usePolling } from '@/shared/composables/usePolling'
import JobListItem from '@/features/jobs/components/JobListItem.vue'
import JobDetailDrawer from '@/features/jobs/components/JobDetailDrawer.vue'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import {
  cancelJob,
  downloadJob,
  fetchJob,
  fetchJobSystemStatus,
  fetchJobs,
  isActiveJobStatus,
  type JobFilters,
  type Job,
  type JobSystemStatus
} from '@/features/jobs/api/jobs'

const themeVars = useThemeVars()
const route = useRoute()
const router = useRouter()
const preferences = viewPreferences(useSessionStore().getUser.id, 'jobs')
const saved = preferences.read()
const statusOptions = [
  'attention',
  'awaiting_confirmation',
  'queued',
  'running',
  'cancel_requested',
  'cancelled',
  'succeeded',
  'failed',
  'reconciliation_required',
  'failed,reconciliation_required',
  'running,cancel_requested'
].map((value) => ({ value, label: jobStatusLabel(value) }))

const linked = Boolean(route.query.status || route.query.job)
function validStatus(status: unknown) {
  return statusOptions.find((item) => item.value === status)?.value ?? null
}
function restoreDate(value: unknown) {
  return !linked &&
    typeof value === 'string' &&
    /^\d{4}-\d{2}-\d{2}$/.test(value) &&
    Number.isFinite(Date.parse(value)) &&
    new Date(value).toISOString().startsWith(value)
    ? value
    : null
}
const filterStatus = ref(validStatus(linked ? route.query.status : saved.status))
const filterKind = ref('')
const filterReference = ref('')
const dateFrom = ref(restoreDate(saved.dateFrom))
const dateTo = ref(restoreDate(saved.dateTo))
const invalidDates = computed(
  () => !!(dateFrom.value && dateTo.value && dateFrom.value > dateTo.value)
)
const filters = ref<JobFilters>(currentFilters())
function currentFilters(): JobFilters {
  return {
    attention: filterStatus.value === 'attention' || undefined,
    status: filterStatus.value === 'attention' ? undefined : filterStatus.value || undefined,
    kind: filterKind.value.trim() || undefined,
    reference: filterReference.value.trim() || undefined,
    date_from: dateFrom.value || undefined,
    date_to: dateTo.value || undefined
  }
}

function clearFilters() {
  showWork('all')
}

function resetFilters(status: string | null) {
  filterStatus.value = status
  dateFrom.value = dateTo.value = null
  filterKind.value = filterReference.value = ''
  applyFilters()
}

function showWork(value: string | number) {
  const status = validStatus(value)
  resetFilters(status)
  if (route.query.status && route.query.status !== status) {
    void router.replace({ query: { ...route.query, status: status ?? undefined } })
  }
}

const cancelSearch = useDebouncedSearch([filterKind, filterReference], applyFilters)
watch([filterStatus, dateFrom, dateTo], applyFilters)
function applyFilters() {
  cancelSearch()
  if (invalidDates.value) return
  const next = currentFilters()
  if (
    Object.entries(next).every(([key, value]) => filters.value[key as keyof JobFilters] === value)
  )
    return
  preferences.save({ status: filterStatus.value, dateFrom: dateFrom.value, dateTo: dateTo.value })
  filters.value = next
  currentPage.value = 1
  void loadJobs()
}

watch(
  () => route.query.status,
  (value) => {
    const status = validStatus(value)
    if (status !== filterStatus.value) resetFilters(status)
  }
)

type JobResult = { page: Awaited<ReturnType<typeof fetchJobs>>; filters: JobFilters }
const jobResult = shallowRef<JobResult | null>(null)
const jobs = computed(() => jobResult.value?.page.results ?? [])
const totalJobs = computed(() => jobResult.value?.page.count ?? 0)
const jobCountText = computed(() =>
  errorText(`${totalJobs.value} ${totalJobs.value === 1 ? 'job' : 'jobs'}`, `${totalJobs.value} iş`)
)
const pendingLoad = ref<'query' | 'manual' | null>(null)
const autoRefresh = ref(true)
const refreshIntervalMs = 3000
const refreshAnimationDuration = `${refreshIntervalMs}ms`
const refreshCycle = ref(0)
const refreshOptionsOpen = ref(false)
const autoRefreshLabel = computed(() =>
  autoRefresh.value
    ? errorText('Automatic refresh is on', 'Otomatik yenileme açık')
    : errorText('Automatic refresh is paused', 'Otomatik yenileme duraklatıldı')
)
const refreshOptions = computed(() => [
  {
    key: 'auto-refresh',
    label: autoRefresh.value
      ? errorText('Pause auto refresh', 'Otomatiği duraklat')
      : errorText('Resume auto refresh', 'Otomatiği sürdür')
  }
])
const filtersVisible = ref(false)
const clearFiltersLabel = computed(() => errorText('Clear filters', 'Filtreleri temizle'))
const queueVisible = ref(false)
const errorMessage = ref<ErrorFeedback>('')
const activeJobId = ref('')
const systemStatus = ref<JobSystemStatus | null>(null)
const metrics = computed(() => buildWorkMetrics(systemStatus.value))
const quickStatus = computed(() => {
  const status = filterStatus.value ?? 'all'
  return metrics.value.some((metric) => metric.status === status) ? status : null
})
const advancedFiltersActive = computed(
  () => quickStatus.value === null || hasAdvancedSearch(currentFilters())
)
const emptyFiltered = computed(() => Object.values(jobResult.value?.filters ?? {}).some(Boolean))
const emptyAttention = computed(() => {
  const resultFilters = jobResult.value?.filters
  return !!resultFilters?.attention && !hasAdvancedSearch(resultFilters)
})
const emptyTitle = computed(() => {
  if (emptyAttention.value) return errorText('No jobs need attention', 'Müdahale bekleyen iş yok')
  if (emptyFiltered.value) return errorText('No matching jobs', 'Eşleşen iş yok')
  return errorText('No jobs yet', 'Henüz iş yok')
})
const waitingForWorker = computed(
  () => systemStatus.value && !systemStatus.value.available && !!systemStatus.value.counts.queued
)
const workerStatusText = computed(() => {
  const workers = systemStatus.value?.active_workers ?? 0
  return workers
    ? errorText(
        `${workers} ${workers === 1 ? 'worker' : 'workers'} available`,
        `${workers} işleyici hazır`
      )
    : errorText('No workers available', 'Hazır işleyici yok')
})
const currentPage = ref(1)
const pageSize = 20
const selectedJob = ref<Job | null>(null)
const detailsVisible = ref(false)
const detailsLoading = ref(false)
const listRequests = useLatestRequest()
const detailRequests = useLatestRequest()
const polling = usePolling(loadJobs, refreshIntervalMs)
const { isDisposed } = listRequests

function hasAdvancedSearch(value: JobFilters) {
  return !!(value.kind || value.reference || value.date_from || value.date_to)
}

function queueTime(value: string | null) {
  return value ? formatTurkishDateTime(value, true) : errorText('None', 'Yok')
}

function toggleAutoRefresh() {
  autoRefresh.value = !autoRefresh.value
}

onMounted(initializeJobs)
watch(autoRefresh, scheduleRefresh)
watch(
  detailsVisible,
  (open) => {
    if (!open) {
      if (route.query.job) void router.replace({ query: { ...route.query, job: undefined } })
      detailRequests.invalidate()
      selectedJob.value = null
      detailsLoading.value = false
    }
  },
  { flush: 'sync' }
)
watch(
  () => route.query.job,
  (job) => {
    if (typeof job === 'string') void showJobDetails(job)
  }
)

async function initializeJobs(): Promise<void> {
  const selectionUnchanged = detailRequests.capture()
  await loadJobs()
  if (!selectionUnchanged()) return
  const linkedJobId = route.query.job
  if (typeof linkedJobId === 'string') await showJobDetails(linkedJobId)
}

async function loadJobs(mode: 'query' | 'manual' = 'query'): Promise<void> {
  if (isDisposed()) return
  if (mode === 'manual' && pendingLoad.value) {
    pendingLoad.value = 'manual'
    return
  }
  const isCurrent = listRequests.begin()
  pendingLoad.value = mode
  polling.stop()
  const requestedFilters = filters.value
  try {
    const [jobPage, currentSystemStatus] = await Promise.all([
      fetchJobs(currentPage.value, pageSize, requestedFilters),
      fetchJobSystemStatus()
    ])
    if (!isCurrent()) return
    jobResult.value = { page: jobPage, filters: requestedFilters }
    systemStatus.value = currentSystemStatus
    errorMessage.value = ''
    if (
      detailsVisible.value &&
      selectedJob.value &&
      (isActiveJobStatus(selectedJob.value.status) ||
        selectedJob.value.status === 'awaiting_confirmation')
    ) {
      await showJobDetails(selectedJob.value.id, true)
    }
  } catch (error) {
    if (!isCurrent()) return
    if (jobAccessLost(error)) {
      jobResult.value = null
      systemStatus.value = null
      detailsVisible.value = false
    }
    errorMessage.value = formatApiErrorFeedback(error)
  } finally {
    if (isCurrent()) {
      pendingLoad.value = null
      scheduleRefresh()
    }
  }
}

async function cancel(job: Job): Promise<void> {
  await runAction(
    job,
    () => cancelJob(job.id),
    errorText('Cancellation requested.', 'İptal isteği gönderildi.')
  )
}

async function download(job: Job): Promise<void> {
  if (isDisposed()) return
  try {
    await downloadJob(job, () => !isDisposed())
  } catch (error) {
    if (!isDisposed()) showErrorMessage(formatApiErrorFeedback(error))
  }
}

async function showDetails(job: Job): Promise<void> {
  await showJobDetails(job.id)
}

async function showJobDetails(jobId: string, refreshing = false): Promise<void> {
  if (isDisposed()) return
  const isCurrent = detailRequests.begin()
  detailsVisible.value = true
  if (!refreshing) {
    detailsLoading.value = true
    selectedJob.value = null
  }
  try {
    const job = await fetchJob(jobId)
    if (isCurrent()) selectedJob.value = job
  } catch (error) {
    if (!isCurrent()) return
    detailsVisible.value = false
    const snapshot = jobResult.value
    if (jobAccessLost(error) && snapshot) {
      const results = snapshot.page.results.filter((job) => job.id !== jobId)
      const removed = snapshot.page.results.length - results.length
      jobResult.value = {
        ...snapshot,
        page: { ...snapshot.page, results, count: snapshot.page.count - removed }
      }
    }
    showErrorMessage(formatApiErrorFeedback(error))
  } finally {
    if (isCurrent()) detailsLoading.value = false
  }
}

async function runAction(
  job: Job,
  action: () => Promise<Job>,
  successMessage: string
): Promise<void> {
  if (isDisposed() || activeJobId.value) return
  activeJobId.value = job.id
  try {
    await action()
    if (isDisposed()) return
    window.$message.success(successMessage)
    await loadJobs()
  } catch (error) {
    if (!isDisposed()) showErrorMessage(formatApiErrorFeedback(error))
  } finally {
    if (!isDisposed()) activeJobId.value = ''
  }
}

function scheduleRefresh(): void {
  const scheduled = autoRefresh.value && pendingLoad.value === null
  polling.schedule(scheduled)
  if (scheduled) refreshCycle.value++
}
</script>

<style scoped>
.jobs-page {
  display: grid;
  gap: 20px;
}

.jobs-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 16px;
  padding-block: 4px 8px;
}

.jobs-title {
  margin: 0 0 4px;
}

.jobs-refresh-button {
  isolation: isolate;
}

.jobs-refresh-fill {
  position: absolute;
  inset: 1px;
  z-index: -1;
  border-start-start-radius: v-bind('themeVars.borderRadius');
  border-end-start-radius: v-bind('themeVars.borderRadius');
  background-color: color-mix(in srgb, v-bind('themeVars.textColorBase') 18%, transparent);
  transform-origin: left center;
  pointer-events: none;
}

.jobs-refresh-fill--counting {
  animation: jobs-refresh-countdown v-bind(refreshAnimationDuration) linear both;
}

@keyframes jobs-refresh-countdown {
  from {
    transform: scaleX(0);
  }
  to {
    transform: scaleX(1);
  }
}

@media (prefers-reduced-motion: reduce) {
  .jobs-refresh-fill--counting {
    animation: none;
  }
}

.job-status-label {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.jobs-filter-panel {
  container: jobs-filter-panel / inline-size;
}

.jobs-filter-fields {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr)) auto;
  align-items: center;
  gap: 12px;
}

.jobs-clear-filters {
  justify-self: start;
}

.jobs-filter-error {
  grid-column: 1 / -1;
}

@container jobs-filter-panel (max-width: 740px) {
  .jobs-filter-fields {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

.jobs-list {
  container-type: inline-size;
}

.jobs-empty {
  min-height: 245px;
  justify-content: center;
  text-align: center;
}

.jobs-empty-title {
  margin: 12px 0 4px;
}

.jobs-footer {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  align-items: start;
  row-gap: 12px;
}

.jobs-count {
  grid-column: 1;
  grid-row: 1;
  margin-right: 16px;
}

.jobs-queue-toggle {
  grid-column: 2;
  grid-row: 1;
  justify-self: end;
}

.jobs-queue-chevron {
  margin-inline-start: 6px;
}

.jobs-queue-chevron--open {
  transform: rotate(180deg);
}

.jobs-pagination,
.jobs-queue-details {
  grid-column: 1 / -1;
}

.jobs-pagination {
  justify-self: end;
}

@media (max-width: 600px) {
  .job-status-filters {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 4px;
    width: 100%;
  }

  .job-status-filters :deep(.n-radio-button) {
    border-radius: v-bind('themeVars.borderRadius');
  }

  .job-status-filters :deep(.n-radio-button__state-border) {
    inset: -1px;
    border-radius: inherit;
  }

  .job-status-filters :deep(.n-radio__label) {
    padding-inline: 6px;
    text-align: center;
  }
}
</style>
