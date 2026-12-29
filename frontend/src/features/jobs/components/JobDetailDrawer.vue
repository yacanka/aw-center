<template>
  <n-drawer
    :show="show"
    width="min(560px, calc(100vw - 8px))"
    @update:show="$emit('update:show', $event)"
  >
    <n-drawer-content :title="job?.title || errorText('Job details', 'İş ayrıntıları')" closable>
      <n-spin :show="loading">
        <n-space v-if="job" :data-attention-job="job.id" vertical size="large">
          <RecoveryAlert
            v-if="isFailedJobStatus(job.status)"
            :message="jobFeedback(job)"
            :code="job.error_code"
          />
          <n-alert v-if="coverWarning(job.result_summary)" type="warning">
            {{ coverWarning(job.result_summary) }}
            <details v-if="job.result_summary.skipped_rows?.length">
              <summary>{{ errorText('Show skipped rows', 'Atlanan satırları göster') }}</summary>
              <p
                v-if="
                  job.result_summary.skipped_rows.length < (job.result_summary.skipped_count || 0)
                "
              >
                {{ errorText('Rows shown', 'Gösterilen satırlar') }} ·
                {{ job.result_summary.skipped_rows.length }} /
                {{ job.result_summary.skipped_count }}
              </p>
              <ul>
                <li v-for="row in job.result_summary.skipped_rows" :key="row.row">
                  {{ errorText('Row', 'Satır') }} {{ row.row }} · {{ row.missing.join(', ') }}
                </li>
              </ul>
            </details>
          </n-alert>
          <n-descriptions :column="isNarrow ? 1 : 2" bordered size="small">
            <n-descriptions-item :label="errorText('Status', 'Durum')">{{
              coverWarning(job.result_summary)
                ? errorText('Partially completed', 'Kısmen tamamlandı')
                : jobStatusLabel(job.status)
            }}</n-descriptions-item>
            <n-descriptions-item :label="errorText('Attempt', 'Deneme')">
              {{ job.attempt }}/{{ job.max_attempts }}
            </n-descriptions-item>
            <n-descriptions-item :label="errorText('Created', 'Oluşturuldu')">
              {{ formatDate(job.created_at) }}
            </n-descriptions-item>
            <n-descriptions-item v-if="job.completed_at" :label="errorText('Finished', 'Sonlandı')">
              {{ formatDate(job.completed_at) }}
            </n-descriptions-item>
            <n-descriptions-item
              v-if="job.input_name"
              :label="errorText('Input file', 'Girdi dosyası')"
            >
              {{ job.input_name }}
            </n-descriptions-item>
            <n-descriptions-item :label="errorText('Job ID', 'İş kimliği')">{{
              job.id
            }}</n-descriptions-item>
            <n-descriptions-item :label="errorText('Request ID', 'İstek kimliği')">
              {{ job.request_id || errorText('Unavailable', 'Yok') }}
            </n-descriptions-item>
            <n-descriptions-item
              v-if="job.source_job"
              :label="errorText('Workflow source', 'Kaynak iş')"
            >
              <n-button text type="primary" @click="$emit('open-job', job.source_job)">
                {{ job.source_job }}
              </n-button>
            </n-descriptions-item>
          </n-descriptions>
          <n-card
            v-if="job.result_summary.type === 'dcc_preview'"
            title="DCC snapshot review"
            size="small"
          >
            <n-space vertical>
              <n-descriptions :column="isNarrow ? 1 : 2" bordered size="small">
                <n-descriptions-item label="JIRA task">
                  {{ job.result_summary.issue_key }}
                </n-descriptions-item>
                <n-descriptions-item label="Project">
                  {{ job.result_summary.project }}
                </n-descriptions-item>
                <n-descriptions-item label="Output">
                  {{ job.result_summary.output_name }}
                </n-descriptions-item>
                <n-descriptions-item label="Panels">
                  {{ job.result_summary.panel_count ?? 0 }}
                </n-descriptions-item>
              </n-descriptions>
              <n-alert
                v-if="job.status === 'awaiting_confirmation'"
                type="warning"
                :bordered="false"
              >
                This immutable source has not been exposed to a worker yet.
              </n-alert>
              <n-alert v-else type="info" :bordered="false">
                Snapshot confirmation is recorded. Current job status: {{ job.status }}.
              </n-alert>
              <router-link
                v-if="job.status === 'awaiting_confirmation'"
                :to="{ name: 'jira', query: { dcc_job: job.id } }"
              >
                Review and confirm in DCC Creator
              </router-link>
            </n-space>
          </n-card>
          <n-button v-if="job.download_url" type="primary" @click="$emit('download', job)">
            {{ errorText('Download', 'İndir') }} {{ job.output_name }}
          </n-button>
          <router-link
            v-if="
              job.kind === 'teamcenter.set_properties' && job.status === 'reconciliation_required'
            "
            :to="{ name: 'teamcenterAgent', query: { review: job.id } }"
          >
            {{
              errorText(
                'Verify current Teamcenter values',
                'Güncel Teamcenter değerlerini kontrol et'
              )
            }}
          </router-link>
          <JiraIssueDraftPanel v-if="show && supportsJiraIssueDraft(job)" :job="job" />
          <n-timeline>
            <n-timeline-item
              v-for="event in job.events || []"
              :key="event.id"
              :type="eventType(event.status)"
              :title="jobStatusLabel(event.status)"
              :content="isFailedJobStatus(event.status) ? undefined : errorText(event.message, '')"
              :time="formatDate(event.created_at)"
            />
          </n-timeline>
        </n-space>
      </n-spin>
    </n-drawer-content>
  </n-drawer>
</template>

<script setup lang="ts">
import { defineAsyncComponent } from 'vue'
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import { errorText } from '@/shared/api/errorLanguage'
import { coverWarning, jobFeedback, jobStatusLabel } from '../jobFeedback'
import { formatTurkishDateTime } from '@/shared/utils/time'
import { supportsJiraIssueDraft } from '@/features/integrations/jira/models/meetingMinutes'
import { isFailedJobStatus, type Job, type JobStatus } from '@/features/jobs/api/jobs'
import { useMediaQuery } from '@/shared/composables/mediaQuery'

const JiraIssueDraftPanel = defineAsyncComponent(
  () => import('@/features/integrations/jira/components/JiraIssueDraftPanel.vue')
)
const isNarrow = useMediaQuery('(max-width: 640px)')

defineProps<{ show: boolean; loading: boolean; job: Job | null }>()
defineEmits<{
  'update:show': [show: boolean]
  'open-job': [jobId: string]
  download: [job: Job]
}>()

function eventType(status: JobStatus): 'default' | 'success' | 'error' | 'warning' | 'info' {
  if (status === 'succeeded') return 'success'
  if (status === 'reconciliation_required') return 'warning'
  if (isFailedJobStatus(status)) return 'error'
  if (status.includes('cancel')) return 'warning'
  return status === 'running' ? 'info' : 'default'
}

function formatDate(value: string): string {
  return formatTurkishDateTime(value, true)
}
</script>
