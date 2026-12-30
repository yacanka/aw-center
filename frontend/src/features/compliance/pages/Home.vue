<script setup lang="ts">
import { computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useProjectCatalogStore } from '@/features/projects/stores/projectCatalog'
import { downloadArtwork, downloadTcCertificate } from '../api/compdocFiles'
import { certificationCards, onlyCertificationProject } from '../models/certificationProjects'
import CertificationCertificatePreview from '../components/CertificationCertificatePreview.vue'
import CertificationProjectPicker from '../components/CertificationProjectPicker.vue'

const route = useRoute()
const router = useRouter()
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
    :load-artwork="downloadArtwork"
    :certificate-preview="CertificationCertificatePreview"
    :load-certificate="downloadTcCertificate"
    :route-name="documents ? 'compdocs' : 'certificationProject'"
    :title="documents ? 'Compliance Docs' : undefined"
    :loading="catalog.status === 'loading'"
    :error="catalog.error"
    @retry="load"
  />
</template>
