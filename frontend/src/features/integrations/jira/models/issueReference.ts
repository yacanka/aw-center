function jiraUrl(value: string): URL | null {
  if (
    value.length > 2048 ||
    !/^https?:\/\/[^/?#@]+(?:\/|$)/i.test(value) ||
    /[\s\\\u0000-\u001f\u007f]/.test(value)
  )
    return null
  try {
    const url = new URL(value)
    if (
      !url.hostname ||
      url.hostname.startsWith('.') ||
      url.hostname.includes('..') ||
      url.username ||
      url.password
    )
      return null
    return url
  } catch {
    return null
  }
}

function isIssueKey(value: string): boolean {
  return value.length <= 128 && /^[A-Za-z][A-Za-z0-9_]*-[1-9]\d*$/.test(value)
}

/** Strip link metadata. The server also checks the configured JIRA origin and base path. */
export function parentIssueUrl(value: string): string | null {
  const url = jiraUrl(value)
  const key = url?.pathname.match(/\/browse\/([^/]+)\/?$/)?.[1]
  if (!url || !key || !isIssueKey(key)) return null
  return url.origin + url.pathname.replace(/\/$/, '')
}

/** Keep URLs intact for server-side origin validation. */
export function issueReference(value: string) {
  const input = value.trim()
  if (isIssueKey(input)) return input.toUpperCase()
  return parentIssueUrl(input)
}

/** Convert JIRA issue and board links to browse links without losing the installation path. */
export function documentIssueReference(value: string): string | null {
  const reference = issueReference(value)
  if (reference) return reference
  const url = jiraUrl(value.trim())
  if (!url) return null
  const path = url.pathname.replace(/\/$/, '')
  const issue = path.match(/(?:\/projects\/[^/]+)?\/issues\/([^/]+)$/)
  if (issue && isIssueKey(issue[1]))
    return url.origin + path.slice(0, issue.index) + '/browse/' + issue[1]

  const selection = url.searchParams.getAll('selectedIssue')
  if (selection.length !== 1 || !isIssueKey(selection[0])) return null
  const board = path.match(
    /\/(?:secure\/RapidBoard\.jspa|jira\/software\/(?:c\/)?projects\/[^/]+\/boards\/\d+|issues)$/
  )
  if (!board) return null
  return url.origin + path.slice(0, board.index) + '/browse/' + selection[0]
}
