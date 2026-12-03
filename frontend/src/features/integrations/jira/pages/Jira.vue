<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import JiraConnection from '@/features/integrations/jira/components/JiraConnection.vue'
import JiraDocumentGeneration from '../components/JiraDocumentGeneration.vue'
import JiraTemplateLibrary from '../components/JiraTemplateLibrary.vue'
import DCCCreator from '@/features/integrations/jira/pages/DCCCreator.vue'
import MeetingMinutes from './MeetingMinutes.vue'
import Watcher from '@/features/integrations/jira/pages/Watcher.vue'
import SubtaskGenerator from '@/features/integrations/jira/pages/SubtaskGenerator.vue'
import ExcelSubtaskGenerator from '@/features/integrations/jira/pages/ExcelSubtaskGenerator.vue'
import { useProjectCatalogStore } from '@/features/projects/stores/projectCatalog'
import { hasProjectJiraRole } from '@/features/projects/models/projectRegistry'

const operatorTabs = ['minutes', 'jira', 'subtask', 'excelSubtask']
const jobTabs = [
  ['minutes_job', 'minutes'],
  ['subtask_job', 'subtask'],
  ['excel_subtask_job', 'excelSubtask'],
  ['dcc_job', 'jira']
]
const route = useRoute()
const router = useRouter()
const projectCatalog = useProjectCatalogStore()
const initializing = ref(true)
const canUseWatcher = computed(() => projectCatalog.hasAnyRole('jira'))
const canCreateDcc = computed(
  () =>
    canUseWatcher.value &&
    projectCatalog.jiraProjects.some((project) =>
      hasProjectJiraRole(project.roles.jira, 'operator')
    )
)
const activeTab = computed(() => {
  const requestedTab = route.query.jira_tab
  if (requestedTab === 'documents') return 'documents'
  if (requestedTab === 'watcher' && canUseWatcher.value) return 'watcher'
  if (
    canCreateDcc.value &&
    typeof requestedTab === 'string' &&
    operatorTabs.includes(requestedTab)
  ) {
    return requestedTab
  }
  if (typeof route.query.document_job === 'string') return 'documents'
  if (canCreateDcc.value) {
    const jobTab = jobTabs.find(([query]) => typeof route.query[query] === 'string')
    if (jobTab) return jobTab[1]
  }
  return canUseWatcher.value ? 'watcher' : 'documents'
})

async function initialize(): Promise<void> {
  try {
    await projectCatalog.load()
  } catch {
    // Documents can still be used while project roles are unavailable.
  } finally {
    initializing.value = false
  }
}

function handleTabChange(tab: string): void {
  void router.replace({ query: { ...route.query, jira_tab: tab } })
}

onMounted(initialize)
</script>

<template>
  <n-spin v-if="initializing" />
  <JiraConnection v-else v-slot="{ connected }">
    <n-alert v-if="projectCatalog.status === 'error'" type="warning">
      Project catalog unavailable. Tools that require a project role are disabled.
    </n-alert>
    <n-tabs :value="activeTab" placement="top" style="width: 100%" @update:value="handleTabChange">
      <n-tab-pane v-if="canUseWatcher" name="watcher" tab="Watcher">
        <template v-if="connected">
          <n-divider style="margin: 0 0 10px" />
          <Watcher />
        </template>
      </n-tab-pane>
      <n-tab-pane v-if="canCreateDcc" name="minutes" tab="Meeting Minutes">
        <MeetingMinutes v-if="connected" />
      </n-tab-pane>
      <n-tab-pane v-if="canCreateDcc" name="jira" tab="DCC Creator">
        <template v-if="connected">
          <n-divider style="margin: 0 0 10px" />
          <DCCCreator />
        </template>
      </n-tab-pane>
      <n-tab-pane v-if="canCreateDcc" name="subtask" tab="Subtask Generator (List)">
        <template v-if="connected">
          <n-divider style="margin: 0 0 10px" />
          <SubtaskGenerator />
        </template>
      </n-tab-pane>
      <n-tab-pane v-if="canCreateDcc" name="excelSubtask" tab="Subtask Generator (Excel)">
        <template v-if="connected">
          <n-divider style="margin: 0 0 10px" />
          <ExcelSubtaskGenerator />
        </template>
      </n-tab-pane>
      <n-tab-pane name="documents" tab="Documents">
        <n-card class="app-page-container">
          <n-tabs type="line" default-value="generate">
            <n-tab-pane name="generate" tab="Generate document">
              <JiraDocumentGeneration v-if="connected" />
            </n-tab-pane>
            <n-tab-pane name="library" tab="Template library">
              <JiraTemplateLibrary />
            </n-tab-pane>
          </n-tabs>
        </n-card>
      </n-tab-pane>
    </n-tabs>
  </JiraConnection>
</template>

<style scoped>
:deep(.no-mask .n-modal-mask) {
  display: none !important;
}
</style>
