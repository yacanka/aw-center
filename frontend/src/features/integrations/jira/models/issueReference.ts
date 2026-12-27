/** Strip link metadata. The server also checks the configured JIRA origin and base path. */
export function parentIssueUrl(value: string): string | null {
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
      url.password ||
      !/\/browse\/(?=[^/]{1,128}\/?$)[A-Za-z][A-Za-z0-9_]*-[1-9][0-9]*\/?$/.test(url.pathname)
    )
      return null
    return url.origin + url.pathname.replace(/\/$/, '')
  } catch {
    return null
  }
}

/** Keep URLs intact for server-side origin validation. */
export function issueReference(value: string) {
  const input = value.trim()
  if (/^[A-Za-z][A-Za-z0-9_]*-[1-9]\d*$/.test(input) && input.length <= 128)
    return input.toUpperCase()
  return parentIssueUrl(input)
}
