<template>
  <n-card title="JIRA DCC Creator">
    <n-space vertical size="large">
      <n-text depth="2">
        Preview the Jira issue before generating a DOCX. Your source and document stay private in
        Job Center.
      </n-text>
      <n-form class="dcc-lookup" label-placement="top" @submit.prevent="previewDcc">
        <n-form-item
          :show-feedback="false"
          :label-props="{ for: 'dcc-issue' }"
          label="JIRA task URL or issue key"
        >
          <n-input
            :input-props="{ id: 'dcc-issue' }"
            v-model:value="generator.url"
            placeholder="DCC-123 or JIRA browse URL"
          />
        </n-form-item>
        <div>
          <n-button attr-type="submit" type="primary" :loading="submitting" :disabled="!canSubmit">
            Review document preview
          </n-button>
        </div>
      </n-form>

      <n-alert v-if="errorMessage" type="error" closable @close="errorMessage = ''">
        {{ errorMessage }}
      </n-alert>

      <DccCreationPreview
        v-if="currentJob"
        :job="currentJob"
        :confirming="confirming"
        @confirm="confirmPreview"
      />
      <DccJobStatus
        v-if="currentJob"
        :job="currentJob"
        :cancelling="cancelling"
        :downloading="downloading"
        @cancel="cancelCurrentJob"
        @open="openJobCenter"
        @download="downloadCurrentJob"
      />
    </n-space>
  </n-card>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import DccCreationPreview from '@/features/integrations/jira/components/DccCreationPreview.vue'
import DccJobStatus from '@/features/integrations/jira/components/DccJobStatus.vue'
import { formatApiError } from '@/shared/api/apiError'
import {
  confirmDccDocumentJob,
  previewDccDocumentJob
} from '@/features/integrations/jira/api/dccJobs'
import {
  cancelJob,
  downloadJob,
  fetchJob,
  isActiveJobStatus,
  type Job
} from '@/features/jobs/api/jobs'
import { useJiraStore } from '@/features/integrations/jira/stores/jira'
const route = useRoute()
const router = useRouter()
const jiraStore = useJiraStore()
const generator = reactive({ url: '' })
const currentJob = ref<Job | null>(null)
const errorMessage = ref('')
const submitting = ref(false)
const confirming = ref(false)
const cancelling = ref(false)
const downloading = ref(false)
let refreshTimer: number | undefined
let disposed = false
let requestRevision = 0
const canSubmit = computed(() => Boolean(jiraStore.isJiraConnected && generator.url.trim()))
const isActive = computed(() => isActiveJobStatus(currentJob.value?.status))

onMounted(initialize)
onBeforeUnmount(() => {
  disposed = true
  requestRevision++
  stopRefresh()
})
async function initialize(): Promise<void> {
  if (typeof route.query.url === 'string') generator.url = route.query.url
  if (typeof route.query.dcc_job !== 'string') return
  await refreshJob(route.query.dcc_job)
}
async function previewDcc(): Promise<void> {
  if (disposed || !canSubmit.value) return
  const revision = beginJobRequest()
  submitting.value = true
  errorMessage.value = ''
  try {
    const job = await previewDccDocumentJob(generator.url)
    if (!isCurrentRequest(revision)) return
    setCurrentJob(job)
    window.$notification.success({
      title: 'DCC preview ready',
      description: 'Review the captured issue details before generating the document.',
      duration: 3000
    })
  } catch (error) {
    if (isCurrentRequest(revision)) errorMessage.value = formatApiError(error)
  } finally {
    if (isCurrentRequest(revision)) {
      submitting.value = false
      scheduleRefresh()
    }
  }
}
async function confirmPreview(warningCodes: string[]): Promise<void> {
  if (disposed || !currentJob.value || currentJob.value.status !== 'awaiting_confirmation') return
  const revision = beginJobRequest()
  confirming.value = true
  errorMessage.value = ''
  try {
    const job = await confirmDccDocumentJob(currentJob.value.id, warningCodes)
    if (!isCurrentRequest(revision)) return
    setCurrentJob(job)
    window.$notification.success({
      title: 'DCC queued',
      description: 'The reviewed snapshot is available to the worker.',
      duration: 3000
    })
  } catch (error) {
    if (isCurrentRequest(revision)) errorMessage.value = formatApiError(error)
  } finally {
    if (isCurrentRequest(revision)) {
      confirming.value = false
      scheduleRefresh()
    }
  }
}

async function refreshJob(jobId = currentJob.value?.id): Promise<void> {
  if (disposed || !jobId) return
  const revision = beginJobRequest()
  try {
    const job = await fetchJob(jobId)
    if (isCurrentRequest(revision)) setCurrentJob(job, false)
  } catch (error) {
    if (!isCurrentRequest(revision)) return
    errorMessage.value = formatApiError(error)
    stopRefresh()
  }
}

function setCurrentJob(job: Job, updateUrl = true): void {
  currentJob.value = job
  if (updateUrl) void router.replace({ query: { ...route.query, dcc_job: job.id } })
  scheduleRefresh()
}

function scheduleRefresh(): void {
  stopRefresh()
  if (!disposed && isActive.value) refreshTimer = window.setTimeout(refreshJob, 2000)
}

function beginJobRequest(): number {
  stopRefresh()
  submitting.value = false
  confirming.value = false
  cancelling.value = false
  return ++requestRevision
}

function isCurrentRequest(revision: number): boolean {
  return !disposed && revision === requestRevision
}

function stopRefresh(): void {
  if (refreshTimer !== undefined) window.clearTimeout(refreshTimer)
  refreshTimer = undefined
}

async function cancelCurrentJob(): Promise<void> {
  if (disposed || !currentJob.value) return
  const revision = beginJobRequest()
  cancelling.value = true
  try {
    const job = await cancelJob(currentJob.value.id)
    if (!isCurrentRequest(revision)) return
    setCurrentJob(job)
    window.$message.success('Cancellation requested.')
  } catch (error) {
    if (isCurrentRequest(revision)) errorMessage.value = formatApiError(error)
  } finally {
    if (isCurrentRequest(revision)) {
      cancelling.value = false
      scheduleRefresh()
    }
  }
}

async function downloadCurrentJob(): Promise<void> {
  if (disposed || !currentJob.value) return
  const jobId = currentJob.value.id
  downloading.value = true
  try {
    await downloadJob(currentJob.value)
  } catch (error) {
    if (!disposed && currentJob.value?.id === jobId) errorMessage.value = formatApiError(error)
  } finally {
    if (!disposed) downloading.value = false
  }
}

function openJobCenter(): void {
  if (currentJob.value) void router.push({ name: 'jobs', query: { job: currentJob.value.id } })
}
</script>
<style scoped>
.dcc-lookup {
  max-width: var(--jira-entry-width);
  display: flex;
  flex-wrap: wrap;
  align-items: end;
  gap: 8px;
}
.dcc-lookup > .n-form-item {
  flex: 1 1 16rem;
  min-width: 0;
}
</style>
