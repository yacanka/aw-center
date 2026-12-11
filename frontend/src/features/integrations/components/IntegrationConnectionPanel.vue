<script setup lang="ts">
import {
  CheckmarkCircle20Regular,
  PlugDisconnected20Regular,
  Settings16Regular
} from '@vicons/fluent'
import { NCard, useThemeVars } from 'naive-ui'
import IntegrationFaultPath from './IntegrationFaultPath.vue'
import type { ConnectionState } from '../api/personalConnection'

withDefaults(
  defineProps<{
    name: string
    state?: ConnectionState
    detail?: string
    connectedLabel?: string
    configured?: boolean
    faultStage?: string
    actionsOnly?: boolean
  }>(),
  { configured: undefined }
)

const themeVars = useThemeVars()
</script>

<template>
  <div
    class="connection-panel"
    :class="{
      'inline-actions':
        configured !== undefined && (!state || state === 'connected') && !connectedLabel && !detail
    }"
  >
    <div v-if="!actionsOnly" role="status" :class="{ 'hub-status': configured !== undefined }">
      <component :is="configured === undefined ? NCard : 'div'" size="small" embedded>
        <n-flex align="center" :size="[6, 4]">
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
          <n-tag
            v-if="configured !== undefined"
            :type="configured ? 'success' : 'warning'"
            size="small"
            :bordered="false"
          >
            <template #icon>
              <n-icon :component="Settings16Regular" aria-hidden="true" />
            </template>
            {{ configured ? 'Configured' : 'Needs configuration' }}
          </n-tag>
        </n-flex>
        <IntegrationFaultPath
          v-if="faultStage && state === 'disconnected'"
          class="account-path"
          :target="name"
          :stage="faultStage"
        />
        <n-text v-if="detail" class="connection-detail app-long-content">{{ detail }}</n-text>
      </component>
    </div>
    <div v-if="state || $slots.actions" class="connection-actions">
      <slot name="actions" />
    </div>
  </div>
</template>

<style scoped>
.connection-panel {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.inline-actions {
  flex-flow: row wrap;
  align-items: center;
}
.inline-actions :deep(.n-button) {
  padding-inline: 6px;
  font-size: v-bind('themeVars.fontSizeTiny');
}
.connection-detail {
  display: block;
  margin-block-start: 4px;
}
.account-path {
  margin-block-start: 6px;
}
.connection-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.hub-status {
  font-size: v-bind('themeVars.fontSizeSmall');
}
</style>
