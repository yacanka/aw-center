<template>
  <n-list-item :data-attention-job="isFailedJobStatus(job.status) ? job.id : undefined">
    <article class="job-row" :style="{ '--job-tone': statusColor }">
      <span class="job-icon" aria-hidden="true">
        <n-icon :component="documentIcon" :size="24" />
      </span>
      <div class="job-summary">
        <n-h3 class="job-title">{{ job.title }}</n-h3>
        <n-text v-if="subtitle" class="job-subtitle" depth="2">{{ subtitle }}</n-text>
      </div>
      <div class="job-state">
        <n-progress
          v-if="job.status === 'running'"
          type="line"
          :percentage="job.progress"
          :color="themeVars.primaryColor"
          :aria-label="jobStatusLabel(job.status)"
        />
        <n-tag v-else :type="statusType" :bordered="false" size="small">{{ statusLabel }}</n-tag>
      </div>
      <div class="job-actions">
        <n-button
          v-if="job.download_url"
          quaternary
          size="small"
          :aria-label="detailsLabel"
          :title="detailsLabel"
          @click="$emit('details', job)"
        >
          <template #icon><Info20Regular aria-hidden="true" /></template>
        </n-button>
        <n-button v-else size="small" @click="$emit('details', job)">{{ detailsLabel }}</n-button>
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
          <template #icon><ArrowDownload16Regular aria-hidden="true" /></template>
          {{ errorText('Download', 'İndir') }}
        </n-button>
      </div>
      <n-alert v-if="warning" class="job-feedback" type="warning" :bordered="false">
        {{ warning }}
      </n-alert>
      <n-alert
        v-else-if="isFailedJobStatus(job.status)"
        class="job-feedback"
        :type="statusType === 'warning' ? 'warning' : 'error'"
        :bordered="false"
      >
        <ErrorMessage :message="jobFeedback(job)" />
      </n-alert>
    </article>
  </n-list-item>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useThemeVars } from 'naive-ui'
import {
  ArrowDownload16Regular,
  Document24Regular,
  DocumentPdf24Regular,
  Info20Regular
} from '@vicons/fluent'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { errorText } from '@/shared/api/errorLanguage'
import { coverWarning, jobFeedback, jobStatusLabel } from '../jobFeedback'
import { isFailedJobStatus, type Job } from '@/features/jobs/api/jobs'

const props = defineProps<{ job: Job; active: boolean }>()
defineEmits<{
  details: [job: Job]
  cancel: [job: Job]
  download: [job: Job]
}>()

const themeVars = useThemeVars()
const warning = computed(() => coverWarning(props.job.result_summary))
const statusType = computed(() => {
  const { status } = props.job
  if (warning.value || status === 'awaiting_confirmation' || status === 'reconciliation_required')
    return 'warning'
  if (status === 'succeeded') return 'success'
  if (isFailedJobStatus(status)) return 'error'
  if (status === 'running') return 'info'
  return status === 'cancel_requested' ? 'warning' : 'default'
})
const statusColor = computed(() => {
  switch (statusType.value) {
    case 'success':
      return themeVars.value.successColor
    case 'warning':
      return themeVars.value.warningColor
    case 'error':
      return themeVars.value.errorColor
    case 'info':
      return themeVars.value.primaryColor
    default:
      return themeVars.value.textColor2
  }
})
const statusLabel = computed(() =>
  warning.value
    ? errorText('Partially completed', 'Kısmen tamamlandı')
    : jobStatusLabel(props.job.status)
)
const detailsLabel = computed(() =>
  props.job.status === 'awaiting_confirmation'
    ? errorText('Review', 'İncele')
    : errorText('Details', 'Ayrıntılar')
)
const documentIcon = computed(() =>
  [props.job.input_name, props.job.output_name].some((name) => name?.toLowerCase().endsWith('.pdf'))
    ? DocumentPdf24Regular
    : Document24Regular
)
const subtitle = computed(() => {
  const { status, download_url, output_name, input_name, message } = props.job
  if (download_url && output_name) return output_name
  if (status === 'awaiting_confirmation') {
    return errorText(
      'Your confirmation is needed to continue.',
      'Devam etmek için onayınız gerekiyor.'
    )
  }
  if (isFailedJobStatus(status)) return input_name
  if (message) return errorText(message, input_name || jobStatusLabel(status))
  return input_name
})
</script>

<style scoped>
.job-row {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) minmax(8rem, 22%) minmax(7rem, auto);
  gap: 12px 16px;
  align-items: center;
  min-height: 64px;
}

.job-icon {
  display: grid;
  place-items: center;
  inline-size: 44px;
  block-size: 44px;
  color: var(--job-tone);
  background-color: color-mix(in srgb, var(--job-tone) 16%, transparent);
  border-radius: v-bind('themeVars.borderRadius');
}

.job-title {
  margin: 0;
  overflow-wrap: anywhere;
}

.job-subtitle {
  display: block;
  margin-top: 3px;
  overflow-wrap: anywhere;
}

.job-state {
  min-width: 0;
  text-align: right;
}

.job-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 8px;
}

.job-feedback {
  grid-column: 2 / -1;
  overflow-wrap: anywhere;
}

@container (max-width: 600px) {
  .job-row {
    grid-template-columns: auto minmax(0, 1fr) auto;
    column-gap: 10px;
  }

  .job-summary {
    grid-column: 2 / -1;
  }

  .job-state {
    grid-column: 2;
    justify-self: start;
    min-width: min(100%, 8rem);
    text-align: left;
  }

  .job-actions {
    grid-column: 3;
  }

  .job-feedback {
    grid-column: 1 / -1;
  }
}

@container (max-width: 360px) {
  .job-state,
  .job-actions {
    grid-column: 2 / -1;
  }

  .job-actions {
    justify-content: flex-start;
  }
}
</style>
