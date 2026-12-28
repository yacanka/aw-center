<template>
  <n-modal
    :show="showModal"
    @update:show="setActive"
    preset="dialog"
    title="Upload Excel"
    :mask-closable="!busy"
    :close-on-esc="!busy"
    :closable="!busy"
    centered
    class="app-modal app-modal--small"
  >
    <div class="modal-content">
      <n-upload
        v-show="!busy"
        :disabled="busy"
        directory-dnd
        ref="uploader"
        :default-upload="false"
        @change="onSelection"
        :max="1"
        accept=".xlsm,.xlsx"
        :custom-request="handleUploadReq"
      >
        <n-upload-dragger>
          <n-text style="font-size: 16px"> Click or drag a workbook here </n-text>
          <n-p depth="3" style="margin: 8px 0 0 0">
            Choose a compliance document workbook. Review changes before importing.
          </n-p>
        </n-upload-dragger>
      </n-upload>
      <n-alert v-if="fileError" type="error">{{ fileError }}</n-alert>
      <n-button
        type="primary"
        v-if="!busy"
        :disabled="!workbook"
        @click="selectedId ? uploader?.submit(selectedId) : replaceWorkbook(workbook)"
        >Upload and review</n-button
      >
      <ImportProgressIndicator :progress="progress" />
    </div>
  </n-modal>

  <n-modal
    :show="showPreviewModal"
    :mask-closable="!busy"
    :close-on-esc="!busy"
    :closable="!busy"
    @update:show="
      (show: boolean) => {
        if (!show) cancelPreview()
      }
    "
    preset="card"
    title="Confirm Excel Import"
    class="app-modal app-modal--large"
  >
    <n-tabs v-model:value="mode" type="line" style="margin-bottom: 16px">
      <n-tab name="automatic" :disabled="busy || !!pendingReceipt">Automatic linking</n-tab>
      <n-tab name="manual" :disabled="busy || !!pendingReceipt">Manual linking</n-tab>
    </n-tabs>
    <n-alert type="info" :bordered="false">
      Header row {{ source?.header_row }} was detected. Review mappings and validation warnings
      before saving. This preview is protected against concurrent database changes. Use one company
      per row. Matching uses the company, full set of panels and document number, or the name if
      there is no number. List all panels for one document in the same cell. Keep the exported
      record ID and version to change panels. Omit the Company column to keep its value on exported
      rows or leave a mapped cell blank to clear it.
    </n-alert>
    <n-alert v-if="previewNotice" type="warning" style="margin-top: 12px">
      {{ previewNotice }}
    </n-alert>
    <div v-if="mode === 'manual'" style="margin-top: 16px">
      <n-p>Link Excel columns to document fields. Only Document Name is required.</n-p>
      <n-form-item v-for="column in source?.source_columns || []" :key="column" :label="column">
        <n-select
          :value="mapping[column] || null"
          :options="fieldOptions(column)"
          :disabled="busy || !!pendingReceipt"
          clearable
          filterable
          placeholder="Do not import"
          @update:value="(value: string | null) => updateMapping(column, value)"
        />
      </n-form-item>
    </div>
    <template v-if="preview">
      <ImportPreviewNotices :preview="preview" />
      <n-alert v-if="preview.unknown_status_rows?.length" type="info" title="Unknown status">
        Rows {{ preview.unknown_status_rows.join(', ') }} will use Unknown, including existing
        documents.
      </n-alert>

      <details v-if="preview.mapped_columns.length">
        <summary>{{ preview.mapped_columns.length }} mapped columns</summary>
        <n-data-table
          :columns="mappingColumns"
          :data="preview?.mapped_columns || []"
          class="import-mappings"
          size="small"
        />
      </details>
      <n-alert v-if="preview?.missing_columns.length" type="error" style="margin-top: 12px">
        Missing required columns: {{ preview.missing_columns.join(', ') }}
      </n-alert>

      <ImportValidationErrors
        :errors="preview.invalid_documents"
        :total="preview.rejected_count"
        style="margin-top: 12px"
      />
      <n-upload
        v-if="!pendingReceipt && (preview.rejected_count || preview.missing_columns.length)"
        :default-upload="false"
        :show-file-list="false"
        :file-list="[]"
        :disabled="busy"
        accept=".xlsm,.xlsx"
        @change="onCorrection"
      >
        <n-button :disabled="busy">{{
          errorText('Choose corrected file', 'Düzeltilmiş dosyayı seç')
        }}</n-button>
      </n-upload>
    </template>
    <template #footer>
      <n-space vertical>
        <ImportProgressIndicator v-if="progress" :progress="progress" />
        <n-space justify="end">
          <n-button :disabled="busy" @click="cancelPreview">Cancel</n-button>
          <n-button
            v-if="pendingReceipt && canViewAudits"
            :disabled="busy"
            @click="emit('history')"
          >
            {{ errorText('Open import history', 'Aktarım geçmişini aç') }}
          </n-button>
          <n-button
            v-if="!pendingReceipt"
            :loading="validating"
            :disabled="busy"
            @click="validateImport"
            >Validate import</n-button
          >
          <n-button
            type="primary"
            :loading="confirmingImport"
            :disabled="!canConfirm"
            @click="confirmImport"
            >{{
              pendingReceipt
                ? errorText('Check import status', 'Aktarım durumunu kontrol et')
                : 'Confirm Import'
            }}</n-button
          >
        </n-space>
      </n-space>
    </template>
  </n-modal>
</template>

<script setup lang="ts">
import ImportPreviewNotices from './ImportPreviewNotices.vue'
import ImportProgressIndicator from './ImportProgressIndicator.vue'
import ImportValidationErrors from './ImportValidationErrors.vue'
import {
  NModal,
  NUpload,
  NButton,
  NDataTable,
  NSpace,
  NAlert,
  NTabs,
  NTab,
  NSelect,
  NFormItem,
  NP
} from 'naive-ui'
import type { DataTableColumns, UploadInst, UploadOnChange } from 'naive-ui'
import { ref, watch } from 'vue'
import { errorText } from '@/shared/api/errorLanguage'
import { useWorkbookSelection } from '@/shared/composables/useWorkbookSelection'
import type { ImportMappingRow } from '@/features/compliance/api/compdocImports'
import { useCompdocImport } from '@/features/compliance/composables/useCompdocImport'
const mappingColumns: DataTableColumns<ImportMappingRow> = [
  { title: 'Excel Column', key: 'source', width: '46%' },
  { title: 'Mapped Model Field', key: 'target' }
]

const props = defineProps<{
  uploadUrl: string
  canViewAudits?: boolean
}>()
const emit = defineEmits<{ history: [] }>()

const {
  mode,
  mapping,
  source,
  validating,
  busy,
  canConfirm,
  validateImport,
  showModal,
  showPreviewModal,
  confirmingImport,
  previewNotice,
  preview,
  progress,
  setActive,
  handleUploadReq,
  pendingReceipt,
  replaceWorkbook,
  confirmImport,
  cancelPreview
} = useCompdocImport(() => props.uploadUrl)

const uploader = ref<UploadInst>()
const selectedId = ref<string>()
const onSelection: UploadOnChange = (event) => {
  selectedId.value = event.fileList[0]?.id
  selectWorkbook(event)
}
const { workbook, fileError, selectWorkbook, resetWorkbook } = useWorkbookSelection()
const onCorrection: UploadOnChange = (event) => {
  if (busy.value || pendingReceipt.value) return
  selectedId.value = undefined
  selectWorkbook(event)
  void replaceWorkbook(workbook.value)
}
watch(showModal, () => {
  if (!showModal.value) resetWorkbook()
  if (showModal.value) uploader.value?.clear()
})

function fieldOptions(column: string) {
  return (source.value?.target_fields || []).map((field) => ({
    label: `${field.label}${field.required ? ' (required)' : ''}`,
    value: field.key,
    disabled: Object.entries(mapping.value).some(
      ([sourceColumn, target]) => sourceColumn !== column && target === field.key
    )
  }))
}

function updateMapping(column: string, value: string | null) {
  const next = { ...mapping.value }
  if (value) next[column] = value
  else delete next[column]
  mapping.value = next
}

defineExpose({
  setActive
})
</script>

<style scoped>
.import-mappings :deep(.n-data-table-td) {
  overflow-wrap: anywhere;
}
</style>
