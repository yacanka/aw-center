<script setup lang="ts">
import { errorText } from '@/shared/api/errorLanguage'
import { nextTick, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { darkTheme, lightTheme, NConfigProvider, NRadioButton, NRadioGroup } from 'naive-ui'
import { themeOverrides, type ThemeName } from '@/app/services/theme'
import { saveBlobAsFile } from '@/shared/services/download'
import { dashboardPng, fitsPng } from '../models/dashboardPng'
import DashboardPngButton from './DashboardPngButton.vue'
import type { DashboardAnalytics } from '../models/compdocDashboard'

const props = defineProps<{ themeName: ThemeName; scope: DashboardAnalytics }>()
const trigger = shallowRef<HTMLElement>()
const theme = ref<ThemeName>('light')
const transparent = ref(true)
const scale = ref<2 | 3>(3)
const busy = ref(false)
const surface = ref<HTMLElement>()
const error = ref('')
let generation = 0

function cancel() {
  generation++
  const button = trigger.value
  trigger.value = undefined
  busy.value = false
  if (button) void nextTick(() => button.focus({ preventScroll: true }))
}
watch(() => props.scope, cancel)
onBeforeUnmount(cancel)

function open(event: MouseEvent) {
  if (busy.value) return
  theme.value = props.themeName
  transparent.value = true
  scale.value = 3
  error.value = ''
  trigger.value = event.currentTarget as HTMLElement
}

const frame = () => new Promise<void>((resolve) => requestAnimationFrame(() => resolve()))

async function download() {
  if (!trigger.value || busy.value) return
  const request = ++generation
  busy.value = true
  error.value = ''
  try {
    // Give Chart.js and the SVG labels time to settle at the export width.
    await nextTick()
    await document.fonts.ready
    await frame()
    await frame()
    if (request !== generation) return
    const grid = surface.value?.querySelector<HTMLElement>('.dashboard-grid')
    if (!grid) throw new Error('Missing dashboard')
    const { width, height } = grid.getBoundingClientRect()
    if (!fitsPng(width, height, scale.value)) {
      if (scale.value === 3 && fitsPng(width, height, 2)) {
        scale.value = 2
        error.value = errorText(
          'This image is too large for 3× resolution. Download it at 2×.',
          'Görsel 3× çözünürlük için çok büyük. 2× çözünürlükte indirebilirsiniz.'
        )
      } else {
        error.value = errorText(
          'This image is too large for PNG. Choose a filter with fewer results.',
          'Görsel PNG için çok büyük. Daha az veri gösteren bir filtre seçin.'
        )
      }
      return
    }
    const image = await dashboardPng(grid, scale.value)
    if (request !== generation) return
    saveBlobAsFile(image, 'dashboard-charts.png')
    cancel()
  } catch {
    if (request === generation)
      error.value = errorText(
        'The PNG could not be created. Try again.',
        'PNG oluşturulamadı. Tekrar deneyin.'
      )
  } finally {
    if (request === generation) busy.value = false
  }
}
</script>

<template>
  <DashboardPngButton @open="open" />
  <slot :theme="themeName" :capture="undefined" />
  <n-modal
    v-if="trigger"
    :show="true"
    preset="card"
    class="app-modal app-modal--small"
    :title="errorText('All charts · PNG', 'Tüm grafikler · PNG indir')"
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
  <Teleport v-if="busy" to="body">
    <NConfigProvider
      :theme="theme === 'dark' ? darkTheme : lightTheme"
      :theme-overrides="themeOverrides"
      abstract
    >
      <div ref="surface" class="png-surface" aria-hidden="true" inert :class="{ transparent }">
        <slot :theme="theme" :capture="scale" />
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
  width: 1240px;
  container: certification-dashboard / inline-size;
}
.png-surface.transparent :deep(.n-card) {
  background: transparent;
  border-color: transparent;
}
.chart-actions {
  margin-bottom: 8px;
}
.png-surface :deep(*) {
  transition: none !important;
  animation: none !important;
}
</style>
