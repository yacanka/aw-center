<template>
  <n-card title="Integration exceptions" size="small" class="home-card">
    <template #header-extra>
      <n-flex>
        <n-button quaternary size="small" :loading="loading" @click="loadExceptions">
          Refresh
        </n-button>
        <n-button quaternary size="small" @click="openHub">View hub</n-button>
      </n-flex>
    </template>
    <n-alert v-if="errorMessage" type="error" :bordered="false"
      ><ErrorMessage :message="errorMessage"
    /></n-alert>
    <n-skeleton v-else-if="loading && !exceptions.length" text :repeat="3" />
    <n-alert v-else-if="checksPending" type="info" :bordered="false">
      {{ checksPending }} integration health check(s) are still refreshing.
    </n-alert>
    <n-alert v-else-if="!exceptions.length" type="success" :bordered="false">
      Configured integrations are healthy.
    </n-alert>
    <n-list v-if="exceptions.length">
      <n-list-item v-for="item in exceptions.slice(0, 4)" :key="item.id">
        <n-thing :title="item.name" :description="exceptionDetail(item)">
          <template #header-extra>
            <n-tag size="small" :type="exceptionType(item)">{{ exceptionLabel(item) }}</n-tag>
          </template>
        </n-thing>
      </n-list-item>
    </n-list>
    <n-text v-if="exceptions.length > 4" depth="3">
      {{ exceptions.length - 4 }} more exception(s) available in Integration Hub.
    </n-text>
  </n-card>
</template>

<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { integrationExceptions } from '@/app/services/homeDashboard'
import {
  fetchIntegrationCatalog,
  type IntegrationItem
} from '@/features/integrations/api/integrationHub'

const router = useRouter()
const exceptions = ref<IntegrationItem[]>([])
const integrations = ref<IntegrationItem[]>([])
const loading = ref(false)
const errorMessage = ref<ErrorFeedback>('')
const checksPending = computed(
  () => integrations.value.filter((item) => item.health?.status === 'checking').length
)

let timer: ReturnType<typeof setTimeout> | undefined
let disposed = false
onMounted(loadExceptions)
onBeforeUnmount(() => {
  disposed = true
  clearTimeout(timer)
})

async function loadExceptions(): Promise<void> {
  if (loading.value) return
  clearTimeout(timer)
  loading.value = true
  try {
    integrations.value = await fetchIntegrationCatalog(true)
    exceptions.value = integrationExceptions(integrations.value)
    if (!disposed && checksPending.value) timer = setTimeout(loadExceptions, 3000)
    errorMessage.value = ''
  } catch (error) {
    errorMessage.value = formatApiErrorFeedback(error)
  } finally {
    loading.value = false
  }
}

function exceptionLabel(item: IntegrationItem): string {
  if (item.status === 'attention') return 'needs configuration'
  return item.health?.status.replaceAll('_', ' ') || 'needs configuration'
}

function exceptionDetail(item: IntegrationItem): string {
  if (item.status === 'attention') return item.description
  return item.health?.detail || item.description
}

function exceptionType(item: IntegrationItem): 'warning' | 'error' {
  return item.health?.status === 'unavailable' ? 'error' : 'warning'
}

function openHub(): void {
  void router.push('/integrations')
}
</script>

<style scoped>
.home-card {
  height: 100%;
}
</style>
