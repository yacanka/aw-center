import { h } from 'vue'
import ImportWarnings from '../components/ImportWarnings.vue'
import type { ImportResult } from '../api/compdocImports'

export function notifyImportResult(result: ImportResult) {
  const count = result.warning_count ?? result.warnings?.length ?? 0
  window.$notification.success({
    title: 'Import completed',
    description: result.detail,
    ...(count > 0
      ? { content: () => h(ImportWarnings, { count, warnings: result.warnings }) }
      : { duration: 3000 })
  })
}
