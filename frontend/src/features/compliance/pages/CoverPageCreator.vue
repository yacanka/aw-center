<template>
  <n-flex justify="center">
    <n-card title="Cover Page Creator from Excel" class="app-page-container">
      <n-space vertical size="large">
        <n-alert type="info" :bordered="false">
          The workbook is checked before queueing. The output is private and remains available for
          the retention period.
          <template v-if="session.getUser.dashboard_only !== true">
            You can also download it from Job Center.
          </template>
        </n-alert>
        <details>
          <summary>Required columns ({{ requiredColumns.length }})</summary>
          <n-p>{{ requiredColumns.join(', ') }}</n-p>
        </details>
        <n-upload
          ref="picker"
          :max="1"
          :file-list="[]"
          :show-file-list="false"
          :default-upload="false"
          accept=".xlsm,.xlsx"
          :disabled="queueing || active"
          @change="selectWorkbook"
        >
          <n-upload-dragger>
            <n-text style="font-size: 16px">{{
              selectedFile?.name || 'Click or drag a workbook here'
            }}</n-text>
            <n-p depth="3">Required columns are inspected without retaining this preview.</n-p>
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
          :busy="queueing || active"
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
          <n-button :disabled="queueing || active" @click="picker?.openOpenFileDialog()">
            {{ replaceLabel }}
          </n-button>
        </n-alert>
        <n-button
          v-else-if="
            job?.status === 'failed' && job.error_code.startsWith('COVER_PAGE_') && !replaced
          "
          :disabled="queueing"
          @click="picker?.openOpenFileDialog()"
          >{{ replaceLabel }}</n-button
        >
        <n-button
          type="primary"
          :loading="queueing"
          :disabled="!selectedFile || missingColumns.length > 0 || queueing || active || !!partial"
          @click="queueCoverPages"
        >
          Check, create and download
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
</template>

<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import type { UploadInst } from 'naive-ui'
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import { errorText } from '@/shared/api/errorLanguage'
import PageJobStatus from '@/features/jobs/components/PageJobStatus.vue'
import { usePageJob } from '@/features/jobs/composables/usePageJob'
import { inspectExcelColumns } from '@/features/tools/api/excelTools'
import { createCoverPageJob } from '@/features/jobs/api/jobs'
import { useSessionStore } from '@/features/session/stores/session'
import { formatApiErrorFeedback } from '@/shared/api/apiError'
import { useWorkbookSelection } from '@/shared/composables/useWorkbookSelection'

const session = useSessionStore()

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
const queueing = ref(false)
let disposed = false
onBeforeUnmount(() => {
  disposed = true
})
watch(selectedFile, () => {
  missingColumns.value = []
  replaced.value = true
  errorMessage.value = ''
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
const partial = computed(() => {
  const summary = job.value?.result_summary
  return !replaced.value &&
    job.value?.status === 'succeeded' &&
    summary?.type === 'cover_pages' &&
    summary.skipped_count
    ? summary
    : null
})

async function queueCoverPages(): Promise<void> {
  const file = selectedFile.value
  if (!file || missingColumns.value.length || queueing.value || active.value) return
  queueing.value = true
  errorMessage.value = ''
  try {
    const columns = await inspectExcelColumns(file)
    if (disposed || file !== selectedFile.value) return
    const detected = new Set(columns.map((column) => column.trim().toLowerCase()))
    missingColumns.value = requiredColumns.filter((column) => !detected.has(column.toLowerCase()))
    if (missingColumns.value.length || active.value || partial.value) return
    setJob(await createCoverPageJob(file))
    replaced.value = false
  } catch (error) {
    if (!disposed) errorMessage.value = formatApiErrorFeedback(error)
  } finally {
    queueing.value = false
  }
}
</script>
