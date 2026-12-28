<template>
  <ParticleBackground v-if="useSessionStore().getPreferences.has_particles" />
  <n-layout
    has-sider
    class="transparent protected-shell"
    :class="{ 'register-shell': route.name === 'compdocs' }"
  >
    <n-layout-sider
      bordered
      collapse-mode="width"
      :collapsed="collapsed"
      :collapsed-width="64"
      :width="240"
      :show-trigger="!isNarrow"
      class="transparent protected-sider"
      @update:collapsed="handleCollapsedUpdate"
    >
      <div v-if="route.name === 'compdocs' && !collapsed" class="register-brand">
        <n-icon :size="36"><Send24Filled /></n-icon> AW Center
      </div>
      <MainNavigation :options="menuOptions" :collapsed="collapsed" />
      <Profile :collapsed="collapsed" />
    </n-layout-sider>

    <div class="protected-main">
      <n-layout-content class="transparent protected-content" content-class="protected-scroll">
        <main class="protected-page" :class="{ 'home-page': route.name === 'home' }">
          <RecoveryAlert
            v-if="projectProblem && projectCatalog.status !== 'ready'"
            :message="projectProblem"
            :busy="projectCatalog.status === 'loading'"
            :action-label="errorText('Reload projects', 'Projeleri yenile')"
            @action="loadProjectRegistry"
          />
          <RouterView />
        </main>
      </n-layout-content>
      <footer class="protected-footer">
        <nav class="protected-tools" aria-label="Application tools">
          <CommandPalette :options="menuOptions" />
          <n-button
            class="assistant-trigger"
            round
            size="small"
            type="primary"
            secondary
            aria-label="Open AW Center Assistant"
            aria-haspopup="dialog"
            :aria-expanded="assistantVisible"
            @click="openAssistant"
          >
            <template #icon
              ><n-icon><Sparkle24Regular /></n-icon
            ></template>
            Assistant
          </n-button>
        </nav>
      </footer>
    </div>
    <ReleaseNotesModal />
  </n-layout>
  <AssistantPanel v-if="assistantLoaded" v-model:show="assistantVisible" />
  <Popup />
</template>

<script setup lang="ts">
import { ref, computed, provide, watch, defineAsyncComponent } from 'vue'
import { Send24Filled, Sparkle24Regular } from '@vicons/fluent'
import { useThemeVars } from 'naive-ui'
import { RouterView, useRoute } from 'vue-router'
import MainNavigation from '@/app/components/navigation/MainNavigation.vue'
import ParticleBackground from '@/shared/components/ParticleBackground.vue'
import Profile from '@/features/session/pages/Profile.vue'
import Popup from '@/app/components/GlobalPopup.vue'
import { useSessionStore } from '@/features/session/stores/session'
import ReleaseNotesModal from '@/app/components/ReleaseNotesModal.vue'
import { useReleaseNotesStore } from '@/app/stores/releaseNotes'
import type { ErrorFeedback } from '@/shared/api/apiError'
import { errorText } from '@/shared/api/errorLanguage'
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import { createMainMenuOptions, MAIN_MENU_OPTIONS_KEY } from '@/app/services/mainMenu'
import CommandPalette from '@/app/components/navigation/CommandPalette.vue'
import { provideFollowMonitor } from '@/features/compliance/composables/useFollowMonitor'
import { provideJobAttention } from '@/features/attention/composables/useJobAttention'
import { useProjectCatalogStore } from '@/features/projects/stores/projectCatalog'
import { useMediaQuery } from '@/shared/composables/mediaQuery'

const themeVars = useThemeVars()
const userStore = useSessionStore()
const projectCatalog = useProjectCatalogStore()
const projectProblem = ref<ErrorFeedback>('')
provideFollowMonitor(() =>
  userStore.isAuthenticated && !userStore.getUser.dashboard_only ? userStore.getUser.id : undefined
)
provideJobAttention(() =>
  userStore.isAuthenticated && !userStore.getUser.dashboard_only ? userStore.getUser.id : undefined
)

const route = useRoute()
const releaseNotes = useReleaseNotesStore()
const AssistantPanel = defineAsyncComponent(
  () => import('@/features/assistant/components/AssistantPanel.vue')
)
const assistantLoaded = ref(false)
const assistantVisible = ref(false)

function openAssistant(): void {
  assistantLoaded.value = true
  assistantVisible.value = true
}

const menuOptions = computed(() =>
  createMainMenuOptions(
    projectCatalog.complianceProjects,
    userStore.getUser,
    projectCatalog.hasAnyRole('organization')
  )
)
provide(MAIN_MENU_OPTIONS_KEY, menuOptions)

const isNarrow = useMediaQuery('(max-width: 900px)')
const desktopCollapsed = ref(false)
const collapsed = computed(() => isNarrow.value || desktopCollapsed.value)

function handleCollapsedUpdate(value: boolean): void {
  if (!isNarrow.value) desktopCollapsed.value = value
}

const authenticatedShellLoaded = ref(false)

async function initializeAuthenticatedShell() {
  if (authenticatedShellLoaded.value || !userStore.getUser.id) return
  authenticatedShellLoaded.value = true
  await loadProjectRegistry()
  await releaseNotes.checkUnseen()
}

watch(
  () => userStore.getUser.id,
  (userId, previousUserId) => {
    if (!userId || (previousUserId && previousUserId !== userId)) {
      authenticatedShellLoaded.value = false
      projectProblem.value = ''
      assistantVisible.value = false
      assistantLoaded.value = false
    }
    if (userId) void initializeAuthenticatedShell()
  },
  { immediate: true }
)

async function loadProjectRegistry() {
  const owner = userStore.getUser.id
  try {
    await projectCatalog.load()
    if (owner === userStore.getUser.id) projectProblem.value = ''
  } catch {
    if (owner !== userStore.getUser.id) return
    projectProblem.value = {
      detail: errorText('Project list could not be refreshed.', 'Proje listesi yenilenemedi.'),
      hint: errorText(
        'Check your connection and reload the list.',
        'Bağlantınızı kontrol edip listeyi yenileyin.'
      )
    }
  }
}
</script>

<style scoped>
.transparent {
  background-color: transparent !important;
}

/* Bound the shell so only the navigation and page scroll containers can scroll. */
.protected-shell {
  --shell-footer-height: calc(58px + env(safe-area-inset-bottom));
  height: 100dvh;
  min-width: 0;
  overflow: hidden;
}

.protected-shell :deep(> .n-layout-scroll-container) {
  overflow: hidden;
}

.protected-main {
  display: flex;
  flex: 1;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  min-width: 0;
  overflow: hidden;
}

.register-brand {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 10px 18px;
  font-size: 24px;
  font-weight: 750;
  letter-spacing: -0.04em;
  color: v-bind('themeVars.textColor1');
}
.register-brand .n-icon {
  color: v-bind('themeVars.primaryColor');
  transform: rotate(-26deg);
}
.register-shell .protected-main {
  background: color-mix(
    in srgb,
    v-bind('themeVars.infoColor') 3%,
    v-bind('themeVars.tableHeaderColor')
  );
}
.register-shell .protected-page {
  max-width: none;
}
.register-shell .protected-content :deep(.protected-scroll) {
  padding: 10px min(12px, var(--app-gutter));
}
.register-shell .protected-footer {
  background: transparent;
  border-top: 0;
}
.protected-sider {
  height: 100%;
}

.protected-sider :deep(.n-layout-sider-scroll-container) {
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.protected-content {
  flex: 1;
  min-height: 0;
  min-width: 0;
}

.protected-tools {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  min-width: 0;
}

.protected-content :deep(.protected-scroll) {
  padding: var(--app-gutter);
  scroll-padding-bottom: var(--app-gutter);
  overscroll-behavior: contain;
}

.protected-page {
  margin-inline: auto;
  max-width: var(--app-content-max-width);
  min-width: 0;
  width: 100%;
}

.home-page {
  height: 100%;
}

.protected-footer {
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 2px;
  box-sizing: border-box;
  min-height: var(--shell-footer-height);
  flex-shrink: 0;
  background: v-bind('themeVars.bodyColor');
  border-top: 1px solid v-bind('themeVars.borderColor');
  color: v-bind('themeVars.textColor3');
  font-size: 11px;
  padding: 2px var(--app-gutter) calc(2px + env(safe-area-inset-bottom));
  text-align: right;
}

.assistant-trigger::before {
  content: '';
  position: absolute;
  inset: -2px;
  padding: 2px;
  border-radius: inherit;
  pointer-events: none;
  background: linear-gradient(
      110deg,
      v-bind('themeVars.primaryColor'),
      v-bind('themeVars.infoColor'),
      v-bind('themeVars.errorColor'),
      v-bind('themeVars.warningColor'),
      v-bind('themeVars.primaryColor')
    )
    0% 50% / 250% 100%;
  mask:
    linear-gradient(currentColor 0 0) content-box,
    linear-gradient(currentColor 0 0);
  mask-composite: exclude;
  opacity: 0;
}
.assistant-trigger:is(:hover, :focus-visible)::before {
  opacity: 1;
}
.assistant-trigger:is(:hover, :focus-visible) {
  box-shadow:
    -3px 0 12px color-mix(in srgb, v-bind('themeVars.infoColor') 32%, transparent),
    3px 0 12px color-mix(in srgb, v-bind('themeVars.warningColor') 32%, transparent);
}
@media (prefers-reduced-motion: no-preference) {
  .assistant-trigger:is(:hover, :focus-visible)::before {
    animation: assistant-glow 1.8s ease-in-out infinite alternate;
  }
}
@keyframes assistant-glow {
  to {
    background-position: 100% 50%;
    opacity: 0.65;
  }
}

.assistant-trigger {
  min-width: 44px;
  min-height: 32px;
}

.assistant-trigger:focus-visible {
  outline: 2px solid v-bind('themeVars.primaryColor');
  outline-offset: 2px;
}

@media (max-width: 600px) {
  .protected-shell {
    --shell-footer-height: calc(68px + env(safe-area-inset-bottom));
  }
  .assistant-trigger {
    min-height: 44px;
    padding-inline: 10px;
  }
}
</style>
