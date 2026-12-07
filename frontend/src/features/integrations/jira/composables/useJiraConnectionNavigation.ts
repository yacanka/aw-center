import { useRoute, useRouter } from 'vue-router'
import { useJiraStore } from '../stores/jira'

const jiraQueryKeys = [
  'jira_tab',
  'jira_document_tab',
  'document_job',
  'minutes_job',
  'subtask_job',
  'excel_subtask_job',
  'dcc_job'
]
const connectionReturnKeys = {
  jira: jiraQueryKeys,
  ecrTask: ['ecr_workflow'],
  jobs: ['job', 'status']
}

export function useJiraConnectionNavigation() {
  const route = useRoute()
  const router = useRouter()
  const jira = useJiraStore()

  function openJiraConnection(jobId?: string) {
    const name = route.name
    if (name === 'jira' || name === 'ecrTask' || name === 'jobs') {
      const query = Object.fromEntries(
        connectionReturnKeys[name].flatMap((key) => {
          const value = route.query[key]
          return typeof value === 'string' ? [[key, value]] : []
        })
      )
      if (name === 'jira') {
        const value = route.query.url
        if (typeof value === 'string') {
          const issueKey = value
            .trim()
            .match(/^(?:https?:\/\/[^?#]+\/browse\/)?([A-Z][A-Z0-9_]*-\d+)\/?$/i)
          if (issueKey) query.url = issueKey[1]
        }
      }
      if (name === 'jobs' && jobId) query.job = jobId
      jira.connectionReturn = { name, query }
    }
    return router.push({ name: 'integrations', query: { connect: 'jira' } })
  }

  return { openJiraConnection }
}
