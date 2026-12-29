<script setup lang="ts">
import { NEmpty, useThemeVars } from 'naive-ui'

defineProps<{ description: string }>()
const theme = useThemeVars()
</script>

<template>
  <NEmpty
    :description="description"
    :theme-overrides="{ textColor: theme.textColor2, iconColor: theme.textColor3 }"
    size="small"
    class="certification-empty"
  />
</template>

<style scoped>
.certification-empty {
  min-block-size: 128px;
  justify-content: center;
  padding: 16px;
}
</style>
