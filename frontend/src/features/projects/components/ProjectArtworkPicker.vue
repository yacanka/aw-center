<script setup lang="ts">
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import { errorText } from '@/shared/api/errorLanguage'
import FileDropzone from '@/shared/components/FileDropzone.vue'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { onMounted, ref } from 'vue'
import { Image24Regular } from '@vicons/fluent'
import { useThemeVars } from 'naive-ui'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import {
  artworkPreview,
  fetchArtwork,
  uploadArtwork,
  type ProjectArtwork
} from '../api/projectManagement'

const t = useInterfaceText()

const value = defineModel<string>('value', { required: true })
const props = defineProps<{ disabled: boolean }>()
const emit = defineEmits<{ busy: [boolean] }>()
const theme = useThemeVars()
const options = ref<ProjectArtwork[]>([])
const failedPreviews = ref(new Set<string>())
const busy = ref(false)
const error = ref<ErrorFeedback>('')
const progress = ref('')
const failures = ref<{ name: string; message: ErrorFeedback }[]>([])

async function load() {
  busy.value = true
  error.value = ''
  try {
    options.value = await fetchArtwork()
    failedPreviews.value.clear()
  } catch (cause) {
    error.value = formatApiErrorFeedback(cause)
  } finally {
    busy.value = false
  }
}
async function selectFiles(files: File[]) {
  if (busy.value || props.disabled) return
  failures.value = []
  busy.value = true
  emit('busy', true)
  const added = new Map<string, ProjectArtwork>()
  try {
    for (const [index, file] of files.entries()) {
      progress.value = `${t('Uploading')} · ${index + 1} / ${files.length}`
      if (!file.size || !/\.(png|jpe?g|webp)$/i.test(file.name) || file.size > 10 * 1024 * 1024) {
        failures.value.push({
          name: file.name,
          message: errorText(
            'Choose a PNG, JPEG or WebP image of up to 10 MiB.',
            'En fazla 10 MiB boyutunda bir PNG, JPEG veya WebP görseli seçin.'
          )
        })
        continue
      }
      try {
        const image = await uploadArtwork(file)
        if (!added.size) value.value = image.key
        added.set(image.key, image)
        failedPreviews.value.delete(image.key)
      } catch (cause) {
        failures.value.push({ name: file.name, message: formatApiErrorFeedback(cause) })
      }
    }
    options.value = [...added.values(), ...options.value.filter((option) => !added.has(option.key))]
  } finally {
    progress.value = ''
    busy.value = false
    emit('busy', false)
  }
}
onMounted(load)
</script>
<template>
  <n-space vertical>
    <strong>{{ t('Project image') }}</strong>
    <FileDropzone
      accept=".png,.jpg,.jpeg,.webp"
      :disabled="disabled"
      :busy="busy"
      multiple
      :label="progress || t('Drop images here or click to select')"
      :hint="
        t('PNG, JPEG or WebP · Up to 10 MiB per image · Images are added to the shared catalog.')
      "
      @batch="selectFiles"
    />
    <n-alert
      v-if="failures.length"
      type="error"
      role="alert"
      :title="t('Images that could not be uploaded')"
    >
      <div v-for="(failure, index) in failures" :key="index">
        <strong>{{ failure.name }}</strong> · <ErrorMessage :message="failure.message" />
      </div>
    </n-alert>
    <n-alert v-if="error" type="error" role="alert"
      ><ErrorMessage :message="error" />
      <n-button text @click="load">{{ t('Refresh') }}</n-button></n-alert
    >
    <div class="artwork-grid" role="group" :aria-label="t('Project image')">
      <n-button
        v-for="option in [{ key: '', label: t('Image icon') }, ...options]"
        :key="option.key"
        :disabled="disabled || busy"
        :aria-pressed="option.key === value"
        :type="option.key === value ? 'primary' : 'default'"
        secondary
        @click="value = option.key"
      >
        <img
          v-if="option.key && !failedPreviews.has(option.key)"
          @error="failedPreviews.add(option.key)"
          alt=""
          loading="lazy"
          :src="artworkPreview(option.key)"
        />
        <n-icon v-else size="40"><Image24Regular /></n-icon>
        <n-ellipsis :line-clamp="1">{{ option.label }}</n-ellipsis>
      </n-button>
    </div>
  </n-space>
</template>
<style scoped>
.artwork-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(118px, 1fr));
  gap: 10px;
  max-height: 300px;
  overflow: auto;
  padding: 3px;
}
.artwork-grid .n-button {
  height: 92px;
  padding: 8px;
  min-width: 0;
}
.artwork-grid .n-button[aria-pressed='true'] {
  outline: 2px solid v-bind('theme.primaryColor');
}
.artwork-grid :deep(.n-button__content) {
  display: grid;
  grid-template-rows: 52px auto;
  justify-items: center;
  align-items: center;
  width: 100%;
  min-width: 0;
  gap: 6px;
}
.artwork-grid img {
  width: 100%;
  height: 52px;
  object-fit: contain;
  min-width: 0;
}
.artwork-grid .n-ellipsis {
  max-width: 100%;
  font-size: 12px;
}
</style>
