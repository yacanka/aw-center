<template>
  <n-flex justify="center">
    <n-card :title="t('Cover Page Creator from Excel')" class="app-page-container">
      <template v-if="canEditRules" #header-extra>
        <n-button tertiary aria-haspopup="dialog" @click="showSettings = true">
          <template #icon><Settings24Regular aria-hidden="true" /></template>
          {{ t('Cover settings') }}
        </n-button>
      </template>
      <n-space vertical size="large">
        <n-alert type="info" :bordered="false">
          {{
            t(
              'The workbook is checked before queueing. The output is private and remains available for the retention period.'
            )
          }}
          <template v-if="session.getUser.dashboard_only !== true">
            {{ t('You can also download it from Job Center.') }}
          </template>
        </n-alert>
        <details>
          <summary>{{ t('Required columns') }} ({{ requiredColumns.length }})</summary>
          <n-p>{{ requiredColumns.join(', ') }}</n-p>
        </details>
        <n-upload
          ref="picker"
          :max="1"
          :file-list="[]"
          :show-file-list="false"
          :default-upload="false"
          accept=".xlsm,.xlsx"
          :disabled="busy"
          @change="onWorkbook"
        >
          <n-upload-dragger>
            <n-flex vertical align="center">
              <n-text v-if="selectedFile" strong>{{ selectedFile.name }}</n-text>
              <n-button text :disabled="busy">{{
                selectedFile ? t('Change file') : t('Click or drag a workbook here')
              }}</n-button>
            </n-flex>
            <n-p depth="3" role="status">{{
              inspecting
                ? t('Checking required columns…')
                : checked
                  ? t(
                      'All required columns found. Click or drop another file to replace this workbook.'
                    )
                  : t('Required columns are inspected without retaining this preview.')
            }}</n-p>
          </n-upload-dragger>
        </n-upload>
        <RecoveryAlert
          v-if="fileError || missingColumns.length"
          :message="
            fileError ||
            errorText(
              `Add these columns to the first row of the workbook: ${missingColumns.join(', ')}.`,
              `Dosyanın ilk satırına şu başlıkları ekleyin: ${missingColumns.join(', ')}.`
            )
          "
          :action-label="replaceLabel"
          :busy="busy"
          @action="picker?.openOpenFileDialog()"
        />
        <n-alert v-if="partial" type="warning" role="alert">
          {{
            errorText(
              `${partial.created_count} cover pages created. ${partial.skipped_count} rows skipped. The ZIP contains only completed pages.`,
              `${partial.created_count} kapak oluşturuldu. ${partial.skipped_count} satır atlandı. ZIP yalnızca tamamlanan kapakları içeriyor.`
            )
          }}
          <details v-if="partial.skipped_rows?.length">
            <summary>
              {{ errorText('Show rows with errors', 'Hatalı satırları göster') }} ({{
                partial.skipped_rows.length
              }}/{{ partial.skipped_count }})
            </summary>
            <ul>
              <li v-for="item in partial.skipped_rows" :key="item.row">
                {{ errorText(`Row ${item.row} needs`, `${item.row}. satırda eksik bilgi`) }}
                {{ item.missing.join(', ') }}
              </li>
            </ul>
          </details>
          <n-button :disabled="busy" @click="picker?.openOpenFileDialog()">
            {{ replaceLabel }}
          </n-button>
        </n-alert>
        <n-button
          v-else-if="
            job?.status === 'failed' && job.error_code.startsWith('COVER_PAGE_') && !replaced
          "
          :disabled="busy"
          @click="picker?.openOpenFileDialog()"
          >{{ replaceLabel }}</n-button
        >
        <n-button
          type="primary"
          :loading="queueing"
          :disabled="!checked || busy || !!partial"
          @click="queueCoverPages"
        >
          {{ t('Create and download') }}
        </n-button>
        <n-alert v-if="errorMessage" type="error" closable @close="errorMessage = ''">
          <ErrorMessage :message="errorMessage" />
        </n-alert>
        <PageJobStatus
          :job="job"
          :cancelling="cancelling"
          :downloading="downloading"
          :hide-job-center="session.getUser.dashboard_only"
          @cancel="cancel"
          @download="download"
          @open="openJobCenter"
        />
      </n-space>
    </n-card>
  </n-flex>
  <ProjectSettingsEditor
    v-if="canEditRules && showSettings"
    @close="showSettings = false"
    @saved="settingsSaved"
  />
</template>

<script setup lang="ts">
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { computed, defineAsyncComponent, onBeforeUnmount, ref } from 'vue'
import { Settings24Regular } from '@vicons/fluent'
import type { UploadInst, UploadOnChange } from 'naive-ui'
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import { errorText } from '@/shared/api/errorLanguage'
import PageJobStatus from '@/features/jobs/components/PageJobStatus.vue'
import { usePageJob } from '@/features/jobs/composables/usePageJob'
import { inspectExcelColumns } from '@/features/tools/api/excelTools'
import { createCoverPageJob } from '@/features/jobs/api/jobs'
import { useSessionStore } from '@/features/session/stores/session'
import { formatApiErrorFeedback } from '@/shared/api/apiError'
import { useWorkbookSelection } from '@/shared/composables/useWorkbookSelection'

const t = useInterfaceText()

const session = useSessionStore()
const canEditRules = computed(() => session.getUser.is_superuser && !session.getUser.dashboard_only)
const showSettings = ref(false)
const ProjectSettingsEditor = defineAsyncComponent(
  () => import('@/features/projects/components/ProjectSettingsEditor.vue')
)

function settingsSaved(message: string) {
  showSettings.value = false
  window.$message.success(message)
}

const requiredColumns = [
  'Cover Page Number',
  'Cover Page Issue',
  'ATA Chapter',
  'Disciplines',
  'Technical Document Name',
  'CAT',
  'Requirements',
  'MoC',
  'Technical Document Number',
  'Technical Document Issue',
  'AS Name',
  'CVE Name'
]
const { workbook: selectedFile, fileError, selectWorkbook } = useWorkbookSelection()
const picker = ref<UploadInst>()
const replaceLabel = computed(() => errorText('Choose corrected file', 'Düzeltilmiş dosyayı seç'))
const replaced = ref(false)
const missingColumns = ref<string[]>([])
const inspecting = ref(false)
const checked = ref(false)
const queueing = ref(false)
let disposed = false
onBeforeUnmount(() => {
  disposed = true
})
const {
  active,
  cancel,
  cancelling,
  download,
  downloading,
  errorMessage,
  job,
  openJobCenter,
  setJob
} = usePageJob('cover_page_job', { downloadOnSuccess: true })
const busy = computed(() => inspecting.value || queueing.value || active.value)
const partial = computed(() => {
  const summary = job.value?.result_summary
  return !replaced.value &&
    job.value?.status === 'succeeded' &&
    summary?.type === 'cover_pages' &&
    summary.skipped_count
    ? summary
    : null
})

const onWorkbook: UploadOnChange = async (event) => {
  if (busy.value) return
  checked.value = false
  missingColumns.value = []
  replaced.value = true
  errorMessage.value = ''
  selectWorkbook(event)
  const file = selectedFile.value
  if (!file) return
  inspecting.value = true
  try {
    const columns = await inspectExcelColumns(file)
    if (disposed || file !== selectedFile.value) return
    const detected = new Set(columns.map((column) => column.trim().toLowerCase()))
    missingColumns.value = requiredColumns.filter((column) => !detected.has(column.toLowerCase()))
    checked.value = !missingColumns.value.length
  } catch (error) {
    if (!disposed) errorMessage.value = formatApiErrorFeedback(error)
  } finally {
    inspecting.value = false
  }
}

async function queueCoverPages(): Promise<void> {
  const file = selectedFile.value
  if (!file || !checked.value || busy.value || partial.value) return
  queueing.value = true
  errorMessage.value = ''
  try {
    setJob(await createCoverPageJob(file))
    replaced.value = false
  } catch (error) {
    if (!disposed) errorMessage.value = formatApiErrorFeedback(error)
  } finally {
    queueing.value = false
  }
}
</script>
