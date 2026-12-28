<script setup lang="ts">
import { useRouter } from 'vue-router'
import { errorText } from '@/shared/api/errorLanguage'
import { useSessionStore } from '@/features/session/stores/session'
import { authenticatedHomeRoute } from '@/features/session/services/sessionRouteGuard'
import { Search24Regular } from '@vicons/fluent'

const router = useRouter()
const session = useSessionStore()
function home() {
  void router.replace(
    session.isAuthenticated ? authenticatedHomeRoute(session.getUser) : { name: 'login' }
  )
}
</script>

<template>
  <n-result
    status="404"
    :title="errorText('Page not found', 'Sayfa bulunamadı')"
    :description="
      errorText(
        'This link is no longer available. Open AW Center to continue.',
        'Bağlantı artık kullanılamıyor. Devam etmek için AW Center’ı açın.'
      )
    "
  >
    <template #icon>
      <n-icon size="144">
        <Search24Regular />
      </n-icon>
    </template>

    <template #footer>
      <n-button type="primary" @click="home">{{
        errorText('Open AW Center', 'AW Center’ı aç')
      }}</n-button>
    </template>
  </n-result>
</template>
