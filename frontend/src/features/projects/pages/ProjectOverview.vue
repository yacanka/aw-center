<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { ref } from 'vue'
import { ArrowDownload24Regular } from '@vicons/fluent'
import { saveBlobAsFile } from '@/shared/services/download'
import DashboardExecutableDownload from '@/features/compliance/components/DashboardExecutableDownload.vue'
import { exportDashboardJson } from '@/features/compliance/api/compdocFiles'
import { useSessionStore } from '@/features/session/stores/session'
import ProjectActionButton from '../components/ProjectActionButton.vue'
import ProjectManagement from '../components/ProjectManagement.vue'
import { moduleLabels as services } from '../models/management'
import { NAlert, NCard, NCollapse, NCollapseItem, NEmpty, NSpace, NSpin, NTag } from 'naive-ui'
import {
  fetchProjectOverview,
  fieldLabels,
  statusLabels,
  type ProjectOverview
} from '../api/projectOverview'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { useProjectCatalogStore } from '../stores/projectCatalog'

const session = useSessionStore()
const catalog = useProjectCatalogStore()
const projects = ref<ProjectOverview[]>([])
const loading = ref(false)
const error = ref<ErrorFeedback>('')
async function load(refresh = false) {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try {
    projects.value = refresh ? await catalog.refreshConfiguration() : await fetchProjectOverview()
  } catch (cause) {
    projects.value = []
    error.value = formatApiErrorFeedback(cause)
  } finally {
    loading.value = false
  }
}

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

const active = ref('manage')
function changeTab(value: string) {
  active.value = value
  if (value === 'overview') void load()
}
</script>

<template>
  <n-tabs
    v-if="session.getUser.is_superuser && !session.getUser.dashboard_only"
    type="line"
    :value="active"
    @update:value="changeTab"
  >
    <n-tab-pane name="manage" tab="Proje yönetimi"><ProjectManagement /></n-tab-pane>
    <n-tab-pane name="dashboard" tab="Dashboard">
      <n-card title="Certification Dashboard">
        <n-flex v-if="catalog.complianceProjects.length" align="center">
          <DashboardExecutableDownload :project="catalog.complianceProjects[0].slug" />
          <n-button :disabled="exporting" :loading="exporting" @click="downloadDashboardJson">
            <template #icon><ArrowDownload24Regular aria-hidden="true" /></template>
            Download dashboard JSON
          </n-button>
        </n-flex>
        <n-empty v-else description="Etkin bir uyumluluk dokümanları projesi bulunamadı." />
        <n-alert v-if="exportError" type="error" role="alert"
          ><ErrorMessage :message="exportError"
        /></n-alert>
      </n-card>
    </n-tab-pane>
    <n-tab-pane name="overview" tab="Genel bakış">
      <n-card title="Projects">
        <template #header-extra>
          <ProjectActionButton action="refresh" :loading="loading" @click="load(true)" />
        </template>
        <n-spin v-if="loading && !projects.length" aria-label="Projeler yükleniyor" />
        <n-alert v-else-if="error" type="error" role="alert"
          ><ErrorMessage :message="error"
        /></n-alert>
        <n-empty v-else-if="!projects.length" description="Erişebildiğiniz proje bulunmuyor." />
        <n-space v-else vertical :size="16" :aria-busy="loading">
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
      </n-card></n-tab-pane
    ></n-tabs
  >
</template>

<style scoped>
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
