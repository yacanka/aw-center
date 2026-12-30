import type {
  InterfaceText,
  InterfaceTextKey
} from '@/features/session/composables/useInterfaceText'
import { PROJECT_CAPABILITIES, type ProjectCapability } from './projectRegistry'
import type { ManagedProject, ProjectForm } from '../api/projectManagement'
import {
  formatApiErrorFeedback,
  isApiErrorPayload,
  type ErrorFeedback
} from '@/shared/api/apiError'

export const featureLabels: Record<ProjectCapability, InterfaceTextKey> = {
  certification: 'Certification',
  office: 'Office',
  doors: 'DOORS',
  jira: 'JIRA',
  docproof: 'DocProof',
  teamcenter: 'Teamcenter',
  numarator: 'Document numbering'
}
export const featureDescriptions: Record<ProjectCapability, InterfaceTextKey> = {
  certification: 'Dashboard and compliance documents',
  office: 'Word, Excel and PowerPoint',
  doors: 'Import and export',
  jira: 'Issues, subtasks and change management',
  docproof: 'Revision checks and monitoring',
  teamcenter: 'Revision checks and monitoring',
  numarator: 'Assign document numbers'
}
export function featureOptions(t: InterfaceText) {
  return PROJECT_CAPABILITIES.map((value) => ({ value, label: t(featureLabels[value]) }))
}
export const fieldNames: Record<string, InterfaceTextKey> = {
  name: 'Project name',
  slug: 'Project code',
  enabled: 'Status',
  capabilities: 'Project features',
  order: 'Order',
  label: 'Short label',
  group: 'Group',
  artwork: 'Image',
  jira_component: 'JIRA component',
  aliases: 'Aliases',
  doors_module_path: 'DOORS module path',
  doors_module_path_editable: 'Allow users to change the DOORS module path',
  doors_export_target: 'DOORS export target',
  doors_export_approval: 'DOORS target approval',
  module_path: 'DOORS module path',
  numarator_formats: 'Document number formats',
  dcc_label: 'DCC label',
  dcc_template_name: 'DCC template',
  mail_template_name: 'Email template',
  dcc_controller: 'DCC workflow',
  certificate: 'TC certificate',
  cover_template_name: 'Cover page template',
  cover_pages: 'Cover pages',
  has_tc_certificate: 'TC certificate'
}

export function projectError(error: unknown, t: InterfaceText): ErrorFeedback {
  const payload = (error as { response?: { data?: unknown } } | null)?.response?.data
  if (!isApiErrorPayload(payload) || !payload.errors) return formatApiErrorFeedback(error)
  const fields = Object.entries(payload.errors).flatMap(([key, detail]) => {
    if (!Object.hasOwn(fieldNames, key)) return []
    const messages = Array.isArray(detail)
      ? detail.filter((value) => typeof value === 'string')
      : []
    return [t(fieldNames[key]) + ' · ' + (messages.join(' ') || t('Check the value you entered.'))]
  })
  return formatApiErrorFeedback(error, fields.length ? fields.join(' / ') : undefined)
}

export function projectForm(project?: ManagedProject): ProjectForm {
  return {
    slug: project?.slug ?? '',
    name: project?.name ?? '',
    enabled: project?.enabled ?? true,
    capabilities: project ? [...project.capabilities] : ['certification', 'office'],
    order: project?.order ?? 0,
    label: project?.label ?? '',
    group: project?.group ? { ...project.group } : null,
    artwork: project?.artwork ?? '',
    jira_component: project?.jira_component ?? '',
    aliases: [...(project?.aliases ?? [])],
    doors_module_path: project?.doors_module_path ?? '',
    doors_module_path_editable: project?.doors_module_path_editable ?? true,
    numarator_formats: [...(project?.numarator_formats ?? [])],
    dcc_label: project?.dcc_label ?? '',
    dcc_template_name: project?.dcc_template_name ?? '',
    mail_template_name: project?.mail_template_name ?? '',
    dcc_controller: project?.dcc_controller ?? ''
  }
}

export function describeChange(
  value: unknown,
  field: string | undefined,
  t: InterfaceText
): string {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'boolean') return value ? t('Active') : t('Inactive')
  if (Array.isArray(value))
    return (
      value
        .map((item) =>
          field === 'capabilities' && Object.hasOwn(featureLabels, item)
            ? t(featureLabels[item as ProjectCapability])
            : describeChange(item, undefined, t)
        )
        .join(', ') || '—'
    )
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}
