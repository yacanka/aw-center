// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { reactive } from 'vue'
import { create, NDropdown, NSelect } from 'naive-ui'
import { NAIVE_UI_COMPONENTS } from '@/app/plugins/naiveUi'
import { NAIVE_UI_FEATURE_COMPONENTS } from '@/app/plugins/naiveUiFeatures'
import SubtaskList from '@/features/integrations/jira/components/SubtaskList.vue'

const http = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn() }))
const identity = vi.hoisted(() => ({
  getUser: { id: 1 },
  getPreferences: {},
  updatePreference: vi.fn()
}))
vi.mock('@/shared/api/http', () => ({ apiClient: http }))
vi.mock('@/features/session/stores/session', () => ({ useSessionStore: () => sessionIdentity }))
const sessionIdentity = reactive(identity)
enableAutoUnmount(afterEach)

function renderList() {
  return mount(SubtaskList, {
    global: {
      plugins: [create({ components: [...NAIVE_UI_COMPONENTS, ...NAIVE_UI_FEATURE_COMPONENTS] })]
    }
  })
}

describe('saved JIRA lists', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    sessionIdentity.getUser.id = 1
  })

  it('loads saved content from the JIRA resource', async () => {
    http.get.mockResolvedValue({
      data: { lists: [{ title: 'Saved review', list: [] }], version: 4 }
    })
    const wrapper = renderList()
    await flushPromises()
    expect(wrapper.text()).toContain('Saved review')
  })

  it('blocks saving after load failure and lets the owner retry', async () => {
    http.get.mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce({
      data: { lists: [{ title: 'Recovered list', list: [] }], version: 2 }
    })
    const wrapper = renderList()
    await flushPromises()
    expect(
      wrapper
        .findAll('button')
        .find((button) => button.text() === 'Save')!
        .attributes('disabled')
    ).toBeDefined()
    const retry = wrapper.findAll('button').find((button) => button.text() === 'Retry loading')
    expect(retry).toBeDefined()
    await retry!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Recovered list')
  })

  it('clears an in-progress title edit before showing another account content', async () => {
    http.get
      .mockResolvedValueOnce({
        data: { lists: [{ title: 'Account A private title', list: [] }], version: 1 }
      })
      .mockResolvedValueOnce({
        data: { lists: [{ title: 'Account B list', list: [] }], version: 1 }
      })
    const wrapper = renderList()
    await flushPromises()
    wrapper.getComponent(NDropdown).vm.$emit('select', 'rename')
    await flushPromises()
    await wrapper.get('input[aria-label="List name"]').setValue('Account A unsaved title')
    sessionIdentity.getUser.id = 2
    await flushPromises()
    expect(wrapper.text()).toContain('Account B list')
    expect(wrapper.find('input[aria-label="List name"]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('Account A')
    wrapper.unmount()
  })

  it('saves selected columns and retains newer edits while their save is pending', async () => {
    const description = { id: 'description', name: 'Description', schema: { type: 'string' } }
    const list = {
      title: 'Review checklist',
      list: [{ summary: 'Review', fields: {} }],
      fields: []
    }
    http.get.mockResolvedValue({ data: { lists: [list], version: 1 } })
    let finishSave!: (value: unknown) => void
    http.put.mockReturnValueOnce(
      new Promise((resolve) => {
        finishSave = resolve
      })
    )
    const wrapper = mount(SubtaskList, {
      props: { fields: [description] },
      global: {
        plugins: [create({ components: [...NAIVE_UI_COMPONENTS, ...NAIVE_UI_FEATURE_COMPONENTS] })]
      }
    })
    await flushPromises()
    const selector = wrapper.findAllComponents(NSelect).find((select) => select.props('multiple'))!
    selector.vm.$emit('update:value', ['description'])
    await flushPromises()
    const save = wrapper.findAll('button').find((button) => button.text() === 'Save')!

    await save.trigger('click')

    expect(save.attributes('disabled')).toBeDefined()
    expect(http.put).toHaveBeenCalledWith('integrations/jira/subtasks/saved-lists/', {
      lists: [{ ...list, fields: [description] }],
      version: 1
    })
    selector.vm.$emit('update:value', [])
    await flushPromises()
    finishSave({ data: { lists: [{ ...list, fields: [description] }], version: 2 } })
    await flushPromises()

    expect(selector.props('value')).toEqual([])
    expect(save.attributes('disabled')).toBeUndefined()
    http.put.mockResolvedValueOnce({ data: { lists: [list], version: 3 } })
    await save.trigger('click')
    await flushPromises()
    expect(http.put).toHaveBeenLastCalledWith('integrations/jira/subtasks/saved-lists/', {
      lists: [list],
      version: 2
    })
    expect(save.attributes('disabled')).toBeDefined()
  })
})
