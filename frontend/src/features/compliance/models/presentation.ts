export const presentationSections = {
  summary: ['Executive summary', 'Yönetici özeti'],
  timeline: ['Schedule and delivery burndown', 'Planlanan ve gerçekleşen yayınlar'],
  distribution: ['Document status and CAT', 'Belge durumu ve CAT'],
  methods: ['Unissued documents by MoC', 'MoC bazında yayınlanmamış belgeler'],
  health: ['Panel health', 'Panel performansı'],
  risks: ['Critical risks', 'Kritik riskler'],
  quality: ['Data quality', 'Veri kalitesi'],
  panels: ['Panel summaries', 'Panel özetleri'],
  panelCharts: ['Panel burndown charts', 'Panel yayın grafikleri'],
  overdue: ['Delayed documents by panel', 'Panel bazında geciken belgeler'],
  assignments: ['CVE and ATA assignments', 'CVE ve ATA sorumlulukları']
} as const

export type PresentationSection = keyof typeof presentationSections
export const sectionKeys = Object.keys(presentationSections) as PresentationSection[]
export const panelSections: PresentationSection[] = [
  'panels',
  'panelCharts',
  'overdue',
  'assignments'
]
export interface PresentationOptions {
  title: string
  language: 'tr' | 'en'
  /** Null explicitly selects every panel in the fresh report, including newly added panels. */
  panelIds: string[] | null
  sections: PresentationSection[]
}
