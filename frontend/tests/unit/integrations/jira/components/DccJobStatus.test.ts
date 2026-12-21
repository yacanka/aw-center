// @vitest-environment jsdom
import { mount } from '@vue/test-utils'
import { NAlert, NButton, NCard, NFlex, NProgress, NSpace, NTag, NText } from 'naive-ui'
import { expect, it } from 'vitest'
import DccJobStatus from '@/features/integrations/jira/components/DccJobStatus.vue'
import type { Job } from '@/features/jobs/api/jobs'

it('keeps preview separate and forwards only the available DCC job actions', async () => {
  const job = {
    title: 'Document',
    status: 'awaiting_confirmation',
    attempt: 1,
    max_attempts: 3,
    progress: 0,
    can_cancel: true
  } as Job
  const wrapper = mount(DccJobStatus, {
    props: { job, cancelling: false, downloading: false },
    global: { components: { NAlert, NButton, NCard, NFlex, NProgress, NSpace, NTag, NText } }
  })
  const buttons = () => wrapper.findAll('button').map((button) => button.text())
  expect(wrapper.text()).toBe('')

  await wrapper.setProps({ job: { ...job, status: 'running', progress: 45 } })
  expect(wrapper.getComponent(NProgress).props('percentage')).toBe(45)
  expect(buttons()).toEqual(['Show in Job Center', 'Cancel'])
  for (const button of wrapper.findAll('button')) await button.trigger('click')
  expect(wrapper.emitted('open')).toEqual([[]])
  expect(wrapper.emitted('cancel')).toEqual([[]])

  await wrapper.setProps({
    job: { ...job, status: 'succeeded', can_cancel: false, download_url: '/api/jobs/1/download/' }
  })
  expect(buttons()).toEqual(['Show in Job Center', 'Download DOCX'])
  await wrapper.findAll('button')[1].trigger('click')
  expect(wrapper.emitted('download')).toEqual([[]])
  wrapper.unmount()
})
