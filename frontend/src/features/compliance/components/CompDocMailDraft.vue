<script setup lang="ts">
import { errorText } from '@/shared/api/errorLanguage'
import { computed, ref, watch } from 'vue'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { fetchMailDraft, mailDraftLink, type MailDraft, type MailTarget } from '../api/mailDraft'

const props = defineProps<{ target: MailTarget }>()
const emit = defineEmits<{ close: [] }>()
const draft = ref<MailDraft>()
const error = ref<ErrorFeedback>('')
const link = computed(() => draft.value && mailDraftLink(draft.value))
const fields = computed(() => {
  const value = draft.value
  return value
    ? [
        { label: 'Kime', text: value.to.join('; ') },
        { label: 'Bilgi (CC)', text: value.cc.join('; ') },
        { label: 'Konu', text: value.subject },
        { label: 'Mesaj', text: value.body, multiline: true }
      ]
    : []
})

watch(
  () => props.target,
  async (target, _, onCleanup) => {
    const controller = new AbortController()
    onCleanup(() => controller.abort())
    draft.value = undefined
    error.value = ''
    try {
      const value = await fetchMailDraft(target, controller.signal)
      if (!controller.signal.aborted) draft.value = value
    } catch (cause) {
      if (!controller.signal.aborted) error.value = formatApiErrorFeedback(cause)
    }
  },
  { immediate: true }
)

async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text)
    window.$message.success('Panoya kopyalandı.')
  } catch {
    window.$message.error(
      errorText(
        'Copy failed. Select the text and press Ctrl+C.',
        'Kopyalanamadı. Metni seçip Ctrl+C ile kopyalayabilirsiniz.'
      )
    )
  }
}
</script>

<template>
  <n-modal
    show
    preset="card"
    title="E-posta hazırla"
    :style="{ width: 'min(640px, calc(100vw - 24px))' }"
    @update:show="!$event && emit('close')"
  >
    <n-alert v-if="error" type="error"><ErrorMessage :message="error" /></n-alert>
    <n-skeleton v-else-if="!draft" text :repeat="5" />
    <n-flex v-else vertical :size="12">
      <n-text depth="2">
        {{ draft.overdue ? 'Gecikme hatırlatması' : 'Doküman bilgisi' }} · Taslağı varsayılan
        e-posta uygulamanızda düzenleyip gönderebilirsiniz. Outlook açılmazsa alanları ayrı ayrı
        kopyalayabilirsiniz.
      </n-text>
      <n-alert v-if="draft.warnings.length || !link" type="warning" :bordered="false">
        <div v-if="!link">Taslak bağlantı için çok uzun. Alanları Outlook’a kopyalayın.</div>
        <div v-for="warning in draft.warnings" :key="warning">{{ warning }}</div>
      </n-alert>
      <div v-for="field in fields" :key="field.label">
        <n-flex align="center" justify="space-between">
          <n-text strong>{{ field.label }}</n-text>
          <n-button
            size="small"
            quaternary
            :disabled="!field.text"
            :aria-label="field.label + ' alanını kopyala'"
            @click="copy(field.text)"
            >Kopyala</n-button
          >
        </n-flex>
        <n-input
          type="textarea"
          readonly
          placeholder="—"
          :input-props="{ 'aria-label': field.label }"
          :value="field.text"
          :autosize="field.multiline ? { minRows: 4, maxRows: 9 } : { minRows: 1, maxRows: 3 }"
        />
      </div>
    </n-flex>
    <template #footer>
      <n-flex justify="end">
        <n-button @click="emit('close')">Kapat</n-button>
        <n-button v-if="link" tag="a" type="primary" :href="link"
          >E-posta uygulamasında aç</n-button
        >
      </n-flex>
    </template>
  </n-modal>
</template>
