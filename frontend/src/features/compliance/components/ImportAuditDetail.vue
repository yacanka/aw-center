<template>
  <n-modal
    v-model:show="show"
    preset="card"
    title="Import audit details"
    class="app-modal app-modal--large"
  >
    <n-spin :show="loading">
      <n-descriptions v-if="audit" bordered :column="isNarrow ? 1 : 3" label-placement="top">
        <n-descriptions-item label="File">{{ audit.source_filename }}</n-descriptions-item>
        <n-descriptions-item label="Importer">
          {{ audit.imported_by_username || `User ${audit.imported_by}` }}
        </n-descriptions-item>
        <n-descriptions-item label="Status">{{ titleCase(audit.status) }}</n-descriptions-item>
        <n-descriptions-item label="Source rows">{{ audit.total_rows }}</n-descriptions-item>
        <n-descriptions-item label="Documents">
          {{ audit.created_count }} created · {{ audit.updated_count }} updated ·
          {{ audit.unchanged_count }} unchanged
        </n-descriptions-item>
        <n-descriptions-item label="Rejected groups">{{
          audit.rejected_count
        }}</n-descriptions-item>
        <n-descriptions-item label="Duration">{{
          formatDuration(audit.duration_ms)
        }}</n-descriptions-item>
        <n-descriptions-item label="SHA-256" :span="3">
          <n-text code>{{ audit.source_sha256 }}</n-text>
        </n-descriptions-item>
        <n-descriptions-item label="Request reference" :span="3">
          {{ audit.request_id || '—' }}
        </n-descriptions-item>
      </n-descriptions>
      <n-divider v-if="audit" title-placement="left">Detected mappings</n-divider>
      <n-data-table
        v-if="audit"
        size="small"
        :columns="mappingColumns"
        :data="audit.mapped_columns"
        :pagination="false"
        class="audit-mappings"
      />
      <n-alert v-if="audit?.missing_columns.length" type="error" class="detail-alert">
        Missing columns: {{ audit.missing_columns.join(', ') }}
      </n-alert>
      <n-alert v-if="audit?.unmapped_columns.length" type="warning" class="detail-alert">
        Unmapped columns: {{ audit.unmapped_columns.join(', ') }}
      </n-alert>
      <ImportSkipped v-if="audit" :result="audit" />
      <ImportWarnings v-if="audit" :warnings="audit.warning_summary" :count="audit.warning_count" />
      <n-divider v-if="audit && audit.rejected_count > 0" title-placement="left"
        >Rejected groups · showing {{ audit.error_summary.length }} of
        {{ audit.rejected_count }}</n-divider
      >
      <ImportValidationErrors v-if="audit" :errors="audit.error_summary" />
    </n-spin>
  </n-modal>
</template>

<script setup lang="ts">
import { showErrorMessage } from '@/shared/services/notify'
import { onBeforeUnmount, ref, watch } from 'vue'
import { formatApiErrorFeedback } from '@/shared/api/apiError'
import { useMediaQuery } from '@/shared/composables/mediaQuery'
import ImportSkipped from './ImportSkipped.vue'
import ImportWarnings from './ImportWarnings.vue'
import ImportValidationErrors from './ImportValidationErrors.vue'
import {
  getImportAudit,
  type ImportAuditDetail
} from '@/features/compliance/api/compdocImportAudits'

const props = defineProps<{ project: string }>()
const isNarrow = useMediaQuery('(max-width: 700px)')
const show = ref(false)
const loading = ref(false)
const audit = ref<ImportAuditDetail | null>(null)
const mappingColumns = [
  { title: 'Source column', key: 'source', width: '46%' },
  { title: 'Model field', key: 'target' }
]

let requestSequence = 0
function invalidate() {
  requestSequence++
  loading.value = false
  audit.value = null
}
watch(
  () => props.project,
  () => {
    invalidate()
    show.value = false
  },
  { flush: 'sync' }
)
watch(
  show,
  (visible) => {
    if (!visible) invalidate()
  },
  { flush: 'sync' }
)
onBeforeUnmount(invalidate)

async function open(auditId: string): Promise<void> {
  const sequence = ++requestSequence
  show.value = true
  loading.value = true
  audit.value = null
  try {
    const result = await getImportAudit(props.project, auditId)
    if (sequence === requestSequence) audit.value = result
  } catch (error) {
    if (sequence === requestSequence) showErrorMessage(formatApiErrorFeedback(error))
  } finally {
    if (sequence === requestSequence) loading.value = false
  }
}

function formatDuration(duration: number | null): string {
  return duration === null ? '—' : `${duration.toLocaleString()} ms`
}

function titleCase(value: string): string {
  return value.charAt(0).toUpperCase() + value.slice(1)
}

defineExpose({ open })
</script>

<style scoped>
.audit-mappings :deep(.n-data-table-td) {
  overflow-wrap: anywhere;
}
.detail-alert {
  margin-top: 12px;
}
</style>
