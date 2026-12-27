import type { TeamcenterPropertyUpdate } from '@/features/integrations/api/teamcenter'

type Review =
  | { error: string; updates?: undefined }
  | { updates: TeamcenterPropertyUpdate[]; error?: undefined }

/** Local feedback only. The server still validates and authorizes every update. */
export function inspectTeamcenterUpdates(source: string): Review {
  if (!source.trim()) return { error: 'Enter updates to read current values or queue a change.' }
  let payload: unknown
  try {
    payload = JSON.parse(source)
  } catch {
    return { error: 'The updates are not valid JSON. Check quotes, commas and brackets.' }
  }
  if (
    !isRecord(payload) ||
    !Array.isArray(payload.updates) ||
    !payload.updates.length ||
    payload.updates.length > 50
  ) {
    return { error: 'Provide an updates array containing 1 to 50 objects.' }
  }
  const seen = new Set<string>()
  const updates: TeamcenterPropertyUpdate[] = []
  for (const [index, item] of payload.updates.entries()) {
    const label = 'Update ' + (index + 1)
    if (!isRecord(item) || !isRecord(item.object) || !validName(item.object.uid)) {
      return { error: label + ' needs an object UID of 1 to 128 characters.' }
    }
    const uid = item.object.uid.trim()
    if (seen.has(uid))
      return { error: label + ' repeats UID ' + uid + '. Combine its properties in one update.' }
    seen.add(uid)
    const type = item.object.type
    if (type !== undefined && !validName(type))
      return { error: label + ' has an invalid object type.' }
    if (!validProperties(item.properties)) {
      return {
        error:
          label +
          ' needs 1 to 50 named properties, each with 1 to 100 text values of up to 4,000 characters.'
      }
    }
    updates.push({
      object: { uid, ...(type === undefined ? {} : { type: type.trim() }) },
      properties: item.properties
    })
  }
  return { updates }
}

function validName(value: unknown): value is string {
  return typeof value === 'string' && Boolean(value.trim()) && value.trim().length <= 128
}

function validProperties(value: unknown): value is Record<string, string[]> {
  if (!isRecord(value)) return false
  const entries = Object.entries(value)
  return (
    entries.length > 0 &&
    entries.length <= 50 &&
    entries.every(
      ([key, values]) =>
        validName(key) &&
        key.length <= 128 &&
        Array.isArray(values) &&
        values.length > 0 &&
        values.length <= 100 &&
        values.every((item) => typeof item === 'string' && item.length <= 4000)
    )
  )
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}
