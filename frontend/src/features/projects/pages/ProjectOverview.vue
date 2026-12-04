<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  NAlert,
  NButton,
  NCard,
  NCollapse,
  NCollapseItem,
  NEmpty,
  NSpace,
  NSpin,
  NTag
} from 'naive-ui'
import {
  configurationErrorMessages,
  fetchProjectOverview,
  fieldLabels,
  statusLabels,
  type ProjectOverview
} from '../api/projectOverview'
import { formatApiError } from '@/shared/api/apiError'
import { useProjectCatalogStore } from '../stores/projectCatalog'

const catalog = useProjectCatalogStore()
const projects = ref<ProjectOverview[]>([])
const loading = ref(false)
const error = ref('')
const services = { jira: 'JIRA', compliance: 'Uygunluk dokümanları', organization: 'Organizasyon' }
const configurationUnavailable = computed(() =>
  projects.value.some((project) => project.configuration.jira_component?.status === 'unavailable')
)
const configurationError = computed(
  () => projects.value.find((project) => project.configuration_error)?.configuration_error
)

async function load(refreshCatalog = false) {
  if (loading.value) return
  loading.value = true
  error.value = ''
  const catalogRefresh = refreshCatalog ? catalog.load(true).catch(() => undefined) : undefined
  try {
    projects.value = await fetchProjectOverview()
  } catch (cause) {
    projects.value = []
    error.value = formatApiError(cause)
  } finally {
    await catalogRefresh
    loading.value = false
  }
}

onMounted(() => load())
</script>

<template>
  <n-card title="Projeler">
    <template #header-extra>
      <n-button
        aria-label="Yenile"
        :aria-busy="loading"
        :loading="loading"
        :disabled="loading"
        @click="load(true)"
      >
        Yenile
      </n-button>
    </template>
    <n-spin v-if="loading && !projects.length" aria-label="Projeler yükleniyor" />
    <n-alert v-else-if="error" type="error" role="alert">{{ error }}</n-alert>
    <n-empty v-else-if="!projects.length" description="Erişebildiğiniz proje bulunmuyor." />
    <n-space v-else vertical :size="16" :aria-busy="loading">
      <n-alert
        v-if="configurationUnavailable"
        type="warning"
        title="Proje yapılandırma dosyası okunamadı."
        role="status"
      >
        <p v-if="configurationError" class="configuration-diagnostic">
          {{ configurationErrorMessages[configurationError] }}
          <code>{{ configurationError }}</code>
        </p>
        Sunucunun kullandığı .env dosyasında <code>PROJECT_CONFIGURATION_FILE</code> ayarını ve JSON
        dosyasını kontrol edin. Dosya yolu değiştiyse sunucuyu yeniden başlatın.
      </n-alert>
      <n-collapse>
        <n-collapse-item v-for="project in projects" :key="project.slug" :name="project.slug">
          <template #header>
            <n-space align="center" size="small">
              <strong>{{ project.name }}</strong>
              <code>{{ project.slug }}</code>
              <n-tag v-if="!project.enabled" size="small" type="warning">Devre dışı</n-tag>
              <n-tag v-for="service in project.capabilities" :key="service" size="small">{{
                services[service]
              }}</n-tag>
            </n-space>
          </template>
          <dl>
            <template v-for="service in project.capabilities" :key="service">
              <dt>{{ services[service] }} rolünüz</dt>
              <dd>{{ project.roles[service] || 'Atanmamış' }}</dd>
            </template>
            <template v-if="project.capabilities.includes('jira')">
              <template v-for="(label, key) in fieldLabels" :key="key">
                <dt>{{ label }}</dt>
                <dd v-if="project.configuration[key]">
                  <template
                    v-if="
                      project.configuration[key]!.status !== 'configured' ||
                      project.configuration[key]!.value === undefined
                    "
                  >
                    {{ statusLabels[project.configuration[key]!.status] }}
                  </template>
                  <code v-if="project.configuration[key]!.value !== undefined">{{
                    [project.configuration[key]!.value].flat().join(', ')
                  }}</code>
                </dd>
                <dd v-else>Tanımlanmamış</dd>
              </template>
            </template>
            <template v-else>
              <dt>JIRA ve DCC yapılandırması</dt>
              <dd>Uygulanmıyor</dd>
            </template>
          </dl>
        </n-collapse-item>
      </n-collapse>
    </n-space>
  </n-card>
</template>

<style scoped>
.configuration-diagnostic {
  margin: 0 0 0.5rem;
}
dl {
  display: grid;
  grid-template-columns: minmax(8rem, 13rem) minmax(0, 1fr);
  gap: 0.5rem 1rem;
}
dd {
  margin: 0;
  overflow-wrap: anywhere;
}
dd code {
  display: block;
}
@media (max-width: 600px) {
  dl {
    grid-template-columns: 1fr;
    gap: 0.15rem;
  }
  dd {
    margin-bottom: 0.6rem;
  }
}
</style>
