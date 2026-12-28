export interface QualityFinding {
  document_id: string
  document_name: string
  document_no: string
  panel: string
  ata: string
  rule: string
}
export interface QualityReport {
  checked: number
  affected: number
  results: QualityFinding[]
}
export type QualitySeverity = 'critical' | 'warning' | 'information' | 'unchecked'
export interface QualityRule {
  key: string
  code: string
  en: string
  tr: string
  severity: QualitySeverity
}
export const qualityRules: QualityRule[] = [
  {
    key: 'missing_document_no',
    severity: 'critical',
    en: 'Missing published document number',
    tr: 'Yayınlanmış belge numarası eksik',
    code: 'Q01'
  },
  {
    key: 'missing_document_issue',
    severity: 'warning',
    en: 'Missing document issue',
    tr: 'Belge revizyonu eksik',
    code: 'Q02'
  },
  {
    key: 'missing_release',
    severity: 'critical',
    en: 'Published status without release date',
    tr: 'Yayınlanmış statüde yayın tarihi eksik',
    code: 'Q03'
  },
  {
    key: 'missing_cover_issue',
    severity: 'warning',
    en: 'Missing cover page issue',
    tr: 'Kapak revizyonu eksik',
    code: 'Q04'
  },
  {
    key: 'unexpected_release',
    severity: 'critical',
    en: 'Release date before publication stage',
    tr: 'Yayın öncesi statüde yayın tarihi var',
    code: 'Q05'
  },
  {
    key: 'future_release',
    severity: 'critical',
    en: 'Future release date',
    tr: 'Yayın tarihi gelecekte',
    code: 'Q06'
  },
  {
    key: 'moc_mismatch',
    severity: 'warning',
    en: 'Document code and MoC differ',
    tr: 'Belge kodu ile MoC uyuşmuyor',
    code: 'Q07'
  },
  {
    key: 'cam_single',
    severity: 'warning',
    en: '/CAM requires multiple methods',
    tr: '/CAM için birden fazla yöntem gerekli',
    code: 'Q08'
  },
  {
    key: 'missing_target',
    severity: 'warning',
    en: 'Missing target date',
    tr: 'Hedef tarihi eksik',
    code: 'Q09'
  },
  {
    key: 'missing_panel',
    severity: 'information',
    en: 'Missing panel',
    tr: 'Panel eksik',
    code: 'Q10'
  },
  { key: 'missing_ata', severity: 'information', en: 'Missing ATA', tr: 'ATA eksik', code: 'Q11' },
  {
    key: 'blank_cover_page',
    severity: 'information',
    en: 'Blank cover page',
    tr: 'Kapak numarası eksik',
    code: 'Q12'
  },
  {
    key: 'unknown_status',
    severity: 'warning',
    en: 'Unknown status',
    tr: 'Durum bilinmiyor',
    code: 'Q13'
  },
  {
    key: 'out_of_order_dates',
    severity: 'warning',
    en: 'Out-of-order workflow dates',
    tr: 'İş akışı tarihleri tutarsız',
    code: 'Q14'
  },
  {
    key: 'unchecked_moc',
    severity: 'unchecked',
    en: 'MoC details unavailable',
    tr: 'MoC ayrıntısı bilinmiyor',
    code: 'U01'
  },
  {
    key: 'unchecked_stage',
    severity: 'unchecked',
    en: 'Publication stage not classified',
    tr: 'Yayın aşaması sınıflandırılmamış',
    code: 'U02'
  }
]
