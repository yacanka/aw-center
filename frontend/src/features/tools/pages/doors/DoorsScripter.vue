<template>
  <n-flex class="app-page-container">
    <n-card title="DXL Generator">
      <n-grid responsive="self" item-responsive cols="12" x-gap="12" y-gap="18">
        <n-grid-item span="12">
          <n-form-item label="Mode">
            <n-select
              v-model:value="mode"
              :options="modeOptions"
              aria-label="Script mode"
              :input-props="{ 'aria-describedby': 'script-mode-help' }"
            />
          </n-form-item>
          <n-alert type="info" :bordered="false">
            <span id="script-mode-help" aria-live="polite">{{ modeHelp }}</span>
          </n-alert>
        </n-grid-item>
        <n-grid-item span="12">
          <n-form-item label="DOORS Module Path (optional)">
            <n-flex align="center" style="width: 100%" :wrap="true">
              <n-input
                v-model:value="modulePath"
                :disabled="attributesLoaded || attributesLoading"
                :input-props="{ 'aria-label': 'DOORS module path' }"
                placeholder="/Project/Module"
                style="flex: 1; min-width: min(220px, 100%)"
              />
              <n-button
                :loading="attributesLoading"
                :disabled="
                  attributesLoading || generating || (!attributesLoaded && !modulePath.trim())
                "
                @click="toggleAttributes"
              >
                {{ attributesLoaded ? 'Unload Attributes' : 'Load Attributes' }}
              </n-button>
            </n-flex>
          </n-form-item>
          <n-alert v-if="attributeError" type="error" :bordered="false"
            ><ErrorMessage :message="attributeError"
          /></n-alert>
          <PageJobStatus
            :job="attributeJob"
            :cancelling="attributeCancelling"
            :downloading="attributeDownloading"
            @cancel="cancelAttributes"
            @download="downloadAttributes"
            @open="openAttributeJob"
          />
        </n-grid-item>
        <n-grid-item span="12">
          <n-upload
            ref="upload"
            :max="1"
            accept=".xlsm,.xlsx"
            :default-upload="false"
            :disabled="reading || generating"
            @change="handleFileChange"
          >
            <n-upload-dragger>
              <n-text>Click or drag an Excel file (.xlsx, .xlsm)</n-text>
            </n-upload-dragger>
          </n-upload>
          <n-alert v-if="fileError" type="error" role="alert">{{
            errorText(fileError, 'Boş olmayan bir .xlsx veya .xlsm dosyası seçin.')
          }}</n-alert>
          <n-button
            v-else-if="workbook && !columns.length"
            type="primary"
            :loading="reading"
            @click="inspectWorkbook"
          >
            Upload and read columns
          </n-button>
          <n-text v-if="columns.length && attributesLoaded" role="status">
            {{ matchedCount }} of {{ columns.length }} columns mapped. Check the matches and select
            your unique attributes.
          </n-text>
        </n-grid-item>

        <n-grid-item span="0:12 700:3" v-if="columns.length">
          <n-h4 style="margin-bottom: -10px"> Excel Column Names </n-h4>
        </n-grid-item>
        <n-grid-item span="0:12 700:4" v-if="columns.length">
          <n-h4 style="margin-bottom: -10px"> DOORS Column Names </n-h4>
        </n-grid-item>
        <n-grid-item span="0:12 700:2" v-if="columns.length">
          <n-h4 style="margin-bottom: -10px"> Unique Attribute </n-h4>
        </n-grid-item>
        <n-grid-item span="0:12 700:3" v-if="columns.length">
          <n-h4 style="margin-bottom: -10px"> Match Mode </n-h4>
        </n-grid-item>

        <n-grid-item span="12" v-for="(column, index) in columns" :key="index">
          <n-grid responsive="self" item-responsive cols="12" x-gap="12" y-gap="18">
            <n-grid-item span="0:12 700:3">
              <n-input
                v-model:value="column.excel"
                :input-props="{ 'aria-label': `Excel column ${column.excel}` }"
                readonly
              />
            </n-grid-item>
            <n-grid-item span="0:12 700:4">
              <n-input
                v-if="!attributesLoaded"
                :ref="
                  (control: unknown) => {
                    fields[index] = control as InputInst | null
                  }
                "
                :value="column.doors"
                @update:value="setAttribute(column, $event)"
                :input-props="{ 'aria-label': `DOORS attribute for ${column.excel}` }"
              />
              <n-select
                v-else
                :ref="
                  (control: unknown) => {
                    fields[index] = control as SelectInst | null
                  }
                "
                :value="column.doors"
                @update:value="setAttribute(column, $event)"
                :options="attributeOptions"
                filterable
                clearable
                :input-props="{ 'aria-label': `DOORS attribute for ${column.excel}` }"
                :aria-label="`DOORS attribute for ${column.excel}`"
              />
              <n-button
                v-if="column.suggestion && !column.doors && attributesLoaded"
                text
                type="primary"
                @click="setAttribute(column, column.suggestion)"
              >
                Use {{ column.suggestion }}
              </n-button>
            </n-grid-item>
            <n-grid-item span="0:12 700:2">
              <n-switch
                v-model:value="column.search"
                :aria-label="`Unique Attribute for ${column.excel}`"
              />
            </n-grid-item>
            <n-grid-item span="0:12 700:3">
              <n-select
                v-if="column.search"
                v-model:value="column.match_mode"
                :options="matchModeOptions"
                :input-props="{ 'aria-label': `Match mode for ${column.excel}` }"
                :aria-label="`Match mode for ${column.excel}`"
              />
            </n-grid-item>
          </n-grid>
        </n-grid-item>
        <n-grid-item span="12" v-if="scriptError">
          <RecoveryAlert
            :message="scriptError"
            :code="scriptCode"
            :busy="generating || reading"
            :action-label="
              mappingIndex >= 0
                ? errorText('Fix mapping', 'Eşlemeyi düzelt')
                : workbookIssue
                  ? errorText('Choose corrected workbook', 'Düzeltilmiş dosyayı seç')
                  : undefined
            "
            @action="fixScriptInput"
          />
        </n-grid-item>
        <n-grid-item span="12" v-if="columns.length">
          <n-flex justify="center">
            <n-button
              type="success"
              ghost
              :loading="generating"
              :disabled="generating || attributesLoading"
              @click="createScript"
              >Generate</n-button
            >
          </n-flex>
        </n-grid-item>
      </n-grid>
    </n-card>
  </n-flex>

  <n-modal
    v-model:show="modal.show"
    preset="card"
    title="Generated DXL"
    transform-origin="center"
    class="app-modal app-modal--large"
  >
    <template #header-extra>
      {{ modal.rowCount }} rows · {{ modal.mappingCount }} mappings
    </template>
    <n-scrollbar style="max-height: 500px; white-space: pre-wrap">
      {{ modal.content }}
    </n-scrollbar>
    <template #action>
      <n-flex justify="center">
        <n-button type="info" @click="copyToClipboard">Copy</n-button>
      </n-flex>
    </template>
  </n-modal>
</template>

<script setup lang="ts">
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import { errorText } from '@/shared/api/errorLanguage'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { computed, ref, watch } from 'vue'
import {
  createDoorsScript,
  getExcelColumns,
  type DoorsScriptMode,
  type DoorsScriptMatchMode
} from '@/features/tools/api/doorsScript'
import type { UploadFileInfo, UploadInst, SelectInst, InputInst } from 'naive-ui'
import { matchFields } from '@/shared/utils/matchFields'
import { useLatestRequest } from '@/shared/composables/useLatestRequest'
import { useWorkbookSelection } from '@/shared/composables/useWorkbookSelection'
import { formatApiErrorFeedback, getApiErrorCode, type ErrorFeedback } from '@/shared/api/apiError'
import PageJobStatus from '@/features/jobs/components/PageJobStatus.vue'
import { useDoorsScriptAttributes } from '@/features/tools/composables/useDoorsScriptAttributes'

type OptionItem = {
  excel: string
  doors: string | null
  search: boolean
  match_mode: DoorsScriptMatchMode
  edited?: boolean
  suggestion?: string
}

const columns = ref<OptionItem[]>([])
const fields: (InputInst | SelectInst | null)[] = []
const upload = ref<UploadInst>()
const scriptError = ref<ErrorFeedback>('')
const scriptCode = ref('')
const mappingIndex = ref(-1)
const workbookIssue = computed(
  () =>
    scriptCode.value.startsWith('DOORS_WORKBOOK_') || scriptCode.value === 'DOORS_SCRIPT_SIZE_LIMIT'
)
const matchedCount = computed(() => columns.value.filter((column) => column.doors?.trim()).length)
const { workbook, fileError, selectWorkbook } = useWorkbookSelection()
const reading = ref(false)
const inspection = useLatestRequest()
const mode = ref<DoorsScriptMode>('update')
const generation = useLatestRequest()
watch(
  [columns, mode, workbook],
  () => {
    generation.invalidate()
    generating.value = false
    scriptError.value = ''
    mappingIndex.value = -1
  },
  { deep: true, flush: 'sync' }
)
const uniqueColumns = computed(() => columns.value.filter((column) => column.search))
const modeHelp = computed(() => {
  if (mode.value === 'update') {
    return 'Select at least one Unique Attribute. Updates every matching object and skips rows with no match.'
  }
  if (uniqueColumns.value.length) {
    return 'Creates objects for new rows. Skips rows that match all selected Unique Attributes or leave any of them blank.'
  }
  return 'Creates one object per non-empty mapped row, including duplicates. Select a Unique Attribute to skip duplicates.'
})
const generating = ref(false)
const {
  modulePath,
  names: attributeNames,
  options: attributeOptions,
  loaded: attributesLoaded,
  loading: attributesLoading,
  error: attributeError,
  load: loadAttributes,
  unload: unloadAttributes,
  monitor: {
    job: attributeJob,
    cancelling: attributeCancelling,
    downloading: attributeDownloading,
    cancel: cancelAttributes,
    download: downloadAttributes,
    openJobCenter: openAttributeJob
  }
} = useDoorsScriptAttributes()

function setAttribute(column: OptionItem, value: string | null) {
  column.doors = value
  column.edited = true
  column.suggestion = undefined
}

function matchAttributes() {
  if (!attributesLoaded.value || !columns.value.length) return
  const matches = matchFields(
    columns.value.map((column) => column.excel),
    attributeOptions.value
  )
  const assigned = new Set(columns.value.map((column) => column.doors?.trim()).filter(Boolean))
  columns.value.forEach((column, index) => {
    if (column.edited || column.doors) return
    const { value, suggestion } = matches[index]
    column.suggestion = suggestion
    if (!value || assigned.has(value)) return
    if (['object number', 'absolute number'].includes(value.toLowerCase())) {
      if (mode.value === 'update') column.suggestion = value
      return
    }
    column.doors = value
    assigned.add(value)
  })
}

watch(attributeNames, (names) => {
  if (!names.length) return
  const validNames = new Set(names)
  const cleared: string[] = []
  for (const column of columns.value) {
    const name = column.doors?.trim() || ''
    if (name && !validNames.has(name)) {
      column.doors = ''
      cleared.push(column.excel)
    } else column.doors = name
  }
  matchAttributes()
  if (cleared.length)
    window.$message.warning(
      `Select a module attribute again for Excel columns: ${cleared.join(', ')}.`
    )
})

function toggleAttributes() {
  if (attributesLoaded.value) unloadAttributes()
  else void loadAttributes()
}
const modeOptions = [
  { label: 'Update Existing Objects', value: 'update' },
  { label: 'Create New Objects', value: 'create' }
]
const matchModeOptions = [
  { label: 'Exact match', value: 'exact' },
  { label: 'Contains', value: 'contains' }
]

const modal = ref({
  show: false,
  content: '',
  rowCount: 0,
  mappingCount: 0
})

function handleFileChange(options: { fileList: UploadFileInfo[] }) {
  inspection.invalidate()
  reading.value = false
  selectWorkbook(options)
  columns.value = []
}

function fixScriptInput() {
  if (mappingIndex.value >= 0) {
    fields[mappingIndex.value]?.focus?.()
    return
  }
  if (!workbookIssue.value) return
  upload.value?.clear()
  handleFileChange({ fileList: [] })
  upload.value?.openOpenFileDialog()
}

function scriptFailure(error: unknown) {
  scriptCode.value = getApiErrorCode(error) ?? ''
  const { row, column, mapping } =
    (
      error as {
        response?: { data?: { errors?: { row?: number; column?: number; mapping?: number } } }
      } | null
    )?.response?.data?.errors ?? {}
  if (
    scriptCode.value === 'DOORS_SCRIPT_MAPPING_INVALID' &&
    mapping &&
    Number.isSafeInteger(mapping) &&
    mapping > 0
  ) {
    const item = columns.value.filter((entry) => entry.doors?.trim())[mapping - 1]
    if (item) {
      mappingIndex.value = columns.value.indexOf(item)
      scriptError.value = errorText(
        `Mapping ${mapping} has no matching Excel header. Check this column or choose the corrected workbook.`,
        `${mapping}. eşleme için Excel başlığı bulunamadı. Bu sütunu kontrol edin veya düzeltilmiş dosyayı seçin.`
      )
      return
    }
  }
  if (workbookIssue.value && row && Number.isSafeInteger(row) && row > 0 && row <= 10001) {
    const hasColumn = column && Number.isSafeInteger(column) && column > 0 && column <= 1000
    const location = hasColumn
      ? errorText(`Row ${row}, column ${column}`, `${row}. satır, ${column}. sütun`)
      : errorText(`Row ${row}`, `${row}. satır`)
    const guidance =
      scriptCode.value === 'DOORS_WORKBOOK_HEADERS_INVALID'
        ? errorText('Rename the duplicate header.', 'Yinelenen başlığı değiştirin.')
        : scriptCode.value === 'DOORS_WORKBOOK_CELL_LIMIT'
          ? errorText(
              'Shorten this cell to 32,767 characters or fewer.',
              'Bu hücreyi en fazla 32.767 karaktere kısaltın.'
            )
          : errorText(
              'Split the workbook into smaller files.',
              'Çalışma kitabını daha küçük dosyalara bölün.'
            )
    scriptError.value = location + ' · ' + guidance
    return
  }
  scriptError.value = formatApiErrorFeedback(error)
}

function createScript() {
  if (generating.value || attributesLoading.value) return
  const selectedFile = workbook.value
  if (!selectedFile) return
  if (mode.value === 'update' && !uniqueColumns.value.length) {
    window.$message.error(
      errorText('Select at least one Unique Attribute.', 'En az bir benzersiz öznitelik seçin.')
    )
    return
  }
  if (uniqueColumns.value.some((item) => !item.doors?.trim())) {
    fields[columns.value.findIndex((item) => item.search && !item.doors?.trim())]?.focus?.()
    window.$message.error(
      errorText(
        'Enter a DOORS attribute name for every selected Unique Attribute.',
        'Seçtiğiniz her benzersiz öznitelik için DOORS öznitelik adını girin.'
      )
    )
    return
  }
  const filtered = columns.value
    .filter((item) => item.doors?.trim())
    .map(({ excel, doors, search, match_mode }) => ({
      excel,
      doors: doors!.trim(),
      search,
      match_mode
    }))
  if (!filtered.length) {
    fields[0]?.focus?.()
    window.$message.error(
      errorText(
        'Map at least one Excel column to a DOORS attribute.',
        'En az bir Excel sütununu DOORS özniteliğiyle eşleştirin.'
      )
    )
    return
  }
  if (
    filtered.some(
      (item) =>
        ['object number', 'absolute number'].includes(item.doors.toLowerCase()) &&
        (mode.value === 'create' || !item.search)
    )
  ) {
    window.$message.error(
      errorText(
        'Object Number and Absolute Number are read-only; use them only as Unique Attributes in update mode.',
        'Object Number ve Absolute Number salt okunur. Bunları güncelleme modunda benzersiz öznitelik olarak seçin.'
      )
    )
    return
  }
  const formData = new FormData()
  formData.append('file', selectedFile)
  formData.append('json', JSON.stringify(filtered))
  formData.append('mode', mode.value)
  generating.value = true
  scriptError.value = ''
  const current = generation.begin()
  createDoorsScript(formData)
    .then((result) => {
      if (!current()) return
      modal.value.content = result.script
      modal.value.rowCount = result.row_count
      modal.value.mappingCount = result.mapping_count
      modal.value.show = true
      window.$message.success('Script created successfully.')
    })
    .catch((error: unknown) => {
      if (current()) scriptFailure(error)
    })
    .finally(() => {
      if (current()) generating.value = false
    })
}

async function inspectWorkbook() {
  if (reading.value || fileError.value || columns.value.length) return
  const selectedFile = workbook.value
  if (!selectedFile) return
  const current = inspection.begin()
  reading.value = true
  scriptError.value = ''
  const formData = new FormData()
  formData.append('file', selectedFile)
  try {
    const excelColumns = await getExcelColumns(formData)
    if (!current()) return
    if (!excelColumns.length) {
      scriptCode.value = 'DOORS_WORKBOOK_EMPTY'
      scriptError.value = errorText(
        'The workbook has no columns to map. Add headers to the first row.',
        'Eşlenecek sütun bulunamadı. İlk satıra sütun başlıkları ekleyin.'
      )
      return
    }
    columns.value = excelColumns.map((excel) => ({
      excel,
      doors: '',
      search: false,
      match_mode: 'exact'
    }))
    matchAttributes()
  } catch (error) {
    if (current()) scriptFailure(error)
  } finally {
    if (current()) reading.value = false
  }
}

async function copyToClipboard() {
  try {
    await navigator.clipboard.writeText(modal.value.content)
    window.$message.success('Script Copied')
  } catch {
    window.$message.error(
      errorText(
        'Clipboard unavailable. Select the generated DXL and copy it with Ctrl+C.',
        'Pano kullanılamıyor. Oluşturulan DXL metnini seçip Ctrl+C ile kopyalayın.'
      )
    )
  }
}
</script>
