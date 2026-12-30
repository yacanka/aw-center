<script setup lang="ts">
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { errorText } from '@/shared/api/errorLanguage'
import { ref } from 'vue'
import { ArrowDownload24Regular } from '@vicons/fluent'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { saveBlobAsFile } from '@/shared/services/download'
import { fetchDashboardExecutable } from '../api/dashboardExecutable'

const t = useInterfaceText()

const props = defineProps<{ project: string }>()
const show = ref(false)
const databasePath = ref('')
const busy = ref(false)
const error = ref<ErrorFeedback>('')
function setVisible(value: boolean) {
  if (busy.value) return
  databasePath.value = ''
  error.value = ''
  show.value = value
}
async function download() {
  if (!props.project || !databasePath.value.trim() || busy.value) return
  error.value = ''
  busy.value = true
  try {
    const blob = await fetchDashboardExecutable(props.project, databasePath.value)
    saveBlobAsFile(blob, 'CertificationDashboard.exe')
    show.value = false
    databasePath.value = ''
  } catch (cause) {
    error.value = formatApiErrorFeedback(cause)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <n-button @click="setVisible(true)" aria-haspopup="dialog">
    <template #icon><ArrowDownload24Regular aria-hidden="true" /></template>
    {{ t('Download executable') }}
  </n-button>
  <n-modal
    :show="show"
    preset="card"
    :title="t('Download executable')"
    class="dashboard-download-modal"
    :closable="!busy"
    :mask-closable="!busy"
    :close-on-esc="!busy"
    @update:show="setVisible"
  >
    <n-form @submit.prevent="download">
      <p>
        {{
          t(
            'The Windows viewer uses this SQLite file at startup. Its full path is stored in the downloaded EXE.'
          )
        }}
      </p>
      <p>
        {{
          t(
            'The EXE also includes available type certificate PDFs for projects you can access. Anyone who receives the EXE can open these documents.'
          )
        }}
      </p>
      <n-form-item
        :label="t('Windows path to the SQLite file')"
        :label-props="{ for: 'dashboard-database-path' }"
      >
        <n-input
          v-model:value="databasePath"
          :input-props="{ id: 'dashboard-database-path', autocomplete: 'off', spellcheck: false }"
          :disabled="busy"
          :placeholder="
            errorText(
              'C:\\AWCenter\\db.sqlite3 or \\\\server\\share\\db.sqlite3',
              'C:\\AWCenter\\db.sqlite3 veya \\\\sunucu\\paylaşım\\db.sqlite3'
            )
          "
        />
      </n-form-item>
      <n-alert v-if="error" type="error" role="alert"><ErrorMessage :message="error" /></n-alert>
      <n-flex justify="end">
        <n-button :disabled="busy" @click="setVisible(false)">{{ t('Cancel') }}</n-button>
        <n-button
          attr-type="submit"
          type="primary"
          :loading="busy"
          :disabled="!databasePath.trim()"
        >
          {{ t('Download EXE') }}
        </n-button>
      </n-flex>
    </n-form>
  </n-modal>
</template>

<style scoped>
:global(.dashboard-download-modal) {
  width: min(32rem, calc(100vw - 32px));
}
p {
  margin-block-start: 0;
}
.n-alert {
  margin-block-end: 16px;
}
</style>
