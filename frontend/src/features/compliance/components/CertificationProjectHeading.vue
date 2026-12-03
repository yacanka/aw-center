<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import {
  ArrowLeft24Regular,
  Certificate24Filled,
  ChartMultiple24Regular,
  Document24Regular
} from '@vicons/fluent'
import { useThemeVars } from 'naive-ui'
import type { RouteLocationRaw } from 'vue-router'
import { formatApiError } from '@/shared/api/apiError'
import { saveBlobAsFile } from '@/shared/services/download'

const props = defineProps<{
  projectName?: string
  picker: RouteLocationRaw
  alternate: RouteLocationRaw
  documents?: boolean
  certificateProject?: string
  loadCertificate?: (project: string, signal: AbortSignal) => Promise<Blob>
}>()

const theme = useThemeVars()
const downloading = ref(false)
const certificateError = ref('')
let pending: AbortController | undefined

watch(
  () => props.certificateProject,
  () => {
    pending?.abort()
    pending = undefined
    downloading.value = false
    certificateError.value = ''
  }
)
onBeforeUnmount(() => pending?.abort())

async function downloadCertificate() {
  const { certificateProject, loadCertificate } = props
  if (!certificateProject || !loadCertificate || downloading.value) return
  const request = new AbortController()
  pending = request
  downloading.value = true
  certificateError.value = ''
  try {
    const certificate = await loadCertificate(certificateProject, request.signal)
    if (!request.signal.aborted)
      saveBlobAsFile(certificate, `${certificateProject}-tc-certificate.pdf`)
  } catch (error) {
    if (!request.signal.aborted) certificateError.value = formatApiError(error)
  } finally {
    if (pending === request) {
      pending = undefined
      downloading.value = false
    }
  }
}
</script>

<template>
  <n-flex align="center" justify="space-between" class="project-heading">
    <h1 v-if="projectName">
      {{ projectName }} · {{ documents ? 'Proje dokümanları' : 'Certification Dashboard' }}
    </h1>
    <n-flex align="center" :size="8" class="project-actions">
      <router-link :to="picker" v-slot="{ href, navigate }" custom>
        <n-button tag="a" tertiary :href="href" @click="navigate">
          <template #icon><ArrowLeft24Regular aria-hidden="true" /></template>
          Proje seçimi
        </n-button>
      </router-link>
      <router-link v-if="projectName" :to="alternate" v-slot="{ href, navigate }" custom>
        <n-button tag="a" type="primary" secondary :href="href" @click="navigate">
          <template #icon
            ><component
              :is="documents ? ChartMultiple24Regular : Document24Regular"
              aria-hidden="true"
          /></template>
          {{ documents ? 'Dashboard' : 'Proje dokümanları' }}
        </n-button>
      </router-link>
      <n-button
        v-if="certificateProject && loadCertificate"
        class="certificate-action"
        type="warning"
        secondary
        :loading="downloading"
        :disabled="downloading"
        @click="downloadCertificate"
      >
        <template #icon><Certificate24Filled aria-hidden="true" /></template>
        TC sertifikasını indir
      </n-button>
    </n-flex>
  </n-flex>
  <n-alert v-if="certificateError" class="certificate-error" type="error" role="alert">
    {{ certificateError }}
  </n-alert>
</template>

<style scoped>
.project-heading {
  margin-block-end: 20px;
}
.certificate-action {
  border: 1px solid
    color-mix(in srgb, v-bind('theme.warningColor') 65%, v-bind('theme.borderColor'));
  background-image: linear-gradient(
    135deg,
    color-mix(in srgb, v-bind('theme.warningColor') 17%, transparent),
    transparent 65%
  );
  color: v-bind('theme.textColor1');
  font-weight: 700;
}
.certificate-action:focus-visible {
  outline: 2px solid v-bind('theme.warningColor');
  outline-offset: 2px;
}
.certificate-action :deep(.n-button__icon) {
  color: v-bind('theme.warningColor');
}
.certificate-error {
  margin-block-end: 20px;
}
h1 {
  margin: 0;
  font-size: clamp(1.3rem, 3vw, 2rem);
  overflow-wrap: anywhere;
}
@media (max-width: 640px) {
  .project-actions > :is(a, button) {
    min-height: 44px;
    padding-inline: 10px;
  }
}
</style>
