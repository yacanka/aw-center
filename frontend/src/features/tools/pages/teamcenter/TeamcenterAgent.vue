<template>
  <n-space vertical size="large">
    <n-card title="Teamcenter Integration">
      <n-space vertical>
        <n-alert :type="status?.configured ? 'success' : 'warning'" :bordered="false">
          {{ statusMessage }}
        </n-alert>
        <n-descriptions v-if="status" :column="isNarrow ? 1 : 3" bordered>
          <n-descriptions-item label="Authentication">{{ status.auth_mode }}</n-descriptions-item>
          <n-descriptions-item label="Service root">{{ status.service_root }}</n-descriptions-item>
          <n-descriptions-item label="TLS verification">
            {{ status.tls_verification_enabled ? 'Enabled' : 'Disabled' }}
          </n-descriptions-item>
        </n-descriptions>
        <n-button
          type="primary"
          :loading="isProbing"
          :disabled="!status?.configured"
          @click="verifyConnection"
        >
          Verify connection
        </n-button>
        <n-text v-if="version" strong>Teamcenter server version {{ version }}</n-text>
      </n-space>
    </n-card>

    <n-card title="Read Operations">
      <n-tabs type="line">
        <n-tab-pane name="search" tab="Search" display-directive="show">
          <TeamcenterExplorer :disabled="!status?.configured" />
        </n-tab-pane>
        <n-tab-pane name="item" tab="Item revision">
          <n-form @submit.prevent="resolveItem">
            <n-form-item label="Item ID">
              <n-input v-model:value="itemId" :maxlength="128" placeholder="Item or part number" />
            </n-form-item>
            <n-form-item label="Revision">
              <n-input
                v-model:value="revisionId"
                :maxlength="128"
                placeholder="Leave blank for the latest revision"
              />
            </n-form-item>
            <n-button
              attr-type="submit"
              :disabled="!status?.configured || !itemId.trim()"
              :loading="itemLoading"
            >
              Find revision
            </n-button>
          </n-form>
          <n-code v-if="item" :code="formatJson(item)" language="json" word-wrap />
        </n-tab-pane>
        <n-tab-pane name="queries" tab="Saved Queries">
          <n-space vertical>
            <n-button
              :disabled="!status?.configured"
              :loading="isLoadingQueries"
              @click="loadSavedQueries"
            >
              Load saved queries
            </n-button>
            <n-form @submit.prevent="runQuery">
              <n-form-item label="Saved query UID">
                <n-input
                  v-model:value="queryUid"
                  :maxlength="128"
                  placeholder="UID from the saved query list"
                />
              </n-form-item>
              <n-form-item label="Criteria (one field=value per line)">
                <n-input v-model:value="criteria" type="textarea" placeholder="Name=*" />
              </n-form-item>
              <n-button
                attr-type="submit"
                :loading="queryLoading"
                :disabled="!status?.configured || !queryUid.trim() || !criteria.trim()"
              >
                Run saved query
              </n-button>
            </n-form>
            <n-code
              v-if="queryResults"
              :code="formatJson(queryResults)"
              language="json"
              word-wrap
            />
            <n-code
              v-if="savedQueries"
              :code="formatJson(savedQueries)"
              language="json"
              word-wrap
            />
          </n-space>
        </n-tab-pane>
        <n-tab-pane name="objects" tab="Load Objects">
          <n-form label-placement="top">
            <n-form-item label="Object UIDs (comma or newline separated)">
              <n-input
                v-model:value="objectUids"
                type="textarea"
                placeholder="UID-1, UID-2"
                :autosize="{ minRows: 3, maxRows: 8 }"
              />
            </n-form-item>
            <n-button
              type="primary"
              :loading="isLoadingObjects"
              :disabled="!status?.configured || parsedUids.length === 0 || parsedUids.length > 250"
              @click="loadObjects"
            >
              Load objects
            </n-button>
          </n-form>
          <n-code v-if="objects" :code="formatJson(objects)" language="json" word-wrap />
        </n-tab-pane>
      </n-tabs>
    </n-card>

    <n-card v-if="canAdminister" title="Property Update Job">
      <n-space vertical>
        <n-alert type="warning" :bordered="false">
          This external write is queued as an idempotent job. Review its terminal state in Job
          Center; the browser never performs a synchronous Teamcenter mutation.
        </n-alert>
        <n-form-item label="Validated updates JSON">
          <n-input
            v-model:value="propertyUpdatesJson"
            :readonly="Boolean(reviewJobId)"
            type="textarea"
            :autosize="{ minRows: 8, maxRows: 18 }"
          />
        </n-form-item>
        <n-button :disabled="!status?.configured" :loading="reviewLoading" @click="reviewUpdates"
          >Read current values</n-button
        >
        <n-table v-if="reviewRows.length" size="small">
          <thead>
            <tr>
              <th>Object</th>
              <th>Field</th>
              <th>Current</th>
              <th>Proposed</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(row, index) in reviewRows" :key="index">
              <td>{{ row.uid }}</td>
              <td>{{ row.field }}</td>
              <td>{{ row.current === null ? 'Unavailable' : JSON.stringify(row.current) }}</td>
              <td>{{ JSON.stringify(row.proposed) }}</td>
            </tr>
          </tbody>
        </n-table>
        <n-space>
          <n-button
            v-if="!reviewJobId"
            type="warning"
            :loading="isQueueingUpdate"
            :disabled="!status?.configured"
            @click="queuePropertyUpdate"
          >
            Queue property update
          </n-button>
          <n-button v-if="lastUpdateJob" text type="primary" @click="openUpdateJob">
            Open job {{ lastUpdateJob.id }}
          </n-button>
        </n-space>
      </n-space>
    </n-card>
  </n-space>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { formatApiError } from '@/shared/api/apiError'
import TeamcenterExplorer from '@/features/integrations/components/TeamcenterExplorer.vue'
import {
  executeTeamcenterQuery,
  resolveTeamcenterItem,
  enqueueTeamcenterPropertyUpdate,
  fetchTeamcenterProposal,
  reviewTeamcenterUpdates,
  type TeamcenterReviewRow,
  fetchTeamcenterSavedQueries,
  fetchTeamcenterStatus,
  loadTeamcenterObjects,
  probeTeamcenter,
  type TeamcenterPropertyUpdate,
  type TeamcenterStatus
} from '@/features/integrations/api/teamcenter'
import { useSessionStore } from '@/features/session/stores/session'
import type { Job } from '@/features/jobs/api/jobs'
import { useMediaQuery } from '@/shared/composables/mediaQuery'

const router = useRouter()
const route = useRoute()
const reviewJobId = computed(() =>
  typeof route.query.review === 'string' ? route.query.review : ''
)
const session = useSessionStore()
const isNarrow = useMediaQuery('(max-width: 700px)')
const status = ref<TeamcenterStatus | null>(null)
const savedQueries = ref<Record<string, unknown> | null>(null)
const objects = ref<Record<string, unknown> | null>(null)
const objectUids = ref('')
const isProbing = ref(false)
const version = ref('')
const itemId = ref('')
const revisionId = ref('')
const item = ref<Record<string, unknown>>()
const itemLoading = ref(false)
const queryUid = ref('')
const criteria = ref('')
const queryLoading = ref(false)
const queryResults = ref<Record<string, unknown>>()
const isLoadingQueries = ref(false)
const isLoadingObjects = ref(false)
const isQueueingUpdate = ref(false)
const lastUpdateJob = ref<Job | null>(null)
const propertyUpdatesJson = ref(
  JSON.stringify(
    {
      updates: [
        {
          object: { uid: 'UID-1', type: 'WorkspaceObject' },
          properties: { object_name: ['Reviewed name'] }
        }
      ]
    },
    null,
    2
  )
)
let propertyUpdateAttempt: { fingerprint: string; key: string } | null = null

const statusMessage = computed(() =>
  status.value?.configured
    ? 'Teamcenter server-side configuration is ready.'
    : 'Teamcenter environment variables are incomplete.'
)
const parsedUids = computed(() =>
  objectUids.value
    .split(/[\n,]/)
    .map((value) => value.trim())
    .filter(Boolean)
)
const canAdminister = computed(() =>
  Boolean(session.getUser.is_staff || session.getUser.is_superuser)
)

const reviewRows = ref<TeamcenterReviewRow[]>([])
const reviewLoading = ref(false)
let reviewRevision = 0
watch(
  propertyUpdatesJson,
  () => {
    reviewRevision++
    reviewLoading.value = false
    reviewRows.value = []
  },
  { flush: 'sync' }
)

watch(
  reviewJobId,
  async (id, previous) => {
    if (!id && !previous) return
    propertyUpdatesJson.value = ''
    if (!id || !canAdminister.value) return
    try {
      const updates = await fetchTeamcenterProposal(id)
      if (reviewJobId.value !== id) return
      propertyUpdatesJson.value = JSON.stringify({ updates }, null, 2)
      await reviewUpdates()
    } catch (error) {
      if (reviewJobId.value === id) window.$message.error(formatApiError(error))
    }
  },
  { immediate: true }
)

async function reviewUpdates() {
  const updates = parsePropertyUpdates(propertyUpdatesJson.value)
  if (!updates) return
  const revision = ++reviewRevision
  reviewLoading.value = true
  reviewRows.value = []
  try {
    const rows = await reviewTeamcenterUpdates(updates)
    if (revision === reviewRevision) reviewRows.value = rows
  } catch (error) {
    if (revision === reviewRevision) window.$message.error(formatApiError(error))
  } finally {
    if (revision === reviewRevision) reviewLoading.value = false
  }
}

onMounted(loadStatus)

async function loadStatus() {
  try {
    status.value = await fetchTeamcenterStatus()
  } catch (error) {
    window.$message.error(formatApiError(error))
  }
}

async function verifyConnection() {
  isProbing.value = true
  version.value = ''
  try {
    version.value = (await probeTeamcenter()).server_version
    window.$message.success('Teamcenter connection verified.')
  } catch (error) {
    window.$message.error(formatApiError(error))
  } finally {
    isProbing.value = false
  }
}

async function resolveItem() {
  if (itemLoading.value || !itemId.value.trim() || !status.value?.configured) return
  itemLoading.value = true
  item.value = undefined
  try {
    item.value = await resolveTeamcenterItem(itemId.value.trim(), revisionId.value.trim())
  } catch (error) {
    window.$message.error(formatApiError(error))
  } finally {
    itemLoading.value = false
  }
}

async function runQuery() {
  if (queryLoading.value || !queryUid.value.trim() || !status.value?.configured) return
  const lines = criteria.value.split(/\r?\n/).filter((line) => line.trim())
  const entries = lines.map((line) => line.split('=', 1)[0].trim())
  if (
    !lines.length ||
    lines.length > 25 ||
    lines.some((line, i) => !line.includes('=') || !entries[i])
  ) {
    window.$message.error('Provide 1 to 25 field=value lines.')
    return
  }
  queryLoading.value = true
  queryResults.value = undefined
  try {
    const values = lines.map((line) => line.slice(line.indexOf('=') + 1).trim())
    queryResults.value = await executeTeamcenterQuery(queryUid.value.trim(), entries, values)
  } catch (error) {
    window.$message.error(formatApiError(error))
  } finally {
    queryLoading.value = false
  }
}

async function loadSavedQueries() {
  isLoadingQueries.value = true
  try {
    savedQueries.value = await fetchTeamcenterSavedQueries()
  } catch (error) {
    window.$message.error(formatApiError(error))
  } finally {
    isLoadingQueries.value = false
  }
}

async function loadObjects() {
  isLoadingObjects.value = true
  try {
    objects.value = await loadTeamcenterObjects(parsedUids.value)
  } catch (error) {
    window.$message.error(formatApiError(error))
  } finally {
    isLoadingObjects.value = false
  }
}

async function queuePropertyUpdate(): Promise<void> {
  const updates = parsePropertyUpdates(propertyUpdatesJson.value)
  if (!updates) return
  const fingerprint = JSON.stringify(updates)
  if (propertyUpdateAttempt?.fingerprint !== fingerprint) {
    propertyUpdateAttempt = { fingerprint, key: crypto.randomUUID() }
  }

  isQueueingUpdate.value = true
  try {
    lastUpdateJob.value = await enqueueTeamcenterPropertyUpdate(updates, propertyUpdateAttempt.key)
    propertyUpdateAttempt = null
    window.$message.success('Teamcenter property update queued.')
  } catch (error) {
    window.$message.error(formatApiError(error))
  } finally {
    isQueueingUpdate.value = false
  }
}

function parsePropertyUpdates(source: string): TeamcenterPropertyUpdate[] | null {
  try {
    const payload: unknown = JSON.parse(source)
    if (!isRecord(payload) || !Array.isArray(payload.updates) || !payload.updates.length) {
      throw new Error('Provide a non-empty updates array.')
    }
    if (!payload.updates.every(isPropertyUpdate)) {
      throw new Error('Each update needs an object UID and string-list properties.')
    }
    return payload.updates
  } catch (error) {
    window.$message.error(error instanceof Error ? error.message : 'Updates JSON is invalid.')
    return null
  }
}

function isPropertyUpdate(value: unknown): value is TeamcenterPropertyUpdate {
  if (!isRecord(value) || !isRecord(value.object) || !isRecord(value.properties)) return false
  return (
    typeof value.object.uid === 'string' &&
    Boolean(value.object.uid.trim()) &&
    Object.keys(value.properties).length > 0 &&
    Object.values(value.properties).every(
      (items) =>
        Array.isArray(items) && items.length > 0 && items.every((item) => typeof item === 'string')
    )
  )
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Object.prototype.toString.call(value) === '[object Object]'
}

function openUpdateJob(): void {
  if (lastUpdateJob.value) {
    void router.push({ name: 'jobs', query: { job: lastUpdateJob.value.id } })
  }
}

function formatJson(value: unknown) {
  return JSON.stringify(value, null, 2)
}
</script>
