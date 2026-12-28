import type { AttentionItem, AttentionKind } from './api/actionCenter'

export const turkishLabels: Record<AttentionKind, string> = {
  job: 'İş',
  import: 'İçe aktarma',
  invitation: 'Davet',
  jira_draft: 'JIRA taslağı',
  compliance_revision: 'Revizyon uyuşmazlığı',
  compliance_overdue: 'Geciken teslim'
}

const importMessages: Record<string, [string, string]> = {
  IMPORT_TARGET_CONFLICT: [
    'Kayıtlar önizlemeden sonra değişti.',
    'Yeni bir önizleme oluşturun ve onaylamadan önce değişiklikleri inceleyin.'
  ],
  IMPORT_CONFIRMATION_FAILED: [
    'İçe aktarma sonucu doğrulanamadı.',
    'Yeni bir önizleme başlatmadan önce aktarım geçmişini ve güncel kayıtları kontrol edin.'
  ],
  IMPORT_ROWS_SKIPPED: [
    'Proje yetkileri nedeniyle bazı satırlar atlandı.',
    'Aktarım geçmişinde atlanan satırları ve gerekli proje yetkilerini inceleyin.'
  ]
}

/** Static recovery copy uses stable kinds and codes. Preserve user-authored titles. */
export function localizeAttention(item: AttentionItem): AttentionItem {
  switch (item.kind) {
    case 'job':
      return { ...item, action_label: 'İşi incele' }
    case 'import': {
      const [detail, guidance] = importMessages[item.code || ''] ?? [
        'Bazı satırlar aktarılamadı.',
        'Aktarım geçmişindeki satır hatalarını inceleyin ve kaynak dosyayı düzeltin.'
      ]
      return { ...item, detail, guidance, action_label: 'Aktarımı incele' }
    }
    case 'jira_draft': {
      const approved = item.severity === 'warning'
      return {
        ...item,
        action_label: 'JIRA taslağını incele',
        detail: approved
          ? 'Onaylanan taslak yayımlanmayı bekliyor.'
          : 'Taslağın JIRA’da yayımlandığı doğrulanamadı.',
        guidance: approved
          ? 'Onaylanan sürümü yayımlayın veya göndermeden önce düzenleyin.'
          : 'Yeniden göndermeden önce JIRA’da kaydın oluşup oluşmadığını kontrol edin.'
      }
    }
    case 'invitation':
      return {
        ...item,
        action_label: 'Davetleri yönet',
        detail: 'Davetin süresi altı saat içinde dolacak.',
        guidance: 'Davetin ulaştığını doğrulayın veya yeni bağlantı oluşturun.'
      }
    case 'compliance_overdue':
      return {
        ...item,
        action_label: 'Belgeyi incele',
        guidance: 'Belgenin teslim durumunu kontrol edin.'
      }
    case 'compliance_revision':
      return {
        ...item,
        action_label: 'Belgeyi incele',
        guidance: 'Güncel revizyonla kayıtlı revizyonu karşılaştırın.'
      }
  }
}
