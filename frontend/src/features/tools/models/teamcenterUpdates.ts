import type { TeamcenterPropertyUpdate } from '@/features/integrations/api/teamcenter'
import { errorText } from '@/shared/api/errorLanguage'

type Review =
  | { error: string; updates?: undefined }
  | { updates: TeamcenterPropertyUpdate[]; error?: undefined }

/** Local feedback only. The server still validates and authorizes every update. */
export function inspectTeamcenterUpdates(source: string): Review {
  if (!source.trim())
    return {
      error: errorText(
        'Enter updates to read current values or queue a change.',
        'Güncel değerleri okumak veya işlem başlatmak için değişiklikleri girin.'
      )
    }
  let payload: unknown
  try {
    payload = JSON.parse(source)
  } catch {
    return {
      error: errorText(
        'The updates are not valid JSON. Check quotes, commas and brackets.',
        'JSON geçersiz. Tırnak işaretlerini, virgülleri ve parantezleri kontrol edin.'
      )
    }
  }
  if (
    !isRecord(payload) ||
    !Array.isArray(payload.updates) ||
    !payload.updates.length ||
    payload.updates.length > 50
  ) {
    return {
      error: errorText(
        'Provide an updates array containing 1 to 50 objects.',
        'updates dizisine 1 ile 50 arasında nesne ekleyin.'
      )
    }
  }
  const seen = new Set<string>()
  const updates: TeamcenterPropertyUpdate[] = []
  for (const [index, item] of payload.updates.entries()) {
    const label = 'Update ' + (index + 1)
    if (!isRecord(item) || !isRecord(item.object) || !validName(item.object.uid)) {
      return {
        error: errorText(
          label + ' needs an object UID of 1 to 128 characters.',
          `${index + 1}. değişiklik için 1–128 karakterli bir nesne kimliği girin.`
        )
      }
    }
    const uid = item.object.uid.trim()
    if (seen.has(uid))
      return {
        error: errorText(
          label + ' repeats UID ' + uid + '. Combine its properties in one update.',
          `${index + 1}. değişiklik önceki bir nesneye ait. Aynı nesnenin özelliklerini tek değişiklikte birleştirin.`
        )
      }
    seen.add(uid)
    const type = item.object.type
    if (type !== undefined && !validName(type))
      return {
        error: errorText(
          label + ' has an invalid object type.',
          `${index + 1}. değişiklikteki nesne türünü kontrol edin.`
        )
      }
    if (!validProperties(item.properties)) {
      return {
        error: errorText(
          label +
            ' needs 1 to 50 named properties, each with 1 to 100 text values of up to 4,000 characters.',
          `${index + 1}. değişiklik için 1–50 özellik ve her özellik için en fazla 4.000 karakterlik 1–100 metin değeri girin.`
        )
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
