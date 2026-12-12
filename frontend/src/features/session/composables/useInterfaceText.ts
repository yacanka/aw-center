import { useSessionStore } from '@/features/session/stores/session'

const turkish = {
  Settings: 'Ayarlar',
  Language: 'Dil',
  'Choose your interface language.': 'Arayüz dilinizi seçin.',
  'Quick command': 'Hızlı komut',
  Import: 'İçe aktar',
  'Import Excel': 'Excel’den içe aktar',
  'Import DOORS': 'DOORS’tan içe aktar',
  'Import history': 'İçe aktarma geçmişi',
  New: 'Yeni',
  'Unfinished allocations': 'Tamamlanmamış numara tahsisleri',
  'Assign missing numbers': 'Eksik numaraları ata',
  Summary: 'Özet',
  'Check Issues': 'Revizyonları kontrol et',
  'Project charts': 'Proje grafikleri',
  'Export Excel': 'Excel’e aktar',
  'Search documents': 'Belgelerde ara',
  Archived: 'Arşivlenmiş',
  'Quick filter': 'Hızlı filtre',
  'Page Size': 'Sayfa boyutu',
  Total: 'Toplam'
} as const

export function useInterfaceText() {
  const session = useSessionStore()
  return (key: keyof typeof turkish) =>
    session.getPreferences.language === 'tr' ? turkish[key] : key
}
