import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, expect, it, vi } from 'vitest'
import { useJiraStore } from '@/features/integrations/jira/stores/jira'
import { useJiraConnectionNavigation } from '@/features/integrations/jira/composables/useJiraConnectionNavigation'

const navigation = vi.hoisted(() => ({
  route: { name: '', query: {} as Record<string, string> },
  push: vi.fn()
}))
vi.mock('vue-router', () => ({
  useRoute: () => navigation.route,
  useRouter: () => ({ push: navigation.push })
}))

beforeEach(() => {
  setActivePinia(createPinia())
  navigation.push.mockClear()
})

it.each<{
  name: string
  query: Record<string, string>
  expected: Record<string, string>
  jobId?: string
}>([
  {
    name: 'jira',
    query: { jira_tab: 'jira', dcc_job: 'document-1', url: 'https://jira.test/browse/DCC-22' },
    expected: { jira_tab: 'jira', dcc_job: 'document-1', url: 'DCC-22' }
  },
  {
    name: 'ecrTask',
    query: { ecr_workflow: 'workflow-1' },
    expected: { ecr_workflow: 'workflow-1' }
  },
  {
    name: 'jobs',
    query: { status: 'failed' },
    expected: { status: 'failed', job: 'drawer-job' },
    jobId: 'drawer-job'
  }
])('keeps $name return context in memory, outside the Hub URL', async (testCase) => {
  navigation.route.name = testCase.name
  navigation.route.query = { ...testCase.query, redirect: 'https://outside.test/' }

  await useJiraConnectionNavigation().openJiraConnection(testCase.jobId)

  expect(navigation.push).toHaveBeenCalledWith({
    name: 'integrations',
    query: { connect: 'jira' }
  })
  expect(useJiraStore().connectionReturn).toEqual({
    name: testCase.name,
    query: testCase.expected
  })
})
