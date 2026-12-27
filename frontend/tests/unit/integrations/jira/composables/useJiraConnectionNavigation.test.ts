// @vitest-environment jsdom
import { mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { expect, it } from 'vitest'
import {
  provideConnectionPrompt,
  useConnectionPrompt,
  type Connect
} from '@/features/integrations/composables/useConnectionPrompt'
import { useJiraConnectionNavigation } from '@/features/integrations/jira/composables/useJiraConnectionNavigation'

function setup() {
  let prompt!: ReturnType<typeof provideConnectionPrompt>
  let jira!: ReturnType<typeof useJiraConnectionNavigation>
  let connect!: Connect
  const Child = defineComponent({
    setup() {
      jira = useJiraConnectionNavigation()
      connect = useConnectionPrompt()
      return () => null
    }
  })
  const wrapper = mount(
    defineComponent({
      setup() {
        prompt = provideConnectionPrompt()
        return () => h(Child)
      }
    })
  )
  return { prompt, jira, connect, wrapper }
}

it('shares one in-page dialog for concurrent JIRA requests and only resolves upon confirmation', async () => {
  const { prompt, jira, connect, wrapper } = setup()
  const first = jira.openJiraConnection()
  expect(jira.openJiraConnection()).toBe(first)
  expect(prompt.pending.value?.provider).toBe('jira')
  await expect(connect('teamcenter')).resolves.toBe(false)
  prompt.pending.value?.finish(true)
  await expect(first).resolves.toBe(true)
  expect(prompt.pending.value).toBeUndefined()
  wrapper.unmount()
})

it('cancels pending work on close or unmount and ignores stale confirmations', async () => {
  const { prompt, jira, connect, wrapper } = setup()
  await expect(jira.reconnectJira({ code: 'FORBIDDEN' })).resolves.toBe(false)
  const initial = jira.openJiraConnection()
  const stale = prompt.pending.value
  prompt.cancel()
  await expect(initial).resolves.toBe(false)
  const next = connect('docproof')
  stale?.finish(true)
  expect(prompt.pending.value?.provider).toBe('docproof')
  wrapper.unmount()
  await expect(next).resolves.toBe(false)
})

it('does not re-prompt after a failed read retry or retry a stale selection', async () => {
  const { prompt, jira, wrapper } = setup()
  const expired = { code: 'JIRA_SESSION_INVALID', detail: 'Session expired.' }
  let current = true
  let attempts = 0
  const read = async () => {
    attempts++
    throw expired
  }
  const first = jira.readJira(read, () => current)
  await Promise.resolve()
  prompt.pending.value?.finish(true)
  await expect(first).rejects.toBe(expired)
  expect(attempts).toBe(2)
  expect(prompt.pending.value).toBeUndefined()
  const next = jira.readJira(read, () => current)
  await Promise.resolve()
  current = false
  prompt.pending.value?.finish(true)
  await expect(next).rejects.toBe(expired)
  expect(attempts).toBe(3)
  wrapper.unmount()
})
