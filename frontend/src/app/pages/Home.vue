<template>
  <HomeAssistant :key="userStore.getUser.id" :options="menuOptions">
    <n-button
      v-if="single"
      round
      secondary
      :title="single.title"
      :aria-label="single.action_label + ' · ' + single.title"
      @click="$router.push(single.action_path)"
      >{{ single.action_label }}</n-button
    >
    <n-button
      v-else-if="summary?.total"
      round
      quaternary
      aria-controls="attention"
      @click="jumpTo(attention)"
    >
      {{ t('Needs attention') }}
      <n-tag round size="small" :type="summary.critical ? 'error' : 'warning'">
        {{ summary.total }}
      </n-tag>
    </n-button>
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
  </HomeAssistant>

  <section id="attention" ref="attention" tabindex="-1" :aria-label="t('Needs attention')">
    <n-button round quaternary @click="jumpTo(attention?.previousElementSibling)">
      <template #icon><n-icon :component="ArrowUp24Regular" /></template>
      {{ t('Back to assistant') }}
    </n-button>
    <ActionCenter @summary="summary = $event" @single="single = $event" />
  </section>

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
      </n-space>
    </n-drawer-content>
  </n-drawer>
</template>

<script setup lang="ts">
import { computed, inject, ref } from 'vue'
import { ArrowUp24Regular, History24Regular } from '@vicons/fluent'
import HomeAssistant from '@/app/components/home/HomeAssistant.vue'
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import { buildNavigationCommands, prioritizeRecentCommands } from '@/app/services/commandSearch'
import { quickCommandStorageKey, readJson } from '@/shared/services/storage'
import type { AttentionItem, AttentionSummary } from '@/features/attention/api/actionCenter'
import ActionCenter from '@/features/attention/components/ActionCenter.vue'
import JobOverview from '@/app/components/home/JobOverview.vue'
import { MAIN_MENU_OPTIONS_KEY, type ProjectMenuOption } from '@/app/services/mainMenu'
import { useSessionStore } from '@/features/session/stores/session'

const attention = ref<HTMLElement>()
const single = ref<AttentionItem>()
const summary = ref<AttentionSummary>()
const showRecent = ref(false)
const t = useInterfaceText()
const userStore = useSessionStore()
const menuOptions = inject(
  MAIN_MENU_OPTIONS_KEY,
  computed<ProjectMenuOption[]>(() => [])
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
function jumpTo(target?: Element | null) {
  if (!(target instanceof HTMLElement)) return
  target.focus({ preventScroll: true })
  target.scrollIntoView({ block: 'start' })
}
</script>

<style scoped>
#attention {
  padding-top: var(--app-gutter);
}
#attention > .n-button {
  margin-bottom: 12px;
}
.n-tag {
  margin-left: 8px;
}
</style>
