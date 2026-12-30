<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import type { ThemeName } from '@/app/services/theme'
import CertificationProjectHeading from '@/features/compliance/components/CertificationProjectHeading.vue'
import { useDashboardSettings } from '@/features/compliance/composables/dashboardSettings'
import ComplianceDashboard from '@/features/compliance/components/ComplianceDashboard.vue'
import CertificationCertificatePreview from '@/features/compliance/components/CertificationCertificatePreview.vue'
import CertificationProjectPicker from '@/features/compliance/components/CertificationProjectPicker.vue'
import {
  certificationCards,
  onlyCertificationProject
} from '@/features/compliance/models/certificationProjects'
import { formatApiError } from '@/shared/api/apiError'
import { formatTurkishDateTime } from '@/shared/utils/time'
import {
  readDashboard,
  readDashboardRisks,
  readPresentation,
  readDocuments,
  readSource,
  readArtwork,
  readTcCertificate,
  viewerDashboardSettings,
  type ViewerTheme,
  type ViewerSource
} from './api'
import ViewerDocuments from './ViewerDocuments.vue'

defineProps<{
  themeName: ThemeName
  preference: ViewerTheme
  themeBusy: boolean
  themeError: string
}>()
const emit = defineEmits<{ changeTheme: [value: ViewerTheme] }>()
const themeOptions = [
  { label: 'Sistem', value: 'system' },
  { label: 'Açık', value: 'light' },
  { label: 'Koyu', value: 'dark' }
]
const router = useRouter()
const route = useRoute()
const source = shallowRef<ViewerSource>()
const sourceError = ref('')
const loadingSource = ref(true)
let sourceRequest: AbortController | undefined
const project = computed(() =>
  source.value?.projects.find((item) => item.slug === route.params.project)
)
const cards = computed(() => certificationCards(source.value?.projects ?? []))
const selectingProject = computed(() => route.name === 'projects')
const views = new Map<string, Record<string, unknown>>()
function dashboardPreferences(slug: string) {
  return {
    read: () => views.get(slug) ?? {},
    save: (value: Record<string, unknown>) => {
      views.set(slug, value)
    }
  }
}
const viewingDocuments = computed(() => route.name === 'compdocs')
const settings = useDashboardSettings(
  () => (route.name === 'dashboard' ? project.value?.slug : undefined),
  viewerDashboardSettings
)

async function selectSource(next: ViewerSource) {
  source.value = next
  if (!selectingProject.value && !project.value) {
    await router.replace({ name: 'projects' })
  }
}

async function initialize(refresh = false) {
  sourceRequest?.abort()
  const controller = new AbortController()
  sourceRequest = controller
  loadingSource.value = true
  sourceError.value = ''
  try {
    const next = await readSource(controller.signal, refresh)
    if (controller.signal.aborted) return
    const firstVisit = !source.value && selectingProject.value && route.query.picker !== '1'
    await selectSource(next)
    const onlyProject = onlyCertificationProject(cards.value)
    if (firstVisit && onlyProject && selectingProject.value && !controller.signal.aborted) {
      await router.replace({
        name: route.query.view === 'documents' ? 'compdocs' : 'dashboard',
        params: { project: onlyProject }
      })
    }
  } catch (error) {
    if (!controller.signal.aborted) sourceError.value = formatApiError(error)
  } finally {
    if (!controller.signal.aborted) loadingSource.value = false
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
watch(selectingProject, (selecting) => {
  if (selecting && !loadingSource.value) void initialize()
})
onBeforeUnmount(() => sourceRequest?.abort())
</script>

<template>
  <main class="viewer" :class="{ documents: viewingDocuments }">
    <CertificationProjectHeading
      :settings="settings"
      v-if="!selectingProject"
      :project-name="project?.name"
      :documents="viewingDocuments"
      :picker="{
        name: 'projects',
        query: {
          view: viewingDocuments ? 'documents' : undefined,
          picker: onlyCertificationProject(cards) ? '1' : undefined
        }
      }"
      :alternate="{
        name: viewingDocuments ? 'dashboard' : 'compdocs',
        params: { project: route.params.project }
      }"
    >
      <template #viewer-settings>
        <n-flex justify="space-between" align="center">
          <span id="viewer-theme">Görüntüleyici teması</span>
          <n-select
            aria-labelledby="viewer-theme"
            style="width: 132px"
            :value="preference"
            :options="themeOptions"
            :disabled="themeBusy"
            @update:value="emit('changeTheme', $event)"
          />
        </n-flex>
        <n-alert v-if="themeError" type="warning" role="alert">{{ themeError }}</n-alert>
      </template>
    </CertificationProjectHeading>
    <n-alert v-if="source?.warning" type="warning">{{ source.warning }}</n-alert>
    <CertificationProjectPicker
      v-if="selectingProject"
      :cards="cards"
      :load-artwork="readArtwork"
      :certificate-preview="CertificationCertificatePreview"
      :load-certificate="readTcCertificate"
      :route-name="route.query.view === 'documents' ? 'compdocs' : 'dashboard'"
      :new-tab="route.query.view !== 'documents'"
      :loading="loadingSource"
      :error="sourceError"
      empty-description="Kaynakta görüntülenebilecek proje bulunamadı."
      @retry="initialize(true)"
    />
    <n-spin v-else-if="loadingSource" />
    <template v-else-if="project">
      <ViewerDocuments
        v-if="viewingDocuments"
        :project="project.slug"
        :load-documents="loadDocuments"
      />
      <ComplianceDashboard
        v-else
        retry-label="Kaynağı yenile"
        error-title="Pano yüklenemedi"
        :project="project.slug"
        :load-dashboard="loadDashboard"
        :preferences="dashboardPreferences(project.slug)"
        :load-risks="readDashboardRisks"
        :load-presentation="project.office ? readPresentation : undefined"
        :theme-name="themeName"
        :timeline-display="settings.state"
        :show-slice-labels="settings.state.showSliceLabels"
      />
    </template>
    <n-alert v-else-if="sourceError" type="error">
      {{ sourceError }}
      <n-button @click="initialize(true)">Kaynağı yenile</n-button>
    </n-alert>
    <footer v-if="source">
      <n-text depth="3">
        {{ source.source_kind === 'backup' ? 'Yedekten okundu' : 'Yerel SQLite' }} · Son okuma
        {{ formatTurkishDateTime(source.read_at, true) }}
      </n-text>
    </footer>
  </main>
</template>

<style scoped>
.viewer {
  box-sizing: border-box;
  margin: 0 auto;
  max-width: var(--app-content-max-width);
  padding: var(--app-gutter);
}
.viewer.documents {
  max-width: none;
}
.viewer > .n-alert {
  margin-bottom: 16px;
}
footer {
  margin-top: 16px;
}
</style>
