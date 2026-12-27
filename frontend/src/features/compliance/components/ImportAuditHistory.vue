<template>
  <n-modal
    v-model:show="show"
    preset="card"
    title="CompDoc import history"
    class="app-modal app-modal--xlarge"
  >
    <n-flex align="center" style="margin-bottom: 16px">
      <n-input
        v-model:value="search"
        clearable
        placeholder="Search filename or importer"
        @keyup.enter="fetchFirstPage"
      />
      <n-select
        v-model:value="selectedStatus"
        clearable
        placeholder="All statuses"
        :options="statusOptions"
      />
      <n-button :loading="loading" @click="fetchFirstPage">Search</n-button>
    </n-flex>
    <n-data-table
      remote
      striped
      :loading="loading"
      :columns="columns"
      :data="audits"
      :pagination="pagination"
      :row-key="(row: ImportAudit) => row.id"
      :scroll-x="1380"
      @update:page="updatePage"
      @update:page-size="updatePageSize"
    />
  </n-modal>
  <ImportAuditDetail v-if="allowed" ref="detail" :project="project" />
</template>

<script setup lang="ts">
import { showErrorMessage } from '@/shared/services/notify'
import { formatTurkishDateTime } from '@/shared/utils/time'
import { computed, h, onBeforeUnmount, watch, ref } from 'vue'
import { useRoute } from 'vue-router'
import { NButton, NTag, type DataTableColumns, type PaginationInfo } from 'naive-ui'
import ImportAuditDetail from '@/features/compliance/components/ImportAuditDetail.vue'
import { formatApiErrorFeedback } from '@/shared/api/apiError'
import {
  listImportAudits,
  type ImportAudit,
  type ImportAuditStatus
} from '@/features/compliance/api/compdocImportAudits'

const props = defineProps<{ allowed: boolean; project: string }>()
const route = useRoute()
const statusOptions = ['processing', 'success', 'partial', 'failed'].map((value) => ({
  label: titleCase(value),
  value
}))
const statusTypes = {
  processing: 'info',
  success: 'success',
  partial: 'warning',
  failed: 'error'
} as const
const show = ref(false)
const loading = ref(false)
const audits = ref<ImportAudit[]>([])
const search = ref('')
const selectedStatus = ref<ImportAuditStatus | null>(null)
const page = ref(1)
const pageSize = ref(12)
const count = ref(0)
const detail = ref<InstanceType<typeof ImportAuditDetail> | null>(null)
const pagination = computed<Partial<PaginationInfo>>(() => ({
  page: page.value,
  pageSize: pageSize.value,
  itemCount: count.value,
  showSizePicker: true,
  pageSizes: [12, 25, 50, 100]
}))
const columns: DataTableColumns<ImportAudit> = [
  {
    title: '',
    key: 'actions',
    width: 90,
    fixed: 'left',
    render: (row) =>
      h(NButton, { size: 'small', onClick: () => detail.value?.open(row.id) }, () => 'Details')
  },
  { title: 'File', key: 'source_filename', width: 240, ellipsis: { tooltip: true } },
  {
    title: 'Importer',
    key: 'imported_by_username',
    width: 160,
    render: (row) => row.imported_by_username || `User ${row.imported_by}`
  },
  {
    title: 'Status',
    key: 'status',
    width: 110,
    render: (row) => h(NTag, { type: statusTypes[row.status] }, () => titleCase(row.status))
  },
  { title: 'Source rows', key: 'total_rows', width: 100 },
  { title: 'Warnings', key: 'warning_count', width: 100, render: (row) => row.warning_count || 0 },
  {
    title: 'Documents created / updated / unchanged',
    key: 'result',
    width: 280,
    render: (row) => `${row.created_count} / ${row.updated_count} / ${row.unchanged_count}`
  },
  { title: 'Rejected groups', key: 'rejected_count', width: 130 },
  { title: 'Started', key: 'started_at', width: 170, render: (row) => formatDate(row.started_at) }
]

let requestSequence = 0
function invalidate() {
  requestSequence++
  audits.value = []
  count.value = 0
  loading.value = false
}
watch(
  show,
  (visible) => {
    if (!visible) invalidate()
  },
  { flush: 'sync' }
)
watch(
  () => [props.project, props.allowed],
  () => {
    invalidate()
    show.value = false
    search.value = ''
    selectedStatus.value = null
  },
  { flush: 'sync' }
)
watch(
  [() => props.project, () => props.allowed, () => route.query.audit, detail],
  openLinkedAudit,
  { flush: 'post' }
)
onBeforeUnmount(invalidate)

function openLinkedAudit(): void {
  const auditId = route.query.audit
  if (props.allowed && typeof auditId === 'string') void detail.value?.open(auditId)
}

function openModal(): void {
  if (!props.allowed) return
  show.value = true
  fetchFirstPage()
}

function fetchFirstPage(): void {
  page.value = 1
  void fetchAudits()
}

async function fetchAudits(): Promise<void> {
  const sequence = ++requestSequence
  loading.value = true
  try {
    const result = await listImportAudits({
      project: props.project,
      page: page.value,
      page_size: pageSize.value,
      search: search.value.trim() || undefined,
      status: selectedStatus.value || undefined
    })
    if (requestSequence !== sequence) return
    audits.value = result.results
    count.value = result.count
  } catch (error) {
    if (requestSequence === sequence) showErrorMessage(formatApiErrorFeedback(error))
  } finally {
    if (requestSequence === sequence) loading.value = false
  }
}

function updatePage(value: number): void {
  page.value = value
  void fetchAudits()
}

function updatePageSize(value: number): void {
  pageSize.value = value
  fetchFirstPage()
}

function formatDate(value: string): string {
  return formatTurkishDateTime(value)
}

function titleCase(value: string): string {
  return value.charAt(0).toUpperCase() + value.slice(1)
}

defineExpose({ openModal })
</script>
