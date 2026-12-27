import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'

const componentUrl = new URL(
  '../../src/features/organization/components/NSearch.vue',
  import.meta.url
)
const composableUrl = new URL(
  '../../src/features/organization/composables/usePeopleSearch.ts',
  import.meta.url
)
const peopleStoreUrl = new URL(
  '../../src/features/organization/api/organizationPeople.ts',
  import.meta.url
)
const peopleViewUrl = new URL('../../src/features/organization/pages/People.vue', import.meta.url)
const responsiblePopupUrl = new URL(
  '../../src/features/organization/components/ResponsiblePopup.vue',
  import.meta.url
)

test('NSearch delegates lookup to a server-paginated search controller', async () => {
  const component = await readFile(componentUrl, 'utf8')

  assert.match(component, /usePeopleSearch/)
  assert.match(component, /search\.hasMore\.value/)
  assert.match(component, /keepDropdownOpen\(search\.loadMore\)/)
  assert.match(component, /inputRef\.value\?\.focus\(\)/)
  assert.match(component, /Show more results/)
  assert.doesNotMatch(component, /findMostSimilarWord|\blist\??:/)
})

test('people search controller cancels stale requests and appends ranked pages', async () => {
  const composable = await readFile(composableUrl, 'utf8')

  assert.match(composable, /new AbortController\(\)/)
  assert.match(composable, /requestController\?\.abort\(\)/)
  assert.match(composable, /context\.id == this\.requestId/)
  assert.match(composable, /this\.searchPage\(this\.page \+ 1, true\)/)
  assert.match(composable, /append \? \[\.\.\.this\.people\.value/)
  assert.match(composable, /onBeforeUnmount\(\(\) => controller\.cancel\(\)\)/)
})

test('NSearch exposes bounded loading, empty, retry, and minimum-input states', async () => {
  const component = await readFile(componentUrl, 'utf8')

  assert.match(component, /Type at least 2 characters/)
  assert.match(component, /Searching people/)
  assert.match(component, /Loading more people/)
  assert.match(component, /No matching person found/)
  assert.match(component, /People search failed/)
  assert.match(component, /<ErrorMessage :message="search.error.value"/)
  assert.match(component, /Retry people search/)
  assert.match(component, /retry-search/)
})

test('Responsible creation selects a related person without copying identity fields', async () => {
  const component = await readFile(componentUrl, 'utf8')
  const popup = await readFile(responsiblePopupUrl, 'utf8')

  assert.match(component, /select: \[person: IPerson \\| null\]/)
  assert.match(component, /emit\('select', option\.person\)/)
  assert.match(component, /emit\('select', null\)/)
  assert.match(popup, /@select="selectDirectoryPerson"/)
  assert.match(popup, /person\.value\.person_id = selectedPerson\?\.person_id/)
  assert.doesNotMatch(popup, /person\.value\.(name|email) = selectedPerson/)
})

test('people API keeps DRF page metadata and sends the requested page', async () => {
  const store = await readFile(peopleStoreUrl, 'utf8')

  assert.match(store, /searchPeople\([\s\S]*page = 1[\s\S]*signal\?: AbortSignal/)
  assert.match(store, /search, page, page_size: pageSize/)
  assert.match(store, /signal/)
  assert.match(store, /getPaginatedResults<IPerson>/)
  assert.match(store, /hasMore: Boolean\(metadata\?\.next\)/)
  assert.match(store, /requestId == state\.peopleRequestId/)
})

test('People directory applies search queries to server pagination', async () => {
  const view = await readFile(peopleViewUrl, 'utf8')

  assert.match(view, /store.fetchPeople\(true, requested\)/)
  assert.match(view, /page_size: pageSize\.value/)
  assert.match(view, /search: appliedSearch\.value/)
  assert.match(view, /page\.value = 1/)
})
