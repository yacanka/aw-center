<template>
  <n-modal
    v-model:show="visible"
    preset="dialog"
    title="Görev hatırlatması"
    centered
    :mask-closable="!submitting"
    :closable="!submitting"
    :close-on-esc="!submitting"
  >
    <n-space vertical>
      <n-alert type="info" :bordered="false">
        Açık alt görevlerin sorumluları tek iletinin Kime alanına eklenir. İleti panoya kopyalanır.
        Gönderimi Outlook’ta siz yaparsınız.
      </n-alert>
      <n-text strong>{{ record?.issue }} · {{ record?.title }}</n-text>
      <n-form-item label="CCB numarası">
        <n-input-number
          v-model:value="ccbNo"
          :min="1"
          :precision="0"
          :max="999999"
          placeholder="CCB numarası"
          :disabled="submitting"
          :input-props="{ 'aria-label': 'CCB numarası' }"
          style="width: 100%"
        />
      </n-form-item>
      <n-form-item label="Son kapatma tarihi">
        <n-date-picker
          v-model:formatted-value="dueDate"
          type="date"
          :disabled="submitting"
          :input-props="{ 'aria-label': 'Son kapatma tarihi' }"
          value-format="yyyy-MM-dd"
          format="dd.MM.yyyy"
          style="width: 100%"
        />
      </n-form-item>
      <n-alert v-if="copied" role="status" type="success" :bordered="false">
        İleti panoya kopyalandı. Outlook’ta imzanızın üstüne Ctrl+V ile yapıştırın. Tasarımı korumak
        için iletinin altında beliren pano simgesine tıklayıp “Kaynak biçimlendirmesini koru”
        seçeneğini kullanın. Outlook açılmadıysa tarayıcıdaki açma isteğini kontrol edip tekrar
        deneyin.
      </n-alert>
      <n-alert v-if="errorMessage" role="alert" type="error"
        ><ErrorMessage :message="errorMessage"
      /></n-alert>
    </n-space>
    <template #action>
      <n-button :disabled="submitting" @click="visible = false">Kapat</n-button>
      <n-button
        type="primary"
        :loading="submitting"
        :disabled="!record || !ccbNo || !dueDate"
        @click="submit"
      >
        Kopyala ve Outlook’u aç
      </n-button>
    </template>
  </n-modal>
</template>

<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { onBeforeUnmount, ref, watch } from 'vue'
import { openReminder } from '../composables/reminderOutlook'
import type { IJiraTrackedIssue } from '@/features/integrations/jira/models/records'
import { fetchReminderDraft } from '@/features/integrations/jira/api/jiraRecords'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'

let request: AbortController | undefined
const copied = ref(false)
const visible = ref(false)
const record = ref<IJiraTrackedIssue | null>(null)
const ccbNo = ref<number | null>(null)
const dueDate = ref<string | null>(null)
const submitting = ref(false)
const errorMessage = ref<ErrorFeedback>('')

onBeforeUnmount(() => request?.abort())
watch([ccbNo, dueDate], () => {
  copied.value = false
  errorMessage.value = ''
})

function open(value: IJiraTrackedIssue): void {
  if (submitting.value) return
  copied.value = false
  record.value = value
  ccbNo.value = null
  dueDate.value = null
  errorMessage.value = ''
  visible.value = true
}

async function submit(): Promise<void> {
  if (submitting.value || !record.value || !ccbNo.value || !dueDate.value) return
  submitting.value = true
  copied.value = false
  errorMessage.value = ''
  request = new AbortController()
  const { signal } = request
  try {
    const draft = await fetchReminderDraft(record.value, ccbNo.value, dueDate.value, signal)
    if (signal.aborted) return
    const warning = await openReminder(draft, signal)
    if (signal.aborted) return
    errorMessage.value = warning ?? ''
    copied.value = !warning
  } catch (error) {
    if (!signal.aborted) errorMessage.value = formatApiErrorFeedback(error)
  } finally {
    request = undefined
    submitting.value = false
  }
}

defineExpose({ open })
</script>
