<script setup lang="ts">
import { formatTurkishDateTime } from '@/shared/utils/time'
import {
  ArrowClockwise16Regular,
  BoxMultiple24Regular,
  BrainCircuit24Regular,
  Chat24Regular,
  Checkmark16Regular,
  Circle16Regular,
  Database24Regular,
  Diamond24Regular,
  DocumentText24Regular,
  Grid24Regular,
  Layer20Regular,
  Open16Regular,
  PlugConnected24Regular,
  ShieldCheckmark16Regular,
  Tag24Regular,
  VideoClip24Regular,
  Warning16Regular
} from '@vicons/fluent'
import type { Component } from 'vue'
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
import IntegrationFaultPath from '@/features/integrations/components/IntegrationFaultPath.vue'
import {
  integrationDiagnostic,
  isDoorsWorkerOffline
} from '@/features/integrations/models/integrationDiagnostics'

const integrations = ref<IntegrationItem[]>([])
const loading = ref(false)
const verifyingTeamcenter = ref(false)
const verificationError = ref('')
const errorMessage = ref('')
const showDetails = ref(false)
const selectedId = ref('')
const router = useRouter()
const themeVars = useThemeVars()
const icons: Record<string, Component> = {
  jira: Diamond24Regular,
  teamcenter: BoxMultiple24Regular,
  doors: Database24Regular,
  docproof: DocumentText24Regular,
  numarator: Tag24Regular,
  office: Grid24Regular,
  ai: BrainCircuit24Regular,
  'ai-chat': Chat24Regular,
  media: VideoClip24Regular
}
const shortNames: Record<string, string> = {
  doors: 'DOORS',
  office: 'Office',
  ai: 'Local AI',
  'ai-chat': 'AI Chat',
  media: 'Media'
}
const cards = computed(() =>
  integrations.value.map((item) => ({
    item,
    icon: icons[item.id] ?? PlugConnected24Regular,
    target: shortNames[item.id] ?? item.name,
    diagnostic:
      item.id === 'teamcenter' && verificationError.value && item.configured
        ? { stage: 'Verification', detail: verificationError.value }
        : integrationDiagnostic(item)
  }))
)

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
    const { connected } = await probeTeamcenter()
    if (!connected) {
      verificationError.value = 'The configured account could not be verified.'
      return
    }
    verificationError.value = ''
    window.$message.success('Teamcenter connection verified.')
  } catch (error) {
    verificationError.value = formatApiError(error)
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
    <n-page-header class="hub-header" subtitle="One center for engineering bridges">
      <template #title><h1>Integration Hub</h1></template>
    </n-page-header>
    <n-flex align="center" :size="8">
      <n-tag type="success" :bordered="false">
        <template #icon><n-icon :component="Checkmark16Regular" /></template>
        {{ configuredCount }} / {{ integrations.length }} configured
      </n-tag>
      <n-tag v-if="checkResults.length" type="info" :bordered="false">
        <template #icon><n-icon :component="Layer20Regular" /></template>
        {{ availableCount }} / {{ integrations.length }} available
      </n-tag>
      <n-button size="small" :loading="loading" @click="runLiveChecks(true)">
        <template #icon><n-icon :component="ArrowClockwise16Regular" /></template>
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
      <n-grid cols="1 600:2 900:3" :x-gap="14" :y-gap="14">
        <n-grid-item v-for="{ item, icon, diagnostic, target } in cards" :key="item.id">
          <n-card size="small" class="integration-card" :class="{ 'needs-attention': diagnostic }">
            <template #header
              ><h2 class="card-title"><n-icon :component="icon" />{{ item.name }}</h2></template
            >
            <template #header-extra>
              <n-button
                size="small"
                text
                type="info"
                class="details-link"
                :aria-label="`Details for ${item.name}`"
                @click="openDetails(item)"
              >
                Details
              </n-button>
            </template>
            <n-space vertical size="small">
              <n-text depth="2">{{ item.description }}</n-text>
              <n-flex
                v-if="item.health || isDoorsWorkerOffline(item) || item.id === 'ai-chat'"
                align="center"
              >
                <n-tag v-if="isDoorsWorkerOffline(item)" type="warning" size="small">
                  <template #icon><n-icon :component="Warning16Regular" /></template>
                  Worker offline
                </n-tag>
                <n-tag
                  v-else-if="
                    item.health && (item.configured || item.health.status !== 'not_configured')
                  "
                  :type="healthType(item.health.status)"
                  :bordered="false"
                  size="small"
                >
                  <template #icon
                    ><n-icon
                      :component="
                        item.health.status === 'available'
                          ? Checkmark16Regular
                          : diagnostic
                            ? Warning16Regular
                            : Circle16Regular
                      "
                  /></template>
                  {{ healthLabels[item.health.status] }}
                </n-tag>
                <n-tag v-else-if="item.id === 'ai-chat'" size="small"
                  ><template #icon><n-icon :component="Circle16Regular" /></template>No live
                  check</n-tag
                >
              </n-flex>
              <template v-if="diagnostic">
                <IntegrationFaultPath :target="target" :stage="diagnostic.stage" :icon="icon" />
                <n-text class="app-long-content">{{ diagnostic.detail }}</n-text>
              </template>
            </n-space>
            <template #footer>
              <JiraIntegrationConnection
                v-if="item.id === 'jira' && item.configured"
                :show-connection-path="!diagnostic"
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
                :show-connection-path="!diagnostic"
              />
              <IntegrationConnectionPanel
                v-else
                :name="item.name"
                :configured="item.configured"
                :actions-only="
                  !!item.route &&
                  item.configured &&
                  item.health?.status === 'available' &&
                  !diagnostic
                "
              >
                <template v-if="item.route" #actions>
                  <n-flex :size="6" class="tool-actions">
                    <n-button
                      size="small"
                      type="primary"
                      secondary
                      :disabled="item.status !== 'ready'"
                      @click="openIntegration(item)"
                    >
                      <template #icon><n-icon :component="Open16Regular" /></template>
                      {{ actionNames[item.id] ?? `Open ${item.name}` }}
                    </n-button>
                    <n-button
                      v-if="item.id === 'teamcenter' && item.configured"
                      size="small"
                      secondary
                      :loading="verifyingTeamcenter"
                      @click="verifyTeamcenter"
                    >
                      <template #icon><n-icon :component="ShieldCheckmark16Regular" /></template>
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
  container-type: inline-size;
  border-radius: v-bind('themeVars.borderRadius');
  font-size: v-bind('themeVars.fontSizeSmall');
}
.integration-card :deep(.n-card-header) {
  padding-bottom: 4px;
}
.integration-card :deep(.n-card-header),
.integration-card :deep(.n-card__content),
.integration-card :deep(.n-card__footer) {
  padding-inline: 12px;
}
.integration-card :deep(.n-card__content) {
  padding-bottom: 6px;
}
.tool-actions :deep(.n-button) {
  padding-inline: 7px;
  font-size: v-bind('themeVars.fontSizeTiny');
}
.hub-header h1 {
  margin: 0;
  font-size: clamp(24px, 2.2vw, 32px);
  line-height: 1.2;
  color: v-bind('themeVars.textColor1');
}
.hub-header :deep(.n-page-header__main) {
  flex-direction: column;
  align-items: flex-start;
}
.hub-header :deep(.n-page-header__subtitle) {
  margin: 0;
}
.card-title {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  line-height: 1.3;
  font-size: v-bind('themeVars.fontSizeLarge');
  font-weight: 650;
}
.card-title .n-icon {
  flex: none;
  font-size: 1.25em;
}
.details-link {
  margin-inline-start: 6px;
  text-decoration: underline;
}
.needs-attention {
  border-color: color-mix(
    in srgb,
    v-bind('themeVars.warningColor') 60%,
    v-bind('themeVars.borderColor')
  );
  background-color: color-mix(
    in srgb,
    v-bind('themeVars.warningColor') 4%,
    v-bind('themeVars.cardColor')
  );
}
</style>
