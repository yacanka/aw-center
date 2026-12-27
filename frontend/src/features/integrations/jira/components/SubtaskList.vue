<template>
  <n-alert v-if="contentError" type="error" title="Saved JIRA lists">
    <ErrorMessage :message="contentError" />
    <n-button v-if="!initialized" :disabled="loadingContent" @click="loadSavedLists"
      >Retry loading</n-button
    >
    <n-button v-else :disabled="saving" @click="reloadSavedLists">Reload saved lists</n-button>
  </n-alert>
  <p v-if="loadingContent" role="status">Loading saved lists…</p>
  <section class="list-editor" aria-label="Subtask lists">
    <div class="list-heading">
      <h3>Subtask lists</h3>
      <n-button
        tertiary
        :type="modified ? 'warning' : 'default'"
        :disabled="
          !initialized || loadingContent || saving || renamingListIndex !== null || !modified
        "
        aria-label="Save"
        :aria-busy="saving"
        :loading="saving"
        @click="saveAllList"
      >
        <template #icon><Save24Regular /></template>Save
      </n-button>
    </div>
    <div v-if="renamingListIndex !== null" class="list-controls">
      <n-input
        ref="titleInput"
        v-model:value="listTitleDraft"
        :input-props="{ 'aria-label': 'List name' }"
        @keydown.enter.prevent="commitListTitle(true)"
        @keydown.esc.prevent="cancelListTitleEdit(true)"
      />
      <n-flex :size="6"
        ><n-button @click="cancelListTitleEdit(true)">Cancel</n-button
        ><n-button secondary type="primary" @click="commitListTitle(true)">Rename</n-button></n-flex
      >
    </div>
    <div v-else class="list-controls">
      <n-select
        filterable
        :value="activeList ? activeListTab : null"
        :options="listOptions"
        :disabled="!subtaskLists.length"
        placeholder="Choose a list"
        class="list-picker"
        :input-props="{ 'aria-label': 'Subtask list' }"
        @update:value="handleTabUpdate"
      />
      <n-dropdown
        v-model:show="actionsOpen"
        trigger="click"
        :options="listActions"
        :node-props="() => ({ role: 'menuitem' })"
        :menu-props="() => ({ role: 'menu', 'aria-label': 'List actions' })"
        @select="selectAction"
      >
        <n-button
          :disabled="!initialized || saving || loadingContent"
          ref="actionsButton"
          aria-haspopup="menu"
          :aria-expanded="actionsOpen"
          aria-label="List actions"
          title="List actions"
          ><template #icon><n-icon :component="MoreHorizontal20Regular" /></template
          ><span class="list-actions-label">List actions</span></n-button
        >
      </n-dropdown>
    </div>
    <div v-if="activeList" :key="activeListTab" class="list-content">
      <div class="subtask-tools">
        <n-select
          v-model:value="selectedFieldIdentifiers"
          multiple
          filterable
          clearable
          :options="fieldOptions"
          placeholder="Add Jira fields"
          :input-props="{ 'aria-label': 'Fields shown in this list' }"
          @update:value="handleFieldSelection"
        />
        <details v-if="activeList.list.length" class="bulk-panel">
          <summary>Bulk edit</summary>
          <div class="bulk-editor">
            <div class="subtask-bulk-fields">
              <n-input v-model:value="bulkValues.summary" placeholder="Summary" clearable />
              <jira-field-input
                v-for="field in activeFields"
                :key="`bulk-${field.id}`"
                :field="field"
                :model-value="getBulkFieldValue(field.id)"
                @update:model-value="setBulkFieldValue(field.id, $event)"
              />
            </div>
            <n-button
              class="subtask-tool-button"
              secondary
              :disabled="!Object.keys(bulkChanges).length"
              @click="setBulkValues"
            >
              Apply to {{ activeList.list.length }}
              {{ activeList.list.length === 1 ? 'row' : 'rows' }}
            </n-button>
          </div>
        </details>
      </div>
      <n-divider style="margin: 4px 0 8px" />
      <n-dynamic-input
        :value="activeList.list"
        :on-create="createListItem"
        :on-remove="removeListItem"
      >
        <template #create-button-default>Add subtask row</template>
        <template #default="{ value }">
          <div class="subtask-row-fields">
            <n-input
              v-model:value="value.summary"
              placeholder="Summary"
              @update:value="activateSave"
            />
            <jira-field-input
              v-for="field in activeFields"
              :key="field.id"
              :field="field"
              :model-value="getFieldValue(value, field.id)"
              @update:model-value="setFieldValue(value, field.id, $event)"
              @change="activateSave"
            />
          </div>
        </template>
      </n-dynamic-input>
    </div>
    <n-button v-else-if="initialized" @click="handleTabAdd">New list</n-button>
  </section>
</template>

<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { NAlert, NButton, useThemeVars, type InputInst } from 'naive-ui'
import { MoreHorizontal20Regular, Save24Regular } from '@vicons/fluent'
import JiraFieldInput from './JiraFieldInput.vue'
import type {
  IJiraField,
  ISubtaskItem,
  ISubtaskListItem,
  JiraFieldValue
} from '@/features/integrations/jira/models/jira'
import { useSessionStore } from '@/features/session/stores/session'
import { fetchSavedJiraLists, saveJiraLists } from '../api/jiraSavedLists'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'

const theme = useThemeVars()
const actionsOpen = ref(false)
const titleInput = ref<InputInst | null>(null)
const session = useSessionStore()
const saving = ref(false)
const loadingContent = ref(false)
const initialized = ref(false)
const contentError = ref<ErrorFeedback>('')
const contentVersion = ref(0)
let requestSequence = 0
let disposed = false
onBeforeUnmount(() => {
  disposed = true
  requestSequence++
})
let editVersion = 0

const activeListTab = ref(0)
const modified = ref(false)
const subtaskLists = ref<ISubtaskListItem[]>([])
const selectedFieldIdentifiers = ref<string[]>([])
const renamingListIndex = ref<number | null>(null)
const listTitleDraft = ref('')
let titleEditOwner: number | undefined
const actionsButton = ref<{ $el: HTMLElement } | null>(null)
const bulkValues = ref<ISubtaskItem>({ fields: {} })

const props = defineProps<{
  list?: ISubtaskItem[]
  fields?: IJiraField[]
}>()

const emits = defineEmits<{
  'update:list': [value: ISubtaskItem[]]
  change: []
  dirty: [value: boolean]
}>()

const availableFields = computed(() => mergeFields(props.fields || [], activeFields.value))
const fieldOptions = computed(() =>
  availableFields.value
    .filter((field) => field.id != 'summary')
    .map((field) => ({ label: field.name, value: field.id }))
)
const activeList = computed(() => subtaskLists.value[activeListTab.value])
const unsaved = computed(
  () =>
    initialized.value &&
    (modified.value ||
      (renamingListIndex.value !== null && listTitleDraft.value !== activeList.value?.title))
)
watch(unsaved, (value) => emits('dirty', value), { flush: 'sync' })
onBeforeUnmount(() => emits('dirty', false))

const activeFields = computed(() => activeList.value?.fields || [])
const listOptions = computed(() =>
  subtaskLists.value.map((list, value) => ({ label: list.title, value }))
)
const listActions = computed(() => [
  { label: 'New list', key: 'add' },
  { label: 'Rename list', key: 'rename', disabled: !activeList.value },
  { label: 'Remove list', key: 'remove', disabled: !activeList.value }
])
function selectAction(action: string) {
  if (!initialized.value || saving.value) return
  if (action === 'add') handleTabAdd()
  if (!activeList.value) return
  if (action === 'rename') startListTitleEdit(activeListTab.value)
  if (action === 'remove') handleTabClose(activeListTab.value)
}

watch(
  () => props.fields,
  () => syncActiveFieldsWithLoadedFields()
)

async function saveAllList() {
  if (saving.value || !initialized.value || loadingContent.value) return
  saving.value = true
  const savedVersion = editVersion
  const owner = session.getUser.id
  const sequence = requestSequence
  contentError.value = ''
  try {
    const result = await saveJiraLists({
      lists: JSON.parse(JSON.stringify(subtaskLists.value)),
      version: contentVersion.value
    })
    if (disposed || sequence !== requestSequence || owner !== session.getUser.id) return
    contentVersion.value = result.version
    if (savedVersion === editVersion) modified.value = false
  } catch (error) {
    if (!disposed && sequence === requestSequence && owner === session.getUser.id)
      contentError.value = formatApiErrorFeedback(error)
  } finally {
    if (!disposed && sequence === requestSequence && owner === session.getUser.id)
      saving.value = false
  }
}

function activateSave() {
  editVersion += 1
  modified.value = true
  emits('change')
}

function handleFieldSelection(values: string[]) {
  const list = subtaskLists.value[activeListTab.value]
  if (!list) return
  list.fields = availableFields.value.filter((field) => values.includes(field.id))
  selectedFieldIdentifiers.value = values
  activateSave()
}

function handleTabAdd() {
  subtaskLists.value.push({ title: 'New List', list: [], fields: [] })
  setActiveList(subtaskLists.value.length - 1)
  activateSave()
}

function handleTabClose(name: string | number) {
  cancelListTitleEdit()
  subtaskLists.value.splice(Number(name), 1)
  setActiveList(Math.max(0, Math.min(activeListTab.value, subtaskLists.value.length - 1)))
  activateSave()
}

function handleTabUpdate(name: string | number) {
  cancelListTitleEdit()
  setActiveList(Number(name))
}

function startListTitleEdit(index: number) {
  titleEditOwner = session.getUser.id
  renamingListIndex.value = index
  listTitleDraft.value = subtaskLists.value[index]?.title || ''
  void nextTick(() => titleInput.value?.focus())
}

function commitListTitle(restoreFocus = false) {
  if (titleEditOwner !== session.getUser.id || !initialized.value) {
    cancelListTitleEdit()
    return
  }
  if (renamingListIndex.value == null) return
  const title = listTitleDraft.value.trim() || 'New List'
  subtaskLists.value[renamingListIndex.value].title = title
  cancelListTitleEdit(restoreFocus)
  activateSave()
}

function cancelListTitleEdit(restoreFocus = false) {
  renamingListIndex.value = null
  listTitleDraft.value = ''
  if (restoreFocus) void nextTick(() => actionsButton.value?.$el.focus())
}

function createListItem(index: number) {
  subtaskLists.value[activeListTab.value].list.splice(index, 0, { fields: {} })
  activateSave()
}

function removeListItem(index: number) {
  subtaskLists.value[activeListTab.value].list.splice(index, 1)
  activateSave()
}

function getFieldValue(value: ISubtaskItem, fieldIdentifier: string) {
  return fieldIdentifier == 'assignee'
    ? value.assignee || null
    : ensureFields(value)[fieldIdentifier]
}

function setFieldValue(value: ISubtaskItem, fieldIdentifier: string, fieldValue: JiraFieldValue) {
  if (fieldIdentifier == 'assignee') value.assignee = fieldValue ? String(fieldValue) : ''
  else ensureFields(value)[fieldIdentifier] = fieldValue
}

function getBulkFieldValue(fieldIdentifier: string) {
  return getFieldValue(bulkValues.value, fieldIdentifier)
}

function setBulkFieldValue(fieldIdentifier: string, fieldValue: JiraFieldValue) {
  setFieldValue(bulkValues.value, fieldIdentifier, fieldValue)
}

function setBulkValues() {
  const values = bulkChanges.value
  if (Object.keys(values).length == 0) return
  subtaskLists.value[activeListTab.value]?.list.forEach((item) => applyBulkValues(item, values))
  activateSave()
}

const bulkChanges = computed(() => {
  const values: Record<string, JiraFieldValue> = {}
  if (hasBulkValue(bulkValues.value.summary)) values.summary = bulkValues.value.summary || ''
  for (const field of activeFields.value) {
    const value = getBulkFieldValue(field.id)
    if (value !== undefined && hasBulkValue(value)) values[field.id] = value
  }
  return values
})

function hasBulkValue(value: JiraFieldValue | undefined) {
  return value !== undefined && value !== null && String(value).trim() !== ''
}

function applyBulkValues(item: ISubtaskItem, values: Record<string, JiraFieldValue>) {
  Object.entries(values).forEach(([key, value]) => applyBulkValue(item, key, value))
}

function applyBulkValue(item: ISubtaskItem, key: string, value: JiraFieldValue) {
  if (key == 'summary') item.summary = String(value)
  else if (key == 'assignee') item.assignee = String(value)
  else ensureFields(item)[key] = Array.isArray(value) ? [...value] : value
}

function ensureFields(value: ISubtaskItem) {
  value.fields = value.fields || {}
  return value.fields
}

function setActiveList(index: number) {
  activeListTab.value = index
  bulkValues.value = { fields: {} }
  selectedFieldIdentifiers.value = activeFields.value.map((field) => field.id)
  try {
    localStorage.setItem(`jira>activetab>sglist>${session.getUser.id}`, index.toString())
  } catch {
    /* Storage is optional. */
  }
  emits('update:list', subtaskLists.value[index]?.list || [])
}

function syncActiveFieldsWithLoadedFields() {
  const list = subtaskLists.value[activeListTab.value]
  if (!list) return
  list.fields = mergeFields(props.fields || [], list.fields || []).filter((field) =>
    selectedFieldIdentifiers.value.includes(field.id)
  )
}

function mergeFields(primaryFields: IJiraField[], secondaryFields: IJiraField[]) {
  const fieldsByIdentifier = new Map<string, IJiraField>()
  secondaryFields.forEach((field) => fieldsByIdentifier.set(field.id, field))
  primaryFields.forEach((field) => fieldsByIdentifier.set(field.id, field))
  return Array.from(fieldsByIdentifier.values())
}

async function loadSavedLists() {
  const sequence = ++requestSequence
  const owner = session.getUser.id
  loadingContent.value = true
  contentError.value = ''
  try {
    const result = await fetchSavedJiraLists()
    if (disposed || sequence !== requestSequence || owner !== session.getUser.id) return
    subtaskLists.value = result.lists
    contentVersion.value = result.version
    initialized.value = true
    editVersion = 0
    modified.value = false
    if (!subtaskLists.value.length)
      subtaskLists.value.push({ title: 'New List', list: [], fields: [] })
    let storedTab = 0
    try {
      storedTab = parseInt(
        localStorage.getItem(`jira>activetab>sglist>${session.getUser.id}`) || '0'
      )
    } catch {
      /* Storage is optional. */
    }
    setActiveList(storedTab >= 0 && storedTab < subtaskLists.value.length ? storedTab : 0)
  } catch (error) {
    if (!disposed && sequence === requestSequence && owner === session.getUser.id)
      contentError.value = formatApiErrorFeedback(error)
  } finally {
    if (!disposed && sequence === requestSequence && owner === session.getUser.id)
      loadingContent.value = false
  }
}

function reloadSavedLists() {
  window.$dialog.warning({
    title: 'Reload saved lists?',
    content: 'Your unsaved changes will be replaced by the saved content.',
    positiveText: 'Reload',
    negativeText: 'Keep edits',
    onPositiveClick: () => loadSavedLists()
  })
}

watch(
  () => session.getUser.id,
  () => {
    requestSequence++
    initialized.value = false
    saving.value = false
    cancelListTitleEdit()
    bulkValues.value = { fields: {} }
    selectedFieldIdentifiers.value = []
    contentError.value = ''
    subtaskLists.value = []
    emits('update:list', [])
    if (session.getUser.id) void loadSavedLists()
  }
)
onMounted(loadSavedLists)
</script>

<style scoped>
.list-editor,
.list-content,
.subtask-tools,
.bulk-editor {
  display: grid;
  min-width: 0;
  gap: 12px;
}
.list-editor {
  container-type: inline-size;
}
@container (max-width: 430px) {
  .list-actions-label {
    display: none;
  }
  .list-controls > .list-picker {
    flex: 1 1 100px;
  }
}
.list-heading,
.list-controls {
  display: flex;
  align-items: center;
  gap: 8px;
  justify-content: space-between;
}
.list-heading h3 {
  margin: 0;
  color: v-bind('theme.textColor1');
  font-size: 18px;
  font-weight: 600;
}
.list-controls {
  flex-wrap: wrap;
}
.list-controls > .n-input,
.list-picker {
  min-width: 0;
  flex: 1 1 180px;
}
.bulk-panel {
  background: v-bind('theme.actionColor');
  border: 1px solid v-bind('theme.dividerColor');
  border-radius: v-bind('theme.borderRadius');
}
.bulk-panel summary {
  cursor: pointer;
  padding: 10px 12px;
  color: v-bind('theme.textColor1');
  font-weight: 500;
}
.bulk-panel summary:focus-visible {
  outline: 2px solid v-bind('theme.primaryColor');
}
.bulk-editor {
  padding: 0 12px 12px;
}
.subtask-tool-button {
  justify-self: start;
}
.subtask-bulk-fields,
.subtask-row-fields {
  display: grid;
  gap: 8px 12px;
  grid-template-columns: repeat(auto-fit, minmax(min(160px, 100%), 1fr));
}
.subtask-row-fields {
  flex: 1;
  min-width: 0;
}
</style>
