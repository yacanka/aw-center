<template>
  <n-card title="JIRA Subtask Generator from Excel">
    <n-grid cols="6" x-gap="12" y-gap="18">
      <n-grid-item span="6">
        <n-form-item
          class="excel-parent"
          label="Parent issue key or URL"
          :label-props="{ for: 'excel-parent' }"
          :show-feedback="false"
        >
          <n-input
            v-model:value="generator.url"
            :input-props="{ id: 'excel-parent' }"
            placeholder="e.g. TEST-1"
            :disabled="busy"
            @keydown.enter.prevent="loadSubtaskFields"
        /></n-form-item>
      </n-grid-item>
      <n-grid-item span="6">
        <n-flex class="excel-actions" :wrap="false">
          <n-button
            :type="fieldsReady ? 'default' : 'primary'"
            :loading="fieldLoading"
            :disabled="fieldLoadDisabled"
            @click="loadSubtaskFields"
          >
            Load Fields
          </n-button>
          <n-button
            :type="fieldsReady ? 'primary' : 'default'"
            :disabled="generateDisabled"
            @click="createSubtasks"
          >
            Create subtasks
          </n-button>
        </n-flex>
      </n-grid-item>
      <n-grid-item span="6">
        <n-text v-if="fieldLoading" role="status">Loading fields for this task…</n-text>
        <SubtaskFieldError v-else-if="fieldError" :error="fieldError" />
        <n-text v-else-if="fieldsReady" role="status">
          {{ loadedIssue }}: {{ jiraFields.length }} subtask fields loaded. Required fields are
          marked *.
        </n-text>
        <n-text v-else depth="3"
          >Enter a parent task and load its JIRA fields before mapping columns.</n-text
        >
        <n-p v-if="unsupportedRequired.length" style="margin-bottom: 0">
          <n-text type="error"
            >Unsupported required fields:
            {{ unsupportedRequired.map((field) => field.name).join(', ') }}.</n-text
          >
        </n-p>
        <n-p v-else-if="missingRequired.length && generator.list.length" style="margin-bottom: 0">
          <n-text type="warning"
            >Map required fields:
            {{ missingRequired.map((field) => field.name).join(', ') }}.</n-text
          >
        </n-p>
      </n-grid-item>
      <n-grid-item v-if="loadingBar.show" span="6">
        <n-ellipsis v-if="loadingBar.content">{{ loadingBar.content }}</n-ellipsis>
        <n-progress
          type="line"
          :status="loadingBar.status"
          :percentage="loadingBar.percentage"
          indicator-placement="outside"
          :height="30"
          :processing="loadingBar.status === 'default'"
        />
      </n-grid-item>
      <n-grid-item span="6">
        <n-upload
          class="excel-upload"
          :max="1"
          accept=".xlsm,.xlsx"
          :disabled="busy"
          :custom-request="handleUploadReq"
          @change="handleFileChange"
          @remove="handleFileRemove"
        >
          <n-upload-dragger>
            <n-button type="primary" secondary :disabled="busy || fileList.length >= 1"
              >Choose an Excel workbook</n-button
            >
            <n-p depth="3" style="margin: 8px 0 0 0"
              >Drop an .xlsx or .xlsm file here to map its columns to Jira fields.</n-p
            >
          </n-upload-dragger>
        </n-upload>
      </n-grid-item>
      <n-grid-item v-if="generator.list.length" span="3">
        <n-h4 style="margin-bottom: -10px">Excel Column Names</n-h4>
      </n-grid-item>
      <n-grid-item v-if="generator.list.length" span="3">
        <n-h4 style="margin-bottom: -10px">JIRA Field Names</n-h4>
      </n-grid-item>
      <n-grid-item v-for="mapping in generator.list" :key="mapping.excel" span="6">
        <n-grid cols="6" x-gap="12" y-gap="18">
          <n-grid-item span="3"><n-input :value="mapping.excel" readonly /></n-grid-item>
          <n-grid-item span="3">
            <n-select
              v-model:value="mapping.jira"
              :options="optionsFor(mapping.jira)"
              :disabled="!fieldsReady || busy"
              :loading="fieldLoading"
              placeholder="Select Field"
              :input-props="{ 'aria-label': 'JIRA field for ' + mapping.excel }"
              filterable
              clearable
            />
            <n-text v-if="mapping.jira" depth="3">{{ fieldHint(mapping.jira) }}</n-text>
          </n-grid-item>
        </n-grid>
      </n-grid-item>
    </n-grid>
  </n-card>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import type { UploadCustomRequestOptions, UploadFileInfo } from 'naive-ui'
import { useJiraStore } from '@/features/integrations/jira/stores/jira'
import { useSubtaskProgress } from '@/features/integrations/jira/composables/useSubtaskProgress'
import {
  createWorkbookSubtaskJob,
  fetchSubtaskFields,
  inspectSubtaskWorkbook
} from '@/features/integrations/jira/api/jiraSubtasks'
import type { IJiraField } from '@/features/integrations/jira/models/jira'
import { formatApiError } from '@/shared/api/apiError'
import SubtaskFieldError from '../components/SubtaskFieldError.vue'
import { selectedUploadFile } from '@/shared/utils/uploads'

type ListItem = { excel: string; jira: string | null }
const generator = ref({ url: '', list: [] as ListItem[] })
const fileList = ref<UploadFileInfo[]>([])
const inspecting = ref(false)
const jiraFields = ref<IJiraField[]>([])
const fieldLoading = ref(false)
const fieldError = shallowRef<unknown>()
const loadedReference = ref('')
const loadedIssue = ref('')
const jiraStore = useJiraStore()
const { loadingBar, busy, submit } = useSubtaskProgress('excel_subtask_job')
let inspectionVersion = 0
let fieldVersion = 0
const fieldsReady = computed(
  () =>
    Boolean(loadedIssue.value) &&
    loadedReference.value === generator.value.url.trim() &&
    !fieldLoading.value &&
    jiraStore.isJiraConnected
)
const fieldLoadDisabled = computed(
  () =>
    busy.value || fieldLoading.value || !generator.value.url.trim() || !jiraStore.isJiraConnected
)
const selectedFields = computed(() => new Set(generator.value.list.map((item) => item.jira)))
const requiredFields = computed(() =>
  jiraFields.value.filter(
    (field) =>
      field.id === 'summary' || (field.required && !field.hasDefaultValue && field.id !== 'labels')
  )
)
const missingRequired = computed(() =>
  requiredFields.value.filter((field) => !selectedFields.value.has(field.id))
)
const unsupportedRequired = computed(() =>
  requiredFields.value.filter((field) => field.supported === false)
)
const generateDisabled = computed(
  () =>
    busy.value ||
    inspecting.value ||
    !fieldsReady.value ||
    !generator.value.list.length ||
    !selectedFields.value.has('summary') ||
    Boolean(missingRequired.value.length) ||
    Boolean(unsupportedRequired.value.length)
)

watch(
  [() => generator.value.url.trim(), () => jiraStore.isJiraConnected],
  () => {
    fieldVersion += 1
    fieldLoading.value = false
    fieldError.value = ''
    jiraFields.value = []
    loadedReference.value = ''
    loadedIssue.value = ''
    generator.value.list.forEach((item) => {
      item.jira = null
    })
  },
  { flush: 'sync' }
)
onBeforeUnmount(() => {
  fieldVersion += 1
  inspectionVersion += 1
})

function optionsFor(current: string | null) {
  return jiraFields.value.map((field) => ({
    value: field.id,
    label: `${field.name}${requiredFields.value.some((required) => required.id === field.id) ? ' *' : ''}`,
    disabled:
      field.supported === false || (selectedFields.value.has(field.id) && field.id !== current)
  }))
}

function fieldHint(identifier: string) {
  const field = jiraFields.value.find((field) => field.id === identifier)
  const schema = field?.schema
  if (schema?.type === 'array')
    return `${schema.items} list: separate values with semicolons, or use a JSON array.`
  if (schema?.type === 'date')
    return 'Date: YYYY-MM-DD or DD.MM.YYYY; Excel date cells are supported.'
  if (schema?.type === 'datetime')
    return 'Date and time: use text with a timezone, e.g. 2026-09-22T10:00:00+03:00.'
  if (
    schema?.type === 'option-with-child' ||
    String(schema?.custom || '').endsWith(':cascadingselect')
  )
    return 'Parent/child selection: {"id":"parent-id","child":{"id":"child-id"}}.'
  if (schema?.type === 'boolean') return 'Boolean: true or false.'
  if (field?.allowedValues?.length) return 'Use an available option ID or a unique option name.'
  if (schema?.type === 'user') return 'Use the JIRA username or an available user identifier.'
  return String(schema?.type || '')
}

async function ensureFieldsLoaded() {
  if (!fieldsReady.value) await loadSubtaskFields()
}

async function loadSubtaskFields(): Promise<void> {
  if (fieldLoadDisabled.value) return
  const version = ++fieldVersion
  const reference = generator.value.url.trim()
  fieldLoading.value = true
  fieldError.value = ''
  loadedReference.value = ''
  try {
    const result = await fetchSubtaskFields(reference, true)
    if (version !== fieldVersion) return
    jiraFields.value = result.fields
    loadedReference.value = reference
    loadedIssue.value = result.issue
    const available = new Set(
      result.fields.filter((field) => field.supported !== false).map((field) => field.id)
    )
    generator.value.list.forEach((item) => {
      if (!available.has(item.jira || '')) item.jira = null
    })
    if (!available.has('summary'))
      fieldError.value = 'Summary is unavailable on the JIRA subtask create screen.'
  } catch (error) {
    if (version !== fieldVersion) return
    jiraFields.value = []
    loadedIssue.value = ''
    fieldError.value = error
  } finally {
    if (version === fieldVersion) fieldLoading.value = false
  }
}

function handleFileChange(options: { fileList: UploadFileInfo[] }): void {
  fileList.value = options.fileList
}

function handleFileRemove(): void {
  inspectionVersion += 1
  inspecting.value = false
  fileList.value = []
  generator.value.list = []
}

async function handleUploadReq({
  file,
  onError,
  onFinish
}: UploadCustomRequestOptions): Promise<void> {
  const selectedFile = selectedUploadFile([file])
  if (!selectedFile) return onError()
  const version = ++inspectionVersion
  inspecting.value = true
  generator.value.list = []
  window.$loadingBar.start()
  try {
    const columns = await inspectSubtaskWorkbook(selectedFile)
    if (version !== inspectionVersion) return
    generator.value.list = columns.map((excel) => ({ excel, jira: null }))
    onFinish()
    await ensureFieldsLoaded()
  } catch (error) {
    if (version !== inspectionVersion) return
    onError()
    window.$notification.error({
      title: 'Error',
      description: formatApiError(error),
      duration: 5000
    })
  } finally {
    if (version === inspectionVersion) inspecting.value = false
    window.$loadingBar.finish()
  }
}

async function createSubtasks(): Promise<void> {
  if (generateDisabled.value) return
  const file = selectedUploadFile(fileList.value)
  if (!file) return
  const mapping = generator.value.list
    .filter((item): item is ListItem & { jira: string } => item.jira !== null)
    .map((item) => ({ column: item.excel, field: item.jira }))
  const issue = loadedIssue.value
  await submit(
    (key) => createWorkbookSubtaskJob(issue, file, mapping, key),
    JSON.stringify([issue, mapping]),
    file
  )
}
</script>
<style scoped>
.excel-parent,
.excel-upload {
  max-width: var(--jira-entry-width);
}
@media (max-width: 640px) {
  .excel-actions > .n-button {
    flex: 1;
    min-width: 0;
    min-height: 36px;
    height: auto;
    padding: 6px;
  }
  .excel-actions :deep(.n-button__content) {
    white-space: normal;
    line-height: 1.2;
  }
}
</style>
