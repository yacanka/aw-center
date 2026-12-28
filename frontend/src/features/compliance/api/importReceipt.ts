import { apiClient } from '@/shared/api/http'
import { errorText } from '@/shared/api/errorLanguage'
import type { ImportResult } from './compdocImports'

/** A missing response is never permission to repeat an import. Check its exact audit entry. */
export class PendingImportReceipt extends Error {
  constructor(private readonly progressUrl: string) {
    super(
      errorText(
        'We could not confirm this import. Check its status before importing again.',
        'Aktarım sonucu doğrulanamadı. Yeniden aktarmadan önce durumunu kontrol edin.'
      )
    )
  }

  async check(signal?: AbortSignal): Promise<ImportResult> {
    const { data } = await apiClient.get<{ receipt?: ImportResult }>(this.progressUrl, {
      params: { receipt: 1 },
      signal
    })
    const receipt = data.receipt
    if (!receipt?.audit_id || !['success', 'partial', 'failed'].includes(receipt.status)) throw this
    return {
      ...receipt,
      panel_changes: [],
      code: 'COMPLIANCE_IMPORT_RECEIPT',
      detail: errorText(
        `${receipt.created_count} created, ${receipt.updated_count} updated, ${receipt.unchanged_count} unchanged, ${receipt.rejected_count} rejected.`,
        `${receipt.created_count} yeni, ${receipt.updated_count} güncellenen, ${receipt.unchanged_count} değişmeyen, ${receipt.rejected_count} hatalı.`
      )
    }
  }
}
