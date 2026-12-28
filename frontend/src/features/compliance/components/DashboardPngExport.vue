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
type Selection = { card: DashboardCard | 'all'; title: string; element: HTMLElement }
const selection = shallowRef<Selection>()
const captureWidth = ref(0)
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
  const trigger = selection.value?.element.querySelector<HTMLButtonElement>(
    selection.value.card === 'all' ? '.png-all' : '.png-download'
  )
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
  const cards = selected.card === 'all' ? (Object.keys(files) as DashboardCard[]) : [selected.card]
  const sizes = cards.map((card) => {
    const element =
      selected.card === 'all'
        ? selected.element.querySelector(`[data-chart="${card}"]`)?.closest('.n-card')
        : selected.element
    const { width, height } = element?.getBoundingClientRect() ?? { width: 0, height: 0 }
    return { card, width, height }
  })
  const fits = (ratio: number) => sizes.every(({ width, height }) => fitsPng(width, height, ratio))
  if (!fits(scale.value)) {
    if (scale.value === 3 && fits(2)) {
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
  try {
    // Render one high-resolution canvas at a time. A scope change cancels the whole download.
    const images = new Map<string, Blob>()
    for (const { card, width, height } of sizes) {
      captureWidth.value = width
      capture.value = { card, height, scale: scale.value }
      await nextTick()
      await document.fonts.ready
      await frame()
      await frame()
      if (selection.value !== selected) return
      const element = surface.value?.querySelector<HTMLElement>('.n-card')
      if (!element) throw new Error('Missing export card')
      images.set(files[card] + '.png', await cardPng(element, scale.value, transparent.value))
      if (selection.value !== selected) return
    }
    if (selected.card === 'all') {
      const { default: JSZip } = await import('jszip')
      const zip = new JSZip()
      for (const [name, image] of images) zip.file(name, image)
      const archive = await zip.generateAsync({ type: 'blob' })
      if (selection.value !== selected) return
      saveBlobAsFile(archive, 'dashboard-charts.zip')
    } else {
      for (const [name, image] of images) saveBlobAsFile(image, name)
    }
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
    :title="selection.title + (selection.card === 'all' ? ' · ZIP indir' : ' · PNG indir')"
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
          >{{ selection.card === 'all' ? 'ZIP' : 'PNG' }} indir · {{ scale }}×</n-button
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
        :key="capture.card"
        ref="surface"
        class="png-surface"
        aria-hidden="true"
        inert
        :style="{ width: captureWidth + 'px' }"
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
