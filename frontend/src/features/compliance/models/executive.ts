import type { ChartAnalytics } from './compdocDashboard'

export function scheduleVariance(scope: ChartAnalytics) {
  return scope.performance.actual.filled - scope.performance.scheduled.filled
}
export function delayedCount(scope: ChartAnalytics) {
  return scope.publication.not_issued.status_counts.delayed ?? 0
}
export function panelHealth(scope: ChartAnalytics) {
  if (!scope.total) return 'empty'
  const delayed = delayedCount(scope)
  if (!delayed) return 'green'
  return delayed * 10 <= scope.total ? 'yellow' : 'red'
}
