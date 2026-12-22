<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watchEffect } from 'vue'
import { darkTheme, dateTrTR, NConfigProvider, NGlobalStyle, useOsTheme } from 'naive-ui'
import { resolvePreferredTheme, themeOverrides } from '@/app/services/theme'

import { readViewerTheme, saveViewerTheme, type ViewerTheme } from './api'

const systemTheme = useOsTheme()
const preference = ref<ViewerTheme>('system')
const themeError = ref('')
const themeBusy = ref(true)
const themeName = computed(() =>
  resolvePreferredTheme({ theme: preference.value }, systemTheme.value ?? undefined)
)
const controller = new AbortController()
onBeforeUnmount(() => controller.abort())
readViewerTheme(controller.signal)
  .then((theme) => {
    preference.value = theme
  })
  .catch(() => {
    themeError.value = 'Tema okunamadı. Sistem teması kullanılıyor.'
  })
  .finally(() => {
    themeBusy.value = false
  })

async function changeTheme(theme: ViewerTheme) {
  if (themeBusy.value) return
  preference.value = theme
  themeBusy.value = true
  themeError.value = ''
  try {
    await saveViewerTheme(theme)
  } catch {
    themeError.value = 'Tema kaydedilemedi. Seçim bu pencerede geçerli.'
  } finally {
    themeBusy.value = false
  }
}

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
    <RouterView
      :theme-name="themeName"
      :preference="preference"
      :theme-error="themeError"
      :theme-busy="themeBusy"
      @change-theme="changeTheme"
    />
  </NConfigProvider>
</template>
