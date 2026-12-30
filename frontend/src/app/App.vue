<template>
  <n-config-provider
    :theme="activeTheme"
    :theme-overrides="themeOverrides"
    :date-locale="isTurkish ? dateTrTR : dateEnUS"
    :locale="isTurkish ? trTR : enUS"
  >
    <n-dialog-provider>
      <n-message-provider>
        <n-notification-provider>
          <n-loading-bar-provider>
            <div class="install-layout">
              <UiFeedbackBridge>
                <RouterView v-if="isPublicPage" />
                <div v-else-if="isSessionInitializing" class="session-loading-shell">
                  <n-spin size="small" />
                  <span>{{ t('Preparing AW Center...') }}</span>
                </div>
                <CertificationLayout v-else-if="isDashboardOnly" />
                <AuthenticatedLayout v-else />
                <ConnectionPrompt v-if="pending" :request="pending" />
              </UiFeedbackBridge>
              <PwaInstallPrompt v-if="!isDashboardOnly" />
            </div>
          </n-loading-bar-provider>
        </n-notification-provider>
      </n-message-provider>
    </n-dialog-provider>
  </n-config-provider>
</template>

<script setup lang="ts">
import { computed, defineAsyncComponent, onBeforeUnmount, ref, watch, watchEffect } from 'vue'
import { RouterView, useRoute } from 'vue-router'
import { darkTheme, lightTheme, dateTrTR, dateEnUS, trTR, enUS } from 'naive-ui'
import { provideConnectionPrompt } from '@/features/integrations/composables/useConnectionPrompt'
import UiFeedbackBridge from '@/app/components/UiFeedbackBridge.vue'
import PwaInstallPrompt from '@/app/components/PwaInstallPrompt.vue'
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import { useSessionStore } from '@/features/session/stores/session'
import { registerErrorLanguage } from '@/shared/api/errorLanguage'
import { applyPreferredTheme, resolvePreferredTheme, themeOverrides } from './services/theme'

const ConnectionPrompt = defineAsyncComponent(
  () => import('@/features/integrations/components/ConnectionPrompt.vue')
)
const AuthenticatedLayout = defineAsyncComponent(() => import('@/app/layouts/ProtectedLayout.vue'))
const CertificationLayout = defineAsyncComponent(
  () => import('@/app/layouts/CertificationLayout.vue')
)
const userStore = useSessionStore()
const t = useInterfaceText()
const isTurkish = computed(() => userStore.getPreferences.language === 'tr')
watchEffect(() => {
  document.documentElement.lang = isTurkish.value ? 'tr' : 'en'
})
onBeforeUnmount(
  registerErrorLanguage(() =>
    userStore.isAuthenticated ? (userStore.getPreferences.language ?? 'en') : undefined
  )
)
const route = useRoute()
const { pending, cancel } = provideConnectionPrompt()
watch([() => route.path, () => userStore.isAuthenticated, () => userStore.getUser.id], cancel, {
  flush: 'sync'
})
const isDashboardOnly = computed(() => userStore.getUser.dashboard_only === true)
const scheme = window.matchMedia('(prefers-color-scheme: dark)')
const systemTheme = ref<'dark' | 'light'>(scheme.matches ? 'dark' : 'light')
const updateScheme = () => {
  systemTheme.value = scheme.matches ? 'dark' : 'light'
}
scheme.addEventListener('change', updateScheme)
onBeforeUnmount(() => scheme.removeEventListener('change', updateScheme))
const activeThemeName = computed(() =>
  resolvePreferredTheme(userStore.getPreferences, systemTheme.value)
)
const activeTheme = computed(() => (activeThemeName.value === 'dark' ? darkTheme : lightTheme))

watchEffect(() => {
  applyPreferredTheme(userStore.getPreferences, systemTheme.value)
})
const isSessionInitializing = computed(
  () => route.meta.public !== true && !userStore.isAuthenticated
)
const isPublicPage = computed(() => route.meta.public === true)
</script>

<style>
.install-layout {
  display: contents;
}
@media (max-width: 760px) {
  .install-layout:has(> .protected-shell):has(> .pwa-install-prompt) {
    display: flex;
    flex-direction: column;
    height: 100dvh;
  }
  .install-layout > .protected-shell {
    min-height: 0;
  }
  .install-layout:has(> .protected-shell) > .pwa-install-prompt {
    position: static;
    box-sizing: border-box;
    flex: none;
    width: 100%;
    max-height: 30dvh;
    padding-bottom: max(10px, env(safe-area-inset-bottom));
  }
}

.session-loading-shell {
  align-items: center;
  display: flex;
  gap: 0.75rem;
  min-height: 100dvh;
  justify-content: center;
}
</style>
