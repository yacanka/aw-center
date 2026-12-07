<script setup lang="ts">
import { Desktop24Regular, PlugDisconnected20Regular } from '@vicons/fluent'
import { useThemeVars } from 'naive-ui'
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import JiraIcon from '@/app/components/icons/JiraIcon.vue'
import { formatApiError } from '@/shared/api/apiError'
import JiraDocumentGeneration from '../components/JiraDocumentGeneration.vue'
import JiraTemplateLibrary from '../components/JiraTemplateLibrary.vue'
import JiraToolTabs from '../components/JiraToolTabs.vue'
import { useJiraConnectionNavigation } from '../composables/useJiraConnectionNavigation'
import { useJiraStore } from '../stores/jira'
import DCCCreator from '@/features/integrations/jira/pages/DCCCreator.vue'
import MeetingMinutes from './MeetingMinutes.vue'
import Watcher from '@/features/integrations/jira/pages/Watcher.vue'
import SubtaskGenerator from '@/features/integrations/jira/pages/SubtaskGenerator.vue'
import ExcelSubtaskGenerator from '@/features/integrations/jira/pages/ExcelSubtaskGenerator.vue'
import { useProjectCatalogStore } from '@/features/projects/stores/projectCatalog'
import { hasProjectJiraRole } from '@/features/projects/models/projectRegistry'

const operatorTabs = [
  { name: 'minutes', label: 'Meeting Minutes' },
  { name: 'jira', label: 'DCC Creator' },
  { name: 'subtask', label: 'Subtask Generator (List)' },
  { name: 'excelSubtask', label: 'Subtask Generator (Excel)' }
]
const documentTabs = [
  { name: 'generate', label: 'Generate document' },
  { name: 'library', label: 'Template library' }
]
const jobTabs = [
  ['minutes_job', 'minutes'],
  ['subtask_job', 'subtask'],
  ['excel_subtask_job', 'excelSubtask'],
  ['dcc_job', 'jira']
]
const route = useRoute()
const router = useRouter()
const themeVars = useThemeVars()
const projectCatalog = useProjectCatalogStore()
const jira = useJiraStore()
const { openJiraConnection } = useJiraConnectionNavigation()
const initializing = ref(true)
const connectionError = ref('')
const canUseWatcher = computed(() => projectCatalog.hasAnyRole('jira'))
const canCreateDcc = computed(
  () =>
    canUseWatcher.value &&
    projectCatalog.jiraProjects.some((project) =>
      hasProjectJiraRole(project.roles.jira, 'operator')
    )
)
const toolTabs = computed(() => [
  ...(canUseWatcher.value ? [{ name: 'watcher', label: 'Watcher' }] : []),
  ...(canCreateDcc.value ? operatorTabs : []),
  { name: 'documents', label: 'Documents' }
])
const documentTab = computed({
  get: () => (route.query.jira_document_tab === 'library' ? 'library' : 'generate'),
  set: (tab: string) => {
    void router.replace({ query: { ...route.query, jira_document_tab: tab } })
  }
})
const activeTab = computed(() => {
  const requestedTab = route.query.jira_tab
  if (requestedTab === 'documents') return 'documents'
  if (requestedTab === 'watcher' && canUseWatcher.value) return 'watcher'
  if (
    canCreateDcc.value &&
    typeof requestedTab === 'string' &&
    operatorTabs.some((tab) => tab.name === requestedTab)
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
    const connection = await jira.restoreJiraConnection()
    if (connection.state === 'connected') {
      await loadProjects()
    }
  } catch (error) {
    connectionError.value = formatApiError(error)
  } finally {
    initializing.value = false
  }
}

async function loadProjects(): Promise<void> {
  await projectCatalog.load().catch(() => undefined)
}

function handleTabChange(tab: string): void {
  void router.replace({ query: { ...route.query, jira_tab: tab } })
}

onMounted(initialize)
</script>

<template>
  <n-spin v-if="initializing" role="status" description="Loading JIRA tools…" />
  <section
    v-else-if="!jira.isJiraConnected"
    class="jira-connection-entry"
    aria-labelledby="jira-connection-title"
  >
    <n-card content-style="padding: clamp(16px, 4cqi, 32px)">
      <div class="jira-connection-layout">
        <div class="jira-connection-copy">
          <n-h1 id="jira-connection-title">Connect to JIRA</n-h1>
          <p>Use a Personal Access Token or Session ID to open your JIRA tools.</p>
          <n-alert v-if="connectionError" class="app-long-content" type="warning" role="alert">
            {{ connectionError }}
          </n-alert>
          <div class="jira-connection-action">
            <n-button class="jira-connection-button" type="primary" @click="openJiraConnection()">
              Connect in Integration Hub
            </n-button>
            <p class="jira-connection-note">After connecting, you’ll return here automatically.</p>
          </div>
        </div>
        <div class="jira-connection-diagram" aria-hidden="true">
          <div class="jira-connection-endpoint">
            <span class="jira-connection-endpoint-icon">
              <n-icon :component="Desktop24Regular" :size="24" />
            </span>
            <span>AW Center</span>
          </div>
          <div class="jira-connection-link">
            <n-icon :component="PlugDisconnected20Regular" :size="20" />
          </div>
          <div class="jira-connection-endpoint">
            <span class="jira-connection-endpoint-icon">
              <n-icon :component="JiraIcon" :size="22" />
            </span>
            <span>JIRA</span>
          </div>
        </div>
      </div>
    </n-card>
  </section>
  <template v-else>
    <n-alert v-if="projectCatalog.status === 'error'" type="warning" role="alert">
      <n-space vertical size="small">
        <n-text
          >Project catalog unavailable. Tools that require a project role are disabled.</n-text
        >
        <n-button text type="primary" @click="loadProjects">Retry project catalog</n-button>
      </n-space>
    </n-alert>
    <JiraToolTabs
      :model-value="activeTab"
      :tabs="toolTabs"
      label="JIRA tools"
      @update:model-value="handleTabChange"
    >
      <template #watcher>
        <Watcher />
      </template>
      <template #minutes>
        <MeetingMinutes />
      </template>
      <template #jira>
        <DCCCreator />
      </template>
      <template #subtask>
        <SubtaskGenerator />
      </template>
      <template #excelSubtask>
        <ExcelSubtaskGenerator />
      </template>
      <template #documents>
        <n-card class="app-page-container">
          <JiraToolTabs v-model="documentTab" :tabs="documentTabs" label="Document tools">
            <template #generate>
              <JiraDocumentGeneration />
            </template>
            <template #library>
              <JiraTemplateLibrary />
            </template>
          </JiraToolTabs>
        </n-card>
      </template>
    </JiraToolTabs>
  </template>
</template>

<style scoped>
.jira-connection-entry {
  container: jira-connection / inline-size;
  margin-block-start: clamp(12px, 4vh, 36px);
  margin-inline: auto;
  inline-size: min(100%, 760px);
}

.jira-connection-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: clamp(16px, 4cqi, 32px);
}

.jira-connection-copy {
  display: grid;
  align-content: center;
  gap: 12px;
  text-align: start;
  overflow-wrap: anywhere;
}

.jira-connection-copy h1,
.jira-connection-copy p {
  margin: 0;
}

.jira-connection-copy h1 {
  font-size: clamp(24px, 5cqi, 32px);
  line-height: 1.25;
}

.jira-connection-copy p {
  color: v-bind('themeVars.textColor2');
}

.jira-connection-action {
  display: grid;
  justify-items: start;
  gap: 8px;
  margin-block-start: 4px;
}

.jira-connection-note {
  font-size: v-bind('themeVars.fontSizeSmall');
}

.jira-connection-diagram {
  --endpoint-size: 44px;

  display: grid;
  grid-template-columns: minmax(max-content, 1fr) minmax(0, 1fr) minmax(max-content, 1fr);
  align-content: center;
  gap: 4px;
  padding: clamp(12px, 3cqi, 24px);
  border: 1px solid v-bind('themeVars.borderColor');
  border-radius: v-bind('themeVars.borderRadius');
  background: v-bind('themeVars.actionColor');
  color: v-bind('themeVars.textColor2');
  font-size: v-bind('themeVars.fontSizeSmall');
  text-align: center;
}

.jira-connection-endpoint {
  display: grid;
  justify-items: center;
  gap: 8px;
}

.jira-connection-endpoint-icon {
  display: grid;
  place-items: center;
  inline-size: var(--endpoint-size);
  block-size: var(--endpoint-size);
  border: 1px solid v-bind('themeVars.borderColor');
  border-radius: v-bind('themeVars.borderRadius');
  background: v-bind('themeVars.cardColor');
  color: v-bind('themeVars.primaryColor');
}

.jira-connection-link {
  display: flex;
  align-items: center;
  gap: 4px;
  block-size: var(--endpoint-size);
}

.jira-connection-link::before,
.jira-connection-link::after {
  content: '';
  flex: 1;
  border-block-start: 1px dashed v-bind('themeVars.textColor3');
}

@container jira-connection (max-width: 360px) {
  .jira-connection-button {
    inline-size: 100%;
    padding-inline: 8px;
  }
}

@container jira-connection (min-width: 600px) {
  .jira-connection-layout {
    grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr);
  }
}
</style>
