<script setup lang="ts">
import { showErrorMessage } from '@/shared/services/notify'
import { errorText } from '@/shared/api/errorLanguage'
import { ref, watch } from 'vue'
import { isActiveJobStatus } from '@/features/jobs/api/jobs'
import { useLatestRequest } from '@/shared/composables/useLatestRequest'
import { formatApiErrorFeedback, getApiErrorCode } from '@/shared/api/apiError'
import { formatTurkishDateTime } from '@/shared/utils/time'
import { withCompany } from '../api/compdocWorkspace'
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
const reads = useLatestRequest()
const actions = useLatestRequest()

async function load() {
  if (!open.value || reads.isDisposed()) return
  const isCurrent = reads.begin()
  rows.value = []
  loading.value = true
  try {
    const data = await listOpenAllocations(props.project, page.value, status.value)
    if (isCurrent()) {
      rows.value = data.results
      count.value = data.count
    }
  } catch (error) {
    if (isCurrent()) showErrorMessage(formatApiErrorFeedback(error))
  } finally {
    if (isCurrent()) loading.value = false
  }
}
watch(
  [status, () => props.project],
  () => {
    page.value = 1
  },
  { flush: 'sync' }
)
watch([open, () => props.project], () => {
  actions.invalidate()
  resuming.value = false
  connectionRequired.value = false
  count.value = 0
  if (open.value) return
  reads.invalidate()
  rows.value = []
  loading.value = false
})
watch([open, status, page, () => props.project], () => {
  if (open.value) void load()
})

async function refreshConnection() {
  const isCurrent = actions.capture()
  try {
    const options = await fetchNumberingOptions(props.project)
    if (isCurrent()) connectionRequired.value = options.configured === true && !options.available
  } catch (error) {
    if (isCurrent()) showErrorMessage(formatApiErrorFeedback(error))
  }
}

async function resume(row: OpenAllocation) {
  if (
    !open.value ||
    row.can_resume === false ||
    resuming.value ||
    isActiveJobStatus(row.job_status ?? undefined)
  )
    return
  resuming.value = true
  const isCurrent = actions.begin()
  const sameList = reads.capture()
  try {
    await resumeCoverPageAllocation(props.project, row)
  } catch (error) {
    if (isCurrent() && sameList()) {
      if (getApiErrorCode(error) === 'INTEGRATION_CONNECTION_REQUIRED') {
        connectionRequired.value = true
      }
      showErrorMessage(formatApiErrorFeedback(error))
    }
  } finally {
    if (isCurrent()) {
      resuming.value = false
      if (sameList()) await load()
    }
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
      <NumaratorConnectionPrompt required v-if="connectionRequired" @refresh="refreshConnection" />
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
              :title="withCompany(row.document_name || row.number || row.id, row.company)"
              :description="formatTurkishDateTime(row.updated_at)"
            >
              {{ row.status.replaceAll('_', ' ') }} · {{ row.job_status || 'No queued job' }}
              <p v-if="row.job_status === 'reconciliation_required'">
                {{
                  errorText(
                    'Check the existing number request before continuing.',
                    'Devam etmeden önce mevcut numara talebini kontrol edin.'
                  )
                }}
              </p>
              <p v-if="row.can_resume === false">
                {{
                  errorText(
                    'Only the requester can resume.',
                    'Yalnızca talep sahibi devam edebilir.'
                  )
                }}
              </p>
              <n-button
                v-else
                size="small"
                :disabled="resuming || isActiveJobStatus(row.job_status ?? undefined)"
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
