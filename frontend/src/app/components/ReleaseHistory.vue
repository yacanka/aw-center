<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { formatTurkishDateTime } from '@/shared/utils/time'
import { ref } from 'vue'
import { useReleaseNotesStore, type ReleaseNote } from '@/app/stores/releaseNotes'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
const store = useReleaseNotesStore()
const visible = ref(false)
const version = ref('')
const kind = ref<string | null>(null)
const rows = ref<ReleaseNote[]>([])
const count = ref(0)
const page = ref(1)
const error = ref<ErrorFeedback>('')
const loading = ref(false)
const kinds = ['feature', 'fix', 'breaking', 'info', 'security'].map((value) => ({
  value,
  label: value
}))
let generation = 0
async function load(next = 1) {
  visible.value = true
  const current = ++generation
  loading.value = true
  error.value = ''
  try {
    const result = await store.history(next, version.value, kind.value)
    if (current !== generation) return
    rows.value = result.results
    count.value = result.count
    page.value = next
  } catch (cause) {
    if (current === generation) {
      error.value = formatApiErrorFeedback(cause)
      rows.value = []
      count.value = 0
    }
  } finally {
    if (current === generation) loading.value = false
  }
}
</script>
<template>
  <n-button secondary @click="load()">Release note history</n-button>
  <n-modal
    v-model:show="visible"
    preset="card"
    title="Release note history"
    class="app-modal app-modal--large"
  >
    <n-form @submit.prevent="load()"
      ><n-form-item label="Version"><n-input v-model:value="version" clearable /></n-form-item>
      <n-form-item label="Change type"
        ><n-select v-model:value="kind" :options="kinds" clearable
      /></n-form-item>
      <n-button attr-type="submit" :loading="loading">Search</n-button></n-form
    >
    <n-alert v-if="error" type="error"><ErrorMessage :message="error" /></n-alert>
    <n-list
      ><n-list-item v-for="row in rows" :key="row.id"
        ><strong>{{ row.version }} · {{ row.title }}</strong>
        <n-text v-if="row.published_at" depth="3">
          · {{ formatTurkishDateTime(row.published_at) }}</n-text
        >
        <div
          v-for="item in row.items.filter((item) => !kind || item.item_type === kind)"
          :key="item.id"
        >
          <b>{{ item.heading }}</b>
          <p>{{ item.body_md }}</p>
        </div></n-list-item
      ></n-list
    >
    <n-empty v-if="!loading && !error && !count" description="No matching release notes." />
    <n-pagination
      v-if="count > 20"
      :page="page"
      :item-count="count"
      :page-size="20"
      @update:page="load"
    />
  </n-modal>
</template>
