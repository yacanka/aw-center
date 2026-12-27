import { PROJECT_CAPABILITIES } from './projectRegistry'
import type { ManagedProject, ProjectForm } from '../api/projectManagement'
import {
  formatApiErrorFeedback,
  isApiErrorPayload,
  type ErrorFeedback
} from '@/shared/api/apiError'

export const moduleLabels = {
  jira: 'JIRA',
  compliance: 'Uygunluk dokümanları',
  organization: 'Organizasyon'
}
export const moduleOptions = PROJECT_CAPABILITIES.map((value) => ({
  value,
  label: moduleLabels[value]
}))
export const fieldNames: Record<string, string> = {
  name: 'Proje adı',
  slug: 'Proje kodu',
  enabled: 'Etkinlik',
  capabilities: 'Modüller',
  order: 'Sıra',
  label: 'Kısa etiket',
  group: 'Grup',
  artwork: 'Görsel',
  jira_component: 'JIRA bileşeni',
  aliases: 'Alternatif adlar',
  numarator_formats: 'Numarator formatları',
  dcc_label: 'DCC etiketi',
  dcc_template_name: 'DCC şablonu',
  mail_template_name: 'E-posta şablonu',
  dcc_controller: 'DCC iş akışı',
  certificate: 'TC sertifikası',
  cover_pages: 'Kapak sayfaları',
  dashboard_shares: 'Güvenilen ağ klasörleri',
  has_tc_certificate: 'TC sertifikası'
}

export function projectError(error: unknown): ErrorFeedback {
  const payload = (error as { response?: { data?: unknown } } | null)?.response?.data
  if (!isApiErrorPayload(payload) || !payload.errors) return formatApiErrorFeedback(error)
  const fields = Object.entries(payload.errors).flatMap(([key, detail]) => {
    if (!Object.hasOwn(fieldNames, key)) return []
    const messages = Array.isArray(detail)
      ? detail.filter((value) => typeof value === 'string')
      : []
    return [fieldNames[key] + ' · ' + (messages.join(' ') || 'Girilen değeri kontrol edin.')]
  })
  return formatApiErrorFeedback(error, fields.length ? fields.join(' / ') : undefined)
}

export function projectForm(project?: ManagedProject): ProjectForm {
  return {
    slug: project?.slug ?? '',
    name: project?.name ?? '',
    enabled: project?.enabled ?? true,
    capabilities: [...(project?.capabilities ?? [])],
    order: project?.order ?? 0,
    label: project?.label ?? '',
    group: project?.group ? { ...project.group } : null,
    artwork: project?.artwork ?? '',
    jira_component: project?.jira_component ?? '',
    aliases: [...(project?.aliases ?? [])],
    numarator_formats: [...(project?.numarator_formats ?? [])],
    dcc_label: project?.dcc_label ?? '',
    dcc_template_name: project?.dcc_template_name ?? '',
    mail_template_name: project?.mail_template_name ?? '',
    dcc_controller: project?.dcc_controller ?? ''
  }
}

export function describeChange(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'boolean') return value ? 'Etkin' : 'Pasif'
  if (Array.isArray(value)) return value.map(describeChange).join(', ') || '—'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}
