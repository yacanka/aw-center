import { ref, watch, type Ref } from 'vue'

/** Keep a local preview available only while the selected file is still current. */
export function useFilePreview(file: Ref<File | undefined>) {
  const preview = ref('')
  watch(
    file,
    (selected, _, cleanup) => {
      const url = selected ? URL.createObjectURL(selected) : ''
      preview.value = url
      if (url) cleanup(() => URL.revokeObjectURL(url))
    },
    { immediate: true }
  )
  return preview
}
