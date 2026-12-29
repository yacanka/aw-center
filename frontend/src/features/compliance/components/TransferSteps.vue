<script setup lang="ts">
import { NSteps, NStep, NText, useThemeVars } from 'naive-ui'
import { errorText as tr } from '@/shared/api/errorLanguage'

defineProps<{ current: number; kind: 'excel' | 'doors' | 'export'; source?: string }>()
const theme = useThemeVars()
</script>

<template>
  <div class="transfer-steps">
    <n-text v-if="source" depth="3">{{ source }}</n-text>
    <n-steps :current="current" size="small">
      <n-step
        :title="
          kind === 'excel'
            ? tr('File', 'Dosya')
            : kind === 'doors'
              ? tr('Module', 'Modül')
              : tr('Target module', 'Hedef modül')
        "
      />
      <n-step
        :title="kind === 'export' ? tr('Preview', 'Önizleme') : tr('Mapping', 'Eşleştirme')"
      />
      <n-step :title="kind === 'export' ? tr('Result', 'Sonuç') : tr('Preview', 'Önizleme')" />
    </n-steps>
  </div>
</template>

<style scoped>
.transfer-steps {
  display: grid;
  gap: 16px;
  overflow-wrap: anywhere;
  padding-bottom: 16px;
  border-bottom: 1px solid v-bind('theme.borderColor');
}
.transfer-steps :deep(.n-step-content-header__title) {
  color: v-bind('theme.textColor2');
}
@media (max-width: 560px) {
  .transfer-steps :deep(.n-step) {
    flex: 1;
    flex-direction: column;
    align-items: center;
    text-align: center;
  }
  .transfer-steps :deep(.n-step-content) {
    margin: 0;
  }
  .transfer-steps :deep(.n-step-splitor) {
    display: none;
  }
}
</style>
