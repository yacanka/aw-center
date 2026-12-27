import { readJson, writeJson } from '@/shared/services/storage'

/** Only for non-sensitive presentation settings. Callers validate against current options on read. */
export function viewPreferences(userId: number | undefined, screen: string, project = '') {
  const key = 'aw:view:v1:' + JSON.stringify([userId, screen, project])
  return {
    read(): Record<string, unknown> {
      if (!userId) return {}
      try {
        const value = readJson<Record<string, unknown> | null>(key, null)
        if (value && typeof value === 'object' && !Array.isArray(value)) return value
      } catch {
        // Storage may be unavailable or contain settings from an incompatible browser version.
      }
      return {}
    },
    save(settings: Record<string, unknown>) {
      if (!userId) return
      try {
        writeJson(key, settings)
      } catch {
        // The current view remains usable in private browsing and at quota.
      }
    }
  }
}
