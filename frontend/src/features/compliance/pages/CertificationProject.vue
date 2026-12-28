<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { viewPreferences } from '@/shared/utils/viewPreferences'
import { computed, watch } from 'vue'
import CertificationProjectHeading from '../components/CertificationProjectHeading.vue'
import { useProjectCatalogStore } from '@/features/projects/stores/projectCatalog'
import ComplianceDashboard from '../components/ComplianceDashboard.vue'
import { browserDashboardSettings, useDashboardSettings } from '../composables/dashboardSettings'
import {
  fetchCompdocDashboard,
  fetchDashboardRisks,
  fetchPresentation
} from '../api/compdocDashboard'
import { resolvePreferredTheme } from '@/app/services/theme'
import { useSessionStore } from '@/features/session/stores/session'

const session = useSessionStore()
const themeName = computed(() => resolvePreferredTheme(session.getPreferences))
const props = defineProps<{ project: string }>()
const catalog = useProjectCatalogStore()
const selected = computed(() =>
  catalog.complianceProjects.find((item) => item.slug === props.project)
)

watch(
  selected,
  (item) => {
    if (item) viewPreferences(session.getUser.id, 'certification').save({ recent: item.slug })
  },
  { immediate: true }
)
const settings = useDashboardSettings(
  () => (selected.value ? `${session.getUser.id}>${selected.value.slug}` : undefined),
  browserDashboardSettings
)

function load() {
  void catalog.load().catch(() => undefined) // The store exposes the error and retry state.
}
load()
</script>

<template>
  <CertificationProjectHeading
    :settings="settings"
    :project-name="selected?.name"
    :picker="{
      name: 'compdocsHome',
      query: catalog.complianceProjects.length === 1 ? { picker: '1' } : {}
    }"
    :alternate="{ name: 'compdocs', params: { project } }"
  />
  <n-spin v-if="catalog.status === 'loading' && !selected" />
  <n-alert v-else-if="catalog.error" type="error">
    <ErrorMessage :message="catalog.error" /> <n-button @click="load">Tekrar dene</n-button>
  </n-alert>
  <ComplianceDashboard
    v-else-if="selected"
    :project="project"
    :preferences="viewPreferences(session.getUser.id, 'dashboard-filter', project)"
    :load-dashboard="fetchCompdocDashboard"
    :load-risks="fetchDashboardRisks"
    :load-presentation="fetchPresentation"
    :theme-name="themeName"
    :timeline-display="settings.state"
    :show-slice-labels="settings.state.showSliceLabels"
  />
  <n-empty v-else description="Bu projeye erişiminiz yok." />
</template>
