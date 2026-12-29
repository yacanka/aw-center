<script setup lang="ts">
import type { ErrorFeedback } from '@/shared/api/apiError'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import {
  CheckmarkCircle20Regular,
  Circle16Regular,
  PlugDisconnected20Regular,
  Settings16Regular,
  Warning16Regular
} from '@vicons/fluent'
import { NCard, useThemeVars } from 'naive-ui'
import IntegrationFaultPath from './IntegrationFaultPath.vue'
import type { ConnectionState } from '../api/personalConnection'
import type { HubStatus } from '../models/integrationDiagnostics'

defineProps<{
  name: string
  state?: ConnectionState
  detail?: ErrorFeedback
  connectedLabel?: string
  faultStage?: string
  hub?: HubStatus
}>()

const themeVars = useThemeVars()
const healthIcons = {
  success: CheckmarkCircle20Regular,
  error: Warning16Regular,
  warning: Warning16Regular,
  info: Circle16Regular,
  default: Circle16Regular
}
</script>

<template>
  <div class="connection-panel" :class="{ 'hub-panel': hub }">
    <div role="status">
      <component :is="hub ? 'div' : NCard" :class="{ 'hub-status': hub }" size="small" embedded>
        <n-flex align="center" :size="[hub ? 4 : 8, 8]">
          <n-tag
            v-if="hub && (state || !hub.configured || hub.health?.type !== 'success')"
            :type="hub.configured ? 'success' : 'warning'"
            size="small"
            :bordered="false"
          >
            <template #icon>
              <n-icon :component="Settings16Regular" aria-hidden="true" />
            </template>
            {{ hub.configured ? 'Configured' : 'Needs configuration' }}
          </n-tag>
          <n-tag
            v-if="state"
            :type="state === 'connected' ? 'success' : 'default'"
            size="small"
            :bordered="false"
          >
            <template #icon>
              <n-spin v-if="state === 'checking'" :size="14" aria-hidden="true" />
              <n-icon
                v-else
                :component="
                  state === 'connected' ? CheckmarkCircle20Regular : PlugDisconnected20Regular
                "
                aria-hidden="true"
              />
            </template>
            <template v-if="state === 'checking'">Checking {{ name }} connection…</template>
            <template v-else-if="state === 'connected'">{{
              connectedLabel || 'Connected'
            }}</template>
            <template v-else>Connection required</template>
          </n-tag>
          <n-tag v-if="hub?.health" :type="hub.health.type" size="small" :bordered="false">
            <template #icon>
              <n-icon :component="healthIcons[hub.health.type]" />
            </template>
            {{ hub.health.label }}
          </n-tag>
        </n-flex>
        <div v-if="hub?.diagnostic" class="connection-info">
          <n-text v-if="detail" class="app-long-content"><ErrorMessage :message="detail" /></n-text>
          <IntegrationFaultPath
            :target="hub.diagnostic.target"
            :stage="hub.diagnostic.stage"
            :icon="hub.diagnostic.icon"
          />
          <n-text class="app-long-content"
            ><ErrorMessage :message="hub.diagnostic.detail"
          /></n-text>
        </div>
        <div
          v-else-if="hub && (detail || (faultStage && state === 'disconnected'))"
          class="connection-info"
        >
          <IntegrationFaultPath
            v-if="faultStage && state === 'disconnected'"
            :target="name"
            :stage="faultStage"
          />
          <n-text v-if="detail" class="app-long-content"><ErrorMessage :message="detail" /></n-text>
        </div>
        <n-text v-else-if="detail" class="connection-detail app-long-content"
          ><ErrorMessage :message="detail"
        /></n-text>
      </component>
    </div>
    <div v-if="$slots.actions" class="connection-actions">
      <slot name="actions" />
    </div>
  </div>
</template>

<style scoped>
.connection-panel,
.hub-status,
.connection-info {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.hub-panel {
  flex: 1;
  gap: var(--card-gap);
}
.hub-status {
  gap: var(--card-gap);
  font-size: v-bind('themeVars.fontSizeSmall');
}
.hub-status .n-tag {
  padding-inline: 4px;
}
.connection-info {
  gap: 8px;
}
.connection-detail {
  display: block;
  margin-block-start: 4px;
}
.connection-actions:empty {
  display: none;
}
.connection-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.hub-panel .connection-actions {
  margin-block-start: auto;
  gap: 10px;
}
</style>
