<script setup lang="ts">
import { useJiraConnectionNavigation } from '../composables/useJiraConnectionNavigation'
import type { ErrorFeedback } from '@/shared/api/apiError'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { useIdempotentAction } from '@/shared/composables/useIdempotentAction'
import { computed, nextTick, ref, useId } from 'vue'
import { useRoute } from 'vue-router'
import { useThemeVars } from 'naive-ui'
import { usePageJob } from '@/features/jobs/composables/usePageJob'
import PageJobStatus from '@/features/jobs/components/PageJobStatus.vue'
import DocumentIssueLookup from './DocumentIssueLookup.vue'
import {
  documentError,
  generateJiraDocument,
  type ResolvedDocumentIssue
} from '../api/documentTemplates'

defineProps<{ publisher: boolean }>()
const emit = defineEmits<{ newTemplate: [issue: ResolvedDocumentIssue] }>()
const issue = ref<ResolvedDocumentIssue | null>(null)
const theme = useThemeVars()
const replacingIssue = ref(false)
const fieldIdPrefix = useId()
const issueSummary = ref<HTMLElement | null>(null)
const selection = ref<string | null>(null)
const manual = ref(new Map<string, string>())
const busy = ref(false)
const error = ref<ErrorFeedback>('')
const route = useRoute()
const pageJob = usePageJob('document_job', { downloadOnSuccess: true })
const { job, cancelling, downloading, errorMessage, active } = pageJob
const generation = useIdempotentAction()
const template = computed(() => issue.value?.templates.find((item) => item.id === selection.value))
const templateOptions = computed(
  () => issue.value?.templates.map((item) => ({ label: item.name, value: item.id })) || []
)
const fields = computed(() => new Map(issue.value?.fields.map((field) => [field.id, field])))
const rows = computed(
  () =>
    template.value?.placeholders.map((placeholder) => {
      const mapping = template.value!.mapping
      const fieldId = Object.hasOwn(mapping, placeholder.name)
        ? mapping[placeholder.name]
        : undefined
      const field = fieldId ? fields.value.get(fieldId) : undefined
      return { ...placeholder, fieldId, field }
    }) || []
)

const manualRows = computed(() => rows.value.filter((row) => !row.fieldId))
const mappedRows = computed(() => rows.value.filter((row) => row.fieldId))
const unavailable = computed(() => rows.value.some((row) => row.fieldId && !row.field?.supported))

function select(id: string | null) {
  selection.value = id
  manual.value.clear()
  error.value = ''
  generation.reset()
}

function resolved(value: ResolvedDocumentIssue | null) {
  if (!value) return
  if (issue.value?.issue !== value.issue && (job.value || route.query.document_job)) {
    pageJob.reset({ jira_tab: 'documents' })
  }
  const previous = template.value
  const keepDraft =
    previous &&
    issue.value?.issue === value.issue &&
    value.templates.some((item) => item.id === previous.id && item.version === previous.version)
  issue.value = value
  if (!keepDraft) select(value.templates.length === 1 ? value.templates[0].id : null)
  finishLookup()
}

function finishLookup() {
  replacingIssue.value = false
  void nextTick(() => issueSummary.value?.focus({ preventScroll: true }))
}

const { reconnectJira } = useJiraConnectionNavigation()
async function generate() {
  if (
    replacingIssue.value ||
    !issue.value ||
    !template.value ||
    busy.value ||
    active.value ||
    unavailable.value
  )
    return
  const payload = {
    issue: issue.value.issue,
    template_id: template.value.id,
    version: template.value.version,
    manual_values: Object.fromEntries(manual.value)
  }
  const input = JSON.stringify(payload)
  busy.value = true
  error.value = ''
  try {
    pageJob.setJob(await generation.run(input, (key) => generateJiraDocument(payload, key)))
  } catch (failure) {
    error.value = documentError(failure)
    void reconnectJira(failure)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <n-space vertical size="large">
    <div v-if="!issue || replacingIssue">
      <DocumentIssueLookup
        label="JIRA issue"
        :disabled="busy"
        :initial-value="issue?.issue"
        :autofocus="replacingIssue"
        @resolved="resolved"
      >
        <n-button v-if="issue" @click="finishLookup">Cancel</n-button>
      </DocumentIssueLookup>
    </div>
    <template v-else>
      <header
        ref="issueSummary"
        tabindex="-1"
        class="issue-context"
        :aria-label="'Selected Jira issue ' + issue.issue"
      >
        <strong>{{ issue.issue }}</strong>
        <n-button size="small" :disabled="busy" @click="replacingIssue = true"
          >Change issue</n-button
        >
        <n-text class="issue-scope" depth="2"
          >{{ issue.project_name }} · {{ issue.issue_type_name }}</n-text
        >
      </header>
      <n-alert v-if="!issue.templates.length" type="info">
        <n-space vertical align="start">
          <span>No active template matches this project and issue type.</span>
          <n-button v-if="publisher" size="small" @click="emit('newTemplate', issue)"
            >New template</n-button
          >
        </n-space>
      </n-alert>
      <n-form-item v-else-if="issue.templates.length > 1" label="Matching templates">
        <n-select
          :value="selection"
          :input-props="{ 'aria-label': 'Matching templates' }"
          :options="templateOptions"
          placeholder="Choose a template"
          filterable
          :disabled="busy"
          @update:value="select"
        />
      </n-form-item>
      <section v-if="template" class="document-preview" aria-label="Document preview">
        <header class="preview-heading">
          <h2>{{ template.name }}</h2>
          <n-text depth="2">Version {{ template.version }}</n-text>
        </header>
        <div class="preview-fields">
          <section v-if="manualRows.length" aria-label="Manual entries">
            <h3>Manual entries</h3>
            <div v-for="(row, index) in manualRows" :key="row.name" class="manual-row">
              <label :for="`${fieldIdPrefix}-${index}`"
                >{{ row.name }}
                <n-text depth="2"
                  >· Optional<span v-if="row.count > 1">
                    · {{ row.count }} occurrences</span
                  ></n-text
                >
              </label>
              <n-input
                type="textarea"
                :autosize="{ minRows: 1, maxRows: 5 }"
                :input-props="{
                  id: `${fieldIdPrefix}-${index}`,
                  'aria-label': 'Manual value for ' + row.name
                }"
                :value="manual.get(row.name) || ''"
                :disabled="busy"
                :maxlength="32768"
                @update:value="(value: string) => manual.set(row.name, value)"
              />
            </div>
          </section>
          <section v-if="mappedRows.length" aria-label="Values from Jira">
            <h3>Values from Jira</h3>
            <dl class="jira-values">
              <div v-for="row in mappedRows" :key="row.name">
                <dt>
                  {{ row.name }}
                  <n-text v-if="row.field && row.field.name !== row.name" depth="2"
                    >· {{ row.field.name }}</n-text
                  >
                  <n-text v-if="row.count > 1" depth="2"> · {{ row.count }} occurrences</n-text>
                </dt>
                <dd>
                  <n-text v-if="!row.field" type="warning"
                    >Mapped field unavailable on this issue.</n-text
                  >
                  <n-text v-else-if="!row.field.supported" type="warning"
                    >Unsupported JIRA field value.</n-text
                  >
                  <template v-else-if="row.field.value">{{ row.field.value }}</template>
                  <n-text v-else depth="2">Blank in document</n-text>
                </dd>
              </div>
            </dl>
          </section>
        </div>
        <n-alert v-if="unavailable" type="warning"
          >Ask a template publisher to review the field mappings before generation.</n-alert
        >
        <n-button
          type="primary"
          :loading="busy"
          :disabled="busy || active || unavailable"
          @click="generate"
          >Generate DOCX and download</n-button
        >
      </section>
    </template>
    <n-alert v-if="error || errorMessage" type="error"
      ><ErrorMessage :message="error || errorMessage"
    /></n-alert>
    <PageJobStatus
      :job="job"
      :cancelling="cancelling"
      :downloading="downloading"
      download-label="Download DOCX"
      @cancel="pageJob.cancel"
      @download="pageJob.download"
      @open="pageJob.openJobCenter"
    />
  </n-space>
</template>
<style scoped>
.preview-fields {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 22rem), 1fr));
  align-items: start;
  gap: 20px 32px;
}
.preview-fields > section:only-child {
  max-width: var(--jira-entry-width);
}
.preview-heading {
  display: flex;
  align-items: center;
  justify-content: flex-start;
  flex-wrap: wrap;
  gap: 8px 12px;
}
.issue-context {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 2px 8px;
  overflow-wrap: anywhere;
  padding-bottom: 12px;
  border-bottom: 1px solid v-bind('theme.dividerColor');
}
@media (min-width: 761px) {
  .issue-context {
    grid-template-columns: auto auto;
    justify-content: start;
    column-gap: 16px;
  }
}
.issue-scope {
  grid-column: 1 / -1;
}
.document-preview {
  display: grid;
  min-width: 0;
  gap: 16px;
  overflow-wrap: anywhere;
}
.document-preview h2,
.document-preview h3 {
  margin: 0;
  color: v-bind('theme.textColor1');
  font-weight: 600;
}
.document-preview h2 {
  font-size: 18px;
}
.document-preview h3 {
  font-size: 14px;
  margin-bottom: 6px;
}
.manual-row {
  display: grid;
  gap: 4px;
}
.manual-row + .manual-row {
  margin-top: 8px;
}
.jira-values {
  margin: 0;
  padding: 0 12px;
  border-radius: v-bind('theme.borderRadius');
  background: v-bind('theme.actionColor');
}
.jira-values > div {
  padding: 8px 0;
}
.jira-values > div + div {
  border-top: 1px solid v-bind('theme.dividerColor');
}
.jira-values dt {
  font-size: 13px;
}
.jira-values dd {
  margin: 2px 0 0;
  white-space: pre-wrap;
}
.document-preview > .n-button {
  justify-self: start;
}
</style>
