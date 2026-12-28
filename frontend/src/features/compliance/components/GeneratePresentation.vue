<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { NCheckbox, NFormItem, NInput } from 'naive-ui'
import { SlideAdd20Regular } from '@vicons/fluent'
import { errorText as t, usesTurkishErrors } from '@/shared/api/errorLanguage'
import { saveBlobAsFile } from '@/shared/services/download'
import { formatTurkishDate } from '@/shared/utils/time'
import type { CompDocDashboardSummary, PresentationLoader } from '../models/compdocDashboard'
import {
  panelSections,
  presentationSections,
  sectionKeys,
  type PresentationOptions
} from '../models/presentation'

const props = defineProps<{
  project: string
  summary: CompDocDashboardSummary
  loadPresentation: PresentationLoader
}>()

const visible = ref(false)
const busy = ref(false)
const title = ref('')
const language = ref<PresentationOptions['language']>('en')
const sections = ref([...sectionKeys])
const allPanels = ref(true)
const selected = ref<string[]>([])
const error = ref('')
const panels = computed(() =>
  props.summary.panel_groups.map((p) => ({ label: p.panel, value: p.id }))
)
const hasPanelSlides = computed(() => sections.value.some((s) => panelSections.includes(s)))
const valid = computed(
  () =>
    title.value.trim() &&
    sections.value.length &&
    (!hasPanelSlides.value || allPanels.value || selected.value.length)
)
let current: AbortController | undefined

function open() {
  language.value = usesTurkishErrors() ? 'tr' : 'en'
  title.value = props.project + ' · ' + t('Certification overview', 'Sertifikasyon özeti')
  allPanels.value = true
  selected.value = []
  sections.value = sectionKeys.filter((s) => panels.value.length || !panelSections.includes(s))
  error.value = ''
  visible.value = true
}

function close() {
  current?.abort()
  current = undefined
  busy.value = false
  visible.value = false
}
watch(() => props.project, close)
onBeforeUnmount(close)

async function generate() {
  if (!valid.value || busy.value) return
  const controller = new AbortController()
  current = controller
  const { signal } = controller
  const project = props.project
  const options: PresentationOptions = {
    title: title.value.trim(),
    language: language.value,
    sections: [...sections.value],
    panelIds: allPanels.value || !hasPanelSlides.value ? null : [...selected.value]
  }
  busy.value = true
  error.value = ''
  try {
    const [{ buildPresentation }, data] = await Promise.all([
      import('../services/presentation'),
      props.loadPresentation(project, signal)
    ])
    signal.throwIfAborted()
    if (
      data.summary.project !== project ||
      options.panelIds?.some((id) => !data.summary.panel_groups.some((p) => p.id === id))
    ) {
      error.value = t(
        'Panel selection changed. Refresh the dashboard and try again.',
        'Panel seçimi değişti. Panoyu yenileyip tekrar deneyin.'
      )
      return
    }
    const blob = await buildPresentation(data, options, signal)
    signal.throwIfAborted()
    saveBlobAsFile(
      blob,
      `AW-Center-${project}-${formatTurkishDate(data.summary.generated_at)}.pptx`
    )
    close()
  } catch {
    if (!signal.aborted)
      error.value = t(
        'Could not generate the presentation. Please retry.',
        'Sunum oluşturulamadı. Tekrar deneyin.'
      )
  } finally {
    if (current === controller) {
      current = undefined
      busy.value = false
    }
  }
}
</script>

<template>
  <n-button size="small" @click="open">
    <template #icon><n-icon :component="SlideAdd20Regular" /></template>
    {{ t('Generate Presentation', 'Sunum oluştur') }}
  </n-button>
  <n-modal
    :show="visible"
    preset="card"
    :title="t('Generate Presentation', 'Sunum oluştur')"
    style="width: min(610px, 94vw)"
    @update:show="close"
  >
    <n-scrollbar style="max-height: 64vh">
      <n-form-item :label="t('Presentation title', 'Sunum başlığı')">
        <n-input
          v-model:value="title"
          :maxlength="120"
          :disabled="busy"
          :aria-label="t('Presentation title', 'Sunum başlığı')"
        />
      </n-form-item>
      <n-form-item :label="t('Output language', 'Sunum dili')">
        <n-select
          v-model:value="language"
          :disabled="busy"
          :options="[
            { label: 'English', value: 'en' },
            { label: 'Türkçe', value: 'tr' }
          ]"
        />
      </n-form-item>
      <n-flex vertical>
        <n-text strong>{{ t('Sections', 'Bölümler') }}</n-text>
        <n-grid responsive="self" cols="1 440:2" :y-gap="6" :x-gap="16">
          <n-gi v-for="key in sectionKeys" :key="key">
            <n-checkbox
              :checked="sections.includes(key)"
              :disabled="busy || (!panels.length && panelSections.includes(key))"
              @update:checked="
                (check) =>
                  (sections = check ? [...sections, key] : sections.filter((s) => s !== key))
              "
            >
              {{ t(presentationSections[key][0], presentationSections[key][1]) }}
            </n-checkbox>
          </n-gi>
        </n-grid>
        <template v-if="hasPanelSlides">
          <n-checkbox v-model:checked="allPanels" :disabled="busy">{{
            t('All panels', 'Tüm paneller')
          }}</n-checkbox>
          <n-select
            v-if="!allPanels"
            v-model:value="selected"
            multiple
            filterable
            clearable
            :placeholder="t('Select panels', 'Panel seçin')"
            :disabled="busy"
            :options="panels"
          />
          <n-text depth="3">{{
            t(
              'Panel selection only affects the panel slides. Project totals include all documents.',
              'Panel seçimi yalnızca panel slaytlarını etkiler. Proje toplamları tüm belgeleri içerir.'
            )
          }}</n-text>
        </template>
      </n-flex>
    </n-scrollbar>
    <n-alert v-if="error" type="error" role="alert">{{ error }}</n-alert>
    <template #footer>
      <n-flex justify="end">
        <n-button @click="close">{{ t('Cancel', 'İptal') }}</n-button>
        <n-button type="primary" :loading="busy" :disabled="!valid" @click="generate">{{
          t('Download PPTX', 'PPTX indir')
        }}</n-button>
      </n-flex>
    </template>
  </n-modal>
</template>
