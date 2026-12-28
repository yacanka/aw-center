<template>
  <n-list-item :data-attention-job="isFailedJobStatus(job.status) ? job.id : undefined">
    <n-thing :title="job.title" :description="job.input_name">
      <template #header-extra>
        <n-tag :type="coverWarning(job.result_summary) ? 'warning' : statusType(job.status)">{{
          coverWarning(job.result_summary)
            ? errorText('Partially completed', 'Kısmen tamamlandı')
            : jobStatusLabel(job.status)
        }}</n-tag>
      </template>
      <n-space vertical size="small">
        <n-progress
          type="line"
          :percentage="job.progress"
          :status="progressStatus(job.status)"
          :indicator-placement="'inside'"
        />
        <n-alert v-if="coverWarning(job.result_summary)" type="warning" :bordered="false">
          {{ coverWarning(job.result_summary) }}
        </n-alert>
        <n-alert
          v-else-if="isFailedJobStatus(job.status)"
          :type="job.status === 'reconciliation_required' ? 'warning' : 'error'"
          :bordered="false"
        >
          <ErrorMessage :message="jobFeedback(job)" />
        </n-alert>
        <n-text v-else>{{
          errorText(job.message || 'Waiting for worker.', jobStatusLabel(job.status))
        }}</n-text>
        <n-alert
          v-if="job.result_summary.type === 'dcc_preview' && job.status === 'awaiting_confirmation'"
          type="warning"
          :bordered="false"
        >
          Immutable DCC snapshot is waiting for your confirmation before worker execution.
        </n-alert>
        <n-space size="large">
          <n-text depth="3"
            >{{ errorText('Attempt', 'Deneme') }} {{ job.attempt }}/{{ job.max_attempts }}</n-text
          >
          <n-text depth="3"
            >{{ errorText('Queued', 'Sıraya alındı') }} {{ formatDate(job.created_at) }}</n-text
          >
          <n-text v-if="job.status === 'queued'" depth="3">
            Waiting
            {{ Math.max(0, Math.floor((Date.now() - Date.parse(job.created_at)) / 60000)) }} min
          </n-text>
          <n-text v-if="job.completed_at" depth="3">
            {{ errorText('Completed', 'Sonlandı') }} {{ formatDate(job.completed_at) }}
          </n-text>
        </n-space>
      </n-space>
      <template #action>
        <n-space>
          <n-button size="small" @click="$emit('details', job)">{{
            errorText('Details', 'Ayrıntılar')
          }}</n-button>
          <n-button
            v-if="job.can_cancel"
            size="small"
            type="warning"
            :loading="active"
            @click="$emit('cancel', job)"
          >
            {{ errorText('Cancel', 'İptal et') }}
          </n-button>
          <n-button
            v-if="job.download_url"
            size="small"
            type="primary"
            @click="$emit('download', job)"
          >
            {{ errorText('Download', 'İndir') }} {{ job.output_name }}
          </n-button>
        </n-space>
      </template>
    </n-thing>
  </n-list-item>
</template>

<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { errorText } from '@/shared/api/errorLanguage'
import { coverWarning, jobFeedback, jobStatusLabel } from '../jobFeedback'
import { formatTurkishDateTime } from '@/shared/utils/time'
import { isFailedJobStatus, type Job, type JobStatus } from '@/features/jobs/api/jobs'

defineProps<{ job: Job; active: boolean }>()
defineEmits<{
  details: [job: Job]
  cancel: [job: Job]
  download: [job: Job]
}>()

function formatDate(value: string): string {
  return formatTurkishDateTime(value, true)
}

function statusType(status: JobStatus): 'default' | 'info' | 'success' | 'warning' | 'error' {
  if (status === 'reconciliation_required') return 'warning'
  if (status === 'succeeded') return 'success'
  if (isFailedJobStatus(status)) return 'error'
  if (status.includes('cancel')) return 'warning'
  return status === 'running' ? 'info' : 'default'
}

function progressStatus(status: JobStatus): 'default' | 'success' | 'error' | 'warning' {
  if (status === 'reconciliation_required') return 'warning'
  if (status === 'succeeded') return 'success'
  if (isFailedJobStatus(status)) return 'error'
  return status.includes('cancel') ? 'warning' : 'default'
}
</script>
