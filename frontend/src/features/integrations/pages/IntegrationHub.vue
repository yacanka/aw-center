<script setup lang="ts">
import { formatTurkishDateTime } from '@/shared/utils/time'
import { useThemeVars } from 'naive-ui'
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  fetchIntegrationCatalog,
  type IntegrationHealth,
  type IntegrationItem
} from '@/features/integrations/api/integrationHub'
import { probeTeamcenter } from '@/features/integrations/api/teamcenter'
import { formatApiError } from '@/shared/api/apiError'
import IntegrationConnectionPanel from '@/features/integrations/components/IntegrationConnectionPanel.vue'
import JiraIntegrationConnection from '@/features/integrations/jira/components/JiraIntegrationConnection.vue'
import PersonalIntegrationConnection from '@/features/integrations/components/PersonalIntegrationConnection.vue'
import { isPersonalProvider } from '@/features/integrations/api/personalConnection'

const integrations = ref<IntegrationItem[]>([])
const loading = ref(false)
const verifyingTeamcenter = ref(false)
const errorMessage = ref('')
const showDetails = ref(false)
const selectedId = ref('')
const router = useRouter()
const themeVars = useThemeVars()

const configuredCount = computed(() => integrations.value.filter((item) => item.configured).length)
const checkResults = computed(() => integrations.value.filter((item) => item.health))
const availableCount = computed(
  () => checkResults.value.filter((item) => item.health?.status === 'available').length
)
const selectedItem = computed(() => integrations.value.find((item) => item.id === selectedId.value))
const detailsTitle = computed(() => `${selectedItem.value?.name ?? 'Integration'} details`)
const selectedHealth = computed(() => selectedItem.value?.health)
const measuredHealth = computed(() => {
  const health = selectedHealth.value
  return health?.source === 'live' || health?.source === 'cache' ? health : undefined
})
const checkedAt = computed(() => {
  const timestamp = formatTurkishDateTime(measuredHealth.value?.checked_at, true)
  return timestamp === '-' ? '' : timestamp
})

const actionNames: Record<string, string> = {
  doors: 'Open DOORS',
  office: 'Open Office Toolkit'
}

const healthLabels: Record<IntegrationHealth['status'], string> = {
  available: 'Available',
  degraded: 'Degraded',
  unavailable: 'Unavailable',
  not_configured: 'Not configured',
  unsupported: 'No live check',
  checking: 'Checking'
}

const healthSources: Record<IntegrationHealth['source'], string> = {
  live: 'Live check',
  cache: 'Cached result',
  circuit: 'Checks paused',
  busy: 'Check in progress'
}

async function loadIntegrations(probe = false, refresh = false) {
  loading.value = true
  errorMessage.value = ''
  try {
    integrations.value = await fetchIntegrationCatalog(probe, refresh)
  } catch (error) {
    errorMessage.value = formatApiError(error)
  } finally {
    loading.value = false
  }
}

function healthType(status: IntegrationHealth['status']) {
  if (status === 'available') return 'success'
  if (status === 'degraded') return 'warning'
  if (status === 'unavailable') return 'error'
  return 'default'
}

function isDoorsWorkerOffline(item: IntegrationItem) {
  return item.id === 'doors' && item.configured && item.status === 'attention'
}

function openDetails(item: IntegrationItem) {
  selectedId.value = item.id
  showDetails.value = true
}

function runLiveChecks(refresh = false) {
  return loadIntegrations(true, refresh)
}

async function verifyTeamcenter() {
  verifyingTeamcenter.value = true
  try {
    await probeTeamcenter()
    window.$message.success('Teamcenter connection verified.')
  } catch (error) {
    window.$message.error(formatApiError(error))
  } finally {
    verifyingTeamcenter.value = false
  }
}

function openIntegration(item: IntegrationItem) {
  if (item.route) router.push(item.route)
}

onMounted(() => loadIntegrations())
</script>

<template>
  <n-space vertical size="large">
    <n-page-header title="Integration Hub" subtitle="One center for engineering bridges" />
    <n-flex align="center">
      <n-tag type="success">{{ configuredCount }} / {{ integrations.length }} configured</n-tag>
      <n-tag v-if="checkResults.length" type="info">
        {{ availableCount }} / {{ checkResults.length }} available
      </n-tag>
      <n-button size="small" :loading="loading" @click="runLiveChecks(true)">
        Run live checks
      </n-button>
    </n-flex>

    <n-alert v-if="errorMessage" type="error" title="Integration catalog unavailable">
      <n-space vertical size="small">
        <n-text>{{ errorMessage }}</n-text>
        <n-button size="small" @click="loadIntegrations()">Retry</n-button>
      </n-space>
    </n-alert>

    <n-spin :show="loading">
      <n-grid cols="1 s:2 l:3" responsive="screen" :x-gap="16" :y-gap="16">
        <n-grid-item v-for="item in integrations" :key="item.id">
          <n-card :title="item.name" size="small" class="integration-card">
            <template #header-extra>
              <n-button
                size="small"
                quaternary
                :aria-label="`Details for ${item.name}`"
                @click="openDetails(item)"
              >
                Details
              </n-button>
            </template>
            <n-space vertical size="small">
              <n-text depth="3">{{ item.description }}</n-text>
              <n-flex align="center" class="health-status-row">
                <n-tag v-if="isDoorsWorkerOffline(item)" type="warning" size="small">
                  Worker offline
                </n-tag>
                <n-tag
                  v-else-if="
                    item.health && (item.configured || item.health.status !== 'not_configured')
                  "
                  :type="healthType(item.health.status)"
                  size="small"
                >
                  {{ healthLabels[item.health.status] }}
                </n-tag>
              </n-flex>
            </n-space>
            <template #footer>
              <JiraIntegrationConnection
                v-if="item.id === 'jira' && item.configured"
                :open-route="item.status === 'ready' ? item.route : null"
              />
              <IntegrationConnectionPanel
                v-else-if="item.id === 'jira'"
                :name="item.name"
                :configured="false"
                state="disconnected"
                detail="Ask an administrator to finish setup."
              />
              <PersonalIntegrationConnection
                v-else-if="isPersonalProvider(item.id) && item.connection?.mode === 'personal'"
                :provider="item.id"
                :name="item.name"
                :configured="item.configured"
                :connection="item.connection"
                show-configuration
              />
              <IntegrationConnectionPanel v-else :name="item.name" :configured="item.configured">
                <template v-if="item.route" #actions>
                  <n-flex>
                    <n-button
                      size="small"
                      type="primary"
                      secondary
                      :disabled="item.status !== 'ready'"
                      @click="openIntegration(item)"
                    >
                      {{ actionNames[item.id] ?? `Open ${item.name}` }}
                    </n-button>
                    <n-button
                      v-if="item.id === 'teamcenter' && item.configured"
                      size="small"
                      secondary
                      :loading="verifyingTeamcenter"
                      @click="verifyTeamcenter"
                    >
                      Verify connection
                    </n-button>
                  </n-flex>
                </template>
              </IntegrationConnectionPanel>
            </template>
          </n-card>
        </n-grid-item>
      </n-grid>
    </n-spin>

    <n-modal
      v-model:show="showDetails"
      preset="card"
      :title="detailsTitle"
      :aria-label="detailsTitle"
      class="app-modal app-modal--small"
      transform-origin="center"
    >
      <n-space v-if="selectedItem" vertical>
        <n-text v-if="selectedItem.details" class="app-long-content">{{
          selectedItem.details
        }}</n-text>
        <n-flex v-if="selectedItem.capabilities?.length" :size="8">
          <n-tag v-for="capability in selectedItem.capabilities" :key="capability" size="small">
            {{ capability.replaceAll('-', ' ') }}
          </n-tag>
        </n-flex>
        <template v-if="selectedHealth">
          <n-alert
            :type="healthType(selectedHealth.status)"
            :title="healthLabels[selectedHealth.status]"
          >
            {{ selectedHealth.detail }}
          </n-alert>
          <n-descriptions :column="1" size="small">
            <n-descriptions-item v-if="checkedAt" label="Checked at">
              {{ checkedAt }}
            </n-descriptions-item>
            <n-descriptions-item v-if="measuredHealth?.latency_ms != null" label="Check duration">
              {{ measuredHealth.latency_ms }} ms
            </n-descriptions-item>
            <n-descriptions-item label="Source">
              {{ healthSources[selectedHealth.source] }}
            </n-descriptions-item>
          </n-descriptions>
        </template>
      </n-space>
    </n-modal>
  </n-space>
</template>

<style scoped>
.integration-card {
  block-size: 100%;
}

.health-status-row {
  min-block-size: v-bind('themeVars.heightTiny');
}
</style>
