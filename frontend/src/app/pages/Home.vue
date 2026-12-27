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
    <n-button v-else-if="recent" round secondary @click="$router.push(recent.path)">
      {{ t('Recent') }} · {{ recent.label }}
    </n-button>
    <n-button round quaternary aria-controls="work-overview" @click="jumpTo(overview)">
      <template #icon><n-icon :component="Board24Regular" /></template>
      {{ t('Work overview') }}
      <n-tag
        v-if="summary?.total"
        round
        size="small"
        :type="summary.critical ? 'error' : 'warning'"
      >
        {{ summary.total }}
      </n-tag>
    </n-button>
  </HomeAssistant>
  <section id="work-overview" ref="overview" tabindex="-1" :aria-label="t('Work overview')">
    <n-button round quaternary @click="jumpTo(overview?.previousElementSibling)">
      <template #icon><n-icon :component="ArrowUp24Regular" /></template>
      {{ t('Back to assistant') }}
    </n-button>
    <ActionCenter @summary="summary = $event" @single="single = $event" />
    <JobOverview />
    <n-grid cols="1 l:2" responsive="screen" :x-gap="16" :y-gap="16">
      <n-grid-item>
        <QuickAccess :options="menuOptions" :user-id="userStore.getUser.id" />
      </n-grid-item>
      <n-grid-item>
        <IntegrationExceptions />
      </n-grid-item>
    </n-grid>
  </section>
</template>

<script setup lang="ts">
import { computed, inject, ref } from 'vue'
import { ArrowUp24Regular, Board24Regular } from '@vicons/fluent'
import HomeAssistant from '@/app/components/home/HomeAssistant.vue'
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import { buildNavigationCommands } from '@/app/services/commandSearch'
import { quickCommandStorageKey, readJson } from '@/shared/services/storage'
import type { AttentionItem, AttentionSummary } from '@/features/attention/api/actionCenter'
import ActionCenter from '@/features/attention/components/ActionCenter.vue'
import IntegrationExceptions from '@/app/components/home/IntegrationExceptions.vue'
import JobOverview from '@/app/components/home/JobOverview.vue'
import QuickAccess from '@/app/components/home/QuickAccess.vue'
import { MAIN_MENU_OPTIONS_KEY, type ProjectMenuOption } from '@/app/services/mainMenu'
import { useSessionStore } from '@/features/session/stores/session'

const overview = ref<HTMLElement>()
const single = ref<AttentionItem>()
const summary = ref<AttentionSummary>()
const t = useInterfaceText()
const userStore = useSessionStore()
const menuOptions = inject(
  MAIN_MENU_OPTIONS_KEY,
  computed<ProjectMenuOption[]>(() => [])
)

const recent = computed(() => {
  const tools = buildNavigationCommands(menuOptions.value)
  const id = userStore.getUser.id
  if (!id) return
  try {
    const paths = readJson<unknown>(quickCommandStorageKey(id), [])
    if (Array.isArray(paths))
      return paths
        .map((path) => tools.find((tool) => tool.path === path && path !== '/home'))
        .find(Boolean)
  } catch {
    // Storage is optional. Access still comes from the current menu.
  }
})
function jumpTo(target?: Element | null) {
  if (!(target instanceof HTMLElement)) return
  target.focus({ preventScroll: true })
  target.scrollIntoView({ block: 'start' })
}
</script>

<style scoped>
#work-overview {
  min-height: 100%;
  padding-top: var(--app-gutter);
}
#work-overview > .n-button {
  margin-bottom: 12px;
}
.n-tag {
  margin-left: 8px;
}
</style>
