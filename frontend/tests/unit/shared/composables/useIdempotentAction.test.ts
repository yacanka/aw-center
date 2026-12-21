import { expect, it, vi } from 'vitest'
import { useIdempotentAction } from '@/shared/composables/useIdempotentAction'

it('retains only the current failed submission and clears it after acknowledgement', async () => {
  const attempt = useIdempotentAction()
  const calls: string[] = []
  const send = vi.fn(async (key: string) => {
    calls.push(key)
    throw new Error('lost response')
  })
  const file = new File(['pdf'], 'document.pdf')
  const other = new File(['pdf'], 'document.pdf')
  for (const [input, upload] of [
    ['a', file],
    ['a', file],
    ['b', file],
    ['b', other]
  ] as const) {
    await expect(attempt.run(input, send, upload)).rejects.toThrow('lost response')
  }
  expect(calls[1]).toBe(calls[0])
  expect(calls[2]).not.toBe(calls[1])
  expect(calls[3]).not.toBe(calls[2])
  const accept = async (key: string) => key
  expect(await attempt.run('b', accept, other)).toBe(calls[3])
  expect(await attempt.run('b', accept, other)).not.toBe(calls[3])
})

it('a delayed acknowledgement cannot release a newer submission', async () => {
  const attempt = useIdempotentAction()
  let finish!: () => void
  const earlier = attempt.run(
    'a',
    () =>
      new Promise<void>((resolve) => {
        finish = resolve
      })
  )
  const fail = vi.fn(async (_key: string) => {
    throw new Error('timeout')
  })
  await expect(attempt.run('b', fail)).rejects.toThrow('timeout')
  finish()
  await earlier
  expect(await attempt.run('b', async (key) => key)).toBe(fail.mock.calls[0][0])
})
