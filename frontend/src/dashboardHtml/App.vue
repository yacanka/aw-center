<script setup lang="ts">
import { computed, ref, watchEffect } from 'vue'
import { darkTheme, dateTrTR, NConfigProvider, NGlobalStyle, trTR, useOsTheme } from 'naive-ui'
import { themeOverrides, type ThemeName } from '@/app/services/theme'
import { formatTurkishDateTime } from '@/shared/utils/time'
import { useRoute } from 'vue-router'
import {
  certificationCards,
  type CertificationProject
} from '@/features/compliance/models/certificationProjects'
import type { ChartSummary } from '@/features/compliance/models/compdocDashboard'
import CertificationProjectPicker from '@/features/compliance/components/CertificationProjectPicker.vue'
import CertificationProjectHeading from '@/features/compliance/components/CertificationProjectHeading.vue'
import Dashboard from './Dashboard.vue'
import {
  useDashboardSettings,
  type DashboardSettings
} from '@/features/compliance/composables/dashboardSettings'

interface Snapshot {
  generated_at: string
  artwork: Record<string, string>
  projects: (CertificationProject & { summary: ChartSummary })[]
}
const { snapshot } = defineProps<{ snapshot: Snapshot }>()
const cards = certificationCards(snapshot.projects)
const route = useRoute()
const selected = computed(() =>
  snapshot.projects.find((item) => item.slug === route.params.project)
)
async function loadArtwork(slug: string) {
  const key = snapshot.projects.find((item) => item.slug === slug)?.selection?.artwork
  if (!key || !snapshot.artwork[key]) throw new Error('Missing project artwork')
  const bytes = Uint8Array.from(atob(snapshot.artwork[key]), (char) => char.charCodeAt(0))
  return new Blob([bytes], { type: 'image/webp' })
}
const preference = ref<ThemeName | 'system'>('system')
const osTheme = useOsTheme()
const themeName = computed(() =>
  preference.value === 'system' ? (osTheme.value ?? 'light') : preference.value
)
watchEffect(() => {
  document.documentElement.dataset.theme = themeName.value
})
const options = [
  { label: 'Sistem', value: 'system' },
  { label: 'Açık', value: 'light' },
  { label: 'Koyu', value: 'dark' }
]
const updated = formatTurkishDateTime(snapshot.generated_at, true)
// Embedded dashboards also work when the host disallows browser storage.
const saved = new Map<string, DashboardSettings>()
const settings = useDashboardSettings(() => selected.value?.slug, {
  async read(slug) {
    return saved.get(slug) ?? { show_slice_labels: false }
  },
  async save(slug, value) {
    saved.set(slug, value)
  }
})
</script>
<template>
  <NConfigProvider
    :theme="themeName === 'dark' ? darkTheme : null"
    :theme-overrides="themeOverrides"
    :locale="trTR"
    :date-locale="dateTrTR"
  >
    <NGlobalStyle />
    <main>
      <template v-if="selected">
        <CertificationProjectHeading :project-name="selected.name" :settings="settings" picker="/">
          <template #viewer-settings>
            <n-flex align="center" justify="space-between">
              <span>Tema</span>
              <n-select
                v-model:value="preference"
                :input-props="{ 'aria-label': 'Tema' }"
                :options="options"
                style="width: 132px"
              />
            </n-flex>
          </template>
        </CertificationProjectHeading>
        <Dashboard
          :summary="selected.summary"
          :updated="updated"
          :theme-name="themeName"
          :settings="settings.state"
        />
      </template>
      <template v-else>
        <n-flex align="center" justify="end" class="picker-heading">
          <n-flex align="center">
            <n-text depth="3">Güncellendi {{ updated }}</n-text>
            <n-select
              v-model:value="preference"
              :input-props="{ 'aria-label': 'Tema' }"
              :options="options"
              style="width: 132px"
            />
          </n-flex>
        </n-flex>
        <CertificationProjectPicker
          :cards="cards"
          route-name="dashboard"
          :load-artwork="loadArtwork"
        />
      </template>
    </main>
  </NConfigProvider>
</template>
<style scoped>
main {
  margin: 0 auto;
  max-width: var(--app-content-max-width);
  padding: var(--app-gutter);
}
.picker-heading {
  margin-bottom: 20px;
}
</style>
