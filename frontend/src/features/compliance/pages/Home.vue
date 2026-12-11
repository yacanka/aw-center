<script setup lang="ts">
import { computed, ref } from 'vue'
import { ArrowDownload24Regular } from '@vicons/fluent'
import { formatApiError } from '@/shared/api/apiError'
import { saveBlobAsFile } from '@/shared/services/download'
import { useProjectCatalogStore } from '@/features/projects/stores/projectCatalog'
import { downloadTcCertificate, exportDashboardJson } from '../api/compdocFiles'
import { certificationCards } from '../models/certificationProjects'
import CertificationProjectPicker from '../components/CertificationProjectPicker.vue'
import DashboardExecutableDownload from '../components/DashboardExecutableDownload.vue'

const catalog = useProjectCatalogStore()
const cards = computed(() => certificationCards(catalog.complianceProjects))
const exporting = ref(false)
const exportError = ref('')

async function downloadDashboardJson() {
  if (exporting.value) return
  exporting.value = true
  exportError.value = ''
  try {
    saveBlobAsFile(await exportDashboardJson(), 'certification-dashboard.json')
  } catch (cause) {
    exportError.value = formatApiError(cause)
  } finally {
    exporting.value = false
  }
}

function load() {
  void catalog.load(true).catch(() => undefined) // The store renders the failure on this page.
}
load()
</script>

<template>
  <CertificationProjectPicker
    :cards="cards"
    :load-certificate="downloadTcCertificate"
    route-name="certificationProject"
    new-tab
    :loading="catalog.status === 'loading'"
    :error="catalog.error"
    @retry="load"
  />
  <n-flex v-if="cards.length" class="tools" align="center">
    <DashboardExecutableDownload :project="cards[0].members[0].slug" />
    <n-button :disabled="exporting" :loading="exporting" @click="downloadDashboardJson">
      <template #icon><ArrowDownload24Regular aria-hidden="true" /></template>
      Download dashboard JSON
    </n-button>
    <router-link :to="{ name: 'docAnalyzer' }" custom v-slot="{ href, navigate }">
      <n-button tag="a" tertiary :href="href" @click="navigate">Doc Analyzer</n-button>
    </router-link>
    <router-link :to="{ name: 'coverpagecreator' }" custom v-slot="{ href, navigate }">
      <n-button tag="a" tertiary :href="href" @click="navigate">Cover Page Creator</n-button>
    </router-link>
  </n-flex>
  <n-alert v-if="exportError" type="error" role="alert">{{ exportError }}</n-alert>
</template>

<style scoped>
.tools {
  margin-block: 16px;
}
</style>
