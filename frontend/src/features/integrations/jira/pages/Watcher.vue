<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { errorText } from '@/shared/api/errorLanguage'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { computed, h, nextTick, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { Settings20Regular } from '@vicons/fluent'
import { useRouter } from 'vue-router'
import {
  NButton,
  NFlex,
  NTag,
  NText,
  type DataTableColumns,
  type InputInst,
  useThemeVars
} from 'naive-ui'
import type { IJiraTrackedIssue } from '@/features/integrations/jira/models/records'
import { issueReference as normalizeReference } from '../models/issueReference'
import { fetchJiraTrackedIssues } from '../api/jiraRecords'
import { useLatestRequest } from '@/shared/composables/useLatestRequest'
import { useWatcherRecords } from '../composables/useWatcherRecords'
import { useWatcherPreferences } from '../composables/useWatcherPreferences'
import { getStringFilterMenuFunc } from '@/shared/components/table/valueFilterMenus'
import DccReminderDialog from '../components/DccReminderDialog.vue'
import WatcherDetails from '../components/WatcherDetails.vue'
import WatcherSettings from '../components/WatcherSettings.vue'
import WatcherRecordActions from '../components/WatcherRecordActions.vue'
import WatcherStatusSummary from '../components/WatcherStatusSummary.vue'
import WatcherAssessmentDialog from '../components/WatcherAssessmentDialog.vue'
import { fetchJiraProjects, type JiraProject } from '../api/jiraProjects'

const router = useRouter()
const watcherElement = ref<HTMLElement | null>(null)
const compactLayout = ref(true)
const toolsOpen = ref(false)
const filtersVisible = ref(false)
const filterToggle = ref<InstanceType<typeof NButton> | null>(null)
const issueFilterInput = ref<InputInst | null>(null)
async function toggleFilters() {
  filtersVisible.value = !filtersVisible.value
  if (filtersVisible.value && !compactLayout.value) {
    await nextTick()
    issueFilterInput.value?.focus()
  }
}
function closeFilters() {
  filtersVisible.value = false
  filterToggle.value?.$el.focus()
}
let resizeObserver: ResizeObserver | undefined
let resizeFrame = 0
onMounted(() => {
  resizeObserver = new ResizeObserver(([entry]) => {
    cancelAnimationFrame(resizeFrame)
    const compact = entry.contentRect.width <= 900
    if (compact === compactLayout.value) return
    // Swap the layout after this observation cycle to avoid resize feedback loops.
    resizeFrame = requestAnimationFrame(() => {
      compactLayout.value = compact
    })
  })
  if (watcherElement.value) resizeObserver.observe(watcherElement.value)
})

const {
  records,
  pageMeta,
  loading,
  page,
  pageSize,
  selectedRecord,
  filters,
  issueFilter,
  titleFilter,
  listError,
  importVisible,
  issueReference,
  mutationBusy,
  mutationError,
  hasFilters,
  showListTools,
  clearFilters,
  fetchDcc,
  handlePageUpdate,
  handlePageSizeUpdate,
  openImport,
  addIssue: importIssue,
  remove,
  updateFilter,
  statuses,
  statusErrors,
  syncingIds,
  syncing,
  checkedCount,
  syncFinished,
  syncTotal,
  applyStatus,
  syncRow,
  canSyncPage,
  syncPage
} = useWatcherRecords()
const duplicateCheck = useLatestRequest()
const checkingReference = ref(false)
const found = ref<IJiraTrackedIssue | null>(null)
const normalized = computed(() => normalizeReference(issueReference.value))
const key = computed(() => normalized.value?.split('/').pop()?.toUpperCase())
const existing = computed(() => records.value.find((row) => row.issue === key.value) ?? found.value)
watch(
  [issueReference, importVisible],
  () => {
    duplicateCheck.invalidate()
    checkingReference.value = false
    found.value = null
    mutationError.value = ''
  },
  { flush: 'sync' }
)

async function pasted(event: Event) {
  if (
    (event as InputEvent).inputType !== 'insertFromPaste' ||
    !normalized.value ||
    mutationBusy.value
  )
    return
  issueReference.value = normalized.value
  if (
    existing.value ||
    !key.value ||
    (pageMeta.value.count === 0 && !hasFilters.value && !loading.value)
  )
    return
  const current = duplicateCheck.begin()
  checkingReference.value = true
  try {
    const result = await fetchJiraTrackedIssues({ issue: key.value })
    if (current()) found.value = result.results.find((row) => row.issue === key.value) ?? null
  } catch (error) {
    if (current()) mutationError.value = formatApiErrorFeedback(error)
  } finally {
    if (current()) checkingReference.value = false
  }
}

function addIssue() {
  if (checkingReference.value || mutationBusy.value) return
  if (existing.value) {
    const record = existing.value
    importVisible.value = false
    openDetails(record)
  } else void importIssue()
}

const { preferences, preferencesLoading, applyPreferences, loadPreferences, saveOutstanding } =
  useWatcherPreferences()
const reminderDialog = ref<InstanceType<typeof DccReminderDialog> | null>(null)
const assessmentDialog = ref<InstanceType<typeof WatcherAssessmentDialog> | null>(null)
const projects = ref<JiraProject[]>([])
const projectError = ref<ErrorFeedback>('')
async function loadProjects() {
  projectError.value = ''
  try {
    projects.value = await fetchJiraProjects()
  } catch (error) {
    projectError.value = formatApiErrorFeedback(error)
  }
}
onMounted(loadProjects)
const settingsVisible = ref(false)
onBeforeUnmount(() => {
  resizeObserver?.disconnect()
  cancelAnimationFrame(resizeFrame)
})
const theme = useThemeVars()
const themeStyle = computed(() => ({
  '--watcher-border': theme.value.borderColor,
  '--watcher-muted': theme.value.textColor2,
  '--watcher-surface': theme.value.cardColor,
  '--watcher-radius': theme.value.borderRadius,
  '--watcher-font': theme.value.fontFamily
}))
const detailsVisible = ref(false)
const columns = computed<DataTableColumns<IJiraTrackedIssue>>(() => [
  {
    title: 'Issue',
    key: 'issue',
    width: 160,
    filter: true,
    filterMultiple: false,
    filterOptionValue: issueFilter.value || null,
    renderFilterMenu: getStringFilterMenuFunc('issue', filters, updateFilter),
    render: (row) =>
      h('div', { class: 'issue-cell' }, [
        h(NFlex, { align: 'center', size: 8 }, () => [
          h(
            NButton,
            {
              text: true,
              type: 'primary',
              tag: 'a',
              href: row.jira_issue_url ?? undefined,
              target: '_blank',
              rel: 'noopener noreferrer',
              disabled: !row.jira_issue_url
            },
            () => row.issue
          )
        ]),
        h(NText, { depth: 2 }, () => row.project_slugs.map(projectName).join(' · '))
      ])
  },
  {
    title: 'Title',
    key: 'title',
    minWidth: 240,
    filter: true,
    filterMultiple: false,
    filterOptionValue: titleFilter.value || null,
    renderFilterMenu: getStringFilterMenuFunc('title', filters, updateFilter),
    render: (row) => h(NText, { strong: true, class: 'record-title' }, () => row.title)
  },
  {
    title: 'Issue status',
    key: 'issue_status',
    width: 150,
    render: (row) =>
      statuses.value[row.id]
        ? h(
            NTag,
            {
              size: 'small',
              bordered: false,
              type: statuses.value[row.id].issue_completed ? 'success' : 'warning'
            },
            () => statuses.value[row.id].status || 'Unknown status'
          )
        : h(NText, { depth: 2 }, () =>
            syncingIds.value.includes(row.id) ? 'Checking…' : 'Not checked'
          )
  },
  {
    title: 'Subtasks status',
    key: 'status',
    width: 230,
    render: (row) =>
      h(WatcherStatusSummary, {
        status: statuses.value[row.id],
        error: statusErrors.value[row.id],
        busy: syncingIds.value.includes(row.id)
      })
  },
  {
    title: 'Actions',
    key: 'actions',
    width: 280,
    render: (row) =>
      h(WatcherRecordActions, {
        record: row,
        busy: syncing.value || syncingIds.value.includes(row.id),
        onDetails: () => openDetails(row),
        onReminder: () => reminderDialog.value?.open(row),
        onCheck: () => syncRow(row),
        onRemove: () => remove(row)
      })
  }
])
function openTool(tool: string) {
  if (tool === 'assessment') assessmentDialog.value?.open()
  if (tool === 'ecr') void router.push({ name: 'ecrTask' })
}
function projectName(slug: string): string {
  return projects.value.find((project) => project.slug === slug)?.name || slug
}
function openDetails(row: IJiraTrackedIssue): void {
  selectedRecord.value = row
  detailsVisible.value = true
  if (!statuses.value[row.id]) void syncRow(row)
}
function rowProps(row: IJiraTrackedIssue) {
  return {
    onDblclick: (event: MouseEvent) => {
      if ((event.target as HTMLElement).closest('button, a, input')) return
      openDetails(row)
    }
  }
}
onMounted(() => {
  void fetchDcc()
  void loadPreferences()
})
</script>

<template>
  <section ref="watcherElement" class="watcher" :style="themeStyle" aria-label="JIRA Watcher">
    <header class="watcher-header">
      <div>
        <h2>JIRA Watcher</h2>
        <p>Track JIRA issues and follow up on open subtasks.</p>
      </div>
      <n-flex :size="8">
        <n-button v-if="showListTools || listError" type="primary" size="large" @click="openImport"
          >Add JIRA issue</n-button
        >
        <n-button
          :circle="compactLayout"
          size="large"
          aria-label="Watcher settings"
          title="Watcher settings"
          @click="settingsVisible = true"
        >
          <template v-if="compactLayout" #icon><n-icon :component="Settings20Regular" /></template>
          <span v-if="!compactLayout">Watcher settings</span>
        </n-button>
      </n-flex>
    </header>
    <n-modal
      v-model:show="settingsVisible"
      preset="card"
      title="Watcher settings"
      class="app-modal app-modal--large"
    >
      <WatcherSettings
        v-if="settingsVisible"
        :on-record-synced="applyStatus"
        :on-preferences-saved="applyPreferences"
      />
    </n-modal>
    <n-alert v-if="projectError" type="warning" role="alert">
      Project names and assessment options are unavailable.
      <ErrorMessage :message="projectError" />
      <n-button text type="primary" @click="loadProjects">Retry project catalog</n-button>
    </n-alert>
    <div class="watcher-toolbar">
      <n-flex :size="8">
        <n-button
          v-if="showListTools && canSyncPage"
          :loading="syncing"
          :disabled="loading || !records.length"
          @click="syncPage"
          >Sync this page</n-button
        >
        <n-dropdown
          v-if="compactLayout"
          v-model:show="toolsOpen"
          trigger="click"
          :options="[
            { key: 'assessment', label: 'Assessment', disabled: !projects.length },
            { key: 'ecr', label: 'Create from ECR' }
          ]"
          :node-props="() => ({ role: 'menuitem' })"
          :menu-props="() => ({ role: 'menu', 'aria-label': 'Watcher tools' })"
          @select="openTool"
        >
          <n-button aria-haspopup="menu" :aria-expanded="toolsOpen">More tools</n-button>
        </n-dropdown>
        <template v-else-if="!compactLayout">
          <n-button :disabled="!projects.length" @click="assessmentDialog?.open()"
            >Assessment</n-button
          >
          <router-link :to="{ name: 'ecrTask' }" custom v-slot="{ href, navigate }">
            <n-button tag="a" :href="href" @click="navigate">Create from ECR</n-button>
          </router-link>
        </template>
        <n-button
          v-if="showListTools"
          ref="filterToggle"
          :aria-expanded="filtersVisible"
          aria-controls="watcher-filters"
          :type="filtersVisible ? 'primary' : 'default'"
          @click="toggleFilters"
          >Filters</n-button
        >
      </n-flex>
      <n-flex v-if="showListTools" align="center" :size="8">
        <strong>{{ pageMeta.count }} {{ pageMeta.count === 1 ? 'issue' : 'issues' }}</strong>
        <template v-if="hasFilters && !filtersVisible">
          <n-text v-if="issueFilter" class="filter-summary" depth="2"
            >Issue key: {{ issueFilter }}</n-text
          >
          <n-text v-if="titleFilter" class="filter-summary" depth="2"
            >Title: {{ titleFilter }}</n-text
          >
        </template>
        <n-button v-if="hasFilters" size="small" @click="clearFilters">Clear filters</n-button>
        <span v-if="records.length" class="check-summary" role="status" aria-live="polite">{{
          syncing
            ? `Checking ${syncFinished} of ${syncTotal} issues…`
            : `${checkedCount} of ${records.length} checked on this page`
        }}</span></n-flex
      >
    </div>
    <n-form
      v-if="showListTools && filtersVisible"
      id="watcher-filters"
      class="watcher-filters"
      label-placement="top"
      :show-feedback="false"
      @submit.prevent
      @keydown.esc.stop.prevent="closeFilters"
    >
      <n-form-item label="Issue key" :label-props="{ for: 'watcher-issue-filter' }"
        ><n-input
          v-model:value="issueFilter"
          ref="issueFilterInput"
          :input-props="{
            id: 'watcher-issue-filter',
            'aria-label': 'Filter by issue key',
            spellcheck: false
          }"
          placeholder="e.g. CHN-42"
          clearable
      /></n-form-item>
      <n-form-item label="Title" :label-props="{ for: 'watcher-title-filter' }"
        ><n-input
          v-model:value="titleFilter"
          :input-props="{ id: 'watcher-title-filter', 'aria-label': 'Filter by title' }"
          placeholder="Search titles"
          clearable
      /></n-form-item>
    </n-form>
    <n-alert
      v-if="listError"
      type="error"
      role="alert"
      :title="errorText('Could not load tracked issues', 'Takip edilen görevler yüklenemedi')"
    >
      <n-space vertical
        ><n-text><ErrorMessage :message="listError" /></n-text
        ><n-button @click="fetchDcc">{{ errorText('Try again', 'Tekrar dene') }}</n-button></n-space
      >
    </n-alert>
    <n-spin :show="loading">
      <n-empty
        v-if="!records.length && !loading && !listError"
        class="watcher-empty"
        :description="hasFilters ? 'No issues match these filters' : 'Your watchlist is empty'"
      >
        <template #extra
          ><n-space vertical align="center"
            ><n-text>{{
              hasFilters
                ? 'Try a different issue key or title, or clear the filters.'
                : 'Add an existing JIRA issue to follow its progress here.'
            }}</n-text
            ><n-button v-if="!hasFilters" type="primary" @click="openImport"
              >Add JIRA issue</n-button
            ></n-space
          ></template
        >
      </n-empty>
      <template v-else-if="records.length">
        <div v-if="!compactLayout" class="watcher-table">
          <n-data-table
            :columns="columns"
            :data="records"
            :row-key="(row: IJiraTrackedIssue) => row.id"
            :bordered="false"
            remote
            :row-props="rowProps"
            :filter-icon-popover-props="{
              trigger: 'click',
              duration: 250,
              displayDirective: 'show'
            }"
          />
        </div>
        <div v-else class="watcher-cards">
          <article v-for="row in records" :key="row.id" class="watcher-record">
            <n-flex align="center" justify="space-between"
              ><n-button
                text
                tag="a"
                :href="row.jira_issue_url ?? undefined"
                :disabled="!row.jira_issue_url"
                target="_blank"
                rel="noopener noreferrer"
                type="primary"
                >{{ row.issue }}</n-button
              ></n-flex
            >
            <h3>{{ row.title }}</h3>
            <n-text depth="2">{{ row.project_slugs.map(projectName).join(' · ') }}</n-text>
            <n-flex align="center" :size="8">
              <n-text depth="2">Issue status</n-text>
              <n-tag
                v-if="statuses[row.id]"
                :bordered="false"
                :type="statuses[row.id].issue_completed ? 'success' : 'warning'"
                >{{ statuses[row.id].status || 'Unknown status' }}</n-tag
              >
              <n-text v-else>Not checked</n-text>
            </n-flex>
            <WatcherStatusSummary
              :status="statuses[row.id]"
              :error="statusErrors[row.id]"
              :busy="syncingIds.includes(row.id)"
            />
            <WatcherRecordActions
              :record="row"
              :busy="syncing || syncingIds.includes(row.id)"
              @details="openDetails(row)"
              @reminder="reminderDialog?.open(row)"
              @check="syncRow(row)"
              @remove="remove(row)"
            />
          </article>
        </div>
      </template>
    </n-spin>
    <div v-if="pageMeta.count" class="watcher-pagination">
      <n-pagination
        v-model:page="page"
        v-model:page-size="pageSize"
        :item-count="pageMeta.count"
        :page-sizes="[12, 25, 50, 100]"
        :page-slot="3"
        show-size-picker
        :disabled="loading"
        @update:page="handlePageUpdate"
        @update:page-size="handlePageSizeUpdate"
      />
    </div>
    <n-drawer v-model:show="detailsVisible" :width="620" :style="{ maxWidth: '100vw' }">
      <n-drawer-content :title="selectedRecord?.issue || 'Issue details'" closable>
        <template v-if="selectedRecord">
          <n-space vertical :size="20">
            <n-flex
              ><n-button
                :loading="syncingIds.includes(selectedRecord.id)"
                @click="syncRow(selectedRecord)"
                >Refresh status</n-button
              ><n-button
                v-if="selectedRecord.jira_issue_url"
                tag="a"
                :href="selectedRecord.jira_issue_url"
                target="_blank"
                rel="noopener noreferrer"
                >Open in JIRA</n-button
              ></n-flex
            >
            <n-alert v-if="statusErrors[selectedRecord.id]" type="error" role="alert"
              ><ErrorMessage :message="statusErrors[selectedRecord.id]"
            /></n-alert>
            <n-spin
              v-if="syncingIds.includes(selectedRecord.id)"
              description="Loading issue details…"
            />
            <WatcherDetails
              v-else-if="statuses[selectedRecord.id]"
              :key="selectedRecord.id"
              :status="statuses[selectedRecord.id]"
              :preferences="preferences"
              :preferences-loading="preferencesLoading"
              @outstanding="saveOutstanding"
            />
          </n-space>
        </template>
        <template #footer
          ><n-button @click="detailsVisible = false">Close details</n-button></template
        >
      </n-drawer-content>
    </n-drawer>
    <DccReminderDialog ref="reminderDialog" />
    <WatcherAssessmentDialog ref="assessmentDialog" :projects="projects" />
    <n-modal
      v-model:show="importVisible"
      preset="dialog"
      title="Add JIRA issue"
      :mask-closable="!mutationBusy"
      :closable="!mutationBusy"
      :close-on-esc="!mutationBusy"
    >
      <n-p>Track an existing parent issue. Its title and projects are filled from JIRA.</n-p>
      <n-form-item label="JIRA issue URL or key" @input="pasted"
        ><n-input
          v-model:value="issueReference"
          :maxlength="2048"
          :disabled="mutationBusy"
          placeholder="Paste a JIRA browse link or enter CHN-42"
          :input-props="{ 'aria-label': 'JIRA issue URL or key' }"
          @keyup.enter="addIssue"
      /></n-form-item>
      <n-text v-if="existing" role="status"
        >{{ existing.issue }} is already tracked · {{ existing.title }}</n-text
      >
      <n-alert v-if="mutationError" type="error" role="alert"
        ><ErrorMessage :message="mutationError"
      /></n-alert>
      <template #action
        ><n-button :disabled="mutationBusy" @click="importVisible = false">Cancel</n-button
        ><n-button
          type="primary"
          :loading="mutationBusy || checkingReference"
          :disabled="!issueReference.trim()"
          @click="addIssue"
          >{{ existing ? 'Open tracked issue' : 'Add issue' }}</n-button
        ></template
      >
    </n-modal>
  </section>
</template>

<style scoped>
.watcher {
  container-type: inline-size;
  display: grid;
  gap: 20px;
  min-width: 0;
  font-family: var(--watcher-font);
}
.watcher-header,
.watcher-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 16px;
}
h2 {
  margin: 0;
  font-size: 24px;
  font-weight: 600;
}
.watcher-header p {
  margin: 6px 0 0;
  color: var(--watcher-muted);
  line-height: 1.6;
}
.watcher-header {
  padding: 8px 0;
}
.check-summary {
  color: var(--watcher-muted);
}
.watcher-filters {
  display: grid;
  grid-template-columns: minmax(8rem, 14rem) minmax(12rem, 30rem);
  gap: 12px;
  align-items: end;
  padding: 16px;
  border: 1px solid var(--watcher-border);
  border-radius: var(--watcher-radius);
  background: var(--watcher-surface);
}
.watcher-filters :deep(.n-form-item) {
  min-width: 0;
}
.filter-summary {
  overflow-wrap: anywhere;
  min-width: 0;
}
.watcher-toolbar :deep(.n-button) {
  min-height: 40px;
}

.watcher :deep(.issue-cell) {
  display: grid;
  gap: 6px;
  padding: 4px 0;
}
.watcher :deep(.record-title) {
  overflow-wrap: anywhere;
  font-size: 15px;
  line-height: 1.5;
}
.watcher-cards {
  display: grid;
  gap: 12px;
}
.watcher-record {
  display: grid;
  gap: 12px;
  min-width: 0;
  padding: 16px;
  border: 1px solid var(--watcher-border);
  border-radius: var(--watcher-radius);
  background: var(--watcher-surface);
}
.watcher-record h3 {
  margin: 0;
  font-size: 16px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}
.watcher-record > :deep(.n-flex .n-button) {
  min-height: 44px;
}
.watcher-pagination {
  display: flex;
  justify-content: end;
  overflow-x: auto;
  padding: 8px 0;
}
.watcher-empty :deep(.n-empty__description) {
  color: var(--watcher-muted);
  font-weight: 600;
}
.watcher-empty {
  border: 1px solid var(--watcher-border);
  border-radius: var(--watcher-radius);
  background: var(--watcher-surface);
  padding: 40px 16px;
  text-align: center;
}
@container (max-width: 900px) {
  .watcher-filters {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@container (max-width: 480px) {
  .watcher-header > .n-button {
    width: 100%;
  }
  .watcher-filters {
    grid-template-columns: minmax(0, 1fr);
  }
  .watcher-toolbar :deep(.n-button) {
    min-height: 44px;
  }
  .watcher-pagination {
    justify-content: start;
  }
}
</style>
