<template>
  <section class="meeting-actions" :aria-labelledby="headingId">
    <h3 :id="headingId">Meeting actions</h3>
    <n-space vertical>
      <n-alert v-if="error" type="error" role="alert"><ErrorMessage :message="error" /></n-alert>
      <n-space v-if="jobId" vertical>
        <router-link
          custom
          :to="{ name: 'jobs', query: { job: jobId } }"
          v-slot="{ href, navigate }"
        >
          <n-button tag="a" text type="primary" :href="href" @click="navigate"
            >Open subtask job</n-button
          >
        </router-link>
        <n-text>{{ jobStatus }}</n-text>
        <n-button
          v-if="jobStatus === 'failed' || jobStatus === 'reconciliation_required'"
          :loading="busy"
          @click="resume"
          >Resume and check existing subtasks</n-button
        >
        <n-button v-else-if="isActiveJobStatus(jobStatus)" :loading="busy" @click="load"
          >Refresh subtask status</n-button
        >
      </n-space>
      <n-button v-else-if="!loaded" :loading="busy" @click="load">{{
        busy ? 'Loading meeting actions…' : 'Retry meeting actions'
      }}</n-button>
      <template v-else>
        <n-text v-if="!rows.length">No actions were found in the minutes.</n-text>
        <div v-for="(row, index) in rows" :key="index" class="action-row">
          <n-checkbox v-model:checked="row.enabled">
            Include action {{ row.source.no || index + 1 }}
          </n-checkbox>
          <n-text v-if="!row.enabled" depth="2" class="excluded-summary">{{
            row.item.summary || row.source.action_item
          }}</n-text>
          <div v-else class="action-fields">
            <n-form-item
              class="action-summary"
              label="Summary"
              required
              :label-props="{ for: headingId + '-summary-' + index }"
              :show-feedback="!row.item.summary.trim()"
              :validation-status="row.item.summary.trim() ? undefined : 'error'"
              feedback="Enter a summary to create this subtask."
            >
              <n-input
                v-model:value="row.item.summary"
                maxlength="255"
                :input-props="{ id: headingId + '-summary-' + index }"
              />
            </n-form-item>
            <n-form-item
              :show-feedback="false"
              :label="
                'Assignee username' + (row.source.responsible ? ' · ' + row.source.responsible : '')
              "
              :label-props="{ for: headingId + '-assignee-' + index }"
            >
              <n-input
                v-model:value="row.item.assignee"
                placeholder="Jira username"
                :input-props="{ id: headingId + '-assignee-' + index, spellcheck: false }"
              />
            </n-form-item>
            <n-form-item
              :show-feedback="false"
              :label="
                'Due date' +
                (row.source.due_date ? ' · ' + displayDeadline(row.source.due_date) : '')
              "
            >
              <n-date-picker
                v-model:formatted-value="row.item.due_date"
                value-format="yyyy-MM-dd"
                format="dd.MM.yyyy"
                clearable
              />
            </n-form-item>
            <n-form-item
              v-for="field in extraFields"
              :key="field.id"
              :label="field.name"
              :required="field.required"
              :show-feedback="false"
            >
              <JiraFieldInput :field="field" v-model="row.item.fields[field.id]" />
            </n-form-item>
          </div>
        </div>
        <n-flex v-if="rows.length" align="center">
          <n-text depth="2" role="status">{{ items.length }} of {{ rows.length }} selected</n-text>
          <n-popconfirm @positive-click="publish">
            <template #trigger
              ><n-button
                type="primary"
                :loading="busy"
                :disabled="!items.length || items.some((item) => !item.summary.trim())"
                >Create selected subtasks</n-button
              ></template
            >
            Create {{ items.length }} {{ items.length === 1 ? 'subtask' : 'subtasks' }} under the
            published meeting Task?
          </n-popconfirm>
        </n-flex>
      </template>
    </n-space>
  </section>
</template>
<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { computed, onMounted, ref, useId, watch } from 'vue'
import { usePolling } from '@/shared/composables/usePolling'
import { useThemeVars } from 'naive-ui'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import {
  fetchMeetingActions,
  publishMeetingActions,
  type MinutesAction
} from '../api/meetingMinutes'
import { isActiveJobStatus, type JobStatus } from '@/features/jobs/api/jobs'
import { resumeSubtaskJob, type JiraSubtaskItem } from '../api/jiraSubtasks'
import type { IJiraField } from '../models/jira'
import { formatTurkishDate } from '@/shared/utils/time'
import JiraFieldInput from './JiraFieldInput.vue'

const theme = useThemeVars()
const headingId = useId()
const props = defineProps<{ draftId: string }>()
const rows = ref<Array<{ enabled: boolean; source: MinutesAction; item: JiraSubtaskItem }>>([])
const items = computed(() => rows.value.filter((row) => row.enabled).map((row) => row.item))
const loaded = ref(false)
const busy = ref(false)
const jobId = ref('')
const jobStatus = ref<JobStatus>()
const error = ref<ErrorFeedback>('')
const extraFields = ref<IJiraField[]>([])
function isoDate(raw: string) {
  const value = raw.trim().replace(/^(\d{2})\.(\d{2})\.(\d{4})$/, '$3-$2-$1')
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return null
  const date = new Date(value)
  return Number.isFinite(date.getTime()) && date.toISOString().startsWith(value) ? value : null
}
function displayDeadline(raw: string) {
  const value = isoDate(raw)
  return value ? formatTurkishDate(value) : raw
}
const polling = usePolling(load)
onMounted(load)
watch(
  busy,
  (pending) => polling.schedule(!pending && !error.value && isActiveJobStatus(jobStatus.value)),
  { flush: 'sync' }
)

async function load() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const result = await fetchMeetingActions(props.draftId)
    if ('job_id' in result) {
      jobId.value = result.job_id
      jobStatus.value = result.status
      return
    }
    extraFields.value = result.fields.filter(
      (field) => !['description', 'assignee', 'duedate'].includes(field.id)
    )
    rows.value = result.actions.map((source) => ({
      source,
      enabled: true,
      item: {
        summary: source.action_item,
        description: [source.no, source.responsible, source.due_date].filter(Boolean).join(' · '),
        assignee: source.assignee || '',
        due_date: isoDate(source.due_date),
        fields: {}
      }
    }))
    loaded.value = true
  } catch (cause) {
    error.value = formatApiErrorFeedback(cause)
  } finally {
    busy.value = false
  }
}
async function resume() {
  if (busy.value || !jobId.value) return
  busy.value = true
  error.value = ''
  try {
    const job = await resumeSubtaskJob(jobId.value, 'meeting-resume-' + jobId.value)
    jobId.value = job.id
    jobStatus.value = job.status
  } catch (cause) {
    error.value = formatApiErrorFeedback(cause)
  } finally {
    busy.value = false
  }
}
async function publish() {
  if (busy.value || jobId.value) return
  busy.value = true
  error.value = ''
  try {
    const job = await publishMeetingActions(props.draftId, items.value)
    jobId.value = job.id
    jobStatus.value = job.status
  } catch (cause) {
    error.value = formatApiErrorFeedback(cause)
  } finally {
    busy.value = false
  }
}
</script>

<style scoped>
.meeting-actions {
  container-type: inline-size;
  min-width: 0;
}
.meeting-actions h3 {
  font-size: 16px;
  margin: 0 0 12px;
  color: v-bind('theme.textColor1');
}
.action-row {
  border-top: 1px solid v-bind('theme.dividerColor');
  padding: 12px 0 4px;
  overflow-wrap: anywhere;
}
.action-fields {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 12px;
  margin-top: 10px;
  max-width: var(--jira-entry-width, 45rem);
}
.action-fields > * {
  min-width: 0;
}
.excluded-summary {
  display: block;
  margin-top: 4px;
}
@container (min-width: 35rem) {
  .action-fields {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .action-summary {
    grid-column: 1 / -1;
  }
}
</style>
