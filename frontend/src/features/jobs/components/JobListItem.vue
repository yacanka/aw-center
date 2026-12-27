<template>
  <n-list-item>
    <n-thing :title="job.title" :description="job.input_name">
      <template #header-extra>
        <n-tag :type="statusType(job.status)">{{ statusLabel(job.status) }}</n-tag>
      </template>
      <n-space vertical size="small">
        <n-progress
          type="line"
          :percentage="job.progress"
          :status="progressStatus(job.status)"
          :indicator-placement="'inside'"
        />
        <n-alert v-if="job.recovery_hint" type="error" :bordered="false">
          <ErrorMessage
            :message="errorFeedback(job.message || statusLabel(job.status), job.recovery_hint)"
          />
        </n-alert>
        <n-text v-else>{{ job.message || 'Waiting for worker.' }}</n-text>
        <n-alert
          v-if="job.result_summary.type === 'dcc_preview' && job.status === 'awaiting_confirmation'"
          type="warning"
          :bordered="false"
        >
          Immutable DCC snapshot is waiting for your confirmation before worker execution.
        </n-alert>
        <n-space size="large">
          <n-text depth="3">Attempt {{ job.attempt }}/{{ job.max_attempts }}</n-text>
          <n-text depth="3">Queued {{ formatDate(job.created_at) }}</n-text>
          <n-text v-if="job.status === 'queued'" depth="3">
            Waiting
            {{ Math.max(0, Math.floor((Date.now() - Date.parse(job.created_at)) / 60000)) }} min
          </n-text>
          <n-text v-if="job.completed_at" depth="3">
            Completed {{ formatDate(job.completed_at) }}
          </n-text>
        </n-space>
      </n-space>
      <template #action>
        <n-space>
          <n-button size="small" @click="$emit('details', job)">Details</n-button>
          <n-button
            v-if="job.can_cancel"
            size="small"
            type="warning"
            :loading="active"
            @click="$emit('cancel', job)"
          >
            Cancel
          </n-button>
          <n-button
            v-if="job.download_url"
            size="small"
            type="primary"
            @click="$emit('download', job)"
          >
            Download {{ job.output_name }}
          </n-button>
        </n-space>
      </template>
    </n-thing>
  </n-list-item>
</template>

<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { errorFeedback } from '@/shared/api/apiError'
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

function statusLabel(status: JobStatus): string {
  return status.replaceAll('_', ' ')
}

function statusType(status: JobStatus): 'default' | 'info' | 'success' | 'warning' | 'error' {
  if (status === 'succeeded') return 'success'
  if (isFailedJobStatus(status)) return 'error'
  if (status.includes('cancel')) return 'warning'
  return status === 'running' ? 'info' : 'default'
}

function progressStatus(status: JobStatus): 'default' | 'success' | 'error' | 'warning' {
  if (status === 'succeeded') return 'success'
  if (isFailedJobStatus(status)) return 'error'
  return status.includes('cancel') ? 'warning' : 'default'
}
</script>
