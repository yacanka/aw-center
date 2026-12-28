<template>
  <n-space vertical size="large">
    <n-card>
      <n-flex justify="space-between" align="center">
        <div>
          <n-h2 style="margin: 0">{{ errorText('Job Center', 'İş Merkezi') }}</n-h2>
          <n-text depth="3">{{
            errorText(
              'Durable operations, progress, cancellation, and output artifacts.',
              'İşlerin ilerlemesini ve sonuçlarını inceleyin.'
            )
          }}</n-text>
        </div>
        <n-flex align="center">
          <n-switch v-model:value="autoRefresh">Auto refresh</n-switch>
          <n-button :loading="loading" @click="loadJobs">{{
            errorText('Refresh', 'Yenile')
          }}</n-button>
        </n-flex>
      </n-flex>
    </n-card>

    <n-card v-if="systemStatus" :title="t('My work')" size="small">
      <n-grid cols="1 480:3" responsive="self" :x-gap="8" :y-gap="8">
        <n-grid-item v-for="metric in metrics" :key="metric.status">
          <n-button
            block
            secondary
            :type="filterStatus === metric.status ? 'primary' : 'default'"
            @click="showWork(metric.status)"
          >
            {{ t(metric.label) }} · {{ metric.value }}
          </n-button>
        </n-grid-item>
      </n-grid>
    </n-card>

    <n-card :title="errorText('Filter jobs', 'İşleri filtrele')">
      <n-flex>
        <n-select
          v-model:value="filterStatus"
          clearable
          :placeholder="errorText('All statuses', 'Tüm durumlar')"
          :aria-label="errorText('Status', 'Durum')"
          :options="statusOptions"
          style="width: 220px"
        />
        <n-input
          v-model:value="filterKind"
          clearable
          placeholder="Job kind"
          aria-label="Job kind"
          style="width: 200px"
        />
        <n-input
          v-model:value="filterReference"
          clearable
          placeholder="Request or job ID"
          aria-label="Request or job ID"
          style="width: 220px"
        />
        <n-date-picker
          v-model:formatted-value="dateFrom"
          type="date"
          clearable
          value-format="yyyy-MM-dd"
          format="dd.MM.yyyy"
          placeholder="Created from"
          aria-label="Created from"
        />
        <n-date-picker
          v-model:formatted-value="dateTo"
          type="date"
          clearable
          value-format="yyyy-MM-dd"
          format="dd.MM.yyyy"
          placeholder="Created through"
          aria-label="Created through"
        />
        <n-button @click="clearFilters">{{
          errorText('Clear filters', 'Filtreleri temizle')
        }}</n-button>
        <n-text v-if="invalidDates" type="error" role="alert">{{
          errorText(
            'End date must be on or after the start date.',
            'Bitiş tarihi için başlangıç gününü veya sonrasını seçin.'
          )
        }}</n-text>
      </n-flex>
    </n-card>

    <n-alert v-if="errorMessage" type="error" closable @close="errorMessage = ''">
      <ErrorMessage :message="errorMessage" />
    </n-alert>
    <n-alert v-if="systemStatus && !systemStatus.available" type="warning" :bordered="false">
      No background worker is currently reporting. Queued jobs are safe and will start when a worker
      becomes available.
    </n-alert>
    <n-alert v-else-if="systemStatus" type="success" :bordered="false">
      {{ systemStatus.active_workers }} worker{{ systemStatus.active_workers === 1 ? '' : 's' }}
      available.
    </n-alert>
    <n-card v-if="systemStatus?.queues" title="Queue activity">
      <n-p v-for="(queue, name) in systemStatus.queues" :key="name">
        {{ name }} · Oldest queued:
        {{ queue.oldest_queued_at ? formatTurkishDateTime(queue.oldest_queued_at, true) : 'None' }}
        · Last completion:
        {{
          queue.last_completed_at ? formatTurkishDateTime(queue.last_completed_at, true) : 'None'
        }}
      </n-p>
    </n-card>
    <n-empty
      v-if="!loading && !errorMessage && jobs.length === 0"
      :description="errorText('No matching jobs.', 'Eşleşen iş yok.')"
    />

    <n-list v-else bordered>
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
    <n-pagination
      v-if="totalJobs > pageSize"
      v-model:page="currentPage"
      :page-size="pageSize"
      :item-count="totalJobs"
      @update:page="loadJobs"
    />
    <JobDetailDrawer
      v-model:show="detailsVisible"
      :job="selectedJob"
      :loading="detailsLoading"
      @open-job="showJobDetails"
      @download="download"
    />
  </n-space>
</template>

<script setup lang="ts">
import { showErrorMessage } from '@/shared/services/notify'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { computed, onMounted, ref, watch } from 'vue'
import { formatTurkishDateTime } from '@/shared/utils/time'
import { errorText } from '@/shared/api/errorLanguage'
import { jobAccessLost, jobStatusLabel } from '@/features/jobs/jobFeedback'
import { buildWorkMetrics } from '@/features/jobs/jobMetrics'
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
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

const t = useInterfaceText()
const jobs = ref<Job[]>([])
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
  filterStatus.value = dateFrom.value = dateTo.value = null
  filterKind.value = filterReference.value = ''
}

function showWork(status: string) {
  clearFilters()
  filterStatus.value = status
}

const cancelSearch = useDebouncedSearch([filterKind, filterReference], applyFilters)
watch([filterStatus, dateFrom, dateTo], applyFilters)
function applyFilters() {
  cancelSearch()
  if (invalidDates.value) return
  preferences.save({ status: filterStatus.value, dateFrom: dateFrom.value, dateTo: dateTo.value })
  filters.value = currentFilters()
  currentPage.value = 1
  void loadJobs()
}

watch(
  () => route.query.status,
  (status) => {
    clearFilters()
    filterStatus.value = validStatus(status)
  }
)

const loading = ref(false)
const autoRefresh = ref(true)
const errorMessage = ref<ErrorFeedback>('')
const activeJobId = ref('')
const systemStatus = ref<JobSystemStatus | null>(null)
const metrics = computed(() => buildWorkMetrics(systemStatus.value))
const currentPage = ref(1)
const pageSize = 20
const totalJobs = ref(0)
const selectedJob = ref<Job | null>(null)
const detailsVisible = ref(false)
const detailsLoading = ref(false)
const listRequests = useLatestRequest()
const detailRequests = useLatestRequest()
const polling = usePolling(loadJobs, 3000)
const { isDisposed } = listRequests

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

async function loadJobs(): Promise<void> {
  if (isDisposed()) return
  const isCurrent = listRequests.begin()
  loading.value = true
  polling.stop()
  try {
    const [jobPage, currentSystemStatus] = await Promise.all([
      fetchJobs(currentPage.value, pageSize, filters.value),
      fetchJobSystemStatus()
    ])
    if (!isCurrent()) return
    jobs.value = jobPage.results
    totalJobs.value = jobPage.count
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
      jobs.value = []
      totalJobs.value = 0
      systemStatus.value = null
      detailsVisible.value = false
    }
    errorMessage.value = formatApiErrorFeedback(error)
  } finally {
    if (isCurrent()) {
      loading.value = false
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
    if (jobAccessLost(error)) jobs.value = jobs.value.filter((job) => job.id !== jobId)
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
  polling.schedule(autoRefresh.value && !loading.value)
}
</script>
