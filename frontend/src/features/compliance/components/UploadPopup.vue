<template>
  <n-modal
    :show="showModal"
    @update:show="setActive"
    preset="card"
    :title="errorText('Upload Excel', 'Excel’den içe aktar')"
    :mask-closable="!busy"
    :close-on-esc="!busy"
    :closable="!busy"
    class="app-modal"
  >
    <n-space vertical size="large">
      <TransferSteps kind="excel" :current="1" />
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
          <n-text strong>{{
            errorText('Click or drag a workbook here', 'Dosyayı buraya sürükleyin veya seçin')
          }}</n-text>
          <n-p depth="3" style="margin: 8px 0 0">{{
            errorText('.xlsx or .xlsm', '.xlsx veya .xlsm')
          }}</n-p>
        </n-upload-dragger>
      </n-upload>
      <n-alert v-if="fileError" type="error">{{ fileError }}</n-alert>
      <ImportProgressIndicator :progress="progress" />
      <n-space justify="space-between">
        <n-button :disabled="busy" @click="setActive(false)">{{
          errorText('Cancel', 'Vazgeç')
        }}</n-button>
        <n-button
          type="primary"
          :loading="busy"
          :disabled="!workbook || busy"
          @click="selectedId ? uploader?.submit(selectedId) : replaceWorkbook(workbook)"
          >{{ errorText('Upload and review', 'Yükle ve incele') }}</n-button
        >
      </n-space>
    </n-space>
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
    :title="
      errorText(reviewing ? 'Confirm Excel Import' : 'Map Excel columns', 'Excel’den içe aktar')
    "
    class="app-modal app-modal--large"
    :content-style="{ overflowY: 'auto' }"
    :segmented="{ footer: true }"
  >
    <n-space vertical size="large">
      <TransferSteps kind="excel" :current="reviewing ? 3 : 2" :source="workbookTitle" />
      <n-alert v-if="previewNotice" type="warning">{{ previewNotice }}</n-alert>
      <template v-if="!reviewing && source">
        <n-tabs v-model:value="mode" type="line">
          <n-tab name="automatic" :disabled="busy">{{
            errorText('Automatic linking', 'Otomatik')
          }}</n-tab>
          <n-tab name="manual" :disabled="busy">{{
            errorText('Manual linking', 'Elle eşleştir')
          }}</n-tab>
        </n-tabs>
        <ImportFieldMapping
          :mapping="mode === 'automatic' ? automatic : mapping"
          :fields="source.target_fields || []"
          :columns="source.source_columns || []"
          :disabled="busy"
          @update:mapping="editMapping"
        />
        <n-alert v-if="preview?.missing_columns.length" type="error">
          {{
            errorText('Missing required columns: ', 'Eksik zorunlu sütunlar: ') +
            preview.missing_columns.join(', ')
          }}
        </n-alert>
      </template>
      <template v-if="reviewing && preview">
        <ImportPreviewNotices :preview="preview" />
        <ImportValidationErrors
          :errors="preview.invalid_documents"
          :total="preview.rejected_count"
        />
        <details v-if="preview.mapped_columns.length">
          <summary>
            {{ preview.mapped_columns.length }} {{ errorText('mapped columns', 'eşleşen sütun') }}
          </summary>
          <n-data-table
            :columns="mappingColumns"
            :data="preview.mapped_columns"
            class="import-mappings"
            size="small"
          />
        </details>
        <n-button v-if="!pendingReceipt" size="small" :disabled="busy" @click="validateImport">
          {{ errorText('Refresh preview', 'Önizlemeyi yenile') }}
        </n-button>
      </template>
      <n-upload
        v-if="
          !pendingReceipt &&
          ((reviewing && preview?.rejected_count) || preview?.missing_columns.length)
        "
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
      <details>
        <summary>
          {{ errorText('How documents are matched', 'Belgeler nasıl eşleştirilir?') }}
        </summary>
        <n-p depth="3">{{
          errorText(
            'This preview is protected against concurrent database changes. Use one company per row. Matching uses the company, all panels in one cell and the document number or, if missing, its name. Keep exported IDs and versions to move panels. Omit Company to keep its value or leave a mapped cell blank to clear it.',
            'Önizleme eşzamanlı değişikliklere karşı korunur. Her satırda tek şirket, aynı hücrede tüm paneller yer alır. Eşleştirmede şirket, panel kümesi ve belge numarası, numara yoksa belge adı kullanılır. Panel değişikliği için kayıt kimliğini ve sürümü koruyun. Şirket sütununu çıkarırsanız değer korunur, eşleşen hücreyi boş bırakırsanız temizlenir.'
          )
        }}</n-p>
      </details>
    </n-space>
    <template #footer>
      <ImportProgressIndicator :progress="progress" />
      <n-flex justify="space-between" size="small">
        <n-button :disabled="busy" @click="cancelPreview">{{
          errorText('Cancel', 'Vazgeç')
        }}</n-button>
        <n-flex justify="end" size="small">
          <n-button
            v-if="pendingReceipt && canViewAudits"
            :disabled="busy"
            @click="emit('history')"
            >{{ errorText('Open import history', 'Aktarım geçmişini aç') }}</n-button
          >
          <template v-if="!pendingReceipt">
            <n-button v-if="reviewing" :disabled="busy" @click="editing = true">{{
              errorText('Back to mapping', 'Eşleştirmeye dön')
            }}</n-button>
            <n-button v-else :disabled="busy" @click="replaceWorkbook(null)">{{
              errorText('Back to file', 'Dosyaya dön')
            }}</n-button>
            <n-button
              v-if="!reviewing"
              type="primary"
              :loading="validating"
              :disabled="busy || missingRequired"
              @click="review"
              >{{ errorText('Validate import', 'Doğrula ve önizle') }}</n-button
            >
          </template>
          <n-button
            v-if="reviewing && preview"
            type="primary"
            :loading="confirmingImport"
            :disabled="!canConfirm"
            @click="confirmImport"
          >
            {{
              pendingReceipt
                ? errorText('Check import status', 'Aktarım durumunu kontrol et')
                : errorText(
                    'Confirm Import',
                    preview.created_count + preview.updated_count + ' belgeyi içe aktar'
                  )
            }}
          </n-button>
        </n-flex>
      </n-flex>
    </template>
  </n-modal>
</template>

<script setup lang="ts">
import ImportPreviewNotices from './ImportPreviewNotices.vue'
import ImportProgressIndicator from './ImportProgressIndicator.vue'
import ImportValidationErrors from './ImportValidationErrors.vue'
import ImportFieldMapping from './ImportFieldMapping.vue'
import TransferSteps from './TransferSteps.vue'
import type { DataTableColumns, UploadInst, UploadOnChange } from 'naive-ui'
import { computed, ref, watch } from 'vue'
import { errorText } from '@/shared/api/errorLanguage'
import { useWorkbookSelection } from '@/shared/composables/useWorkbookSelection'
import type { ImportMappingRow } from '@/features/compliance/api/compdocImports'
import { useCompdocImport } from '@/features/compliance/composables/useCompdocImport'
const mappingColumns: DataTableColumns<ImportMappingRow> = [
  {
    title: errorText('Compliance Docs field', 'Compliance Docs alanı'),
    key: 'target',
    width: '52%'
  },
  { title: errorText('Excel column', 'Excel sütunu'), key: 'source' }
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
  pendingFile,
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

const editing = ref(false)
const reviewing = computed(
  () => !editing.value && !!preview.value && !preview.value.missing_columns.length
)
const automatic = computed(() =>
  Object.fromEntries((source.value?.mapped_columns || []).map((row) => [row.source, row.target]))
)
const workbookTitle = computed(() =>
  [
    pendingFile.value?.name,
    source.value?.header_row
      ? errorText('Header row ', 'Başlık satırı ') + source.value.header_row
      : ''
  ]
    .filter(Boolean)
    .join(' · ')
)
const missingRequired = computed(() => {
  const selected = new Set(
    Object.values(mode.value === 'automatic' ? automatic.value : mapping.value)
  )
  return source.value?.target_fields?.some((field) => field.required && !selected.has(field.key))
})

watch(source, (value) => {
  editing.value = Boolean(value?.target_fields?.length)
})

function editMapping(links: Record<string, string>) {
  mode.value = 'manual'
  mapping.value = links
}

async function review() {
  if (busy.value || pendingReceipt.value) return
  if (!preview.value) await validateImport()
  if (preview.value) editing.value = false
}

defineExpose({ setActive })
</script>
<style scoped>
.import-mappings :deep(.n-data-table-td) {
  overflow-wrap: anywhere;
}
</style>
