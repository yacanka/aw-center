<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { Image24Regular } from '@vicons/fluent'
import { useThemeVars, type UploadFileInfo } from 'naive-ui'
import { formatApiError } from '@/shared/api/apiError'
import {
  artworkPreview,
  fetchArtwork,
  uploadArtwork,
  type ProjectArtwork
} from '../api/projectManagement'

const value = defineModel<string>('value', { required: true })
defineProps<{ disabled: boolean }>()
const emit = defineEmits<{ busy: [boolean] }>()
const theme = useThemeVars()
const options = ref<ProjectArtwork[]>([])
const failedPreviews = ref(new Set<string>())
const busy = ref(false)
const error = ref('')

async function load() {
  busy.value = true
  error.value = ''
  try {
    options.value = await fetchArtwork()
    failedPreviews.value.clear()
  } catch (cause) {
    error.value = formatApiError(cause)
  } finally {
    busy.value = false
  }
}
async function selectFile({ file }: { file: UploadFileInfo }) {
  if (!file.file || busy.value) return
  busy.value = true
  emit('busy', true)
  error.value = ''
  try {
    const image = await uploadArtwork(file.file)
    options.value = [image, ...options.value]
    value.value = image.key
  } catch (cause) {
    error.value = formatApiError(cause)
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
        <n-button size="small" :loading="busy" :disabled="disabled">Kataloğa yükle</n-button>
      </n-upload>
    </n-flex>
    <n-text depth="3">PNG, JPEG veya WebP · Yüklenen görsel ortak kataloğa hemen eklenir.</n-text>
    <n-alert v-if="error" type="error" role="alert"
      >{{ error }} <n-button text @click="load">Yenile</n-button></n-alert
    >
    <div class="artwork-grid" role="group" aria-label="Proje görseli">
      <n-button
        v-for="option in [{ key: '', label: 'Resim simgesi' }, ...options]"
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
