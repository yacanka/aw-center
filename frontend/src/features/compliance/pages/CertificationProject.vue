<script setup lang="ts">
import { computed } from 'vue'
import CertificationProjectHeading from '../components/CertificationProjectHeading.vue'
import { useProjectCatalogStore } from '@/features/projects/stores/projectCatalog'
import ComplianceDashboard from '../components/ComplianceDashboard.vue'
import { fetchCompdocDashboard } from '../api/compdocDashboard'
import { downloadTcCertificate } from '../api/compdocFiles'
import { resolvePreferredTheme } from '@/app/services/theme'
import { useSessionStore } from '@/features/session/stores/session'

const session = useSessionStore()
const themeName = computed(() => resolvePreferredTheme(session.getPreferences))
const props = defineProps<{ project: string }>()
const catalog = useProjectCatalogStore()
const selected = computed(() =>
  catalog.status === 'ready'
    ? catalog.complianceProjects.find((item) => item.slug === props.project)
    : undefined
)
function load() {
  void catalog.load().catch(() => undefined) // The store exposes the error and retry state.
}
load()
</script>

<template>
  <CertificationProjectHeading
    :project-name="selected?.name"
    :certificate-project="selected?.has_tc_certificate ? selected.slug : undefined"
    :load-certificate="downloadTcCertificate"
    :picker="{ name: 'compdocsHome' }"
    :alternate="{ name: 'compdocs', params: { project } }"
  />
  <n-spin v-if="catalog.status === 'loading'" />
  <n-alert v-else-if="catalog.error" type="error">
    {{ catalog.error }} <n-button @click="load">Tekrar dene</n-button>
  </n-alert>
  <ComplianceDashboard
    v-else-if="selected"
    :project="project"
    :load-dashboard="fetchCompdocDashboard"
    :theme-name="themeName"
  />
  <n-empty v-else description="Bu projeye erişiminiz yok." />
</template>
