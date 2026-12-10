<script setup lang="ts">
import { ref, watch, onBeforeUnmount } from 'vue'
import { formatApiError, getApiErrorCode } from '@/shared/api/apiError'
import { formatTurkishDateTime } from '@/shared/utils/time'
import {
  fetchNumberingOptions,
  listOpenAllocations,
  resumeCoverPageAllocation,
  type OpenAllocation
} from '../api/compdocNumbering'
import NumaratorConnectionPrompt from './NumaratorConnectionPrompt.vue'

const props = defineProps<{ project: string }>()
const open = ref(false)
const status = ref<string | null>(null)
const statuses = ['requested', 'allocated', 'use_pending', 'reconciliation_required'].map(
  (value) => ({ value, label: value.replaceAll('_', ' ') })
)
const page = ref(1)
const count = ref(0)
const rows = ref<OpenAllocation[]>([])
const loading = ref(false)
const resuming = ref(false)
const connectionRequired = ref(false)
let sequence = 0
onBeforeUnmount(() => {
  sequence++
})
async function load() {
  const request = ++sequence
  rows.value = []
  loading.value = true
  try {
    const data = await listOpenAllocations(props.project, page.value, status.value)
    if (request === sequence) {
      rows.value = data.results
      count.value = data.count
    }
  } catch (error) {
    if (request === sequence) window.$message.error(formatApiError(error))
  } finally {
    if (request === sequence) loading.value = false
  }
}
watch(
  status,
  () => {
    page.value = 1
  },
  { flush: 'sync' }
)
watch([open, status, page], () => {
  if (open.value) void load()
  else {
    sequence++
    connectionRequired.value = false
  }
})
async function refreshConnection() {
  try {
    const options = await fetchNumberingOptions(props.project)
    connectionRequired.value = options.configured === true && !options.available
  } catch (error) {
    window.$message.error(formatApiError(error))
  }
}

async function resume(row: OpenAllocation) {
  if (resuming.value) return
  resuming.value = true
  const request = sequence
  try {
    await resumeCoverPageAllocation(props.project, row)
  } catch (error) {
    if (request === sequence) {
      if (getApiErrorCode(error) === 'INTEGRATION_CONNECTION_REQUIRED') {
        connectionRequired.value = true
      }
      window.$message.error(formatApiError(error))
    }
  } finally {
    resuming.value = false
    if (request === sequence) await load()
  }
}

function openModal() {
  open.value = true
}

defineExpose({ openModal })
</script>
<template>
  <n-modal
    v-model:show="open"
    preset="card"
    title="Unfinished number allocations"
    class="app-modal app-modal--large"
  >
    <n-space vertical>
      <NumaratorConnectionPrompt v-if="connectionRequired" @refresh="refreshConnection" />
      <n-flex
        ><n-select
          v-model:value="status"
          clearable
          :options="statuses"
          placeholder="All unfinished statuses"
        /><n-button size="small" @click="load">Refresh</n-button></n-flex
      >
      <n-spin :show="loading">
        <n-list v-if="rows.length"
          ><n-list-item v-for="row in rows" :key="row.id">
            <n-thing
              :title="row.document_name || row.number || row.id"
              :description="formatTurkishDateTime(row.updated_at)"
            >
              {{ row.status.replaceAll('_', ' ') }} · {{ row.job_status || 'No queued job' }}
              <n-button
                size="small"
                :disabled="
                  resuming ||
                  ['queued', 'running', 'cancel_requested'].includes(row.job_status || '')
                "
                @click="resume(row)"
                >Resume</n-button
              >
            </n-thing>
          </n-list-item></n-list
        >
        <n-empty v-else-if="!loading" description="No unfinished allocations in this scope." />
      </n-spin>
      <n-pagination v-if="count > 20" v-model:page="page" :item-count="count" :page-size="20" />
    </n-space>
  </n-modal>
</template>
