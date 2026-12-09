<script setup lang="ts">
import { Desktop24Regular, PlugDisconnected20Regular } from '@vicons/fluent'
import JiraIcon from '@/app/components/icons/JiraIcon.vue'
import { computed, onMounted, ref, watch } from 'vue'
import {
  onBeforeRouteLeave,
  onBeforeRouteUpdate,
  useRoute,
  useRouter,
  type LocationQuery
} from 'vue-router'

import { useThemeVars } from 'naive-ui'
import { useMediaQuery } from '@/shared/composables/mediaQuery'
import { useSessionStore } from '@/features/session/stores/session'
import type { ResolvedDocumentIssue } from '../api/documentTemplates'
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
function resolveTab(query: LocationQuery) {
  const requestedTab = query.jira_tab
  if (requestedTab === 'documents' && query.jira_document_tab === 'library')
    return 'templateLibrary'
  if (requestedTab === 'documents' || requestedTab === 'templateLibrary') return requestedTab
  if (requestedTab === 'watcher' && canUseWatcher.value) return 'watcher'
  if (
    canCreateDcc.value &&
    typeof requestedTab === 'string' &&
    operatorTabs.some((tab) => tab.name === requestedTab)
  ) {
    return requestedTab
  }
  if (typeof query.document_job === 'string') return 'documents'
  if (canCreateDcc.value) {
    const jobTab = jobTabs.find(([key]) => typeof query[key] === 'string')
    if (jobTab) return jobTab[1]
  }
  return canUseWatcher.value ? 'watcher' : 'documents'
}

const activeTab = computed(() => resolveTab(route.query))
const listDirty = ref(false)
function confirmListExit() {
  return !listDirty.value || window.confirm('Discard unsaved subtask list changes?')
}
onBeforeRouteLeave(confirmListExit)
onBeforeRouteUpdate((to) => resolveTab(to.query) === 'subtask' || confirmListExit())
watch(
  listDirty,
  (dirty, _, onCleanup) => {
    if (!dirty) return
    const beforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault()
      event.returnValue = ''
    }
    window.addEventListener('beforeunload', beforeUnload)
    onCleanup(() => window.removeEventListener('beforeunload', beforeUnload))
  },
  { flush: 'sync' }
)

const compact = useMediaQuery('(max-width: 760px)')
const section = computed(() => {
  if (activeTab.value === 'templateLibrary') return 'documents'
  return activeTab.value === 'excelSubtask' ? 'subtask' : activeTab.value
})
const sections = computed(() => [
  ...(canUseWatcher.value ? [{ label: 'Watcher', value: 'watcher' }] : []),
  ...(canCreateDcc.value
    ? [
        { label: 'Subtasks', value: 'subtask' },
        { label: 'Meeting Minutes', value: 'minutes' },
        { label: 'DCC Creator', value: 'jira' }
      ]
    : []),
  { label: 'Documents', value: 'documents' }
])
const session = useSessionStore()
const publisher = computed(() =>
  session.hasEffectiveRole('integrations', 'manage_jira_document_templates')
)
const documentView = computed(() =>
  activeTab.value === 'templateLibrary' ? 'library' : 'generate'
)
const templateIssue = ref<ResolvedDocumentIssue | null>(null)
function changeDocumentView(view: string) {
  templateIssue.value = null
  handleTabChange(view === 'library' ? 'templateLibrary' : 'documents')
}
watch(activeTab, (tab) => {
  if (tab !== 'templateLibrary') templateIssue.value = null
})
function startTemplate(issue: ResolvedDocumentIssue) {
  if (!publisher.value) return
  templateIssue.value = issue
  handleTabChange('templateLibrary')
}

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

function toolLocation(tab: string) {
  return { name: 'jira', query: { ...route.query, jira_tab: tab, jira_document_tab: undefined } }
}
function handleTabChange(tab: string): void {
  void router.replace(toolLocation(tab))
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
    <header class="jira-header">
      <h1>Jira workspace</h1>
      <n-button round secondary size="small" @click="openJiraConnection()">
        <span class="connection-dot" aria-hidden="true"></span>
        <span>{{
          jira.jiraConnection.user
            ? `Connected · ${jira.jiraConnection.user.username}`
            : 'Connected'
        }}</span>
      </n-button>
    </header>
    <n-alert v-if="projectCatalog.status === 'error'" type="warning" role="alert">
      <n-space vertical size="small">
        <n-text
          >Project catalog unavailable. Tools that require a project role are disabled.</n-text
        >
        <n-button text type="primary" @click="loadProjects">Retry project catalog</n-button>
      </n-space>
    </n-alert>
    <n-select
      v-if="compact"
      filterable
      :value="section"
      :options="sections"
      aria-label="Jira tool"
      :input-props="{ 'aria-label': 'Jira tool' }"
      @update:value="handleTabChange"
    />
    <nav v-else class="jira-tools" aria-label="Jira tools">
      <router-link
        v-for="tool in sections"
        :key="tool.value"
        custom
        :to="toolLocation(tool.value)"
        replace
        v-slot="{ href, navigate }"
      >
        <a
          :href="href"
          :aria-current="section === tool.value ? 'page' : undefined"
          @click="navigate"
          >{{ tool.label }}</a
        >
      </router-link>
    </nav>
    <div class="jira-panel">
      <Watcher v-if="section === 'watcher'" />
      <MeetingMinutes v-else-if="section === 'minutes'" />
      <DCCCreator v-else-if="section === 'jira'" />
      <template v-else-if="section === 'subtask'">
        <n-radio-group
          :value="activeTab"
          aria-label="Subtask source"
          @update:value="handleTabChange"
        >
          <n-radio-button value="subtask">List</n-radio-button>
          <n-radio-button value="excelSubtask">Excel</n-radio-button>
        </n-radio-group>
        <SubtaskGenerator v-if="activeTab === 'subtask'" @dirty="listDirty = $event" />
        <ExcelSubtaskGenerator v-else />
      </template>
      <template v-else>
        <JiraToolTabs
          :model-value="documentView"
          :tabs="documentTabs"
          label="Document tools"
          @update:model-value="changeDocumentView"
        >
          <template #generate
            ><n-card
              ><JiraDocumentGeneration
                :publisher="publisher"
                @new-template="startTemplate" /></n-card
          ></template>
          <template #library
            ><n-card><JiraTemplateLibrary :initial-issue="templateIssue" /></n-card
          ></template>
        </JiraToolTabs>
      </template>
    </div>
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
.jira-tools {
  display: flex;
  flex-wrap: wrap;
  gap: 0 24px;
  border-bottom: 1px solid v-bind('themeVars.dividerColor');
}
.jira-tools a {
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  color: v-bind('themeVars.textColor2');
  text-decoration: none;
  border-bottom: 2px solid transparent;
}
.jira-tools a:hover,
.jira-tools a[aria-current] {
  color: v-bind('themeVars.primaryColor');
}
.jira-tools a[aria-current] {
  border-color: currentColor;
}
.jira-tools a:focus-visible {
  outline: 2px solid v-bind('themeVars.primaryColor');
  outline-offset: 2px;
}
.jira-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 16px;
  margin-bottom: 16px;
}
.jira-header h1 {
  margin: 0;
  color: v-bind('themeVars.textColor1');
  font-size: 24px;
  font-weight: 600;
}
.connection-dot {
  width: 8px;
  height: 8px;
  margin-right: 8px;
  border-radius: 50%;
  background: v-bind('themeVars.successColor');
}
.jira-panel {
  display: grid;
  gap: 16px;
  grid-template-columns: minmax(0, 1fr);
  margin-top: 16px;
  --jira-entry-width: 45rem;
}
@media (max-width: 760px) {
  .jira-panel :deep(.n-tabs-tab) {
    max-inline-size: 6rem;
    white-space: normal;
    text-align: center;
  }
  .jira-panel :deep(.n-tabs-tab-pad) {
    width: 8px;
  }
}
</style>
