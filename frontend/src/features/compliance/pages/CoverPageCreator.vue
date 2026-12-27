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
        <n-alert v-if="fileError" type="error">{{ fileError }}</n-alert>
        <n-upload
          :max="1"
          :default-upload="false"
          accept=".xlsm,.xlsx"
          :disabled="queueing || active"
          @change="selectWorkbook"
        >
          <n-upload-dragger>
            <n-text style="font-size: 16px">Click or drag a workbook here</n-text>
            <n-p depth="3">Required columns are inspected without retaining this preview.</n-p>
          </n-upload-dragger>
        </n-upload>
        <n-alert v-if="missingColumns.length" type="error">
          Missing columns: {{ missingColumns.join(', ') }}
        </n-alert>
        <n-button
          type="primary"
          :loading="queueing"
          :disabled="!selectedFile || missingColumns.length > 0 || queueing || active"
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
import { onBeforeUnmount, ref, watch } from 'vue'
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
const missingColumns = ref<string[]>([])
const queueing = ref(false)
let disposed = false
onBeforeUnmount(() => {
  disposed = true
})
watch(selectedFile, () => {
  missingColumns.value = []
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
    if (missingColumns.value.length || active.value) return
    setJob(await createCoverPageJob(file))
  } catch (error) {
    if (!disposed) errorMessage.value = formatApiErrorFeedback(error)
  } finally {
    queueing.value = false
  }
}
</script>
