<script setup lang="ts">
import { computed } from 'vue'
import { NTag, useThemeVars } from 'naive-ui'
import { statusColors } from '../api/compdocCatalog'
import { accessibleTagColors } from '../api/compdocStatusColors'
import { humanizeCompdocStatus } from '../api/compdocWorkspace'

const props = defineProps<{ status: string; label?: string }>()
const theme = useThemeVars()
const accent = computed(() =>
  props.status === 'delayed' ? theme.value.errorColor : statusColors[props.status]?.color
)
const color = computed(() =>
  accent.value ? accessibleTagColors(accent.value, theme.value.cardColor) : undefined
)
</script>

<template>
  <NTag :color="color" :bordered="false" class="compdoc-status">
    <span class="compdoc-status-dot" :style="{ backgroundColor: accent || 'currentColor' }" />
    {{ label || humanizeCompdocStatus(status) }}
  </NTag>
</template>

<style scoped>
.compdoc-status-dot {
  display: inline-block;
  width: 9px;
  height: 9px;
  margin-right: 7px;
  border-radius: 50%;
}
</style>
