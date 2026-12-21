import { createUuid } from '@/shared/utils/uuid'

/**
 * One pending submission per form. Reuse its key after an unknown HTTP outcome,
 * never after acknowledgement or input replacement. File identity distinguishes
 * uploads with identical metadata without retaining their contents in a digest.
 */
export function useIdempotentAction() {
  let pending: { input: string; file?: File; key: string } | undefined

  function reset() {
    pending = undefined
  }

  async function run<T>(input: string, send: (key: string) => Promise<T>, file?: File): Promise<T> {
    if (pending?.input !== input || pending.file !== file) {
      pending = { input, file, key: createUuid() }
    }
    const attempt = pending
    const result = await send(attempt.key)
    if (pending === attempt) reset()
    return result
  }

  return { run, reset }
}
