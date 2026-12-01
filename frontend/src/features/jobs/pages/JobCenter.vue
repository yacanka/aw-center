<template>
  <n-space vertical size="large">
    <n-card>
      <n-flex justify="space-between" align="center">
        <div>
          <n-h2 style="margin: 0">Job Center</n-h2>
          <n-text depth="3"
            >Durable operations, progress, cancellation, and output artifacts.</n-text
          >
        </div>
        <n-flex align="center">
          <n-switch v-model:value="autoRefresh">Auto refresh</n-switch>
          <n-button :loading="loading" @click="loadJobs">Refresh</n-button>
        </n-flex>
      </n-flex>
    </n-card>

    <n-card title="Filter jobs">
      <n-flex>
        <n-select
          v-model:value="filterStatus"
          clearable
          placeholder="All statuses"
          aria-label="Status"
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
        <n-button @click="applyFilters">Apply filters</n-button>
      </n-flex>
    </n-card>

    <n-alert v-if="errorMessage" type="error" closable @close="errorMessage = ''">
      {{ errorMessage }}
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
    <n-empty v-if="!loading && jobs.length === 0" description="No matching jobs." />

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
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { formatTurkishDateTime } from '@/shared/utils/time'
import { useRoute } from 'vue-router'
import JobListItem from '@/features/jobs/components/JobListItem.vue'
import JobDetailDrawer from '@/features/jobs/components/JobDetailDrawer.vue'
import { formatApiError } from '@/shared/api/apiError'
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

const jobs = ref<Job[]>([])
const route = useRoute()
const filterStatus = ref<string | null>(
  typeof route.query.status === 'string' ? route.query.status : null
)
const filterKind = ref('')
const filterReference = ref('')
const dateFrom = ref<string | null>(null)
const dateTo = ref<string | null>(null)
const filters = ref<JobFilters>(filterStatus.value ? { status: filterStatus.value } : {})
const statusOptions = [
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
].map((value) => ({ value, label: value.replaceAll('_', ' ').replaceAll(',', ' / ') }))

function applyFilters() {
  filters.value = {
    status: filterStatus.value || undefined,
    kind: filterKind.value.trim() || undefined,
    reference: filterReference.value.trim() || undefined,
    date_from: dateFrom.value || undefined,
    date_to: dateTo.value || undefined
  }
  currentPage.value = 1
  void loadJobs()
}

watch(
  () => route.query.status,
  (status) => {
    filterStatus.value = typeof status === 'string' ? status : null
    applyFilters()
  }
)

const loading = ref(false)
const autoRefresh = ref(true)
const errorMessage = ref('')
const activeJobId = ref('')
const systemStatus = ref<JobSystemStatus | null>(null)
const currentPage = ref(1)
const pageSize = 20
const totalJobs = ref(0)
const selectedJob = ref<Job | null>(null)
const detailsVisible = ref(false)
const detailsLoading = ref(false)
let refreshTimer: number | undefined
let disposed = false
let listRequest = 0
let detailRequest = 0

onMounted(initializeJobs)
onBeforeUnmount(() => {
  disposed = true
  listRequest++
  detailRequest++
  stopRefreshTimer()
})
watch(autoRefresh, scheduleRefresh)
watch(
  detailsVisible,
  (open) => {
    if (!open) {
      ++detailRequest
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
  await loadJobs()
  if (disposed) return
  const linkedJobId = route.query.job
  if (typeof linkedJobId === 'string') await showJobDetails(linkedJobId)
}

async function loadJobs(): Promise<void> {
  if (disposed) return
  const request = ++listRequest
  const isCurrent = () => !disposed && request === listRequest
  loading.value = true
  stopRefreshTimer()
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
    if (isCurrent()) errorMessage.value = formatApiError(error)
  } finally {
    if (isCurrent()) {
      loading.value = false
      scheduleRefresh()
    }
  }
}

async function cancel(job: Job): Promise<void> {
  await runAction(job, () => cancelJob(job.id), 'Cancellation requested.')
}

async function download(job: Job): Promise<void> {
  if (disposed) return
  try {
    await downloadJob(job)
  } catch (error) {
    if (!disposed) window.$message.error(formatApiError(error))
  }
}

async function showDetails(job: Job): Promise<void> {
  await showJobDetails(job.id)
}

async function showJobDetails(jobId: string, refreshing = false): Promise<void> {
  if (disposed) return
  const request = ++detailRequest
  const isCurrent = () => !disposed && request === detailRequest
  detailsVisible.value = true
  if (!refreshing) {
    detailsLoading.value = true
    selectedJob.value = null
  }
  try {
    const job = await fetchJob(jobId)
    if (isCurrent()) selectedJob.value = job
  } catch (error) {
    if (isCurrent()) window.$message.error(formatApiError(error))
  } finally {
    if (isCurrent()) detailsLoading.value = false
  }
}

async function runAction(
  job: Job,
  action: () => Promise<Job>,
  successMessage: string
): Promise<void> {
  if (disposed || activeJobId.value) return
  activeJobId.value = job.id
  try {
    await action()
    if (disposed) return
    window.$message.success(successMessage)
    await loadJobs()
  } catch (error) {
    if (!disposed) window.$message.error(formatApiError(error))
  } finally {
    if (!disposed) activeJobId.value = ''
  }
}

function scheduleRefresh(): void {
  stopRefreshTimer()
  if (!disposed && autoRefresh.value) refreshTimer = window.setTimeout(loadJobs, 3000)
}

function stopRefreshTimer(): void {
  if (refreshTimer) window.clearTimeout(refreshTimer)
  refreshTimer = undefined
}
</script>
