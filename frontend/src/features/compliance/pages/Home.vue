<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useSessionStore } from '@/features/session/stores/session'
import { viewPreferences } from '@/shared/utils/viewPreferences'
import { ArrowDownload24Regular } from '@vicons/fluent'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { saveBlobAsFile } from '@/shared/services/download'
import { useProjectCatalogStore } from '@/features/projects/stores/projectCatalog'
import { downloadArtwork, downloadTcCertificate, exportDashboardJson } from '../api/compdocFiles'
import { certificationCards, onlyCertificationProject } from '../models/certificationProjects'
import CertificationProjectPicker from '../components/CertificationProjectPicker.vue'
import DashboardExecutableDownload from '../components/DashboardExecutableDownload.vue'

const route = useRoute()
const router = useRouter()
const recentProject = viewPreferences(useSessionStore().getUser.id, 'certification').read().recent
const documents = computed(() => route.query.view === 'documents')
const catalog = useProjectCatalogStore()
const cards = computed(() => certificationCards(catalog.complianceProjects))
const exporting = ref(false)
const exportError = ref<ErrorFeedback>('')

async function downloadDashboardJson() {
  if (exporting.value) return
  exporting.value = true
  exportError.value = ''
  try {
    saveBlobAsFile(await exportDashboardJson(), 'certification-dashboard.json')
  } catch (cause) {
    exportError.value = formatApiErrorFeedback(cause)
  } finally {
    exporting.value = false
  }
}

function load() {
  void catalog.load(true).catch(() => undefined) // The store renders the failure on this page.
}
load()
watch(
  [() => catalog.status, cards, documents, () => route.query.picker],
  ([status, available, openDocuments, picker]) => {
    const project = onlyCertificationProject(available)
    if (status !== 'ready' || !project || picker === '1' || route.name !== 'compdocsHome') return
    void router.replace({
      name: openDocuments ? 'compdocs' : 'certificationProject',
      params: { project }
    })
  },
  { immediate: true }
)
</script>

<template>
  <CertificationProjectPicker
    :cards="cards"
    :recent-project="recentProject"
    :load-artwork="downloadArtwork"
    :load-certificate="downloadTcCertificate"
    :route-name="documents ? 'compdocs' : 'certificationProject'"
    :title="documents ? 'Compliance Docs' : undefined"
    :loading="catalog.status === 'loading'"
    :error="catalog.error"
    @retry="load"
  />
  <n-flex v-if="cards.length && !documents" class="tools" align="center">
    <DashboardExecutableDownload :project="cards[0].members[0].slug" />
    <n-button :disabled="exporting" :loading="exporting" @click="downloadDashboardJson">
      <template #icon><ArrowDownload24Regular aria-hidden="true" /></template>
      Download dashboard JSON
    </n-button>
    <router-link :to="{ name: 'coverpagecreator' }" custom v-slot="{ href, navigate }">
      <n-button tag="a" tertiary :href="href" @click="navigate">Cover Page Creator</n-button>
    </router-link>
  </n-flex>
  <n-alert v-if="exportError" type="error" role="alert"
    ><ErrorMessage :message="exportError"
  /></n-alert>
</template>

<style scoped>
.tools {
  margin-block: 16px;
}
</style>
