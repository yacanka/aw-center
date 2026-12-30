<script setup lang="ts">
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import { errorText } from '@/shared/api/errorLanguage'
import { formatTurkishDate } from '@/shared/utils/time'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useThemeVars } from 'naive-ui'
import { CalendarLtr24Regular } from '@vicons/fluent'
import { formatApiErrorFeedback, getApiErrorCode, type ErrorFeedback } from '@/shared/api/apiError'
import { readCertificationTargets, saveCertificationTargets } from '../api/compdocDashboard'
import type { CertificationTargets } from '../models/compdocDashboard'

const t = useInterfaceText()

const props = defineProps<{ project: string }>()
const theme = useThemeVars()
const dates = computed(
  () =>
    [
      { key: 'tc_date', label: t('TC target date') },
      { key: 'stc_date', label: t('STC target date') }
    ] as const
)
const visible = ref(false)
const targets = ref<CertificationTargets>()
const original = ref<CertificationTargets>()
const latest = ref<CertificationTargets>()
const conflict = ref(false)
const error = ref<ErrorFeedback>('')
const loading = ref(false)
const saving = ref(false)
let controller: AbortController | undefined
onBeforeUnmount(() => controller?.abort())
onMounted(() => load())

function edit() {
  if (!original.value || loading.value || saving.value) return
  targets.value = { ...original.value }
  latest.value = undefined
  error.value = ''
  conflict.value = false
  visible.value = true
}

async function load(compare = false) {
  if (saving.value || loading.value) return
  controller?.abort()
  const next = new AbortController()
  controller = next
  error.value = ''
  if (!compare) {
    targets.value = undefined
    original.value = undefined
    latest.value = undefined
    conflict.value = false
  }
  loading.value = true
  try {
    const result = await readCertificationTargets(props.project, next.signal)
    if (next.signal.aborted) return
    if (compare && targets.value && original.value) {
      latest.value = result
      for (const { key } of dates.value) {
        if (targets.value[key] === original.value[key]) targets.value[key] = result[key]
      }
      targets.value.version = result.version
    } else {
      targets.value = result
    }
    original.value = { ...result }
    conflict.value = false
  } catch (reason) {
    if (!next.signal.aborted) error.value = formatApiErrorFeedback(reason)
  } finally {
    if (!next.signal.aborted) loading.value = false
  }
}

async function save() {
  if (!targets.value || saving.value || loading.value || conflict.value) return
  saving.value = true
  error.value = ''
  try {
    original.value = await saveCertificationTargets(props.project, targets.value)
    visible.value = false
  } catch (reason) {
    conflict.value = getApiErrorCode(reason) === 'VERSION_CONFLICT'
    error.value = formatApiErrorFeedback(reason)
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <div aria-live="polite">
    <div v-if="original" class="targets">
      <div v-for="date in dates" :key="date.key" class="target">
        <n-text depth="3">{{ date.label }}</n-text>
        <n-text strong :depth="original[date.key] ? 1 : 3">
          {{ original[date.key] ? formatTurkishDate(original[date.key]!) : t('Not set') }}
        </n-text>
      </div>
      <n-button secondary aria-haspopup="dialog" @click="edit">
        <template #icon><CalendarLtr24Regular aria-hidden="true" /></template>
        {{ original.tc_date || original.stc_date ? t('Edit dates') : t('Set dates') }}
      </n-button>
    </div>
    <n-spin v-else-if="loading" size="small" />
    <RecoveryAlert
      v-else-if="error"
      :message="error"
      :action-label="t('Reload dates')"
      @action="load()"
    />
  </div>
  <n-modal
    v-model:show="visible"
    preset="card"
    :title="t('Certification targets')"
    :aria-label="t('Certification targets')"
    style="width: min(420px, calc(100vw - 32px))"
    :closable="!saving"
    :mask-closable="!saving"
    :close-on-esc="!saving"
  >
    <n-flex vertical>
      <n-text depth="3">{{ t('These dates appear on the project burndown chart.') }}</n-text>
      <RecoveryAlert
        v-if="error"
        :message="error"
        :busy="loading || saving"
        :action-label="
          targets
            ? errorText('Compare current dates', 'Güncel tarihleri karşılaştır')
            : errorText('Reload', 'Yeniden yükle')
        "
        @action="load(!!targets)"
      />
      <n-alert v-if="latest && !error" type="warning">
        {{
          errorText(
            'Current dates are shown below. Review your draft before saving.',
            'Güncel tarihler aşağıda. Kaydetmeden önce taslağınızı kontrol edin.'
          )
        }}
        <p v-for="date in dates" :key="date.key">
          {{ date.label }} · {{ latest[date.key] ? formatTurkishDate(latest[date.key]!) : '—' }}
        </p>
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
        <n-button :disabled="saving" @click="visible = false">{{ t('Cancel') }}</n-button>
        <n-button
          type="primary"
          :loading="saving"
          :disabled="!targets || loading || conflict"
          @click="save"
          >{{ t('Save') }}</n-button
        >
      </n-flex>
    </template>
  </n-modal>
</template>

<style scoped>
.targets {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  background: v-bind('theme.actionColor');
  border-radius: v-bind('theme.borderRadius');
  padding: 12px 16px;
}
.target {
  flex: 1 0 110px;
  display: grid;
  gap: 4px;
}
.target strong,
.target > :last-child {
  font-size: v-bind('theme.fontSizeLarge');
  font-variant-numeric: tabular-nums;
}
</style>
