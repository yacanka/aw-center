// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { create, NSelect } from 'naive-ui'
import { NAIVE_UI_COMPONENTS } from '@/app/plugins/naiveUi'
import { NAIVE_UI_FEATURE_COMPONENTS } from '@/app/plugins/naiveUiFeatures'
import { useProjectCatalogStore } from '@/features/projects/stores/projectCatalog'
import { useJiraStore } from '@/features/integrations/jira/stores/jira'
import { previewEcrPdf } from '@/features/integrations/jira/api/ecrWorkflows'
import EcrTask from '@/features/integrations/jira/components/EcrTask.vue'
import WatcherAssessmentDialog from '@/features/integrations/jira/components/WatcherAssessmentDialog.vue'

vi.mock('@/features/integrations/jira/api/ecrWorkflows', async (importOriginal) => ({
  ...(await importOriginal<object>()),
  previewEcrPdf: vi.fn(),
  fetchEcrWorkflows: vi.fn().mockResolvedValue({ count: 0, results: [] })
}))

const wrappers: VueWrapper[] = []
const naiveUi = create({ components: [...NAIVE_UI_COMPONENTS, ...NAIVE_UI_FEATURE_COMPONENTS] })

async function screen(kind: 'assessment' | 'workflow') {
  window.matchMedia = vi.fn().mockReturnValue({
    matches: false,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn()
  })
  const pinia = createPinia()
  setActivePinia(pinia)
  const catalog = useProjectCatalogStore()
  catalog.projects = [
    {
      slug: 'hys',
      name: 'HYS',
      capabilities: ['jira'],
      roles: { compliance: null, organization: null, jira: 'operator' }
    }
  ]
  catalog.status = 'ready'
  vi.spyOn(catalog, 'load').mockResolvedValue(catalog.projects)
  vi.spyOn(useJiraStore(), 'fetchJiraConnection').mockResolvedValue({
    state: 'disconnected',
    user: null,
    expires_at: null
  })
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/', component: EcrTask }]
  })
  await router.push('/')
  const wrapper = mount(kind === 'assessment' ? WatcherAssessmentDialog : EcrTask, {
    ...(kind === 'assessment' ? { props: { projects: [{ slug: 'hys', name: 'HYS' }] } } : {}),
    attachTo: document.body,
    global: { plugins: [pinia, router, naiveUi] }
  })
  wrappers.push(wrapper)
  if (kind === 'assessment') {
    ;(wrapper.vm as InstanceType<typeof WatcherAssessmentDialog>).open()
  }
  await flushPromises()
  return wrapper
}

function button(label: string): HTMLButtonElement {
  const match = Array.from(document.querySelectorAll<HTMLButtonElement>('button')).find(
    (element) => element.textContent?.trim() === label
  )
  if (!match) throw new Error(`Missing button: ${label}`)
  return match
}

afterEach(() => {
  wrappers.splice(0).forEach((wrapper) => wrapper.unmount())
  document.body.innerHTML = ''
  vi.restoreAllMocks()
})

it('explains assessment data transfer without adding a confirmation step', async () => {
  await screen('assessment')
  expect(document.body.textContent).toContain('including names and technical descriptions')
  expect(document.body.textContent).toContain('The PDF file itself is not sent')
  expect(button('Assess document')).not.toBeNull()
})

it.each([
  ['HYS', 'hys'],
  ['another project', null]
])(
  'only fills a project compatible with PDF source %s on automatic inspection',
  async (project, expected) => {
    const wrapper = await screen('workflow')
    const preview = vi.mocked(previewEcrPdf)
    preview.mockClear().mockResolvedValue({
      snapshot: { project, title: 'Review', ecr_number: '1' },
      project_key: 'ABC'
    } as Awaited<ReturnType<typeof previewEcrPdf>>)
    const input = wrapper.get('input[type=file]')
    const file = new File(['%PDF-1.4'], 'change.pdf', { type: 'application/pdf' })
    Object.defineProperty(input.element, 'files', {
      value: Object.assign([file], { item: (i: number) => (i === 0 ? file : null) })
    })
    await input.trigger('change')
    await flushPromises()
    expect(wrapper.text()).not.toContain('Read PDF and identify project')
    expect(preview).toHaveBeenCalledOnce()
    expect(wrapper.getComponent(NSelect).props('value')).toEqual(expected)
    expect(button('Save PDF for review').disabled).toBe(!expected)
  }
)

describe.each(['assessment', 'workflow'] as const)('%s ECR upload', (kind) => {
  it('provides a button for choosing a PDF and a drop target', async () => {
    await screen(kind)
    const input = document.querySelector<HTMLInputElement>('input[type="file"]')!
    const openFilePicker = vi.spyOn(input, 'click')

    button('Choose PDF').click()

    expect(openFilePicker).toHaveBeenCalledOnce()
    expect(document.querySelector('.n-upload-dragger')).not.toBeNull()
    expect(input.accept).toContain('.pdf')
  })

  it.each(['chooser', 'drop'] as const)('tracks a PDF from the %s and removal', async (source) => {
    const wrapper = await screen(kind)
    const preview = vi.mocked(previewEcrPdf)
    preview.mockClear().mockResolvedValue({
      snapshot: { project: 'Other', title: 'Review', ecr_number: '1' },
      project_key: 'ABC'
    } as Awaited<ReturnType<typeof previewEcrPdf>>)
    const submit = button(kind === 'assessment' ? 'Assess document' : 'Save PDF for review')
    if (kind === 'workflow') {
      wrapper.findComponent(NSelect).vm.$emit('update:value', 'hys')
      await flushPromises()
    }
    expect(submit.disabled).toBe(true)
    const file = new File(['%PDF-1.4'], 'change.pdf', { type: 'application/pdf' })
    if (source === 'chooser') {
      const input = document.querySelector<HTMLInputElement>('input[type="file"]')!
      Object.defineProperty(input, 'files', {
        value: Object.assign([file], { item: (index: number) => (index === 0 ? file : null) }),
        configurable: true
      })
      input.dispatchEvent(new Event('change', { bubbles: true }))
    } else {
      const target = document.querySelector('.n-upload-dragger')!
      const event = new Event('drop', { bubbles: true, cancelable: true })
      Object.defineProperty(event, 'dataTransfer', {
        value: {
          items: [
            {
              webkitGetAsEntry: () => ({
                isFile: true,
                fullPath: '/change.pdf',
                file: (receive: (value: File) => void) => receive(file)
              })
            }
          ]
        }
      })
      target.dispatchEvent(event)
    }
    await flushPromises()

    expect(document.body.textContent).toContain('change.pdf')
    expect(preview).toHaveBeenCalledTimes(kind === 'workflow' ? 1 : 0)
    expect(submit.disabled).toBe(false)
    const input = document.querySelector<HTMLInputElement>('input[type="file"]')!
    const filePicker = vi.spyOn(input, 'click')
    button('Choose PDF').click()
    expect(filePicker).toHaveBeenCalledOnce()
    const replacement = new File(['%PDF-1.4'], 'replacement.pdf', { type: 'application/pdf' })
    Object.defineProperty(input, 'files', {
      value: Object.assign([replacement], {
        item: (index: number) => (index === 0 ? replacement : null)
      }),
      configurable: true
    })
    input.dispatchEvent(new Event('change', { bubbles: true }))
    await flushPromises()
    expect(document.body.textContent).not.toContain('change.pdf')
    expect(document.body.textContent).toContain('replacement.pdf')
    expect(preview).toHaveBeenCalledTimes(kind === 'workflow' ? 2 : 0)
    const remove = document.querySelector<HTMLButtonElement>('.n-upload-file button')!
    expect(remove).not.toBeNull()
    remove.click()
    await flushPromises()
    expect(document.body.textContent).not.toContain('replacement.pdf')
    expect(submit.disabled).toBe(true)
  })
})
