<template>
  <n-space vertical size="large">
    <n-card title="Media Converter">
      <n-text depth="3"
        >Select a file to see its available formats. Conversion starts when you choose Convert and
        download.</n-text
      >
      <n-form :disabled="isQueueing || active" label-placement="top" style="margin-top: 16px">
        <n-form-item label="Input file">
          <MediaUploadDropzone :disabled="isQueueing || active" @selected="setFile" />
        </n-form-item>
        <n-alert v-if="fileError" type="error">{{ fileError }}</n-alert>
        <n-form-item label="Output format" v-if="selectedFile">
          <n-select
            v-model:value="parameters.output_extension"
            :disabled="isQueueing || active"
            :options="extensionOptions"
          />
        </n-form-item>
        <details v-if="selectedFile">
          <summary>Advanced options</summary>
          <n-grid cols="1 640:2 1100:4" :x-gap="16" responsive="screen">
            <n-form-item-gi v-if="!audioOutput" label="Width (px)">
              <n-input-number v-model:value="parameters.width" clearable :min="16" :max="7680" />
            </n-form-item-gi>
            <n-form-item-gi v-if="!audioOutput" label="Height (px)">
              <n-input-number v-model:value="parameters.height" clearable :min="16" :max="4320" />
            </n-form-item-gi>
            <n-form-item-gi v-if="videoOutput" label="Video bitrate preset">
              <n-select v-model:value="videoBitratePreset" :options="videoBitrateOptions" />
            </n-form-item-gi>
            <n-form-item-gi
              v-if="videoOutput && videoBitratePreset === customPreset"
              label="Custom video bitrate (kbps)"
            >
              <n-input-number v-model:value="parameters.video_bitrate_kbps" clearable :min="1" />
            </n-form-item-gi>
            <n-form-item-gi v-if="hasAudioBitrate" label="Audio bitrate preset">
              <n-select v-model:value="audioBitratePreset" :options="audioBitrateOptions" />
            </n-form-item-gi>
            <n-form-item-gi
              v-if="hasAudioBitrate && audioBitratePreset === customPreset"
              label="Custom audio bitrate (kbps)"
            >
              <n-input-number v-model:value="parameters.audio_bitrate_kbps" clearable :min="1" />
            </n-form-item-gi>
          </n-grid>
        </details>
        <n-space>
          <n-button
            :loading="isPreviewing"
            :disabled="!selectedFile || isQueueing || active"
            @click="previewSize"
          >
            Preview output size
          </n-button>
          <n-button
            type="primary"
            :loading="isQueueing"
            :disabled="!selectedFile || active || isQueueing || isPreviewing"
            @click="convertFile"
          >
            Convert and download
          </n-button>
        </n-space>
      </n-form>
    </n-card>
    <n-card v-if="preview" title="Output preview">
      <n-descriptions
        :column="isNarrow ? 1 : 3"
        label-placement="top"
        bordered
        class="media-preview"
      >
        <n-descriptions-item label="Estimated size">
          {{ formatBytes(preview.estimated_bytes) }}
        </n-descriptions-item>
        <n-descriptions-item label="Duration">
          {{ formatDuration(preview.duration_seconds) }}
        </n-descriptions-item>
        <n-descriptions-item label="Method">{{ preview.method }}</n-descriptions-item>
      </n-descriptions>
    </n-card>
    <n-alert v-if="errorMessage" type="error" closable @close="errorMessage = ''">
      <ErrorMessage :message="errorMessage" />
    </n-alert>
    <PageJobStatus
      :job="job"
      :cancelling="cancelling"
      :downloading="downloading"
      @cancel="cancel"
      @download="download"
      @open="openJobCenter"
    />
  </n-space>
</template>

<script setup lang="ts">
import { showErrorMessage } from '@/shared/services/notify'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { computed, reactive, ref, watch } from 'vue'
import MediaUploadDropzone from '@/shared/components/MediaUploadDropzone.vue'
import PageJobStatus from '@/features/jobs/components/PageJobStatus.vue'
import { usePageJob } from '@/features/jobs/composables/usePageJob'
import { formatApiErrorFeedback } from '@/shared/api/apiError'
import { previewMediaConversion, type MediaPreviewResult } from '@/features/tools/api/mediaTools'
import { createMediaJob } from '@/features/jobs/api/jobs'
import { useMediaQuery } from '@/shared/composables/mediaQuery'

const customPreset = 'custom'
const isNarrow = useMediaQuery('(max-width: 700px)')
const images = ['png', 'jpg', 'webp', 'gif']
const audio = ['mp3', 'wav']
const videos = ['mp4', 'webm', 'mov', 'mkv', 'avi']
const fileError = ref('')
const audioOutput = computed(() => audio.includes(parameters.output_extension))
const videoOutput = computed(() => videos.includes(parameters.output_extension))
const hasAudioBitrate = computed(() => videoOutput.value || parameters.output_extension === 'mp3')
const extensionOptions = computed(() =>
  formats(selectedFile.value).map((value) => ({ label: value.toUpperCase(), value }))
)
function formats(file: File | null) {
  const extension = file?.name.split('.').pop()?.toLowerCase() ?? ''
  if (images.includes(extension) || extension === 'jpeg') return images
  if (audio.includes(extension)) return audio
  return videos.includes(extension) ? [...videos, ...audio, 'gif'] : []
}
const videoBitrateOptions = createBitrateOptions([750, 1500, 3000, 6000, 12000])
const audioBitrateOptions = createBitrateOptions([96, 128, 192, 256, 320])

const selectedFile = ref<File | null>(null)
const preview = ref<MediaPreviewResult | null>(null)
const isPreviewing = ref(false)
const isQueueing = ref(false)
const {
  active,
  cancel,
  cancelling,
  download,
  downloading,
  errorMessage,
  job,
  openJobCenter,
  setJob
} = usePageJob('media_job', { downloadOnSuccess: true })
const videoBitratePreset = ref<number | string>(1500)
const audioBitratePreset = ref<number | string>(128)
const parameters = reactive({
  output_extension: 'mp4',
  width: null as number | null,
  height: null as number | null,
  video_bitrate_kbps: 1500 as number | null,
  audio_bitrate_kbps: 128 as number | null
})

watch(videoBitratePreset, (value) => applyPreset(value, 'video_bitrate_kbps'))
watch(audioBitratePreset, (value) => applyPreset(value, 'audio_bitrate_kbps'))

let previewRevision = 0
watch(
  [selectedFile, parameters, videoBitratePreset, audioBitratePreset],
  () => {
    previewRevision++
    preview.value = null
    isPreviewing.value = false
  },
  { deep: true, flush: 'sync' }
)

function setFile(file: File | null) {
  const choices = formats(file)
  fileError.value =
    file && (!choices.length || !file.size)
      ? 'Choose a non-empty MP4, MOV, WebM, MKV, AVI, MP3, WAV, PNG, JPG, WebP or GIF file.'
      : ''
  selectedFile.value = fileError.value ? null : file
  if (selectedFile.value) parameters.output_extension = choices[0]
}

function conversionOptions() {
  return {
    output_extension: parameters.output_extension,
    width: audioOutput.value ? null : parameters.width,
    height: audioOutput.value ? null : parameters.height,
    video_bitrate_kbps: videoOutput.value ? parameters.video_bitrate_kbps : null,
    audio_bitrate_kbps: hasAudioBitrate.value ? parameters.audio_bitrate_kbps : null
  }
}

async function previewSize() {
  if (!selectedFile.value || isQueueing.value || isPreviewing.value || active.value) return
  const revision = ++previewRevision
  isPreviewing.value = true
  try {
    const result = await previewMediaConversion(selectedFile.value, conversionOptions())
    if (revision === previewRevision) preview.value = result
  } catch (error) {
    if (revision === previewRevision) showErrorMessage(formatApiErrorFeedback(error))
  } finally {
    if (revision === previewRevision) isPreviewing.value = false
  }
}

async function convertFile() {
  if (!selectedFile.value || active.value || isQueueing.value || isPreviewing.value) return
  isQueueing.value = true
  try {
    setJob(await createMediaJob(selectedFile.value, conversionOptions()))
    window.$message.success('Conversion queued. Progress is shown below.')
  } catch (error) {
    showErrorMessage(formatApiErrorFeedback(error))
  } finally {
    isQueueing.value = false
  }
}

function createBitrateOptions(values: number[]) {
  return [
    ...values.map((value) => ({ label: `${value} kbps`, value })),
    { label: 'Other', value: customPreset }
  ]
}

function applyPreset(value: number | string, field: 'video_bitrate_kbps' | 'audio_bitrate_kbps') {
  if (value === customPreset) return

  parameters[field] = Number(value)
}

function formatBytes(bytes: number) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

function formatDuration(seconds: number | null) {
  return seconds ? `${seconds.toFixed(1)} s` : 'Unknown'
}
</script>

<style scoped>
summary {
  cursor: pointer;
  padding-block: 12px;
}
@media (max-width: 640px) {
  .media-preview :deep(.n-descriptions-table) {
    display: block;
    overflow-x: auto;
  }
}
</style>
