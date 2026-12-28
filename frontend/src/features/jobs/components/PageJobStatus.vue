<template>
  <n-card v-if="job" :data-attention-job="job.id" size="small" :title="job.title" embedded>
    <n-space vertical>
      <n-flex justify="space-between" align="center">
        <n-tag :type="statusType" role="status">{{ statusLabel }}</n-tag>
        <n-text depth="3"
          >{{ errorText('Attempt', 'Deneme') }} {{ job.attempt }}/{{ job.max_attempts }}</n-text
        >
      </n-flex>
      <n-progress
        type="line"
        :percentage="job.progress"
        :status="progressStatus"
        :processing="active"
      />
      <RecoveryAlert
        v-if="isFailedJobStatus(job.status)"
        :message="jobFeedback(job)"
        :code="job.error_code"
      />
      <n-text v-else-if="job.message || job.status === 'queued'">
        {{ errorText(job.message || 'Waiting for a worker.', statusLabel) }}
      </n-text>
      <n-flex justify="end">
        <n-button v-if="!hideJobCenter" @click="$emit('open')">{{
          errorText('Show in Job Center', 'İşlemlerimde göster')
        }}</n-button>
        <n-button v-if="job.can_cancel" type="error" :loading="cancelling" @click="$emit('cancel')">
          {{ errorText('Cancel', 'İptal et') }}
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
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import { errorText } from '@/shared/api/errorLanguage'
import { coverWarning, jobFeedback, jobStatusLabel } from '../jobFeedback'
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
const partial = computed(() => props.job?.result_summary && coverWarning(props.job.result_summary))
const statusLabel = computed(() =>
  partial.value
    ? errorText('Partially completed', 'Kısmen tamamlandı')
    : jobStatusLabel(props.job?.status || '')
)
const progressStatus = computed(() => {
  const status = props.job?.status
  if (partial.value || status === 'reconciliation_required') return 'warning'
  if (status === 'succeeded') return 'success'
  if (status && isFailedJobStatus(status)) return 'error'
  if (status === 'cancelled') return 'warning'
  return 'default'
})
const statusType = computed(() =>
  progressStatus.value === 'default' ? 'info' : progressStatus.value
)
</script>
