<script setup lang="ts">
import { computed, watchEffect } from 'vue'
import { darkTheme, dateTrTR, NConfigProvider, NGlobalStyle, useOsTheme } from 'naive-ui'
import { resolvePreferredTheme, themeOverrides } from '@/app/services/theme'

const systemTheme = useOsTheme()
const themeName = computed(() => systemTheme.value ?? resolvePreferredTheme())
watchEffect(() => {
  document.documentElement.dataset.theme = themeName.value
})
</script>

<template>
  <NConfigProvider
    :theme="themeName === 'dark' ? darkTheme : null"
    :theme-overrides="themeOverrides"
    :date-locale="dateTrTR"
  >
    <NGlobalStyle />
    <RouterView :theme-name="themeName" />
  </NConfigProvider>
</template>
