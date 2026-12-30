<template>
  <n-button
    v-if="!documentsOnly || searchProject"
    class="command-trigger"
    round
    size="small"
    secondary
    type="primary"
    :aria-label="t(documentsOnly ? 'Search documents' : 'Quick command')"
    aria-haspopup="dialog"
    :aria-expanded="visible"
    @click="openPalette"
  >
    <template #icon
      ><n-icon><Search24Regular /></n-icon
    ></template>
    <span class="command-label">{{ t(documentsOnly ? 'Search documents' : 'Quick command') }}</span>
  </n-button>
  <n-modal
    v-model:show="visible"
    preset="card"
    :title="t(documentsOnly ? 'Search documents' : 'Quick command')"
    class="command-modal"
  >
    <n-checkbox v-if="searchProject && !documentsOnly" v-model:checked="searchDocuments">{{
      t('Search documents in {project}').replace('{project}', searchProject)
    }}</n-checkbox>
    <n-input
      ref="inputReference"
      v-model:value="query"
      clearable
      autofocus
      :input-props="{
        role: 'combobox',
        'aria-autocomplete': 'list',
        'aria-expanded': visible,
        'aria-controls': 'command-results',
        'aria-activedescendant': matches.length ? 'command-option-' + activeIndex : undefined,
        'aria-label': t('Search application commands')
      }"
      :placeholder="
        searchDocuments ? t('Search documents') : t('Search a tool, process, or integration…')
      "
      @keydown="handleSearchKeydown"
    />
    <div v-if="matches.length" id="command-results" class="command-results" role="listbox">
      <button
        v-for="(command, index) in matches"
        :key="command.path"
        :id="'command-option-' + index"
        role="option"
        tabindex="-1"
        type="button"
        class="command-row"
        :class="{ active: index === activeIndex }"
        :aria-selected="index === activeIndex"
        @mouseenter="activeIndex = index"
        @click="executeCommand(command)"
      >
        <span class="command-copy">
          <strong>{{ command.label }}</strong>
          <small>{{ command.category || 'AW Center' }}</small>
        </span>
        <n-tag size="small" :bordered="false">{{ command.path }}</n-tag>
      </button>
    </div>
    <n-empty v-else :description="t('No matching command found.')" class="command-empty" />
    <template #footer>
      <div class="command-footer">
        <n-text depth="3">{{
          t('↑↓ select · Enter open · Esc close · recent commands appear first')
        }}</n-text>
        <n-tag class="command-shortcut" size="small">{{ shortcutLabel }}</n-tag>
      </div>
    </template>
  </n-modal>
</template>

<script setup lang="ts">
import { menuKey } from '@/app/services/mainMenu'
import { showErrorMessage } from '@/shared/services/notify'
import { Search24Regular } from '@vicons/fluent'
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useThemeVars, type InputInst } from 'naive-ui'
import { useRoute, useRouter } from 'vue-router'
import { quickCommandStorageKey, readJson, writeJson } from '@/shared/services/storage'
import { formatApiErrorFeedback } from '@/shared/api/apiError'
import { searchProjectDocuments } from '@/features/compliance/api/documentSearch'
import { useProjectCatalogStore } from '@/features/projects/stores/projectCatalog'
import { useSessionStore } from '@/features/session/stores/session'
import {
  buildNavigationCommands,
  mergeRecentCommand,
  prioritizeRecentCommands,
  searchNavigationCommands,
  type CommandSource,
  type NavigationCommand
} from '@/app/services/commandSearch'

const t = useInterfaceText()
const props = defineProps<{ options: CommandSource[]; documentsOnly?: boolean }>()
const themeVars = useThemeVars()
const router = useRouter()
const route = useRoute()
const userStore = useSessionStore()
const visible = ref(false)
const query = ref('')
const activeIndex = ref(0)
const inputReference = ref<InputInst | null>(null)
const recentStorageKey = quickCommandStorageKey(userStore.getUser.id)
const recentPaths = ref(readJson<string[]>(recentStorageKey, []))
const shortcutLabel = /Mac|iPhone|iPad/.test(navigator.platform) ? '⌘ K' : 'Ctrl K'

const commands = computed(() => (props.documentsOnly ? [] : buildNavigationCommands(props.options)))
const orderedCommands = computed(() => prioritizeRecentCommands(commands.value, recentPaths.value))
const projectCatalog = useProjectCatalogStore()
const searchDocuments = ref(Boolean(props.documentsOnly))
const documentMatches = ref<NavigationCommand[]>([])
const searchProject = computed(() => {
  const project = route.params.project
  return typeof project === 'string' &&
    projectCatalog.hasManagementRole(project, 'compliance', 'viewer')
    ? project
    : ''
})
const matches = computed(() =>
  searchDocuments.value && searchProject.value
    ? documentMatches.value
    : searchNavigationCommands(orderedCommands.value, query.value)
)

watch(
  [visible, searchProject, searchDocuments, query],
  ([open, project, enabled, value], _, cleanup) => {
    documentMatches.value = []
    activeIndex.value = 0
    if (props.documentsOnly && !project) visible.value = false
    if (!open || !enabled || !project || !value.trim()) return
    const controller = new AbortController()
    const timer = setTimeout(async () => {
      try {
        const rows = await searchProjectDocuments(project, value.trim(), controller.signal)
        if (!controller.signal.aborted)
          documentMatches.value = rows
            .filter((row) => row.id)
            .map((row) => ({
              path: router.resolve({
                name: 'compdocs',
                params: { project },
                query: { document: row.id }
              }).fullPath,
              label: row.document_name,
              category: [row.document_no, row.cover_page_no].filter(Boolean).join(' · '),
              searchText: ''
            }))
      } catch (error) {
        if (!controller.signal.aborted) showErrorMessage(formatApiErrorFeedback(error))
      }
    }, 250)
    cleanup(() => {
      clearTimeout(timer)
      controller.abort()
    })
  }
)

watch(query, () => (activeIndex.value = 0))
watch(visible, (isVisible) => isVisible && void focusSearch())
watch(() => menuKey(route), rememberVisitedCommand, { immediate: true })

onMounted(() => window.addEventListener('keydown', handleGlobalShortcut))
onBeforeUnmount(() => window.removeEventListener('keydown', handleGlobalShortcut))

function openPalette(): void {
  query.value = ''
  activeIndex.value = 0
  visible.value = true
}

async function focusSearch(): Promise<void> {
  await nextTick()
  inputReference.value?.focus()
}

function handleGlobalShortcut(event: KeyboardEvent): void {
  if (props.documentsOnly && !searchProject.value) return
  if (!(event.metaKey || event.ctrlKey) || event.key.toLowerCase() !== 'k') return
  event.preventDefault()
  visible.value ? (visible.value = false) : openPalette()
}

function handleSearchKeydown(event: KeyboardEvent): void {
  const actions: Record<string, () => void> = {
    ArrowDown: () => moveSelection(1),
    ArrowUp: () => moveSelection(-1),
    Enter: executeSelected
  }
  const action = actions[event.key]
  if (!action) return
  event.preventDefault()
  action()
}

function moveSelection(step: number): void {
  if (!matches.value.length) return
  const length = matches.value.length
  activeIndex.value = (activeIndex.value + step + length) % length
  void nextTick(() =>
    document
      .getElementById('command-option-' + activeIndex.value)
      ?.scrollIntoView({ block: 'nearest' })
  )
}

function executeSelected(): void {
  const command = matches.value[activeIndex.value]
  if (command) executeCommand(command)
}

function executeCommand(command: NavigationCommand): void {
  if (!searchDocuments.value) {
    recentPaths.value = mergeRecentCommand(recentPaths.value, command.path)
    writeJson(recentStorageKey, recentPaths.value)
  }
  visible.value = false
  void router.push(command.path)
}

function rememberVisitedCommand(path: string): void {
  if (path === '/home' || !commands.value.some((command) => command.path === path)) return
  recentPaths.value = mergeRecentCommand(recentPaths.value, path)
  writeJson(recentStorageKey, recentPaths.value)
}
</script>

<style scoped>
.command-trigger {
  min-height: 32px;
  max-width: 100%;
}

@media (max-width: 410px) {
  .command-label {
    display: none;
  }
  .command-trigger {
    min-width: 44px;
  }
  .command-trigger :deep(.n-button__icon) {
    margin: 0;
  }
}

.command-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.command-shortcut {
  flex-shrink: 0;
}

@media (max-width: 600px) {
  .command-trigger {
    min-height: 44px;
    padding-inline: 10px;
  }
}

:global(.command-modal) {
  width: min(680px, calc(100vw - 32px));
}

.command-results {
  display: grid;
  gap: 4px;
  margin-top: 12px;
  max-height: 430px;
  overflow-y: auto;
}

.command-row {
  align-items: center;
  background: transparent;
  border: 0;
  border-radius: 8px;
  color: inherit;
  cursor: pointer;
  display: flex;
  justify-content: space-between;
  padding: 10px 12px;
  text-align: left;
  width: 100%;
}

.command-row:hover,
.command-row.active {
  background: v-bind('themeVars.hoverColor');
}

.command-copy {
  display: grid;
  gap: 2px;
}

.command-copy small {
  opacity: 0.65;
}

.command-empty {
  padding: 40px 0;
}
</style>
