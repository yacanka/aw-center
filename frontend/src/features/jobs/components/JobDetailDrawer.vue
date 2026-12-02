<template>
  <n-drawer
    :show="show"
    width="min(560px, calc(100vw - 8px))"
    @update:show="$emit('update:show', $event)"
  >
    <n-drawer-content :title="job?.title || 'Job details'" closable>
      <n-spin :show="loading">
        <n-space v-if="job" vertical size="large">
          <n-descriptions :column="isNarrow ? 1 : 2" bordered size="small">
            <n-descriptions-item label="Status">{{ job.status }}</n-descriptions-item>
            <n-descriptions-item label="Attempt">
              {{ job.attempt }}/{{ job.max_attempts }}
            </n-descriptions-item>
            <n-descriptions-item label="Job ID">{{ job.id }}</n-descriptions-item>
            <n-descriptions-item label="Request ID">
              {{ job.request_id || 'Unavailable' }}
            </n-descriptions-item>
            <n-descriptions-item v-if="job.source_job" label="Workflow source">
              <n-button text type="primary" @click="$emit('open-job', job.source_job)">
                {{ job.source_job }}
              </n-button>
            </n-descriptions-item>
          </n-descriptions>
          <n-card
            v-if="job.result_summary.type === 'document_analysis'"
            title="Document analysis summary"
            size="small"
          >
            <n-space vertical>
              <div v-for="check in job.result_summary.checks || []" :key="check.id">
                <n-text>{{ check.title }}</n-text>
                <n-progress
                  type="line"
                  :percentage="Math.round(check.score * 100)"
                  :status="check.status"
                  indicator-placement="inside"
                />
              </div>
            </n-space>
          </n-card>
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
            Download {{ job.output_name }}
          </n-button>
          <router-link
            v-if="
              job.kind === 'teamcenter.set_properties' && job.status === 'reconciliation_required'
            "
            :to="{ name: 'teamcenterAgent', query: { review: job.id } }"
          >
            Verify current Teamcenter values
          </router-link>
          <JiraIssueDraftPanel :job="job" />
          <n-timeline>
            <n-timeline-item
              v-for="event in job.events || []"
              :key="event.id"
              :type="eventType(event.status)"
              :title="event.status.replaceAll('_', ' ')"
              :content="event.message"
              :time="formatDate(event.created_at)"
            />
          </n-timeline>
        </n-space>
      </n-spin>
    </n-drawer-content>
  </n-drawer>
</template>

<script setup lang="ts">
import { formatTurkishDateTime } from '@/shared/utils/time'
import JiraIssueDraftPanel from '@/features/jobs/components/JiraIssueDraftPanel.vue'
import { isFailedJobStatus, type Job, type JobStatus } from '@/features/jobs/api/jobs'
import { useMediaQuery } from '@/shared/composables/mediaQuery'

const isNarrow = useMediaQuery('(max-width: 640px)')

defineProps<{ show: boolean; loading: boolean; job: Job | null }>()
defineEmits<{
  'update:show': [show: boolean]
  'open-job': [jobId: string]
  download: [job: Job]
}>()

function eventType(status: JobStatus): 'default' | 'success' | 'error' | 'warning' | 'info' {
  if (status === 'succeeded') return 'success'
  if (isFailedJobStatus(status)) return 'error'
  if (status.includes('cancel')) return 'warning'
  return status === 'running' ? 'info' : 'default'
}

function formatDate(value: string): string {
  return formatTurkishDateTime(value, true)
}
</script>
