<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import type { ThemeName } from '@/app/services/theme'
import ComplianceDashboard from '@/features/compliance/components/ComplianceDashboard.vue'
import CertificationProjectPicker from '@/features/compliance/components/CertificationProjectPicker.vue'
import { certificationCards } from '@/features/compliance/models/certificationProjects'
import { formatApiError } from '@/shared/api/apiError'
import { formatTurkishDateTime } from '@/shared/utils/time'
import { readDashboard, readDocuments, readSource, type ViewerSource } from './api'
import ViewerDocuments from './ViewerDocuments.vue'

defineProps<{ themeName: ThemeName }>()
const router = useRouter()
const route = useRoute()
const source = shallowRef<ViewerSource>()
const sourceError = ref('')
const loadingSource = ref(true)
const bootstrap = new AbortController()
const project = computed(() =>
  source.value?.projects.find((item) => item.slug === route.params.project)
)
const cards = computed(() => certificationCards(source.value?.projects ?? []))
const selectingProject = computed(() => route.name === 'projects')
const viewingDocuments = computed(() => route.name === 'compdocs')

async function selectSource(next: ViewerSource) {
  source.value = next
  if (!selectingProject.value && !project.value) {
    await router.replace({ name: 'projects' })
  }
}

async function initialize(refresh = false) {
  loadingSource.value = true
  sourceError.value = ''
  try {
    const next = await readSource(bootstrap.signal, refresh)
    if (!bootstrap.signal.aborted) await selectSource(next)
  } catch (error) {
    if (!bootstrap.signal.aborted) sourceError.value = formatApiError(error)
  } finally {
    loadingSource.value = false
  }
}

// Publish the new source timestamp together with the successfully loaded project view.
async function loadProject<T>(
  reader: (slug: string, signal: AbortSignal) => Promise<T>,
  slug: string,
  signal: AbortSignal,
  refresh: boolean
): Promise<T> {
  const next = refresh ? await readSource(signal, true) : undefined
  signal.throwIfAborted()
  if (next && !next.projects.some((item) => item.slug === slug)) {
    await selectSource(next)
    throw new Error('Proje güncel kaynakta bulunamadı.')
  }
  const result = await reader(slug, signal)
  signal.throwIfAborted()
  if (next) await selectSource(next)
  return result
}

const loadDashboard = (slug: string, signal: AbortSignal, refresh: boolean) =>
  loadProject(readDashboard, slug, signal, refresh)
const loadDocuments = (slug: string, signal: AbortSignal, refresh: boolean) =>
  loadProject(readDocuments, slug, signal, refresh)

onMounted(() => initialize())
onBeforeUnmount(() => bootstrap.abort())
</script>

<template>
  <main class="viewer" :style="{ colorScheme: themeName }">
    <header>
      <n-flex v-if="!selectingProject" align="center" justify="space-between">
        <h1>
          Certification Dashboard <template v-if="project">· {{ project.name }}</template>
        </h1>
        <n-flex align="center">
          <router-link
            custom
            :to="{ name: 'projects', query: viewingDocuments ? { view: 'documents' } : {} }"
            v-slot="{ href, navigate }"
          >
            <n-button tag="a" secondary :href="href" @click="navigate">Proje seçimi</n-button>
          </router-link>
          <router-link
            v-if="project"
            custom
            :to="{
              name: viewingDocuments ? 'dashboard' : 'compdocs',
              params: { project: project.slug }
            }"
            v-slot="{ href, navigate }"
          >
            <n-button tag="a" secondary :href="href" @click="navigate">{{
              viewingDocuments ? 'Dashboard' : 'Proje dokümanları'
            }}</n-button>
          </router-link>
        </n-flex>
      </n-flex>
      <n-text v-if="source" depth="3">
        {{ source.source_kind === 'backup' ? 'Yedekten okundu' : 'Yerel SQLite' }} · Son okuma
        {{ formatTurkishDateTime(source.read_at, true) }}
      </n-text>
    </header>
    <n-alert v-if="source?.warning" type="warning">{{ source.warning }}</n-alert>
    <CertificationProjectPicker
      v-if="selectingProject"
      :cards="cards"
      :route-name="route.query.view === 'documents' ? 'compdocs' : 'dashboard'"
      :loading="loadingSource"
      :error="sourceError"
      empty-description="Kaynakta görüntülenebilecek proje bulunamadı."
      @retry="initialize(true)"
    >
      <template #empty-actions><n-button @click="initialize(true)">Yenile</n-button></template>
    </CertificationProjectPicker>
    <n-spin v-else-if="loadingSource" />
    <template v-else-if="project">
      <ViewerDocuments
        v-if="viewingDocuments"
        :project="project.slug"
        :load-documents="loadDocuments"
      />
      <ComplianceDashboard
        v-else
        :project="project.slug"
        :load-dashboard="loadDashboard"
        :theme-name="themeName"
        keep-last-result
      />
    </template>
    <n-alert v-else-if="sourceError" type="error">
      {{ sourceError }}
      <n-button @click="initialize(true)">Yenile</n-button>
    </n-alert>
  </main>
</template>

<style scoped>
.viewer {
  box-sizing: border-box;
  margin: 0 auto;
  max-width: 1600px;
  padding: clamp(12px, 3vw, 40px);
}
header,
.viewer > .n-alert {
  margin-bottom: 16px;
}
h1 {
  margin: 0 0 4px;
  font-size: clamp(1.35rem, 3vw, 2rem);
}
</style>
