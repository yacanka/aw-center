<script setup lang="ts">
import { errorText } from '@/shared/api/errorLanguage'
import { useFilePreview } from '@/shared/composables/useFilePreview'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { onMounted, ref, watch } from 'vue'
import { Image24Regular } from '@vicons/fluent'
import { useThemeVars, type UploadFileInfo } from 'naive-ui'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import {
  artworkPreview,
  fetchArtwork,
  uploadArtwork,
  type ProjectArtwork
} from '../api/projectManagement'

const value = defineModel<string>('value', { required: true })
defineProps<{ disabled: boolean }>()
const emit = defineEmits<{ busy: [boolean]; pending: [boolean] }>()
const theme = useThemeVars()
const options = ref<ProjectArtwork[]>([])
const failedPreviews = ref(new Set<string>())
const busy = ref(false)
const error = ref<ErrorFeedback>('')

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
const staged = ref<File>()
const preview = useFilePreview(staged)
watch(staged, (file) => emit('pending', !!file))
function selectFile({ file }: { file: UploadFileInfo }) {
  if (busy.value) return
  error.value = ''
  staged.value = undefined
  if (
    !file.file?.size ||
    !/\.(png|jpe?g|webp)$/i.test(file.name) ||
    file.file.size > 10 * 1024 * 1024
  ) {
    error.value = errorText(
      'Choose a PNG, JPEG or WebP image of up to 10 MiB.',
      'En fazla 10 MiB boyutunda bir PNG, JPEG veya WebP görseli seçin.'
    )
    return
  }
  staged.value = file.file
}
function choose(key: string) {
  staged.value = undefined
  value.value = key
}
async function upload() {
  if (!staged.value || busy.value) return
  busy.value = true
  emit('busy', true)
  error.value = ''
  try {
    const image = await uploadArtwork(staged.value)
    staged.value = undefined
    options.value = [image, ...options.value]
    value.value = image.key
  } catch (cause) {
    error.value = formatApiErrorFeedback(cause)
  } finally {
    busy.value = false
    emit('busy', false)
  }
}
onMounted(load)
</script>
<template>
  <n-space vertical>
    <n-flex align="center" justify="space-between">
      <strong>Proje görseli</strong>
      <n-upload
        style="width: auto"
        accept=".png,.jpg,.jpeg,.webp"
        :file-list="[]"
        :disabled="disabled || busy"
        :default-upload="false"
        :show-file-list="false"
        @change="selectFile"
      >
        <n-button size="small" :loading="busy" :disabled="disabled">Görsel seç</n-button>
      </n-upload>
    </n-flex>
    <n-flex v-if="staged" align="center">
      <img :src="preview" style="max-width: 140px; max-height: 90px" alt="Yüklenecek görsel" />
      <n-button :disabled="disabled || busy" type="primary" @click="upload"
        >Kataloğa yükle ve seç</n-button
      >
      <n-button :disabled="busy" @click="staged = undefined">Vazgeç</n-button>
    </n-flex>
    <n-text depth="3">PNG, JPEG veya WebP · Yüklediğiniz görsel ortak katalogda görünür.</n-text>
    <n-alert v-if="error" type="error" role="alert"
      ><ErrorMessage :message="error" /> <n-button text @click="load">Yenile</n-button></n-alert
    >
    <div class="artwork-grid" role="group" aria-label="Proje görseli">
      <n-button
        v-for="option in [{ key: '', label: 'Resim simgesi' }, ...options]"
        :key="option.key"
        :disabled="disabled || busy"
        :aria-pressed="option.key === value"
        :type="option.key === value ? 'primary' : 'default'"
        secondary
        @click="choose(option.key)"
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
