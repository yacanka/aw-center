<script setup lang="ts">
import {
  ArrowLeft24Regular,
  ChartMultiple24Regular,
  Document24Regular,
  Settings24Regular
} from '@vicons/fluent'
import type { RouteLocationRaw } from 'vue-router'
import type { useDashboardSettings } from '../composables/dashboardSettings'

defineProps<{
  projectName?: string
  picker: RouteLocationRaw
  alternate: RouteLocationRaw
  documents?: boolean
  settings?: ReturnType<typeof useDashboardSettings>
}>()
</script>

<template>
  <n-flex align="center" justify="space-between" class="project-heading">
    <h1 v-if="projectName">
      {{ projectName }} · {{ documents ? 'Proje dokümanları' : 'Certification Dashboard' }}
    </h1>
    <n-flex align="center" :size="8" class="project-actions">
      <router-link :to="picker" v-slot="{ href, navigate }" custom>
        <n-button tag="a" tertiary :href="href" @click="navigate">
          <template #icon><ArrowLeft24Regular aria-hidden="true" /></template>
          Proje seçimi
        </n-button>
      </router-link>
      <router-link v-if="projectName" :to="alternate" v-slot="{ href, navigate }" custom>
        <n-button tag="a" type="primary" secondary :href="href" @click="navigate">
          <template #icon
            ><component
              :is="documents ? ChartMultiple24Regular : Document24Regular"
              aria-hidden="true"
          /></template>
          {{ documents ? 'Dashboard' : 'Proje dokümanları' }}
        </n-button>
      </router-link>
      <template v-if="settings && projectName && !documents">
        <n-button tertiary aria-haspopup="dialog" @click="settings.state.open = true">
          <template #icon><Settings24Regular aria-hidden="true" /></template>
          Ayarlar
        </n-button>
        <n-modal
          v-model:show="settings.state.open"
          preset="card"
          title="Dashboard ayarları"
          aria-label="Dashboard ayarları"
          style="width: min(420px, calc(100vw - 32px))"
        >
          <n-flex vertical :size="12">
            <n-flex align="center" justify="space-between" :wrap="false">
              <span id="slice-labels">Pasta grafiklerde değerleri göster</span>
              <n-switch
                aria-labelledby="slice-labels"
                :value="settings.state.showSliceLabels"
                :disabled="settings.state.busy"
                @update:value="settings.setSliceLabels"
              />
            </n-flex>
            <n-text depth="3">Bu ayar {{ projectName }} için bu cihazda saklanır.</n-text>
            <n-alert v-if="settings.state.error" type="warning" role="alert">{{
              settings.state.error
            }}</n-alert>
          </n-flex>
        </n-modal>
      </template>
    </n-flex>
  </n-flex>
</template>

<style scoped>
.project-heading {
  margin-block-end: 20px;
}
h1 {
  margin: 0;
  font-size: clamp(1.3rem, 3vw, 2rem);
  overflow-wrap: anywhere;
}
@media (max-width: 640px) {
  .project-actions > :is(a, button) {
    min-height: 44px;
    padding-inline: 10px;
  }
}
</style>
