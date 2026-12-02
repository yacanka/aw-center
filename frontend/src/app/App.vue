<template>
  <n-config-provider
    :theme="activeTheme"
    :theme-overrides="themeOverrides"
    :date-locale="dateTrTR"
    :locale="userStore.getPreferences.language === 'tr' ? trTR : enUS"
  >
    <n-dialog-provider>
      <n-message-provider>
        <n-notification-provider>
          <n-loading-bar-provider>
            <UiFeedbackBridge>
              <RouterView v-if="isPublicPage" />
              <div v-else-if="isSessionInitializing" class="session-loading-shell">
                <n-spin size="small" />
                <span>Preparing AW Center...</span>
              </div>
              <CertificationLayout v-else-if="isDashboardOnly" />
              <AuthenticatedLayout v-else />
            </UiFeedbackBridge>
            <PwaInstallPrompt v-if="!isDashboardOnly" />
          </n-loading-bar-provider>
        </n-notification-provider>
      </n-message-provider>
    </n-dialog-provider>
  </n-config-provider>
</template>

<script setup lang="ts">
import { computed, defineAsyncComponent, onBeforeUnmount, ref, watchEffect } from 'vue'
import { RouterView, useRoute } from 'vue-router'
import { darkTheme, lightTheme, dateTrTR, trTR, enUS } from 'naive-ui'
import UiFeedbackBridge from '@/app/components/UiFeedbackBridge.vue'
import PwaInstallPrompt from '@/app/components/PwaInstallPrompt.vue'
import { useSessionStore } from '@/features/session/stores/session'
import { applyPreferredTheme, resolvePreferredTheme, themeOverrides } from './services/theme'

const AuthenticatedLayout = defineAsyncComponent(() => import('@/app/layouts/ProtectedLayout.vue'))
const CertificationLayout = defineAsyncComponent(
  () => import('@/app/layouts/CertificationLayout.vue')
)
const userStore = useSessionStore()
const route = useRoute()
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
.session-loading-shell {
  align-items: center;
  display: flex;
  gap: 0.75rem;
  min-height: 100dvh;
  justify-content: center;
}
</style>
