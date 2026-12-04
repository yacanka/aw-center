const fs = require('fs')
const { createHash } = require('node:crypto')
const path = require('path')

const frontendDistDirectory = process.argv[2]
  ? path.resolve(process.argv[2])
  : path.resolve(__dirname, '../dist')
const frontendIndexFile = path.join(frontendDistDirectory, 'index.html')
const frontendAssetsDirectory = path.join(frontendDistDirectory, 'assets')

function assertPathExists(filePath, description) {
  if (!fs.existsSync(filePath)) {
    throw new Error(`${description} was not generated: ${filePath}`)
  }
}

function summarizeBuildOutput() {
  assertPathExists(frontendIndexFile, 'Frontend entry file')
  assertPathExists(frontendAssetsDirectory, 'Frontend assets directory')

  const html = fs.readFileSync(frontendIndexFile, 'utf8')
  for (const [rel, href] of [
    ['manifest', '/app/manifest.webmanifest'],
    ['icon', '/app/icons/favicon.ico'],
    ['apple-touch-icon', '/app/icons/apple-touch-icon.png']
  ]) {
    if (!html.includes(`rel="${rel}" href="${href}"`)) {
      throw new Error(`Frontend ${rel} must use the Django URL ${href}`)
    }
    assertPathExists(path.join(frontendDistDirectory, href.slice(1)), `Frontend ${rel}`)
  }

  const workerPath = path.join(frontendDistDirectory, 'app', 'sw.js')
  const source = fs.readFileSync(workerPath, 'utf8')
  const releaseFiles = {}
  function include(url, file) {
    const digest = createHash('sha256').update(fs.readFileSync(file)).digest('base64')
    releaseFiles[url] = 'sha256-' + digest
  }
  include('/app/index.html', frontendIndexFile)
  for (const file of fs.readdirSync(frontendAssetsDirectory).sort()) {
    include('/core/assets/' + file, path.join(frontendAssetsDirectory, file))
  }
  for (const file of [
    'manifest.webmanifest',
    'icons/favicon.ico',
    'icons/apple-touch-icon.png',
    'icons/pwa-192.png',
    'icons/pwa-512.png',
    'icons/pwa-maskable-512.png'
  ]) {
    include('/app/' + file, path.join(frontendDistDirectory, 'app', file))
  }
  const marker = '/* AW_RELEASE_FILES */ {}'
  if (!source.includes(marker) || !source.includes('__AW_BUILD_ID__')) {
    throw new Error('Service worker template is missing its release placeholders.')
  }
  const manifest = JSON.stringify(releaseFiles)
  const buildId = createHash('sha256').update(manifest).update(source).digest('hex').slice(0, 24)
  fs.writeFileSync(workerPath, source.replace(marker, manifest).replace('__AW_BUILD_ID__', buildId))

  console.log('Frontend build verified for Django serving from frontend/dist.')
}

summarizeBuildOutput()
