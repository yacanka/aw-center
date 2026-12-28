<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { formatTurkishDateTime } from '@/shared/utils/time'
import {
  ArrowClockwise16Regular,
  BoxMultiple24Regular,
  Chat24Regular,
  Checkmark16Regular,
  Database24Regular,
  Diamond24Regular,
  DocumentText24Regular,
  Grid24Regular,
  Layer20Regular,
  Open16Regular,
  PlugConnected24Regular,
  ShieldCheckmark16Regular,
  Tag24Regular,
  VideoClip24Regular
} from '@vicons/fluent'
import type { Component } from 'vue'
import { useThemeVars } from 'naive-ui'
import { computed, onMounted, onScopeDispose, reactive, ref } from 'vue'
import { errorText } from '@/shared/api/errorLanguage'
import { useRouter } from 'vue-router'
import {
  fetchIntegrationCatalog,
  type IntegrationHealth,
  type IntegrationItem
} from '@/features/integrations/api/integrationHub'
import { probeTeamcenter } from '@/features/integrations/api/teamcenter'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import IntegrationConnectionPanel from '@/features/integrations/components/IntegrationConnectionPanel.vue'
import JiraIntegrationConnection from '@/features/integrations/jira/components/JiraIntegrationConnection.vue'
import PersonalIntegrationConnection from '@/features/integrations/components/PersonalIntegrationConnection.vue'
import {
  isPersonalProvider,
  type ConnectionState
} from '@/features/integrations/api/personalConnection'
import {
  integrationCardState,
  healthTags
} from '@/features/integrations/models/integrationDiagnostics'

const integrations = ref<IntegrationItem[]>([])
const connections = reactive<Partial<Record<string, ConnectionState>>>({})
const loading = ref(false)
const verifyingTeamcenter = ref(false)
const verificationError = ref<ErrorFeedback>('')
const errorMessage = ref<ErrorFeedback>('')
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
  'ai-chat': Chat24Regular,
  media: VideoClip24Regular
}
const shortNames: Record<string, string> = {
  doors: 'DOORS',
  office: 'Office',
  'ai-chat': 'AI Chat',
  media: 'Media'
}
const cards = computed(() =>
  integrations.value.map((item) => {
    const icon = icons[item.id] ?? PlugConnected24Regular
    const target = shortNames[item.id] ?? item.name
    const { status, openRoute, health, diagnostic } = integrationCardState(
      item,
      item.id === 'teamcenter' && verifyingTeamcenter.value ? 'checking' : connections[item.id],
      item.id === 'teamcenter' ? verificationError.value : ''
    )
    return {
      item,
      icon,
      status,
      openRoute,
      hub: {
        configured: item.configured,
        health,
        diagnostic: diagnostic && { ...diagnostic, target, icon }
      }
    }
  })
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

const healthSources: Record<IntegrationHealth['source'], string> = {
  live: 'Live check',
  cache: 'Cached result',
  circuit: 'Checks paused',
  busy: 'Check in progress'
}

let catalogRead: AbortController | undefined
const reconnecting = ref(false)
onScopeDispose(() => catalogRead?.abort())
async function loadIntegrations(probe = false, refresh = false) {
  catalogRead?.abort()
  const request = new AbortController()
  catalogRead = request
  reconnecting.value = false
  loading.value = true
  errorMessage.value = ''
  try {
    const result = await fetchIntegrationCatalog(probe, refresh, request.signal, () => {
      if (!request.signal.aborted) reconnecting.value = true
    })
    if (!request.signal.aborted) integrations.value = result
  } catch (error) {
    if (!request.signal.aborted) errorMessage.value = formatApiErrorFeedback(error)
  } finally {
    if (!request.signal.aborted) {
      loading.value = false
      reconnecting.value = false
    }
  }
}

function onConnectionChange(id: string, state: ConnectionState) {
  connections[id] = state
  if (id === 'teamcenter') verificationError.value = ''
}

function openDetails(item: IntegrationItem) {
  selectedId.value = item.id
  showDetails.value = true
}

function runLiveChecks(refresh = false) {
  return loadIntegrations(true, refresh)
}

async function verifyTeamcenter(refresh: () => Promise<void>) {
  verifyingTeamcenter.value = true
  try {
    const { connected } = await probeTeamcenter()
    if (!connected) {
      verificationError.value = errorText(
        'Your Teamcenter session could not be verified. Reconnect to Teamcenter.',
        'Teamcenter oturumu doğrulanamadı. Teamcenter’a yeniden bağlanın.'
      )
      return
    }
    verificationError.value = ''
    window.$message.success('Teamcenter connection verified.')
  } catch (error) {
    verificationError.value = formatApiErrorFeedback(error)
    await refresh()
  } finally {
    verifyingTeamcenter.value = false
  }
}

onMounted(() => loadIntegrations())
</script>

<template>
  <n-space vertical size="large">
    <n-page-header class="hub-header" subtitle="Integration Hub">
      <template #title><h1>My Connections</h1></template>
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

    <n-text v-if="reconnecting" role="status">{{
      errorText('Reconnecting…', 'Bağlantı yeniden kuruluyor…')
    }}</n-text>
    <n-alert
      v-if="errorMessage"
      type="error"
      :title="errorText('Integration catalog unavailable', 'Bağlantı listesi yüklenemedi')"
    >
      <n-space vertical size="small">
        <n-text><ErrorMessage :message="errorMessage" /></n-text>
        <n-button size="small" @click="loadIntegrations()">{{
          errorText('Retry', 'Tekrar dene')
        }}</n-button>
      </n-space>
    </n-alert>

    <n-spin :show="loading">
      <n-grid cols="1 600:2 900:3" :x-gap="14" :y-gap="14">
        <n-grid-item v-for="{ item, icon, status, hub, openRoute } in cards" :key="item.id">
          <n-card size="small" class="integration-card" :data-status="status">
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
            <n-text depth="2" class="integration-description">{{ item.description }}</n-text>
            <JiraIntegrationConnection
              v-if="item.id === 'jira' && item.configured"
              :hub="hub"
              :open-route="openRoute"
              @connection-state="connections[item.id] = $event"
            />
            <IntegrationConnectionPanel
              v-else-if="item.id === 'jira'"
              :name="item.name"
              :hub="hub"
              state="disconnected"
              detail="Ask an administrator to finish setup."
            />
            <PersonalIntegrationConnection
              v-else-if="isPersonalProvider(item.id) && item.connection?.mode === 'personal'"
              :provider="item.id"
              :name="item.name"
              :configured="item.configured"
              :connection="item.connection"
              :hub="hub"
              @change="onConnectionChange(item.id, $event.state)"
            >
              <template v-if="item.id === 'teamcenter'" #connected="{ refresh }">
                <n-button
                  v-if="openRoute"
                  size="small"
                  type="primary"
                  secondary
                  @click="router.push(openRoute)"
                >
                  Open Teamcenter
                </n-button>
                <n-button
                  size="small"
                  secondary
                  :loading="verifyingTeamcenter"
                  @click="verifyTeamcenter(refresh)"
                >
                  <template #icon><n-icon :component="ShieldCheckmark16Regular" /></template>
                  Verify connection
                </n-button>
              </template>
            </PersonalIntegrationConnection>
            <IntegrationConnectionPanel v-else :name="item.name" :hub="hub">
              <template v-if="openRoute" #actions>
                <n-flex :size="10" class="tool-actions">
                  <n-button
                    v-if="openRoute"
                    size="small"
                    type="primary"
                    secondary
                    @click="router.push(openRoute)"
                  >
                    <template #icon><n-icon :component="Open16Regular" /></template>
                    {{ actionNames[item.id] ?? `Open ${item.name}` }}
                  </n-button>
                </n-flex>
              </template>
            </IntegrationConnectionPanel>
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
            :type="healthTags[selectedHealth.status].type"
            :title="healthTags[selectedHealth.status].label"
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
  --card-padding: 16px;
  --card-gap: 12px;
  block-size: 100%;
  container-type: inline-size;
  border-radius: v-bind('themeVars.borderRadius');
  font-size: v-bind('themeVars.fontSizeSmall');
}
@media (min-width: 900px) and (max-height: 760px) {
  .integration-card {
    --card-padding: 12px;
    --card-gap: 10px;
  }
}
.integration-card :deep(.n-card-header) {
  padding-bottom: calc(var(--card-gap) - 2px);
}
.integration-card :deep(.n-card-header),
.integration-card :deep(.n-card__content) {
  padding-inline: var(--card-padding);
}
.integration-card :deep(.n-card__content) {
  display: flex;
  flex-direction: column;
  gap: var(--card-gap);
  padding-bottom: var(--card-padding);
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
.integration-card[data-status='setup'] {
  --status-color: color-mix(
    in srgb,
    v-bind('themeVars.warningColor') 80%,
    v-bind('themeVars.errorColor')
  );
}
.integration-card[data-status='error'] {
  --status-color: v-bind('themeVars.errorColor');
}
.integration-card[data-status='pending'] {
  --status-color: v-bind('themeVars.infoColor');
}
.integration-card[data-status='ready'] {
  --status-color: v-bind('themeVars.successColor');
}
.integration-card[data-status] {
  border-color: color-mix(in srgb, var(--status-color) 68%, v-bind('themeVars.borderColor'));
  background-color: color-mix(in srgb, var(--status-color) 8%, v-bind('themeVars.cardColor'));
}
</style>
