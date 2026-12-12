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
        :show-file-list="false"
        :max="1"
        accept=".xlsm,.xlsx"
        :custom-request="handleUploadReq"
      >
        <n-upload-dragger>
          <n-text style="font-size: 16px"> Click or drag a file to this area to upload </n-text>
          <n-p depth="3" style="margin: 8px 0 0 0"> Upload compliance document Excel file </n-p>
        </n-upload-dragger>
      </n-upload>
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
      <n-tab name="automatic" :disabled="busy">Automatic linking</n-tab>
      <n-tab name="manual" :disabled="busy">Manual linking</n-tab>
    </n-tabs>
    <n-alert type="info" :bordered="false">
      Header row {{ source?.header_row }} was detected. Review mappings and validation warnings
      before saving. This preview is protected against concurrent database changes.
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
          :disabled="busy"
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

      <n-data-table
        :columns="mappingColumns"
        :data="preview?.mapped_columns || []"
        class="import-mappings"
        size="small"
      />
      <n-alert v-if="preview?.missing_columns.length" type="error" style="margin-top: 12px">
        Missing required columns: {{ preview.missing_columns.join(', ') }}
      </n-alert>

      <ImportValidationErrors :errors="preview.invalid_documents" style="margin-top: 12px" />
    </template>
    <template #footer>
      <n-space vertical>
        <ImportProgressIndicator v-if="progress" :progress="progress" />
        <n-space justify="end">
          <n-button :disabled="busy" @click="cancelPreview">Cancel</n-button>
          <n-button :loading="validating" :disabled="busy" @click="validateImport"
            >Validate import</n-button
          >
          <n-button
            type="primary"
            :loading="confirmingImport"
            :disabled="!canConfirm"
            @click="confirmImport"
            >Confirm Import</n-button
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
import type { DataTableColumns } from 'naive-ui'
import type { ImportMappingRow } from '@/features/compliance/api/compdocImports'
import { useCompdocImport } from '@/features/compliance/composables/useCompdocImport'
const mappingColumns: DataTableColumns<ImportMappingRow> = [
  { title: 'Excel Column', key: 'source', width: '46%' },
  { title: 'Mapped Model Field', key: 'target' }
]

const props = defineProps<{
  uploadUrl: string
}>()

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
  confirmImport,
  cancelPreview
} = useCompdocImport(() => props.uploadUrl)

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
