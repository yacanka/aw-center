<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'
import { useThemeVars } from 'naive-ui'
import { ArrowReset24Regular, Delete24Regular } from '@vicons/fluent'
import type { ICompDoc } from '@/features/compliance/models/compdocs'
import { provideDocumentOptions } from '@/features/compliance/composables/useDocumentOptions'
import { useSessionStore } from '@/features/session/stores/session'
import CompDocActivity from '@/features/compliance/components/CompDocActivity.vue'
import CompDocContextHelp from '@/features/compliance/components/CompDocContextHelp.vue'
import CompDocOverview from '@/features/compliance/components/CompDocOverview.vue'
import CompDocReviewPanel from '@/features/compliance/components/CompDocReviewPanel.vue'
import CompDocTrackingPanel from '@/features/compliance/components/CompDocTrackingPanel.vue'
import CompDocTransitionPanel from '@/features/compliance/components/CompDocTransitionPanel.vue'
import CompDocWorkPanel from '@/features/compliance/components/CompDocWorkPanel.vue'
import { withCompdocDisplayStatus } from '@/features/compliance/api/compdocStatus'
import { statusTagColors } from '@/features/compliance/api/compdocStatusColors'
import {
  getCompdocReference,
  humanizeCompdocStatus
} from '@/features/compliance/api/compdocWorkspace'
import './CompDocWorkspace.css'

type WorkspaceTab = 'overview' | 'tracking' | 'ownership' | 'reviews' | 'transition' | 'activity'

const props = defineProps<{
  show: boolean
  document: ICompDoc | null
  project: string
  canEdit: boolean
  canDelete: boolean
  initialTab?: WorkspaceTab
}>()
const emit = defineEmits<{
  'update:show': [value: boolean]
  view: [document: ICompDoc]
  edit: [document: ICompDoc]
  export: []
  delete: [document: ICompDoc]
  changed: []
}>()

const session = useSessionStore()
provideDocumentOptions(props, () => session.getUser.id)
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

const trackingPanel = ref<InstanceType<typeof CompDocTrackingPanel>>()
const confirmLeave = async () =>
  !props.show || (await trackingPanel.value?.confirmLeave()) !== false
onBeforeRouteLeave(confirmLeave)
onBeforeRouteUpdate((to, from) => {
  if (to.params.project !== from.params.project || to.query.document !== from.query.document)
    return confirmLeave()
})
async function changeVisibility(visible: boolean) {
  if (visible || (await confirmLeave())) emit('update:show', visible)
}

async function changeArchive() {
  if (props.document && (await confirmLeave())) emit('delete', props.document)
}

watch(
  () => props.document?.id,
  () => (activeTab.value = props.initialTab || 'overview')
)
watch(
  () => props.initialTab,
  (tab) => {
    if (props.show && tab) activeTab.value = tab
  }
)
watch(
  () => props.show,
  (show) => {
    if (!show) activeTab.value = 'overview'
  }
)
watch(
  () => props.canEdit,
  (canEdit) => {
    if (!canEdit && activeTab.value === 'transition') activeTab.value = 'overview'
  }
)
</script>

<template>
  <n-drawer
    :show="show"
    width="min(720px, 96vw)"
    placement="right"
    :trap-focus="true"
    @update:show="changeVisibility"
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
            @export="emit('export')"
          />
        </n-tab-pane>
        <n-tab-pane name="tracking" tab="Tracking & Alerts" display-directive="show:lazy">
          <div class="workspace-pane-heading">
            <n-text strong>Tracking & alerts</n-text>
            <CompDocContextHelp tab="tracking" :active="show && activeTab === 'tracking'" />
          </div>
          <CompDocTrackingPanel
            ref="trackingPanel"
            :show="show && activeTab === 'tracking'"
            :document="document"
            :project="project"
            :can-edit="canEdit"
          />
        </n-tab-pane>
        <n-tab-pane name="ownership" tab="Ownership" display-directive="show:lazy">
          <div class="workspace-pane-heading">
            <n-text strong>Ownership & next action</n-text>
            <CompDocContextHelp tab="ownership" :active="show && activeTab === 'ownership'" />
          </div>
          <CompDocWorkPanel
            :show="show && activeTab === 'ownership'"
            :project="project"
            :document="document"
            :can-edit="canEdit"
            @changed="emit('changed')"
          />
        </n-tab-pane>
        <n-tab-pane name="reviews" tab="Review & Approval" display-directive="show:lazy">
          <div class="workspace-pane-heading">
            <n-text strong>Review & approval</n-text>
            <CompDocContextHelp tab="reviews" :active="show && activeTab === 'reviews'" />
          </div>
          <CompDocReviewPanel
            :show="show && activeTab === 'reviews'"
            :project="project"
            :document="document"
            :can-edit="canEdit"
            @changed="emit('changed')"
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
            :type="document.is_archived ? 'success' : 'error'"
            ghost
            @click="changeArchive"
          >
            <template #icon>
              <ArrowReset24Regular v-if="document.is_archived" />
              <Delete24Regular v-else />
            </template>
            {{ document.is_archived ? 'Restore' : 'Archive' }}
          </n-button>
        </n-flex>
      </template>
    </n-drawer-content>
  </n-drawer>
</template>
