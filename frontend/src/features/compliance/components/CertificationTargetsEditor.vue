<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { onBeforeUnmount, ref } from 'vue'
import { CalendarLtr24Regular } from '@vicons/fluent'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { readCertificationTargets, saveCertificationTargets } from '../api/compdocDashboard'
import type { CertificationTargets } from '../models/compdocDashboard'

const props = defineProps<{ project: string }>()
const dates = [
  { key: 'tc_date', label: 'TC hedef tarihi' },
  { key: 'stc_date', label: 'STC hedef tarihi' }
] as const
const visible = ref(false)
const targets = ref<CertificationTargets>()
const error = ref<ErrorFeedback>('')
const loading = ref(false)
const saving = ref(false)
let controller: AbortController | undefined
onBeforeUnmount(() => controller?.abort())

async function load() {
  controller?.abort()
  const next = new AbortController()
  controller = next
  visible.value = true
  error.value = ''
  targets.value = undefined
  loading.value = true
  try {
    const result = await readCertificationTargets(props.project, next.signal)
    if (!next.signal.aborted) targets.value = result
  } catch (reason) {
    if (!next.signal.aborted) error.value = formatApiErrorFeedback(reason)
  } finally {
    if (!next.signal.aborted) loading.value = false
  }
}

async function save() {
  if (!targets.value || saving.value) return
  saving.value = true
  error.value = ''
  try {
    await saveCertificationTargets(props.project, targets.value)
    visible.value = false
  } catch (reason) {
    error.value = formatApiErrorFeedback(reason)
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <n-button aria-haspopup="dialog" @click="load">
    <template #icon><CalendarLtr24Regular aria-hidden="true" /></template>
    TC / STC
  </n-button>
  <n-modal
    v-model:show="visible"
    preset="card"
    title="Sertifikasyon hedefleri"
    aria-label="Sertifikasyon hedefleri"
    style="width: min(420px, calc(100vw - 32px))"
    :closable="!saving"
    :mask-closable="!saving"
    :close-on-esc="!saving"
  >
    <n-flex vertical>
      <n-text depth="3">Bu tarihler projenin burndown grafiğinde gösterilir.</n-text>
      <n-alert v-if="error" role="alert" type="error">
        <ErrorMessage :message="error" />
        <template #action><n-button size="small" @click="load">Yeniden yükle</n-button></template>
      </n-alert>
      <n-spin v-if="loading" size="small" />
      <n-form v-else-if="targets">
        <n-form-item v-for="date in dates" :key="date.key" :label="date.label">
          <n-date-picker
            v-model:formatted-value="targets[date.key]"
            type="date"
            format="dd.MM.yyyy"
            value-format="yyyy-MM-dd"
            :placeholder="date.label"
            :disabled="saving"
            clearable
            style="width: 100%"
          />
        </n-form-item>
      </n-form>
    </n-flex>
    <template #footer>
      <n-flex justify="end">
        <n-button :disabled="saving" @click="visible = false">İptal</n-button>
        <n-button type="primary" :loading="saving" :disabled="!targets" @click="save"
          >Kaydet</n-button
        >
      </n-flex>
    </template>
  </n-modal>
</template>
