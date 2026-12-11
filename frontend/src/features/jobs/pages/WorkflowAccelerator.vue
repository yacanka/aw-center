<template>
  <n-space vertical size="large">
    <n-card>
      <n-flex justify="space-between" align="center">
        <n-h2 style="margin: 0">Workflow Accelerator</n-h2>
        <n-button @click="router.push({ name: 'jobs' })">Open Job Center</n-button>
      </n-flex>
    </n-card>

    <n-tabs type="line" animated :value="String(route.name)" @update:value="openTab">
      <n-tab-pane
        v-for="tab in tabs"
        :key="tab.name"
        :name="tab.name"
        :display-directive="tab.name === 'workflowAccelerator' ? 'show:lazy' : 'if'"
      >
        <template #tab>
          <router-link class="tool-link" :to="tabLocation(tab.name)" @click.stop>
            {{ tab.label }}
          </router-link>
        </template>
        <WorkflowAutomation v-if="tab.name === 'workflowAccelerator'" @open-job="openJob" />
        <OutlookContainer v-else />
      </n-tab-pane>
    </n-tabs>
  </n-space>
</template>

<script setup lang="ts">
import { useRoute, useRouter } from 'vue-router'
import WorkflowAutomation from '@/features/jobs/components/WorkflowAutomation.vue'
import OutlookContainer from '@/features/tools/pages/Outlook.vue'

const route = useRoute()
const router = useRouter()
const tabs = [
  { name: 'workflowAccelerator', label: 'Accelerator' },
  { name: 'acceleratorOutlook', label: 'Outlook Task' }
]

function tabLocation(name: string) {
  return { name, query: route.query }
}

function openTab(tabName: string): void {
  void router.push(tabLocation(tabName))
}

function openJob(jobId: string): void {
  router.push({ name: 'jobs', query: { job: jobId } })
}
</script>

<style scoped>
.tool-link {
  color: inherit;
  text-decoration: none;
}
.tool-link:focus-visible {
  outline: 2px solid currentColor;
  outline-offset: 2px;
}
</style>
