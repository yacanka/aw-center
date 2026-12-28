<template>
  <n-card title="JIRA Subtask Generator from Excel">
    <n-grid cols="6" x-gap="12" y-gap="18">
      <n-grid-item span="6">
        <n-form-item
          class="excel-parent"
          label="Parent issue URL"
          @input="pasted"
          :label-props="{ for: 'excel-parent' }"
          :show-feedback="false"
        >
          <n-input
            v-model:value="generator.url"
            @keydown.enter.prevent="retry"
            :input-props="{ id: 'excel-parent' }"
            placeholder="https://jira.example.com/browse/TEST-1"
            :disabled="busy"
        /></n-form-item>
      </n-grid-item>
      <n-grid-item span="6">
        <n-flex class="excel-actions">
          <n-button
            v-if="generator.url.trim() && !invalidUrl && !fieldsReady && !fieldError"
            :loading="fieldLoading"
            :disabled="busy"
            @click="retry"
            >Look up parent</n-button
          >
          <n-button
            v-if="!fileList.length || generator.list.length"
            :type="fieldsReady ? 'primary' : 'default'"
            :disabled="generateDisabled"
            @click="createSubtasks"
          >
            Create subtasks{{ fieldsReady ? ' for ' + loadedIssue : '' }}
          </n-button>
          <n-button
            v-else
            type="primary"
            :loading="inspecting"
            :disabled="busy || !!fileError"
            @click="inspect"
            >Analyse workbook</n-button
          >
        </n-flex>
        <RecoveryAlert
          v-if="recovery"
          :data-attention-job="recovery.jobId"
          :message="recovery.message"
          :code="recovery.code"
          :action-label="recovery.actionLabel"
          :secondary-label="recovery.secondaryLabel"
          :busy="busy || inspecting"
          @action="recovery.action()"
          @secondary="openJobCenter"
        />
        <RecoveryAlert
          v-if="fileError || workbookProblem"
          :title="workbookFeedback?.detail"
          :message="workbookFeedback?.hint || fileError"
          :code="workbookProblem ? 'JIRA_WORKBOOK_ROWS_INVALID' : undefined"
          :action-label="
            workbookProblem && !showIssues
              ? errorText('Show affected rows', 'Hatalı satırları göster')
              : replaceLabel
          "
          :secondary-label="workbookProblem && !showIssues ? replaceLabel : undefined"
          :busy="busy || inspecting"
          @action="
            workbookProblem && !showIssues ? (showIssues = true) : replacement?.openOpenFileDialog()
          "
          @secondary="replacement?.openOpenFileDialog()"
        />
        <n-upload
          v-if="fileError || workbookProblem"
          ref="replacement"
          style="display: none"
          :file-list="[]"
          :show-file-list="false"
          :max="1"
          accept=".xlsm,.xlsx"
          :default-upload="false"
          @change="replaceFile"
        />
        <div v-if="showIssues && workbookProblem" ref="issueList" tabindex="-1">
          <n-text v-if="workbookProblem.issues.length === 20">{{
            errorText('Showing the first 20 affected cells.', 'İlk 20 sorunlu hücre gösteriliyor.')
          }}</n-text>
          <ul>
            <li
              v-for="issue in workbookProblem.issues"
              :key="JSON.stringify([issue.row, issue.column])"
            >
              {{ errorText(`Row ${issue.row}`, `${issue.row}. satır`) }} · {{ issue.column }} ·
              {{
                issue.reason === 'required'
                  ? errorText('Required value missing', 'Zorunlu bilgi eksik')
                  : errorText('Check the value', 'Değeri kontrol edin')
              }}
            </li>
          </ul>
        </div>
      </n-grid-item>
      <n-grid-item span="6">
        <n-text v-if="invalidUrl" type="warning" role="status">{{
          errorText(
            'Enter a full JIRA issue URL, such as https://jira.example.com/browse/TEST-1.',
            'JIRA görevinin tam bağlantısını girin. Örnek https://jira.example.com/browse/TEST-1.'
          )
        }}</n-text>
        <n-text v-else-if="fieldLoading" role="status">Loading fields…</n-text>
        <SubtaskFieldError v-else-if="fieldError" :error="fieldError" @retry="retry" />
        <n-text v-else-if="fieldsReady" role="status">
          {{ loadedIssue }}: {{ jiraFields.length }} subtask fields loaded. Required fields are
          marked *.
        </n-text>
        <n-text v-else depth="3">Paste the parent issue URL or type it and press Enter.</n-text>
        <n-p v-if="unsupportedRequired.length" style="margin-bottom: 0">
          <n-text type="error"
            >{{ errorText('Unsupported required fields:', 'Desteklenmeyen zorunlu alanlar:') }}
            {{ unsupportedRequired.map((field) => field.name).join(', ') }}.</n-text
          >
        </n-p>
        <n-p v-else-if="missingRequired.length && generator.list.length" style="margin-bottom: 0">
          <n-text type="warning"
            >{{ errorText('Map required fields:', 'Şu zorunlu alanları eşleştirin:') }}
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
          :file-list="fileList"
          :max="1"
          accept=".xlsm,.xlsx"
          :disabled="busy || inspecting"
          :default-upload="false"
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
      <n-grid-item v-if="automaticCount" span="6">
        <n-flex align="center">
          <n-text role="status"
            >{{ automaticCount }} matched automatically ·
            {{ generator.list.filter((item) => !item.jira).length }} unmapped</n-text
          >
          <n-button size="small" :aria-expanded="showAll" @click="showAll = !showAll">{{
            showAll ? 'Hide matched columns' : 'Show all mappings'
          }}</n-button>
        </n-flex>
      </n-grid-item>
      <n-grid-item v-if="visibleMappings.length" span="3">
        <n-h4 style="margin-bottom: -10px">Excel Column Names</n-h4>
      </n-grid-item>
      <n-grid-item v-if="visibleMappings.length" span="3">
        <n-h4 style="margin-bottom: -10px">JIRA Field Names</n-h4>
      </n-grid-item>
      <n-grid-item v-for="mapping in visibleMappings" :key="mapping.excel" span="6">
        <n-grid cols="6" x-gap="12" y-gap="18">
          <n-grid-item span="3"><n-input :value="mapping.excel" readonly /></n-grid-item>
          <n-grid-item span="3">
            <n-select
              :value="mapping.jira"
              @update:value="(value: string | null) => setField(mapping, value)"
              :options="optionsFor(mapping.jira)"
              :disabled="!fieldsReady || busy"
              :loading="fieldLoading"
              placeholder="Select Field"
              :input-props="{ 'aria-label': 'JIRA field for ' + mapping.excel }"
              filterable
              clearable
            />
            <n-button
              v-if="!mapping.jira && mapping.suggestion && !selectedFields.has(mapping.suggestion)"
              text
              type="primary"
              :disabled="!fieldsReady || busy"
              @click="setField(mapping, mapping.suggestion)"
              >Use {{ jiraFields.find((f) => f.id === mapping.suggestion)?.name }}</n-button
            >
            <n-text v-if="mapping.jira" depth="3">{{ fieldHint(mapping.jira) }}</n-text>
          </n-grid-item>
        </n-grid>
      </n-grid-item>
    </n-grid>
  </n-card>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { errorText } from '@/shared/api/errorLanguage'
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import { workbookSummary } from '../models/workbookIssues'
import { matchFields } from '@/shared/utils/matchFields'
import type { UploadFileInfo, UploadInst } from 'naive-ui'
import { useSubtaskFields } from '../composables/useSubtaskFields'
import { useSubtaskProgress } from '@/features/integrations/jira/composables/useSubtaskProgress'
import {
  createWorkbookSubtaskJob,
  inspectSubtaskWorkbook
} from '@/features/integrations/jira/api/jiraSubtasks'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import SubtaskFieldError from '../components/SubtaskFieldError.vue'
import { selectedUploadFile } from '@/shared/utils/uploads'

type ListItem = { excel: string; jira: string | null; automatic?: boolean; suggestion?: string }
const generator = ref({ url: '', list: [] as ListItem[] })
const fileList = ref<UploadFileInfo[]>([])
const inspecting = ref(false)
const fileError = ref<ErrorFeedback>('')
const replacement = ref<UploadInst>()
const replaceLabel = computed(() => errorText('Upload corrected file', 'Düzeltilmiş dosyayı yükle'))
const issueList = ref<HTMLElement>()
const showIssues = ref(false)
watch(issueList, (list) => list?.focus())
const showAll = ref(false)
const automaticCount = computed(() => generator.value.list.filter((item) => item.automatic).length)
const visibleMappings = computed(() =>
  generator.value.list.filter((item) => showAll.value || !item.automatic)
)
const {
  fields: jiraFields,
  fieldLoading,
  fieldError,
  loadedIssue,
  fieldsReady,
  invalidUrl,
  pasted,
  retry
} = useSubtaskFields(() => generator.value.url, true)
const { loadingBar, busy, submit, workbookProblem, recovery, openJobCenter } =
  useSubtaskProgress('excel_subtask_job')
const workbookFeedback = computed(
  () => workbookProblem.value && workbookSummary(workbookProblem.value)
)
watch([loadedIssue, () => generator.value.list.map((item) => item.jira)], () => {
  workbookProblem.value = undefined
})
watch(workbookProblem, () => {
  showIssues.value = false
})
let inspectionVersion = 0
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
    Boolean(workbookProblem.value) ||
    inspecting.value ||
    !fieldsReady.value ||
    !generator.value.list.length ||
    !selectedFields.value.has('summary') ||
    Boolean(missingRequired.value.length) ||
    Boolean(unsupportedRequired.value.length)
)

function setField(item: ListItem, value: string | null) {
  item.jira = value
  item.automatic = false
}

watch(
  [() => generator.value.list, jiraFields],
  ([items, fields]) => {
    showAll.value = false
    const matches = matchFields(
      items.map((item) => item.excel),
      fields
        .filter((field) => field.supported !== false)
        .map((field) => ({ value: field.id, label: field.name }))
    )
    items.forEach((item, index) => {
      item.jira = matches[index].value ?? null
      item.automatic = !!item.jira
      item.suggestion = matches[index].suggestion
    })
  },
  { flush: 'sync' }
)
onBeforeUnmount(() => {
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

function handleFileChange(options: { fileList: UploadFileInfo[] }): void {
  handleFileRemove()
  fileList.value = options.fileList
  const file = selectedUploadFile(fileList.value, false)
  if (file && (!file.size || !/\.xls[mx]$/i.test(file.name)))
    fileError.value = errorText(
      'Choose a non-empty .xlsx or .xlsm workbook.',
      'Boş olmayan bir .xlsx veya .xlsm dosyası seçin.'
    )
}

function replaceFile(options: { fileList: UploadFileInfo[] }) {
  if (!options.fileList.length || inspecting.value || busy.value) return
  handleFileChange(options)
  if (!fileError.value) void inspect()
}

function handleFileRemove(): void {
  inspectionVersion += 1
  inspecting.value = false
  fileError.value = ''
  workbookProblem.value = undefined
  fileList.value = []
  generator.value.list = []
}

async function inspect(): Promise<void> {
  const selectedFile = selectedUploadFile(fileList.value)
  if (!selectedFile || busy.value || inspecting.value || fileError.value) return
  const version = ++inspectionVersion
  inspecting.value = true
  generator.value.list = []
  window.$loadingBar.start()
  try {
    const columns = await inspectSubtaskWorkbook(selectedFile)
    if (version !== inspectionVersion) return
    generator.value.list = columns.map((excel) => ({ excel, jira: null }))
    if (!columns.length)
      fileError.value = errorText(
        'The workbook has no usable columns.',
        'İlk sayfadaki sütun başlıklarını kontrol edin.'
      )
  } catch (error) {
    if (version !== inspectionVersion) return
    fileError.value = formatApiErrorFeedback(error)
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
.excel-actions + .n-alert {
  margin-block-start: 12px;
}
.excel-parent,
.excel-upload {
  max-width: var(--jira-entry-width);
}
@media (max-width: 640px) {
  .excel-actions > .n-button {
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
