<script setup lang="ts">
import { errorText } from '@/shared/api/errorLanguage'
import { computed, nextTick, onBeforeUnmount, provide, ref, shallowRef, watch } from 'vue'
import { darkTheme, lightTheme, NConfigProvider, NRadioButton, NRadioGroup } from 'naive-ui'
import { themeOverrides, type ThemeName } from '@/app/services/theme'
import { saveBlobAsFile } from '@/shared/services/download'
import {
  cardPng,
  fitsPng,
  openPngDialog,
  type CardCapture,
  type DashboardCard
} from '../models/dashboardPng'
import type { DashboardAnalytics } from '../models/compdocDashboard'

const props = defineProps<{ themeName: ThemeName; scope: DashboardAnalytics }>()
const selection = shallowRef<{ card: DashboardCard; title: string; element: HTMLElement }>()
const theme = ref<ThemeName>('light')
const transparent = ref(true)
const scale = ref<2 | 3>(3)
const capture = shallowRef<CardCapture>()
const surface = ref<HTMLElement>()
const error = ref('')
const busy = computed(() => Boolean(capture.value))
const files = {
  status: 'document-status',
  cat: 'document-cat',
  burndown: 'schedule-and-delivery-burndown',
  release: 'document-release-status'
}

function cancel() {
  const trigger = selection.value?.element.querySelector<HTMLButtonElement>('.png-download')
  selection.value = undefined
  capture.value = undefined
  if (trigger) void nextTick(() => trigger.focus({ preventScroll: true }))
}
watch(() => props.scope, cancel)
onBeforeUnmount(cancel)

provide(openPngDialog, (card, title, element) => {
  if (busy.value) return
  theme.value = props.themeName
  transparent.value = true
  scale.value = 3
  error.value = ''
  selection.value = { card, title, element }
})

const frame = () => new Promise<void>((resolve) => requestAnimationFrame(() => resolve()))

async function download() {
  const selected = selection.value
  if (!selected || busy.value) return
  const { width, height } = selected.element.getBoundingClientRect()
  if (!fitsPng(width, height, scale.value)) {
    if (scale.value === 3 && fitsPng(width, height, 2)) {
      scale.value = 2
      error.value = errorText(
        'This chart is too large for 3× resolution. Download it at 2×.',
        'Kart 3× çözünürlük için çok büyük. 2× çözünürlükte indirebilirsiniz.'
      )
    } else {
      error.value = errorText(
        'This chart is too large for PNG. Choose a filter with fewer results.',
        'Kart PNG için çok büyük. Daha az veri gösteren bir filtre seçin.'
      )
    }
    return
  }
  error.value = ''
  capture.value = { card: selected.card, scale: scale.value }
  try {
    await nextTick()
    await document.fonts.ready
    // Chart.js resizes on mount, then the label plugin updates the SVG and card height.
    await frame()
    await frame()
    const card = surface.value?.querySelector<HTMLElement>('.n-card')
    if (selection.value !== selected) return
    if (!card) throw new Error('Missing export card')
    const blob = await cardPng(card, scale.value, transparent.value)
    if (selection.value !== selected) return
    saveBlobAsFile(blob, files[selected.card] + '.png')
    cancel()
  } catch {
    if (selection.value === selected)
      error.value = errorText(
        'The PNG could not be created. Try again.',
        'PNG oluşturulamadı. Tekrar deneyin.'
      )
  } finally {
    if (selection.value === selected) capture.value = undefined
  }
}
</script>

<template>
  <slot :theme="themeName" :capture="undefined" />
  <n-modal
    v-if="selection"
    :show="true"
    preset="card"
    class="app-modal app-modal--small"
    :title="selection.title + ' · PNG indir'"
    @update:show="cancel"
  >
    <n-flex vertical :size="18">
      <n-flex align="center" justify="space-between">
        <span>Görsel teması</span>
        <NRadioGroup v-model:value="theme" :disabled="busy" aria-label="Görsel teması">
          <NRadioButton value="light">Açık</NRadioButton>
          <NRadioButton value="dark">Koyu</NRadioButton>
        </NRadioGroup>
      </n-flex>
      <n-flex align="center" justify="space-between">
        <span>Şeffaf arka plan</span>
        <n-switch v-model:value="transparent" :disabled="busy" aria-label="Şeffaf arka plan" />
      </n-flex>
      <n-alert v-if="error" type="warning" role="alert">{{ error }}</n-alert>
      <n-flex justify="end">
        <n-button @click="cancel">İptal</n-button>
        <n-button type="primary" :loading="busy" @click="download"
          >PNG indir · {{ scale }}×</n-button
        >
      </n-flex>
    </n-flex>
  </n-modal>
  <Teleport v-if="selection && capture" to="body">
    <NConfigProvider
      :theme="theme === 'dark' ? darkTheme : lightTheme"
      :theme-overrides="themeOverrides"
      abstract
    >
      <div
        ref="surface"
        class="png-surface"
        aria-hidden="true"
        inert
        :style="{ width: selection.element.getBoundingClientRect().width + 'px' }"
      >
        <slot :theme="theme" :capture="capture" />
      </div>
    </NConfigProvider>
  </Teleport>
</template>

<style scoped>
.png-surface {
  position: fixed;
  top: 0;
  right: 100%;
  pointer-events: none;
}
.png-surface :deep(*) {
  transition: none !important;
  animation: none !important;
}
</style>
