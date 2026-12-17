import type { Component } from 'vue'
import type { IntegrationHealthStatus, IntegrationItem } from '../api/integrationHub'
import type { ConnectionState } from '../api/personalConnection'

export interface IntegrationDiagnostic {
  stage: string
  detail: string
}

export interface HubStatus {
  configured: boolean
  health?: IntegrationHealthTag
  diagnostic?: IntegrationDiagnostic & { target: string; icon: Component }
}

interface IntegrationHealthTag {
  label: string
  type: 'success' | 'error' | 'warning' | 'info' | 'default'
}

export const healthTags: Record<IntegrationHealthStatus, IntegrationHealthTag> = {
  available: { label: 'Available', type: 'success' },
  degraded: { label: 'Degraded', type: 'error' },
  unavailable: { label: 'Unavailable', type: 'error' },
  not_configured: { label: 'Not configured', type: 'warning' },
  unsupported: { label: 'No live check', type: 'default' },
  checking: { label: 'Checking', type: 'info' }
}

function healthTag(item: IntegrationItem): IntegrationHealthTag | undefined {
  if (isDoorsWorkerOffline(item)) return { label: 'Worker offline', type: 'error' }
  if (item.health && (item.configured || item.health.status !== 'not_configured'))
    return healthTags[item.health.status]
  if (item.id === 'ai-chat') return healthTags.unsupported
}

/** A personal session can change independently of the last catalog or live check. */
export function integrationCardState(
  item: IntegrationItem,
  connection: ConnectionState | undefined,
  verificationError = ''
) {
  const diagnostic =
    verificationError && item.configured
      ? { stage: 'Verification', detail: verificationError }
      : integrationDiagnostic(item)
  const status = cardStatus(item, diagnostic, connection ?? item.connection?.state)
  return {
    diagnostic,
    status,
    health: healthTag(item),
    openRoute: status === 'ready' ? item.route : null
  }
}

function cardStatus(
  item: IntegrationItem,
  diagnostic: IntegrationDiagnostic | undefined,
  connection: ConnectionState | undefined
) {
  if (!item.configured || item.health?.status === 'not_configured') return 'setup'
  if (diagnostic) return 'error'
  // Access and personal sign-in failures do not indicate a service outage.
  if (item.connection?.can_connect === false) return 'pending'
  if (item.health?.status === 'checking' || connection === 'checking') return 'pending'
  if ((item.id === 'jira' || item.connection) && connection !== 'connected') return 'pending'
  return 'ready'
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
