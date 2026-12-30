<script setup lang="ts">
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import type { Component } from 'vue'
import { QuestionCircle20Regular } from '@vicons/fluent'
import { useThemeVars } from 'naive-ui'
import type { ProjectCapability } from '../models/projectRegistry'

defineProps<{ name: ProjectCapability; title: string; icon: Component; help?: string }>()
const t = useInterfaceText()

const theme = useThemeVars()
</script>

<template>
  <n-collapse-item :name="name">
    <template #header="{ collapsed }">
      <n-button text class="section-title" :aria-expanded="!collapsed">
        <template #icon><n-icon :component="icon" aria-hidden="true" /></template>
        {{ title }}
      </n-button>
      <n-tooltip v-if="help">
        <template #trigger>
          <n-button
            quaternary
            circle
            size="small"
            :aria-label="t('{section} help').replace('{section}', title)"
            @click.stop
          >
            <template #icon><QuestionCircle20Regular aria-hidden="true" /></template>
          </n-button>
        </template>
        {{ help }}
      </n-tooltip>
    </template>
    <div class="section-fields">
      <slot />
    </div>
  </n-collapse-item>
</template>

<style scoped>
.section-title {
  flex: 1;
  justify-content: flex-start;
  font-size: v-bind('theme.fontSizeLarge');
  font-weight: v-bind('theme.fontWeightStrong');
  min-height: 28px;
}
.section-fields {
  padding: 0 8px 4px;
}
</style>
