import { ref } from 'vue'
import type { UploadFileInfo } from 'naive-ui'
import { selectedUploadFile } from '../utils/uploads'

/** Validate a workbook before the caller starts its upload or inspection. */
export function useWorkbookSelection() {
  const workbook = ref<File | null>(null)
  const fileError = ref('')
  function selectWorkbook({ fileList }: { fileList: UploadFileInfo[] }) {
    const file = selectedUploadFile(fileList, false)
    fileError.value =
      fileList.length && (!file || !file.size || !/\.xls[mx]$/i.test(file.name))
        ? 'Choose a non-empty .xlsx or .xlsm workbook.'
        : ''
    workbook.value = fileError.value ? null : file
  }
  function resetWorkbook() {
    workbook.value = null
    fileError.value = ''
  }
  return { workbook, fileError, selectWorkbook, resetWorkbook }
}
