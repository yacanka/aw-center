import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'

const pagePaths = [
  '../../src/features/tools/pages/MediaConverter.vue',
  '../../src/features/compliance/pages/CoverPageCreator.vue'
]

test('worker-backed pages monitor jobs without forced navigation', async () => {
  const sources = await Promise.all(
    pagePaths.map((path) => readFile(new URL(path, import.meta.url), 'utf8'))
  )

  for (const source of sources) {
    assert.match(source, /PageJobStatus/)
    assert.match(source, /usePageJob\(/)
    assert.match(source, /setJob\(await create/)
    assert.doesNotMatch(source, /router\.push\(['"]\/jobs['"]\)/)
  }
})

test('page job monitor restores, polls, cancels, downloads, and opens Job Center', async () => {
  const source = await readFile(
    new URL('../../src/features/jobs/composables/usePageJob.ts', import.meta.url),
    'utf8'
  )

  assert.match(source, /this\.route\.query\[this\.queryKey\]/)
  const polling = await readFile(
    new URL('../../src/shared/composables/usePolling.ts', import.meta.url),
    'utf8'
  )
  assert.match(source, /usePolling\(\(\) => this\.refresh\(\)\)/)
  assert.match(source, /this\.polling\.schedule\(this\.active\.value\)/)
  assert.match(polling, /setTimeout\(refresh, intervalMs\)/)
  assert.match(polling, /onScopeDispose\([\s\S]*stop\(\)/)
  assert.match(source, /onBeforeUnmount\(monitor\.dispose\)/)
  assert.match(source, /cancelJob\(/)
  assert.doesNotMatch(source, /retryJob\(/)
  assert.match(source, /downloadJob\(/)
  assert.match(source, /name: 'jobs', query: \{ job:/)
})

test('inline status surfaces progress, cancellation, and explicit Job Center navigation', async () => {
  const [statusCard, dccStatus, dccCreator] = await Promise.all([
    readFile(
      new URL('../../src/features/jobs/components/PageJobStatus.vue', import.meta.url),
      'utf8'
    ),
    readFile(
      new URL('../../src/features/integrations/jira/components/DccJobStatus.vue', import.meta.url),
      'utf8'
    ),
    readFile(
      new URL('../../src/features/integrations/jira/pages/DCCCreator.vue', import.meta.url),
      'utf8'
    )
  ])

  assert.match(statusCard, /job\.progress/)
  assert.match(statusCard, /job\.message/)
  assert.match(statusCard, /job\.can_cancel/)
  assert.match(statusCard, /Show in Job Center/)
  assert.match(dccStatus, /<PageJobStatus\b/)
  assert.match(dccStatus, /:job="job"/)
  assert.match(dccStatus, /@cancel="\$emit\('cancel'\)"/)
  assert.match(dccCreator, /usePageJob\('dcc_job'\)/)
  assert.match(dccCreator, /@cancel="cancelDocument"/)
  assert.match(
    dccCreator,
    /function cancelDocument\(\) \{\s*beginAction\(\)\s*return cancel\(\)\s*\}/
  )
  assert.match(dccCreator, /@download="download"/)
  assert.match(dccCreator, /@open="openJobCenter"/)
  assert.doesNotMatch(dccCreator, /usePolling|cancelJob\(|downloadJob\(|fetchJob\(/)
})

test('Job Center shares request invalidation and polling across list and detail reads', async () => {
  const source = await readFile(
    new URL('../../src/features/jobs/pages/JobCenter.vue', import.meta.url),
    'utf8'
  )
  assert.equal(source.match(/useLatestRequest\(\)/g)?.length, 2)
  assert.match(source, /usePolling\(loadJobs, refreshIntervalMs\)/)
  assert.match(source, /refreshAnimationDuration = `\$\{refreshIntervalMs\}ms`/)
  assert.doesNotMatch(source, /setTimeout|setInterval|clearTimeout|clearInterval/)
})

test('presentation conversion uses durable jobs and refreshes owner-scoped gallery state', async () => {
  const [gallery, uploader, list, store] = await Promise.all([
    readFile(new URL('../../src/features/tools/pages/Presentations.vue', import.meta.url), 'utf8'),
    readFile(
      new URL('../../src/features/tools/components/presentations/PptUploader.vue', import.meta.url),
      'utf8'
    ),
    readFile(
      new URL('../../src/features/tools/components/presentations/PptList.vue', import.meta.url),
      'utf8'
    ),
    readFile(
      new URL('../../src/features/tools/composables/presentationController.ts', import.meta.url),
      'utf8'
    )
  ])

  assert.match(gallery, /usePageJob\('presentation_job'\)/)
  assert.match(gallery, /PageJobStatus/)
  assert.match(gallery, /await refreshGallery\(\)/)
  assert.match(uploader, /const upload = useIdempotentAction\(\)/)
  assert.match(
    uploader,
    /upload\.run\(\s*fingerprint,[\s\S]*controller\.uploadPresentation\(form, key\)[\s\S]*file\.file/
  )
  const submission = await readFile(
    new URL('../../src/shared/composables/useIdempotentAction.ts', import.meta.url),
    'utf8'
  )
  assert.match(submission, /key: createUuid\(\)/)
  assert.match(list, /reconvertAttempts/)
  assert.match(store, /Idempotency-Key/)
  assert.match(store, /getPaginatedResults/)
  assert.doesNotMatch(store, /Promise<PresentationMutationResult>/)
})
