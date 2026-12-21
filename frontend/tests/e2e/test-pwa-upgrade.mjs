// Build two immutable distributions and exercise their real service workers on the same origin.
import { execFileSync } from 'node:child_process'
import { createServer } from 'node:http'
import { appendFile, mkdtemp, readFile, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join, resolve, sep } from 'node:path'
import { fileURLToPath } from 'node:url'
import assert from 'node:assert/strict'
import { chromium, expect } from '@playwright/test'

const frontend = fileURLToPath(new URL('../../', import.meta.url))
const directory = await mkdtemp(join(tmpdir(), 'aw-pwa-'))
let server, browser
try {
  for (const version of ['previous', 'current']) {
    const out = join(directory, version)
    execFileSync(process.execPath, ['node_modules/vite/bin/vite.js', 'build', '--outDir', out], {
      cwd: frontend,
      stdio: 'pipe'
    })
    // Give each disposable shell distinct content before computing the release manifest.
    await appendFile(join(out, 'index.html'), '<!-- ' + version + ' -->')
    execFileSync(process.execPath, ['scripts/postbuild.js', out], { cwd: frontend })
  }
  let active = 'previous'
  server = createServer(async (req, res) => {
    const pathname = new URL(req.url, 'http://localhost').pathname
    if (pathname === '/transition.html') {
      res.writeHead(200, { 'content-type': 'text/html' }).end('<title>Release transition</title>')
      return
    }
    if (pathname.startsWith('/api/')) {
      res.writeHead(200, { 'content-type': 'application/json' })
      res.end(JSON.stringify({ state: 'anonymous' }))
      return
    }
    const root = resolve(directory, active)
    let target = resolve(root, '.' + pathname.replace(/^\/core\//, '/'))
    if (pathname.startsWith('/app/') && !/\.(js|webmanifest|png|ico)$/.test(pathname))
      target = join(root, 'index.html')
    if (!target.startsWith(root + sep)) {
      res.writeHead(404).end()
      return
    }
    try {
      const content = await readFile(target)
      const type = target.endsWith('.js')
        ? 'text/javascript'
        : target.endsWith('.css')
          ? 'text/css'
          : target.endsWith('.html')
            ? 'text/html'
            : target.endsWith('.png')
              ? 'image/png'
              : target.endsWith('.ico')
                ? 'image/vnd.microsoft.icon'
                : 'application/octet-stream'
      res.writeHead(200, { 'content-type': type, 'cache-control': 'no-cache' }).end(content)
    } catch {
      res.writeHead(404).end()
    }
  })
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))
  const url = 'http://127.0.0.1:' + server.address().port + '/app/login'
  browser = await chromium.launch(
    process.env.AWCENTER_BROWSER_CHANNEL ? { channel: process.env.AWCENTER_BROWSER_CHANNEL } : {}
  )
  const context = await browser.newContext()
  const page = await context.newPage()
  await page.goto(url)
  await page.evaluate(async () => {
    await navigator.serviceWorker.ready
    const foreign = await caches.open('another-app')
    await foreign.put('/unrelated', new Response('kept'))
  })
  await page.waitForFunction(() => navigator.serviceWorker.controller !== null)
  await page.reload()
  await page.getByPlaceholder('Enter your password').waitFor()
  const old = await page.evaluate(async () =>
    (await caches.keys()).find((name) => name.startsWith('aw-center-shell-'))
  )
  assert.ok(old)
  const originalShell = await page.evaluate(
    async (key) => await (await (await caches.open(key)).match('/app/index.html')).text(),
    old
  )
  active = 'current'
  await page.evaluate(async () => (await navigator.serviceWorker.ready).update())
  await expect
    .poll(() => page.evaluate(async () => Boolean((await navigator.serviceWorker.ready).waiting)), {
      timeout: 30_000
    })
    .toBe(true)
  assert.equal(await page.evaluate(async (key) => caches.has(key), old), true)
  // A navigation while the new worker waits stays on the old coherent release.
  await page.reload()
  assert.equal(
    await page.evaluate(async () => await (await fetch('/app/index.html')).text()),
    originalShell
  )
  await page.getByPlaceholder('Enter your password').waitFor()
  const blank = await context.newPage()
  // Observe activation from the same origin, outside the service worker scope.
  await blank.goto(new URL('/transition.html', url).href)
  await page.close()
  await expect
    .poll(
      () =>
        blank.evaluate(async (key) => {
          const registration = await navigator.serviceWorker.getRegistration('/app/')
          return (
            registration?.active?.state === 'activated' &&
            !registration.waiting &&
            !(await caches.has(key))
          )
        }, old),
      { timeout: 30_000 }
    )
    .toBe(true)
  await blank.goto(url)
  await blank.getByPlaceholder('Enter your password').waitFor()
  await blank.evaluate(async () => {
    await fetch('/api/session/')
    await fetch('/core/assets/unlisted.js')
    await fetch('/app/icons/pwa-192.png?variant=unexpected')
    const image = new Image()
    image.src = '/app/icons/pwa-192.png?variant=image'
    await image.decode()
  })
  const retained = await blank.evaluate(async () => {
    const names = await caches.keys()
    const current = names.filter((name) => name.startsWith('aw-center-shell-'))
    const requests = await (await caches.open(current[0])).keys()
    return {
      current,
      foreign: await (await (await caches.open('another-app')).match('/unrelated')).text(),
      unexpected: requests
        .filter((req) => {
          const url = new URL(req.url)
          return (
            url.search || url.pathname.startsWith('/api/') || url.pathname.endsWith('/unlisted.js')
          )
        })
        .map((req) => req.url)
    }
  })
  assert.equal(
    retained.current.length,
    1,
    JSON.stringify({ previous: old, current: retained.current })
  )
  assert.notEqual(retained.current[0], old)
  assert.deepEqual(retained.unexpected, [])
  assert.equal(retained.foreign, 'kept')
  await context.setOffline(true)
  await blank.reload({ waitUntil: 'domcontentloaded' })
  await blank.getByPlaceholder('Enter your password').waitFor()
  console.log(
    'PASS: two builds, previous open tab, scoped cache rotation, offline shell and API exclusion.'
  )
} finally {
  await browser?.close()
  if (server) await new Promise((resolve) => server.close(resolve))
  await rm(directory, { recursive: true, force: true })
}
