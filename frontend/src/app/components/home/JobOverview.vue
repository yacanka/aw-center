<template>
  <n-space vertical>
    <n-text depth="3">{{ t('Successful outputs') }}</n-text>
    <RecoveryAlert
      v-if="errorMessage"
      :message="errorMessage"
      :action-label="t('Retry')"
      @action="loadJobs"
    />
    <n-skeleton v-else-if="loading" text :repeat="3" />
    <n-empty v-else-if="!jobs.length" :description="t('No recent completed work.')" />
    <n-list v-else>
      <n-list-item v-for="job in jobs" :key="job.id">
        <n-space vertical align="start">
          <n-button
            text
            type="primary"
            class="job-title"
            @click="$router.push({ name: 'jobs', query: { job: job.id } })"
            >{{ job.title }}</n-button
          >
          <n-text depth="3" class="output">
            {{ job.output_name || t('Workflow completed') }} ·
            {{ formatTurkishDateTime(job.completed_at || job.updated_at) }}
          </n-text>
          <n-button
            v-if="job.download_url"
            size="small"
            :loading="downloadingJobId === job.id"
            :disabled="!!downloadingJobId"
            @click="download(job)"
          >
            {{ t('Download') }}
          </n-button>
        </n-space>
      </n-list-item>
    </n-list>
  </n-space>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { showErrorMessage } from '@/shared/services/notify'
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { useLatestRequest } from '@/shared/composables/useLatestRequest'
import { formatTurkishDateTime } from '@/shared/utils/time'
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import { recentSuccessfulJobs } from '@/app/services/homeDashboard'
import { downloadJob, fetchJobs, type Job } from '@/features/jobs/api/jobs'

const t = useInterfaceText()
const jobs = ref<Job[]>([])
const loading = ref(true)
const errorMessage = ref<ErrorFeedback>('')
const downloadingJobId = ref('')
const { isDisposed } = useLatestRequest()

onMounted(loadJobs)

async function loadJobs(): Promise<void> {
  loading.value = true
  errorMessage.value = ''
  try {
    const page = await fetchJobs(1, 4, { status: 'succeeded', ordering: '-completed_at' })
    if (!isDisposed()) jobs.value = recentSuccessfulJobs(page.results)
  } catch (error) {
    if (!isDisposed()) errorMessage.value = formatApiErrorFeedback(error)
  } finally {
    loading.value = false
  }
}

async function download(job: Job): Promise<void> {
  downloadingJobId.value = job.id
  try {
    await downloadJob(job, () => !isDisposed())
  } catch (error) {
    if (!isDisposed()) showErrorMessage(formatApiErrorFeedback(error))
  } finally {
    downloadingJobId.value = ''
  }
}
</script>

<style scoped>
.job-title,
.output {
  overflow-wrap: anywhere;
  white-space: normal;
  text-align: left;
}
</style>
