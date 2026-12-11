import type { IntegrationItem } from '../api/integrationHub'

export interface IntegrationDiagnostic {
  stage: string
  detail: string
}

const setup: Record<string, IntegrationDiagnostic> = {
  jira: { stage: 'Setup', detail: 'Configure the JIRA endpoint.' },
  teamcenter: { stage: 'Setup', detail: 'Complete the Teamcenter connection settings.' },
  doors: { stage: 'Setup', detail: 'Configure the Windows DOORS worker.' },
  docproof: { stage: 'Setup', detail: 'Configure the DocProof endpoint.' },
  numarator: { stage: 'Setup', detail: 'Check the numbering service and project settings.' },
  office: { stage: 'Parsers', detail: 'Install the required document parsers.' },
  ai: { stage: 'Local AI', detail: 'Check the local AI runtimes and model directories.' },
  'ai-chat': { stage: 'Setup', detail: 'Review the chat provider configuration.' },
  media: { stage: 'FFmpeg', detail: 'Check that the configured media converter is installed.' }
}

export function isDoorsWorkerOffline(item: IntegrationItem) {
  return item.id === 'doors' && item.configured && item.status === 'attention'
}

export function integrationDiagnostic(item: IntegrationItem): IntegrationDiagnostic | undefined {
  if (isDoorsWorkerOffline(item)) return { stage: 'Worker', detail: 'Start the Windows worker.' }
  const health = item.health
  if (health && ['degraded', 'unavailable', 'not_configured'].includes(health.status)) {
    return { stage: health.stage || 'Live check', detail: health.detail }
  }
  if (!item.configured)
    return setup[item.id] ?? { stage: 'Setup', detail: 'Complete the integration settings.' }
  if (item.status === 'attention')
    return { stage: 'Readiness', detail: 'Check the integration setup.' }
}
