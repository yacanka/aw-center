<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useThemeVars } from 'naive-ui'
import { Delete24Regular } from '@vicons/fluent'
import type { IssueProvider } from '../api/issueLookup'
import type { ICompDoc } from '@/features/compliance/models/compdocs'
import { useSessionStore } from '@/features/session/stores/session'
import InlinePersonalIntegrationConnection from '@/features/integrations/components/InlinePersonalIntegrationConnection.vue'
import CompDocActivity from '@/features/compliance/components/CompDocActivity.vue'
import CompDocContextHelp from '@/features/compliance/components/CompDocContextHelp.vue'
import CompDocOverview from '@/features/compliance/components/CompDocOverview.vue'
import CompDocTrackingPanel from '@/features/compliance/components/CompDocTrackingPanel.vue'
import CompDocTransitionPanel from '@/features/compliance/components/CompDocTransitionPanel.vue'
import { withCompdocDisplayStatus } from '@/features/compliance/api/compdocStatus'
import { statusTagColors } from '@/features/compliance/api/compdocStatusColors'
import {
  getCompdocReference,
  humanizeCompdocStatus
} from '@/features/compliance/api/compdocWorkspace'
import './CompDocWorkspace.css'

type WorkspaceTab = 'overview' | 'tracking' | 'transition' | 'activity'

const props = defineProps<{
  show: boolean
  document: ICompDoc | null
  project: string
  issueProviders: IssueProvider[]
  canEdit: boolean
  canDelete: boolean
  initialTab?: WorkspaceTab
}>()
const emit = defineEmits<{
  'update:show': [value: boolean]
  view: [document: ICompDoc]
  edit: [document: ICompDoc]
  delete: [document: ICompDoc]
  changed: []
}>()

const session = useSessionStore()
const displayDocument = computed(() =>
  props.document ? withCompdocDisplayStatus(props.document) : null
)
const statusLabel = computed(
  () => displayDocument.value?.status_label || humanizeCompdocStatus(displayDocument.value?.status)
)
const reference = computed(() => (props.document ? getCompdocReference(props.document) : ''))
const themeVars = useThemeVars()
const statusColor = computed(() =>
  statusTagColors(
    statusLabel.value === 'In Design (date missing)'
      ? 'missing_target'
      : String(displayDocument.value?.status || ''),
    themeVars.value.cardColor
  )
)
const activeTab = ref<WorkspaceTab>('overview')
const canFollow = computed(() => !session.getUser.dashboard_only)

function initialTab() {
  if (props.initialTab === 'tracking' && !canFollow.value) return 'overview'
  if (props.initialTab === 'transition' && !props.canEdit) return 'overview'
  return props.initialTab || 'overview'
}

watch(
  [() => props.document?.id, () => props.initialTab, () => props.show],
  () => {
    activeTab.value = props.show ? initialTab() : 'overview'
  },
  { immediate: true }
)
watch([canFollow, () => props.canEdit], ([tracking, edit]) => {
  if ((!edit && activeTab.value === 'transition') || (!tracking && activeTab.value === 'tracking'))
    activeTab.value = 'overview'
})
</script>

<template>
  <n-drawer
    :show="show"
    width="min(720px, 96vw)"
    placement="right"
    :trap-focus="true"
    @update:show="emit('update:show', $event)"
  >
    <n-drawer-content v-if="document" :key="session.getUser.id" closable :native-scrollbar="false">
      <template #header>
        <n-space vertical :size="5" class="workspace-heading">
          <n-text depth="3" class="workspace-eyebrow">
            {{ project.toUpperCase() }} · COMPLIANCE DOCUMENT
          </n-text>
          <n-ellipsis :line-clamp="2" class="workspace-title">{{
            document.document_name
          }}</n-ellipsis>
          <n-flex align="center" size="small">
            <n-tag :color="statusColor" :bordered="false" size="small">
              {{ statusLabel }}
            </n-tag>
            <n-text depth="3">{{ reference }}</n-text>
          </n-flex>
        </n-space>
      </template>

      <n-tabs v-model:value="activeTab" type="line" animated class="workspace-tabs">
        <n-tab-pane name="overview" tab="Overview" display-directive="show:lazy">
          <div class="workspace-pane-heading">
            <n-text strong>Quick actions</n-text>
            <CompDocContextHelp tab="overview" :active="show && activeTab === 'overview'" />
          </div>
          <CompDocOverview
            :document="document"
            :can-edit="canEdit"
            @view="emit('view', document)"
            @edit="emit('edit', document)"
          />
          <InlinePersonalIntegrationConnection
            v-if="
              show &&
              activeTab === 'overview' &&
              canEdit &&
              session.getUser.dashboard_only &&
              issueProviders.includes('docproof')
            "
            provider="docproof"
            name="DocProof"
          />
        </n-tab-pane>
        <n-tab-pane
          v-if="canFollow"
          name="tracking"
          tab="Tracking & Alerts"
          display-directive="show:lazy"
        >
          <div class="workspace-pane-heading">
            <n-text strong>Tracking & alerts</n-text>
            <CompDocContextHelp
              tab="tracking"
              :checks="issueProviders.length > 0"
              :active="show && activeTab === 'tracking'"
            />
          </div>
          <CompDocTrackingPanel
            :issue-providers="issueProviders"
            :show="show && activeTab === 'tracking'"
            :document="document"
            :project="project"
          />
        </n-tab-pane>
        <n-tab-pane v-if="canEdit" name="transition" tab="Transition" display-directive="show:lazy">
          <div class="workspace-pane-heading">
            <n-text strong>Record transition</n-text>
            <CompDocContextHelp tab="transition" :active="show && activeTab === 'transition'" />
          </div>
          <CompDocTransitionPanel
            :show="show && activeTab === 'transition'"
            :project="project"
            :document="document"
            @changed="emit('changed')"
          />
        </n-tab-pane>
        <n-tab-pane name="activity" tab="Activity" display-directive="show:lazy">
          <div class="workspace-pane-heading">
            <n-text strong>Activity</n-text>
            <CompDocContextHelp tab="activity" :active="show && activeTab === 'activity'" />
          </div>
          <CompDocActivity
            :show="show && activeTab === 'activity'"
            :project="project"
            :document="document"
          />
        </n-tab-pane>
      </n-tabs>

      <template #footer>
        <n-flex justify="space-between" align="center" class="workspace-footer">
          <n-text depth="3">Select another row to switch context.</n-text>
          <n-button
            v-if="canDelete"
            type="error"
            :disabled="!document.id || !document.version"
            ghost
            @click="emit('delete', document)"
          >
            <template #icon>
              <Delete24Regular aria-hidden="true" />
            </template>
            Delete
          </n-button>
        </n-flex>
      </template>
    </n-drawer-content>
  </n-drawer>
</template>
