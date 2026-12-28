<template>
  <n-modal
    v-model:show="showUpload"
    :closable="!loading"
    :close-on-esc="!loading"
    :mask-closable="!loading"
    preset="dialog"
    title="Import Panels from Excel"
    centered
    class="app-modal app-modal--small"
  >
    <n-upload
      ref="picker"
      :file-list="[]"
      :show-file-list="false"
      directory-dnd
      :default-upload="false"
      :disabled="loading"
      :max="1"
      accept=".xlsm,.xlsx"
      @change="selectWorkbook"
    >
      <n-upload-dragger>
        <n-text style="font-size: 16px">{{
          pendingFile?.name || 'Click or drag a workbook here'
        }}</n-text>
        <n-p depth="3" style="margin: 8px 0 0">
          Only Panel and ATA Chapter columns are imported. One panel may contain multiple ATA values
          separated by commas, semicolons, or new lines.
        </n-p>
      </n-upload-dragger>
    </n-upload>
    <RecoveryAlert
      v-if="fileError || loadError"
      :message="fileError || loadError"
      :action-label="replaceLabel"
      :busy="loading"
      @action="picker?.openOpenFileDialog()"
    />
    <n-button
      type="primary"
      :disabled="!pendingFile || loading"
      :loading="loading"
      @click="pendingFile && loadPreview(pendingFile)"
      >Upload and review</n-button
    >
  </n-modal>

  <n-modal
    v-model:show="showPreview"
    :closable="!confirming"
    :close-on-esc="!confirming"
    :mask-closable="!confirming"
    preset="card"
    title="Confirm Panel Import"
    class="app-modal app-modal--large"
  >
    <n-alert type="info" :bordered="false">
      Header row {{ preview?.header_row }} was detected. Rows with the same panel name share a
      panel.
    </n-alert>
    <n-alert v-if="previewNotice" type="warning" style="margin-top: 12px">
      {{ previewNotice }}
    </n-alert>
    <n-space style="margin: 12px 0">
      <n-tag type="success">Create: {{ preview?.created_count ?? 0 }}</n-tag>
      <n-tag type="warning">Update: {{ preview?.updated_count ?? 0 }}</n-tag>
      <n-tag>Unchanged: {{ preview?.unchanged_count ?? 0 }}</n-tag>
      <n-tag :type="preview?.rejected_count ? 'error' : 'default'">
        Reject: {{ preview?.rejected_count ?? 0 }}
      </n-tag>
    </n-space>

    <n-data-table
      :columns="mappingColumns"
      :data="preview?.mapped_columns ?? []"
      :scroll-x="520"
      size="small"
    />
    <n-alert v-if="preview?.unmapped_columns.length" type="warning" style="margin-top: 12px">
      Ignored columns: {{ preview.unmapped_columns.join(', ') }}
    </n-alert>
    <details v-if="invalidRows.length" :open="invalidRows.length <= 3">
      <summary>
        {{ errorText('Show rows with errors', 'Hatalı satırları göster') }} ({{
          invalidRows.length
        }}/{{ preview?.rejected_count }})
      </summary>
      <n-data-table :columns="validationColumns" :data="invalidRows" :scroll-x="520" size="small" />
    </details>
    <n-upload
      v-if="invalidRows.length"
      :default-upload="false"
      :show-file-list="false"
      :file-list="[]"
      :disabled="confirming || loading"
      accept=".xlsm,.xlsx"
      @change="replaceWorkbook"
    >
      <n-button :disabled="loading || confirming">{{ replaceLabel }}</n-button>
    </n-upload>

    <template #footer>
      <n-space justify="end">
        <n-button :disabled="confirming" @click="cancelPreview">Cancel</n-button>
        <n-button
          type="primary"
          :loading="confirming"
          :disabled="
            !preview?.confirmation_token ||
            loading ||
            !(preview.created_count || preview.updated_count)
          "
          @click="confirmImport"
        >
          Confirm Import
        </n-button>
      </n-space>
    </template>
  </n-modal>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { DataTableColumns, UploadInst, UploadOnChange } from 'naive-ui'
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import { errorText } from '@/shared/api/errorLanguage'
import type { ErrorFeedback } from '@/shared/api/apiError'
import { useWorkbookSelection } from '@/shared/composables/useWorkbookSelection'
import {
  confirmPanelImport,
  previewPanelImport,
  type InvalidPanelImportRow,
  type PanelImportMapping,
  type PanelImportPreview
} from '@/features/organization/api/organizationPanelImports'
import { useOrganizationController } from '@/features/organization/composables/organizationController'
import { formatApiErrorFeedback, getApiErrorCode } from '@/shared/api/apiError'

type ValidationRow = InvalidPanelImportRow & { error_text: string }

const REFRESHABLE_CODES = new Set(['PANEL_IMPORT_VERSION_CONFLICT', 'PANEL_IMPORT_PREVIEW_EXPIRED'])
const store = useOrganizationController()
const showUpload = ref(false)
const showPreview = ref(false)
const confirming = ref(false)
const previewNotice = ref('')
const { workbook: pendingFile, fileError, selectWorkbook, resetWorkbook } = useWorkbookSelection()
const loading = ref(false)
const preview = ref<PanelImportPreview | null>(null)
const picker = ref<UploadInst>()
const replaceLabel = computed(() => errorText('Choose corrected file', 'Düzeltilmiş dosyayı seç'))
const loadError = ref<ErrorFeedback>('')
watch(
  pendingFile,
  () => {
    loadError.value = ''
  },
  { flush: 'sync' }
)
const replaceWorkbook: UploadOnChange = (event) => {
  if (confirming.value || loading.value) return
  reset()
  selectWorkbook(event)
  showUpload.value = true
  if (pendingFile.value) void loadPreview(pendingFile.value)
}
const mappingColumns: DataTableColumns<PanelImportMapping> = [
  { title: 'Excel Column', key: 'source', minWidth: 240 },
  { title: 'Mapped Field', key: 'target', minWidth: 240 }
]
const validationColumns: DataTableColumns<ValidationRow> = [
  { title: 'Row', key: 'row', width: 80 },
  { title: 'Validation Error', key: 'error_text', minWidth: 400 }
]
const invalidRows = computed<ValidationRow[]>(() =>
  (preview.value?.invalid_panels ?? []).map((row) => ({
    ...row,
    error_text: Object.entries(row.fields)
      .map(([field, value]) => `${field}: ${String(value)}`)
      .join('\n')
  }))
)

function openModal(): void {
  reset()
  showUpload.value = true
}

async function loadPreview(file: File, refreshed = false): Promise<void> {
  if (!store.project || loading.value) return
  preview.value = null
  loadError.value = ''
  loading.value = true
  const project = store.project
  window.$loadingBar.start()
  try {
    const result = await previewPanelImport(project, file)
    if (store.project !== project || file !== pendingFile.value) return
    preview.value = result
    previewNotice.value = refreshed
      ? 'Panel records changed after review. The preview was refreshed; review it again.'
      : ''
    showUpload.value = false
    showPreview.value = true
    window.$loadingBar.finish()
  } catch (error: unknown) {
    if (store.project !== project || file !== pendingFile.value) return
    showError(error)
  } finally {
    loading.value = false
  }
}

async function confirmImport(): Promise<void> {
  if (
    confirming.value ||
    loading.value ||
    !pendingFile.value ||
    !preview.value?.confirmation_token ||
    !store.project
  )
    return
  confirming.value = true
  window.$loadingBar.start()
  try {
    const result = await confirmPanelImport(
      store.project,
      pendingFile.value,
      preview.value.confirmation_token
    )
    reset()
    window.$loadingBar.finish()
    window.$notification[result.rejected_count ? 'warning' : 'success']({
      title: 'Panel import completed',
      description: `${result.created_count} created, ${result.updated_count} updated, ${result.rejected_count} rejected.`,
      duration: 4000
    })
    await store.fetchPanels()
  } catch (error: unknown) {
    if (!pendingFile.value) return
    if (pendingFile.value && REFRESHABLE_CODES.has(getApiErrorCode(error) ?? '')) {
      await loadPreview(pendingFile.value, true)
    } else {
      showError(error)
    }
  } finally {
    confirming.value = false
  }
}

function cancelPreview(): void {
  reset()
}

function reset(): void {
  showUpload.value = false
  showPreview.value = false
  resetWorkbook()
  preview.value = null
  previewNotice.value = ''
  loadError.value = ''
}

function showError(error: unknown): void {
  window.$loadingBar.error()
  preview.value = null
  showPreview.value = false
  showUpload.value = true
  loadError.value = formatApiErrorFeedback(error)
}

defineExpose({ openModal })
</script>
