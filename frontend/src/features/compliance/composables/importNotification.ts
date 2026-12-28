import { h } from 'vue'
import { errorText } from '@/shared/api/errorLanguage'
import ImportWarnings from '../components/ImportWarnings.vue'
import type { ImportResult } from '../api/compdocImports'

export function notifyImportResult(result: ImportResult) {
  const count = result.warning_count ?? result.warnings?.length ?? 0
  const skipped = result.skipped_count ?? 0
  const failed = result.status === 'failed'
  const partial = skipped || result.rejected_count || result.status === 'partial'
  window.$notification[failed ? 'error' : partial ? 'warning' : 'success']({
    title: failed
      ? errorText('No documents imported', 'Hiçbir belge aktarılamadı')
      : partial
        ? errorText(
            `Import finished · ${result.rejected_count || 0} rejected · ${skipped} skipped`,
            `Aktarım tamamlandı · ${result.rejected_count || 0} hatalı · ${skipped} atlandı`
          )
        : errorText('Import completed', 'Aktarım tamamlandı'),
    description: result.detail,
    ...(count > 0
      ? { content: () => h(ImportWarnings, { count, warnings: result.warnings }) }
      : { duration: 3000 })
  })
}
