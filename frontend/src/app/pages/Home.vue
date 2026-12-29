<template>
  <HomeAssistant :key="userStore.getUser.id" :options="menuOptions">
    <n-button
      round
      secondary
      aria-haspopup="dialog"
      :aria-expanded="showRecent"
      @click="showRecent = true"
    >
      <template #icon><n-icon :component="History24Regular" /></template>
      {{ t('Recent') }}
    </n-button>
    <n-badge :value="attentionCount ?? 0" :show="Boolean(attentionCount)" :max="99">
      <n-button
        circle
        secondary
        :aria-label="attentionLabel"
        :title="attentionLabel"
        @click="$router.push({ name: 'jobs', query: { status: 'attention' } })"
      >
        <template #icon><n-icon :component="Alert24Regular" /></template>
      </n-button>
    </n-badge>
  </HomeAssistant>

  <n-drawer
    v-model:show="showRecent"
    placement="right"
    width="min(440px, calc(100vw - 8px))"
    :aria-label="t('Recent activity')"
  >
    <n-drawer-content :title="t('Recent activity')" closable>
      <n-space vertical size="large">
        <n-space v-if="recent.length" vertical>
          <n-text depth="3">{{ t('Recently visited') }}</n-text>
          <n-button
            v-for="command in recent"
            :key="command.path"
            block
            secondary
            @click="$router.push(command.path)"
          >
            {{ command.label }}
          </n-button>
        </n-space>
        <JobOverview :key="userStore.getUser.id" />
        <ActionCenter v-if="showRecent" :key="userStore.getUser.id" />
      </n-space>
    </n-drawer-content>
  </n-drawer>
</template>

<script setup lang="ts">
import { computed, inject, ref, watch } from 'vue'
import { NBadge } from 'naive-ui'
import { Alert24Regular, History24Regular } from '@vicons/fluent'
import HomeAssistant from '@/app/components/home/HomeAssistant.vue'
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import { buildNavigationCommands, prioritizeRecentCommands } from '@/app/services/commandSearch'
import { quickCommandStorageKey, readJson } from '@/shared/services/storage'
import { useJobAttentionVersion } from '@/features/attention/composables/useJobAttention'
import { fetchJobs } from '@/features/jobs/api/jobs'
import ActionCenter from '@/features/attention/components/ActionCenter.vue'
import JobOverview from '@/app/components/home/JobOverview.vue'
import { MAIN_MENU_OPTIONS_KEY, type ProjectMenuOption } from '@/app/services/mainMenu'
import { useSessionStore } from '@/features/session/stores/session'

const attentionCount = ref<number>()
const showRecent = ref(false)
const t = useInterfaceText()
const userStore = useSessionStore()
const menuOptions = inject(
  MAIN_MENU_OPTIONS_KEY,
  computed<ProjectMenuOption[]>(() => [])
)

const attentionVersion = useJobAttentionVersion()
const attentionLabel = computed(() => {
  const label = t('Jobs needing attention')
  return attentionCount.value ? `${label} · ${attentionCount.value}` : label
})

watch(
  [() => userStore.getUser.id, () => attentionVersion?.value],
  async ([id], previous, onCleanup) => {
    if (id !== previous?.[0]) attentionCount.value = undefined
    if (!id) return
    let stale = false
    onCleanup(() => {
      stale = true
    })
    try {
      const { count } = await fetchJobs(1, 1, { attention: true })
      if (!stale) attentionCount.value = count
    } catch {
      // Keep the last known count if refreshing fails.
    }
  },
  { immediate: true }
)

const recent = computed(() => {
  const id = userStore.getUser.id
  if (!showRecent.value || !id) return []
  try {
    const paths = readJson<unknown>(quickCommandStorageKey(id), [])
    if (!Array.isArray(paths)) return []
    const tools = buildNavigationCommands(menuOptions.value).filter(
      (tool) => tool.path !== '/home' && paths.includes(tool.path)
    )
    return prioritizeRecentCommands(tools, paths)
  } catch {
    // Recent pages are optional when browser storage is unavailable.
    return []
  }
})
</script>
