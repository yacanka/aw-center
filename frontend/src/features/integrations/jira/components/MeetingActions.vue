<template>
  <section class="meeting-actions" :aria-labelledby="headingId">
    <h3 :id="headingId">Meeting actions</h3>
    <n-space vertical>
      <RecoveryAlert
        v-if="error"
        :message="error"
        :code="errorCode"
        :busy="busy"
        :action-label="recoveryLabel"
        @action="recover"
      />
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
        <n-text v-if="jobStatus">{{ jobStatusLabel(jobStatus) }}</n-text>
        <RecoveryAlert
          v-if="!error && resumable"
          :message="
            errorText(
              'Some subtasks may already exist. Resuming checks JIRA and can create missing subtasks from the original selection.',
              'Bazı alt görevler oluşturulmuş olabilir. Devam ederseniz JIRA kontrol edilir ve önceki seçiminizdeki eksik alt görevler oluşturulabilir.'
            )
          "
          :action-label="errorText('Resume previous batch', 'Önceki işleme devam et')"
          :busy="busy"
          @action="resume"
        />
        <n-button v-else-if="!error && isActiveJobStatus(jobStatus)" :loading="busy" @click="load"
          >Refresh subtask status</n-button
        >
      </n-space>
      <n-text v-else-if="!loaded && busy" role="status">{{
        errorText('Loading meeting actions…', 'Toplantı eylemleri yükleniyor…')
      }}</n-text>
      <template v-else-if="loaded">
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
              :feedback="
                errorText(
                  'Enter a summary to create this subtask.',
                  'Bu alt görevi oluşturmak için özet girin.'
                )
              "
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
              ><n-button type="primary" :loading="busy" :disabled="!canPublish"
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
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import { computed, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue'
import { usePolling } from '@/shared/composables/usePolling'
import { useThemeVars } from 'naive-ui'
import { formatApiErrorFeedback, getApiErrorCode, type ErrorFeedback } from '@/shared/api/apiError'
import { errorText } from '@/shared/api/errorLanguage'
import {
  isJiraConnectionError,
  useJiraConnectionNavigation
} from '../composables/useJiraConnectionNavigation'
import { minutesOutcomeUnknown } from '../models/meetingMinutes'
import {
  fetchMeetingActions,
  publishMeetingActions,
  type MinutesAction
} from '../api/meetingMinutes'
import { isActiveJobStatus, type JobStatus, type Job } from '@/features/jobs/api/jobs'
import { jobStatusLabel, jobAccessLost } from '@/features/jobs/jobFeedback'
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
const errorCode = ref<string>()
const reconnect = ref(false)
const needsCheck = ref(false)
const accessLost = ref(false)
const { readJira, openJiraConnection } = useJiraConnectionNavigation()
const lifetime = new AbortController()
onBeforeUnmount(() => lifetime.abort())
const resumable = computed(
  () => jobStatus.value === 'failed' || jobStatus.value === 'reconciliation_required'
)
const canPublish = computed(
  () =>
    !busy.value &&
    !jobId.value &&
    !needsCheck.value &&
    !reconnect.value &&
    items.value.length > 0 &&
    items.value.every((item) => item.summary.trim())
)
const recoveryLabel = computed(() => {
  if (accessLost.value) return undefined
  if (reconnect.value) return errorText('Reconnect', 'Yeniden bağlan')
  if (needsCheck.value || jobId.value)
    return errorText('Check subtask status', 'Alt görev durumunu kontrol et')
  if (!loaded.value) return errorText('Retry meeting actions', 'Toplantı eylemlerini tekrar yükle')
  return undefined
})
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

function report(cause: unknown) {
  reconnect.value = isJiraConnectionError(cause)
  accessLost.value = !reconnect.value && jobAccessLost(cause)
  if (accessLost.value) {
    rows.value = []
    extraFields.value = []
    jobId.value = ''
    jobStatus.value = undefined
    loaded.value = false
    needsCheck.value = false
  }
  errorCode.value = getApiErrorCode(cause)
  error.value = formatApiErrorFeedback(cause)
}

async function recover() {
  if (busy.value) return
  if (reconnect.value) {
    busy.value = true
    try {
      if (!(await openJiraConnection(errorCode.value === 'JIRA_SAVED_TOKEN_INVALID', error.value)))
        return
      reconnect.value = false
    } finally {
      busy.value = false
    }
  }
  await load()
}

async function load() {
  if (busy.value || accessLost.value || lifetime.signal.aborted) return
  busy.value = true
  error.value = ''
  try {
    const result = await readJira(
      () => fetchMeetingActions(props.draftId, lifetime.signal),
      () => !lifetime.signal.aborted
    )
    if (lifetime.signal.aborted) return
    errorCode.value = undefined
    needsCheck.value = false
    reconnect.value = false
    if ('job_id' in result) {
      jobId.value = result.job_id
      jobStatus.value = result.status
      return
    }
    // A status check must never replace the edits in a partially reviewed batch.
    jobId.value = ''
    jobStatus.value = undefined
    if (loaded.value) {
      error.value = errorText(
        'No subtask job was found. Review your selection before submitting again.',
        'Alt görev işi bulunamadı. Yeniden göndermeden önce seçiminizi kontrol edin.'
      )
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
    report(cause)
  } finally {
    busy.value = false
  }
}
async function resume() {
  if (!jobId.value || !resumable.value) return
  await submit(() => resumeSubtaskJob(jobId.value, 'meeting-resume-' + jobId.value))
}
async function publish() {
  if (!canPublish.value) return
  await submit(() => publishMeetingActions(props.draftId, items.value))
}
async function submit(write: () => Promise<Job>) {
  if (busy.value || needsCheck.value || reconnect.value || lifetime.signal.aborted) return
  busy.value = true
  error.value = ''
  try {
    const job = await write()
    jobId.value = job.id
    jobStatus.value = job.status
  } catch (cause) {
    if (!isJiraConnectionError(cause) && minutesOutcomeUnknown(cause)) needsCheck.value = true
    else report(cause)
  } finally {
    busy.value = false
  }
  if (needsCheck.value) await load()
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
