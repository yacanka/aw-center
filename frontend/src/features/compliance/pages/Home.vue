<script setup lang="ts">
import { computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useSessionStore } from '@/features/session/stores/session'
import { viewPreferences } from '@/shared/utils/viewPreferences'
import { useProjectCatalogStore } from '@/features/projects/stores/projectCatalog'
import { downloadArtwork, downloadTcCertificate } from '../api/compdocFiles'
import { certificationCards, onlyCertificationProject } from '../models/certificationProjects'
import CertificationProjectPicker from '../components/CertificationProjectPicker.vue'

const route = useRoute()
const router = useRouter()
const recentProject = viewPreferences(useSessionStore().getUser.id, 'certification').read().recent
const documents = computed(() => route.query.view === 'documents')
const catalog = useProjectCatalogStore()
const cards = computed(() => certificationCards(catalog.complianceProjects))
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
</template>
