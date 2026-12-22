<script setup lang="ts">
import { computed } from 'vue'
import CertificationProjectHeading from '../components/CertificationProjectHeading.vue'
import { useProjectCatalogStore } from '@/features/projects/stores/projectCatalog'
import ComplianceDashboard from '../components/ComplianceDashboard.vue'
import { browserDashboardSettings, useDashboardSettings } from '../composables/dashboardSettings'
import { fetchCompdocDashboard, fetchDashboardRisks } from '../api/compdocDashboard'
import { resolvePreferredTheme } from '@/app/services/theme'
import { useSessionStore } from '@/features/session/stores/session'

const session = useSessionStore()
const themeName = computed(() => resolvePreferredTheme(session.getPreferences))
const props = defineProps<{ project: string }>()
const catalog = useProjectCatalogStore()
const selected = computed(() =>
  catalog.complianceProjects.find((item) => item.slug === props.project)
)

const settings = useDashboardSettings(() => selected.value?.slug, browserDashboardSettings)

function load() {
  void catalog.load().catch(() => undefined) // The store exposes the error and retry state.
}
load()
</script>

<template>
  <CertificationProjectHeading
    :settings="settings"
    :project-name="selected?.name"
    :picker="{ name: 'compdocsHome' }"
    :alternate="{ name: 'compdocs', params: { project } }"
  />
  <n-spin v-if="catalog.status === 'loading' && !selected" />
  <n-alert v-else-if="catalog.error" type="error">
    {{ catalog.error }} <n-button @click="load">Tekrar dene</n-button>
  </n-alert>
  <ComplianceDashboard
    v-else-if="selected"
    :project="project"
    :load-dashboard="fetchCompdocDashboard"
    :load-risks="fetchDashboardRisks"
    :theme-name="themeName"
    :timeline-display="settings.state"
    :show-slice-labels="settings.state.showSliceLabels"
  />
  <n-empty v-else description="Bu projeye erişiminiz yok." />
</template>
