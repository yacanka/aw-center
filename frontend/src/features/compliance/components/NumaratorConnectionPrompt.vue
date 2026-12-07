<script setup lang="ts">
import InlinePersonalIntegrationConnection from '@/features/integrations/components/InlinePersonalIntegrationConnection.vue'
import { useSessionStore } from '@/features/session/stores/session'

const emit = defineEmits<{ refresh: [] }>()
const session = useSessionStore()
</script>

<template>
  <InlinePersonalIntegrationConnection
    v-if="session.getUser.dashboard_only"
    provider="numarator"
    name="Numarator"
    @change="$event.state !== 'checking' && emit('refresh')"
  />
  <n-alert v-else type="info" title="Connect Numarator to assign cover page numbers">
    <n-flex>
      <RouterLink
        v-slot="{ href }"
        :to="{ name: 'integrations', query: { connect: 'numarator' } }"
        custom
      >
        <n-button tag="a" :href="href" target="_blank" rel="noopener" text type="primary">
          Connect in Integration Hub (new tab)
        </n-button>
      </RouterLink>
      <n-button text type="primary" @click="emit('refresh')">Refresh connection</n-button>
    </n-flex>
  </n-alert>
</template>
