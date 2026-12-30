<script setup lang="ts">
import { ArrowUpload20Regular } from '@vicons/fluent'
import type { UploadFileInfo } from 'naive-ui'

const props = defineProps<{
  accept: string
  label: string
  hint?: string
  multiple?: boolean
  disabled?: boolean
  busy?: boolean
}>()
const emit = defineEmits<{ selected: [file: File]; batch: [files: File[]] }>()
const pending: File[] = []

function dropFiles(event: DragEvent) {
  const data = event.dataTransfer
  if (!data || !data.files.length || props.disabled || props.busy) return
  // Naive UI handles filesystem entries. Some drag sources expose only File objects.
  if (Array.from(data.items).some((item) => item.webkitGetAsEntry?.())) return
  if (props.multiple) emit('batch', Array.from(data.files))
  else emit('selected', data.files[0])
}

function select({ file }: { file: UploadFileInfo }) {
  if (!file.file || props.disabled || props.busy) return false
  if (!props.multiple) {
    emit('selected', file.file)
    return false
  }
  // NUpload visits all files of a single selection synchronously before awaiting validation.
  pending.push(file.file)
  if (pending.length === 1) {
    queueMicrotask(() => emit('batch', pending.splice(0)))
  }
  return false
}
</script>

<template>
  <n-upload
    :accept="accept"
    :max="multiple ? undefined : 1"
    :multiple="multiple"
    :file-list="[]"
    :show-file-list="false"
    :default-upload="false"
    :disabled="disabled || busy"
    trigger-style="width: 100%"
    @before-upload="select"
  >
    <n-upload-dragger class="file-dropzone" :aria-busy="busy" @drop.prevent="dropFiles">
      <n-button text :loading="busy" :disabled="disabled || busy">
        <template #icon><ArrowUpload20Regular aria-hidden="true" /></template>
        {{ label }}
      </n-button>
      <n-text v-if="hint" class="hint" depth="3">{{ hint }}</n-text>
    </n-upload-dragger>
  </n-upload>
</template>

<style scoped>
.file-dropzone {
  padding: 14px 12px;
}
.hint {
  display: block;
  margin-top: 4px;
  overflow-wrap: anywhere;
}
</style>
