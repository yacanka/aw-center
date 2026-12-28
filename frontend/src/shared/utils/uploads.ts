import type { UploadFileInfo } from 'naive-ui'
import { errorText } from '../api/errorLanguage.ts'

/** Return the first browser file and optionally report a stale selection. */
export function selectedUploadFile(fileList: UploadFileInfo[], reportInvalid = true): File | null {
  const file = fileList[0]?.file
  if (file instanceof File) return file

  if (reportInvalid)
    window.$message.error(
      errorText('Select a valid file and try again.', 'Geçerli bir dosya seçip tekrar deneyin.')
    )
  return null
}
