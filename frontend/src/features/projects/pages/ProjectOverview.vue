<script setup lang="ts">
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { computed, ref } from 'vue'
import { ArrowDownload24Regular } from '@vicons/fluent'
import { saveBlobAsFile } from '@/shared/services/download'
import DashboardExecutableDownload from '@/features/compliance/components/DashboardExecutableDownload.vue'
import { exportDashboardJson, exportWebDashboardJson } from '@/features/compliance/api/compdocFiles'
import { useSessionStore } from '@/features/session/stores/session'
import ProjectActionButton from '../components/ProjectActionButton.vue'
import ProjectManagement from '../components/ProjectManagement.vue'
import { featureLabels } from '../models/management'
import { DOMAIN_FEATURE, type ProjectRoleDomain } from '../models/projectRegistry'
import { NAlert, NCard, NCollapse, NCollapseItem, NEmpty, NSpace, NSpin, NTag } from 'naive-ui'
import {
  fetchProjectOverview,
  fieldLabels,
  statusLabels,
  type ProjectOverview
} from '../api/projectOverview'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { useProjectCatalogStore } from '../stores/projectCatalog'

const t = useInterfaceText()

const session = useSessionStore()
const catalog = useProjectCatalogStore()
const roleLabels = computed<Record<ProjectRoleDomain, string>>(() => ({
  compliance: t('Your Compliance Docs role'),
  organization: t('Your organization role'),
  jira: t('Your JIRA role')
}))
const roleNames = computed<Record<string, string>>(() => ({
  viewer: t('Viewer'),
  editor: t('Editor'),
  manager: t('Manager'),
  operator: t('Operator'),
  publisher: t('Publisher')
}))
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

const exporting = ref<'web' | 'public' | null>(null)
const exportError = ref<ErrorFeedback>('')
const selectedSlug = ref<string | null>(null)
const exportOptions = computed(() =>
  catalog.complianceProjects.map(({ slug, name }) => ({ value: slug, label: name }))
)
const exportSlug = computed(() => {
  const options = exportOptions.value
  if (options.length === 1) return options[0].value
  return options.find(({ value }) => value === selectedSlug.value)?.value ?? null
})

function selectExportProject(slug: string) {
  selectedSlug.value = slug
  exportError.value = ''
}

async function downloadDashboardJson(format: 'web' | 'public') {
  const slug = exportSlug.value
  if (exporting.value || (format === 'public' && !slug)) return
  exporting.value = format
  exportError.value = ''
  try {
    if (format === 'web') {
      saveBlobAsFile(await exportWebDashboardJson(), 'certification-dashboard-web.json')
    } else if (slug) {
      saveBlobAsFile(await exportDashboardJson(slug), 'certification-dashboard.json')
    }
  } catch (cause) {
    exportError.value = formatApiErrorFeedback(cause)
  } finally {
    exporting.value = null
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
    <n-tab-pane name="manage" :tab="t('Project management')"><ProjectManagement /></n-tab-pane>
    <n-tab-pane name="dashboard" :tab="t('Dashboard')">
      <n-card :title="t('Certification Dashboard')">
        <n-flex v-if="catalog.complianceProjects.length" align="center">
          <DashboardExecutableDownload :project="catalog.complianceProjects[0].slug" />
          <n-select
            :value="exportSlug"
            :options="exportOptions"
            :input-props="{ 'aria-label': t('Dashboard JSON project') }"
            :disabled="!!exporting || exportOptions.length === 1"
            filterable
            :placeholder="t('Select a project for JSON export')"
            style="flex: 1 1 14rem"
            @update:value="selectExportProject"
          />
          <n-button
            :disabled="!exportSlug || !!exporting"
            :loading="exporting === 'public'"
            @click="downloadDashboardJson('public')"
          >
            <template #icon><ArrowDownload24Regular aria-hidden="true" /></template>
            {{ t('Download dashboard JSON') }}
          </n-button>
        </n-flex>
        <n-empty v-else :description="t('No active projects have certification enabled.')" />
        <n-flex v-if="exportOptions.length" align="center" class="web-export">
          <n-button
            :disabled="!!exporting"
            :loading="exporting === 'web'"
            @click="downloadDashboardJson('web')"
          >
            <template #icon><ArrowDownload24Regular aria-hidden="true" /></template>
            {{ t('Download Web Dashboard JSON') }}
          </n-button>
          <n-text depth="2">{{
            t('All accessible projects with real names. Internal use only.')
          }}</n-text>
        </n-flex>
        <n-alert v-if="exportError" type="error" role="alert"
          ><ErrorMessage :message="exportError"
        /></n-alert>
      </n-card>
    </n-tab-pane>
    <n-tab-pane name="overview" :tab="t('Overview')">
      <n-card :title="t('Projects')">
        <template #header-extra>
          <ProjectActionButton action="refresh" :loading="loading" @click="load(true)" />
        </template>
        <n-spin v-if="loading && !projects.length" :aria-label="t('Loading projects')" />
        <n-alert v-else-if="error" type="error" role="alert"
          ><ErrorMessage :message="error"
        /></n-alert>
        <n-empty
          v-else-if="!projects.length"
          :description="t('You have no accessible projects.')"
        />
        <n-space v-else vertical :size="16" :aria-busy="loading">
          <n-collapse>
            <n-collapse-item v-for="project in projects" :key="project.slug" :name="project.slug">
              <template #header>
                <n-space align="center" size="small">
                  <strong>{{ project.name }}</strong>
                  <code>{{ project.slug }}</code>
                  <n-tag v-if="!project.enabled" size="small" type="warning">{{
                    t('Disabled')
                  }}</n-tag>
                  <n-tag v-for="service in project.capabilities" :key="service" size="small">{{
                    t(featureLabels[service])
                  }}</n-tag>
                </n-space>
              </template>
              <dl>
                <template v-for="(label, domain) in roleLabels" :key="domain">
                  <template v-if="project.capabilities.includes(DOMAIN_FEATURE[domain])">
                    <dt>{{ label }}</dt>
                    <dd>{{ roleNames[project.roles[domain] || ''] ?? t('Unassigned') }}</dd>
                  </template>
                </template>
                <template v-if="project.capabilities.includes('jira')">
                  <template v-for="(label, key) in fieldLabels" :key="key">
                    <dt>{{ t(label) }}</dt>
                    <dd v-if="project.configuration[key]">
                      <template
                        v-if="
                          project.configuration[key]!.status !== 'configured' ||
                          project.configuration[key]!.value === undefined
                        "
                      >
                        {{ t(statusLabels[project.configuration[key]!.status]) }}
                      </template>
                      <code v-if="project.configuration[key]!.value !== undefined">{{
                        [project.configuration[key]!.value].flat().join(', ')
                      }}</code>
                    </dd>
                    <dd v-else>{{ t('Not configured') }}</dd>
                  </template>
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
.web-export {
  margin-top: 16px;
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
