<script setup lang="ts">
import { CheckmarkCircle20Regular, PlugDisconnected20Regular } from '@vicons/fluent'
import { useThemeVars } from 'naive-ui'
import type { ConnectionState } from '../api/personalConnection'

defineProps<{
  name: string
  state: ConnectionState
  detail: string
  connectedLabel?: string
}>()

const themeVars = useThemeVars()
</script>

<template>
  <n-space vertical size="small">
    <div role="status">
      <n-card size="small" embedded>
        <n-space vertical size="small">
          <n-tag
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
          <n-text class="connection-detail app-long-content">
            <n-ellipsis :line-clamp="2">{{ detail }}</n-ellipsis>
          </n-text>
        </n-space>
      </n-card>
    </div>
    <div class="connection-actions">
      <slot name="actions" />
    </div>
  </n-space>
</template>

<style scoped>
.connection-detail {
  display: block;
  block-size: 2lh;
}

.connection-actions {
  display: grid;
  grid-auto-flow: column;
  grid-auto-columns: minmax(0, 1fr);
  gap: 8px;
  min-block-size: v-bind('themeVars.heightSmall');
}
</style>
