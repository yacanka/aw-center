<template>
  <n-card v-if="job" size="small" :title="job.title" embedded>
    <n-space vertical>
      <n-flex justify="space-between" align="center">
        <n-tag :type="statusType" role="status">{{ statusLabel }}</n-tag>
        <n-text depth="3">Attempt {{ job.attempt }}/{{ job.max_attempts }}</n-text>
      </n-flex>
      <n-progress
        type="line"
        :percentage="job.progress"
        :status="progressStatus"
        :processing="active"
      />
      <n-alert v-if="job.recovery_hint" type="warning" :bordered="false">
        <ErrorMessage :message="errorFeedback(job.message || statusLabel, job.recovery_hint)" />
      </n-alert>
      <n-text v-else-if="job.message || job.status === 'queued'">
        {{ job.message || 'Waiting for a worker.' }}
      </n-text>
      <n-flex justify="end">
        <n-button v-if="!hideJobCenter" @click="$emit('open')"> Show in Job Center </n-button>
        <n-button v-if="job.can_cancel" type="error" :loading="cancelling" @click="$emit('cancel')">
          Cancel
        </n-button>
        <n-button
          v-if="job.download_url"
          type="success"
          :loading="downloading"
          @click="$emit('download')"
        >
          {{ downloadLabel }}
        </n-button>
      </n-flex>
    </n-space>
  </n-card>
</template>

<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { errorFeedback } from '@/shared/api/apiError'
import { computed } from 'vue'
import { isActiveJobStatus, isFailedJobStatus, type Job } from '@/features/jobs/api/jobs'

const props = withDefaults(
  defineProps<{
    job: Job | null
    cancelling: boolean
    downloading: boolean
    downloadLabel?: string
    hideJobCenter?: boolean
  }>(),
  { downloadLabel: 'Download result' }
)

defineEmits<{ cancel: []; download: []; open: [] }>()

const active = computed(() => isActiveJobStatus(props.job?.status))
const statusLabel = computed(() => props.job?.status.replaceAll('_', ' ') || '')
const progressStatus = computed(() => {
  const status = props.job?.status
  if (status === 'succeeded') return 'success'
  if (status && isFailedJobStatus(status)) return 'error'
  if (status === 'cancelled') return 'warning'
  return 'default'
})
const statusType = computed(() =>
  progressStatus.value === 'default' ? 'info' : progressStatus.value
)
</script>
