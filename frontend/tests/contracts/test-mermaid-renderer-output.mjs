import assert from 'node:assert/strict'
import test from 'node:test'
import { mkdtemp, readFile, rm } from 'node:fs/promises'
import { join } from 'node:path'
import { tmpdir } from 'node:os'
import { publishRenderer } from '../../scripts/build-mermaid-renderer.mjs'

test('publishes complete renderer files without removing the file observed by concurrent builds', async (t) => {
  const directory = await mkdtemp(join(tmpdir(), 'aw-mermaid-output-'))
  t.after(() => rm(directory, { recursive: true, force: true, maxRetries: 5 }))
  const previous = '/* previous renderer */' + 'a'.repeat(1024 * 1024)
  const next = '/* next renderer */' + 'b'.repeat(1024 * 1024)
  await publishRenderer(previous, directory)
  const writes = Array.from({ length: 12 }, (_, index) =>
    publishRenderer(index % 2 ? previous : next, directory)
  )
  // On Windows an open reader can block replacement. Give the reader its own
  // finite workload so releasing the last handle never depends on a writer succeeding.
  async function readDuringPublication() {
    for (let sample = 0; sample < 32; sample++) {
      const observed = await readFile(join(directory, 'renderer.js'), 'utf8')
      assert.ok(
        observed === previous || observed === next,
        'readers must never see missing or partially written renderer output'
      )
    }
  }
  const results = await Promise.allSettled([...writes, readDuringPublication()])
  for (const result of results) if (result.status === 'rejected') throw result.reason
})
