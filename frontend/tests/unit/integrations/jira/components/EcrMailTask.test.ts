// @vitest-environment jsdom
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { create, NButton, NUpload } from 'naive-ui'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { NAIVE_UI_COMPONENTS } from '@/app/plugins/naiveUi'
import { NAIVE_UI_FEATURE_COMPONENTS } from '@/app/plugins/naiveUiFeatures'
import { useJiraStore } from '@/features/integrations/jira/stores/jira'
import { useProjectCatalogStore } from '@/features/projects/stores/projectCatalog'
import EcrMailTask from '@/features/integrations/jira/components/EcrMailTask.vue'
import type { EcrWorkflow } from '@/features/integrations/jira/api/ecrWorkflows'

const http = vi.hoisted(() => ({ post: vi.fn(), get: vi.fn() }))
vi.mock('@/shared/api/http', () => ({ apiClient: http }))
const download = vi.hoisted(() => vi.fn())
vi.mock('@/features/tools/api/outlookAttachmentFiles', async (original) => ({
  ...(await original<object>()),
  downloadOutlookPdfAttachment: download
}))
enableAutoUnmount(afterEach)
const names = ['A.pdf', 'B.PDF', 'C.txt']
const connected = {
  state: 'connected' as const,
  user: { username: 'Demo', display_name: 'Demo' },
  expires_at: null
}
const snapshot = (name: string) => ({ title: name, ecr_number: name[0], project: 'Example' })
function workflow(id: string, status: EcrWorkflow['status']) {
  return {
    id,
    status,
    version: 1,
    snapshot: snapshot(id),
    approval: { subtasks: [] },
    allowed_actions: {
      publish: status === 'approved',
      resume: status === 'reconciliation_required'
    },
    publication: {
      jira_issue_key: status === 'published' ? 'DEMO-1' : '',
      attachment_confirmed: status === 'published'
    }
  }
}
async function render(files = names, batch?: string) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/', name: 'acceleratorOutlook', component: EcrMailTask }]
  })
  await router.push({ path: '/', query: { task: 'ecr', batch } })
  const wrapper = mount(EcrMailTask, {
    props: {
      message: {
        mail: { subject: 'CRB 1 CALL', to: '', cc: '', date: '', body_plain: '', sender: '' },
        attachments: files.map((name) => ({
          name,
          size: 5,
          mime: 'application/octet-stream',
          download_capability: 'file-' + name
        }))
      }
    },
    global: {
      plugins: [
        router,
        create({ components: [...NAIVE_UI_COMPONENTS, ...NAIVE_UI_FEATURE_COMPONENTS] })
      ],
      stubs: { JiraConnection: true, EcrSavedSubtasks: true }
    }
  })
  await flushPromises()
  async function click(name: string) {
    const button = wrapper
      .findAllComponents(NButton)
      .find((b) => b.attributes('aria-label') === name || b.text() === name)
    expect(button, name).toBeDefined()
    await button!.trigger('click')
    await flushPromises()
  }
  return { wrapper, click, router }
}
const posts = (suffix: string) => http.post.mock.calls.filter(([path]) => path.endsWith(suffix))
beforeEach(() => {
  vi.resetAllMocks()
  setActivePinia(createPinia())
  vi.spyOn(useJiraStore(), 'restoreJiraConnection').mockImplementation(async () => {
    useJiraStore().jiraConnection = connected
    return connected
  })
  const catalog = useProjectCatalogStore()
  vi.spyOn(catalog, 'load').mockImplementation(async () => {
    catalog.projects = [
      {
        slug: 'example',
        name: 'Example',
        roles: { jira: 'publisher', organization: null, compliance: null },
        capabilities: ['jira']
      }
    ]
    catalog.status = 'ready'
    return catalog.projects
  })
  download.mockImplementation(async ({ name }) => new File(['%PDF-'], name))
  http.post.mockImplementation(async (url: string, data) => {
    if (url.endsWith('/preview/'))
      return { data: { snapshot: snapshot(data.get('file').name), project_key: 'DEMO' } }
    if (url === 'workflows/ecr/') return { data: workflow(data.get('file').name[0], 'review') }
    const id = url.split('/')[2]
    if (url.endsWith('/preflight/'))
      return {
        data: { ready: true, warnings: [], fields: [], invalid_fields: [], unsupported_fields: [] }
      }
    if (url.endsWith('/approve/')) return { data: workflow(id, 'approved') }
    if (url.endsWith('/reject/')) return { data: workflow(id, 'rejected') }
    if (url.endsWith('/publish/')) return { data: workflow(id, 'published') }
    throw Error('Unexpected request')
  })
})
describe('Outlook ECR cards', () => {
  it('keeps the original approval field order and separates the four long descriptions', async () => {
    const { click } = await render()
    await click('Review A')
    const form = document.querySelector('.n-modal form')!
    const labels = () =>
      Array.from(form.querySelectorAll('input[aria-label], textarea[aria-label]'), (field) =>
        field.getAttribute('aria-label')
      )
    expect(labels()).toEqual([
      'ECR Title',
      'ECR No',
      'Project',
      'Change Class',
      'Change Type',
      'Record of Change',
      'Track Type',
      'Effectivity',
      'Requestor',
      'Configuration Engineer',
      'ATA / IDA',
      'Sub-ATA'
    ])
    form.querySelector<HTMLElement>('.n-collapse-item__header-main')!.click()
    await flushPromises()
    expect(labels().slice(12)).toEqual([
      'Change Justification',
      'Proposed Solution',
      'Consequence of non-implementation',
      'Impacted Groups'
    ])
  })

  it('automatically reads PDF files once, waits for every decision and publishes only approved documents', async () => {
    const { wrapper, click, router } = await render()
    expect(download).toHaveBeenCalledTimes(2)
    expect(wrapper.emitted('consumed')).toEqual([['file-A.pdf'], ['file-B.PDF']])
    expect(posts('/preview/')).toHaveLength(2)
    expect(wrapper.text()).toContain('2 awaiting review')
    await click('Review A')
    const title = document.querySelector<HTMLInputElement>('input[aria-label="ECR Title"]')!
    title.value = 'Updated title'
    title.dispatchEvent(new Event('input', { bubbles: true }))
    await flushPromises()
    await click('Approve')
    expect(posts('/preflight/')[0][1].corrections).toEqual({ title: 'Updated title' })
    expect(posts('/approve/')[0][1]).toEqual(posts('/preflight/')[0][1])
    expect(posts('/publish/')).toHaveLength(0)
    await click('Review B')
    await click('Reject and publish 1 JIRA task')
    expect(posts('/publish/').map((c) => c[0])).toEqual(['workflows/ecr/A/publish/'])
    expect(router.currentRoute.value.query.batch).toBe('A')
    expect(wrapper.text()).toContain('6. Create Sub-task')
  })
  it('preserves good PDFs and allows manual replacement without reusing capabilities', async () => {
    download.mockRejectedValueOnce({ response: { status: 404 } })
    const { wrapper, click } = await render()
    expect(wrapper.text()).toContain('Choose PDF')
    expect(wrapper.text()).not.toContain('3. Get User')
    wrapper
      .getComponent(NUpload)
      .vm.$emit('change', { file: { file: new File(['%PDF-'], 'D.pdf') } })
    await flushPromises()
    expect(posts('/preview/')).toHaveLength(1)
    await click('Read PDF')
    expect(wrapper.text()).toContain('2 awaiting review')
    expect(wrapper.text()).toContain('D.pdf')
    expect(download).toHaveBeenCalledTimes(2)
    expect(posts('/preview/')).toHaveLength(2)
  })
  it('provides a manual fallback with no PDF and stops if every item is rejected', async () => {
    const { wrapper, click } = await render(['note.txt'])
    expect(wrapper.text()).toContain('No PDF attachment found')
    wrapper
      .getComponent(NUpload)
      .vm.$emit('change', { file: { file: new File(['%PDF-'], 'X.pdf') } })
    await flushPromises()
    expect(posts('/preview/')).toHaveLength(0)
    await click('Read PDF')
    await click('Review X')
    await click('Reject')
    expect(wrapper.text()).toContain('No ECRs approved')
    expect(posts('/publish/')).toHaveLength(0)
  })
  it('does not consume any attachments until connected', async () => {
    vi.mocked(useJiraStore().restoreJiraConnection).mockResolvedValueOnce({
      state: 'disconnected',
      user: null,
      expires_at: null
    })
    const { wrapper } = await render()
    expect(wrapper.text()).toContain('Connect to JIRA')
    expect(download).not.toHaveBeenCalled()
  })
  it('restores a batch without publishing or resuming uncertain writes from a URL', async () => {
    const id = '11111111-1111-1111-1111-111111111111'
    http.get.mockResolvedValue({ data: workflow(id, 'reconciliation_required') })
    const { wrapper } = await render([], id)
    expect(wrapper.text()).toContain('Reconcile with JIRA')
    expect(wrapper.text()).toContain('JIRA did not confirm the result')
    expect(http.post).not.toHaveBeenCalled()
  })
  it('points an invalid batch at existing workflows and never consumes attachments', async () => {
    const { wrapper } = await render(names, 'invalid')
    expect(wrapper.text()).toContain('Review workflows')
    expect(wrapper.text()).not.toContain('Retry')
    expect(download).not.toHaveBeenCalled()
    expect(http.post).not.toHaveBeenCalled()
  })
})
