import { apiClient } from '@/shared/api/http'
import type { ProjectRegistryItem } from '../models/projectRegistry'

export const fieldLabels = {
  jira_component: 'JIRA component',
  aliases: 'Alternatif adlar',
  dcc_label: 'DCC etiketi',
  dcc_template_name: 'DCC Word şablonu',
  mail_template_name: 'Mail şablonu adı'
} as const

export const statusLabels = {
  configured: 'Tanımlı',
  invalid: 'Geçersiz',
  missing: 'Tanımlanmamış',
  unavailable: 'Yapılandırma okunamadı',
  partial: 'Kısmen geçerli',
  ambiguous: 'Çakışan ad'
} as const

export const configurationErrorMessages = {
  not_configured: 'Çalışan sunucuda PROJECT_CONFIGURATION_FILE ayarı boş veya eksik.',
  relative_path: 'PROJECT_CONFIGURATION_FILE mutlak bir dosya yolu olmalı.',
  file_not_found:
    'Belirtilen JSON dosyası sunucuda bulunamadı. Yolu ve dosya uzantısını kontrol edin.',
  access_denied: 'Sunucuyu çalıştıran kullanıcı dosyayı veya bulunduğu klasörü okuyamıyor.',
  blocked_location:
    'Dosya izin verilen bir konumda olmalı. Kaynak ve özel çıktı klasörleri kullanılamaz.',
  not_regular_file: 'Belirtilen yol normal bir dosyayı göstermiyor.',
  file_too_large: 'JSON dosyası 64 KiB sınırını aşıyor.',
  unsafe_permissions:
    'POSIX sisteminde dosya sunucu kullanıcısına ait olmalı ve grup veya diğer kullanıcılara erişim vermemeli.',
  invalid_encoding: 'JSON dosyasını BOM içermeyen UTF-8 biçiminde kaydedin.',
  invalid_json: 'Dosyanın JSON sözdizimi geçersiz.',
  duplicate_json_keys: 'JSON dosyasında aynı nesne içinde yinelenen anahtar var.',
  invalid_schema_version: 'JSON kökü bir nesne olmalı ve schema_version alanı 1 olmalı.',
  invalid_project_schema: 'JSON içindeki projects veya cover_pages alanı beklenen yapıya uymuyor.',
  read_failed: 'Dosya yolu çözülemedi veya dosya okunurken bir sistem hatası oluştu.'
} as const

interface FieldDetail {
  status: keyof typeof statusLabels
  value?: string | string[]
}

export interface ProjectOverview extends ProjectRegistryItem {
  enabled: boolean
  configuration: Partial<Record<keyof typeof fieldLabels, FieldDetail>>
  configuration_error?: keyof typeof configurationErrorMessages
}

export async function fetchProjectOverview(): Promise<ProjectOverview[]> {
  return (await apiClient.get<ProjectOverview[]>('projects/overview/')).data
}

export async function refreshProjectOverview(): Promise<ProjectOverview[]> {
  return (await apiClient.post<ProjectOverview[]>('projects/overview/')).data
}
