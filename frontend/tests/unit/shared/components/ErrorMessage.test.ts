// @vitest-environment jsdom
import { mount } from '@vue/test-utils'
import { expect, it } from 'vitest'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'

it('keeps diagnostics collapsed and actions disabled during recovery', async () => {
  const alert = mount(RecoveryAlert, {
    props: {
      message: 'Message',
      code: 'JOB_TIMEOUT',
      actionLabel: 'Retry',
      secondaryLabel: 'Open job'
    }
  })
  expect(alert.get('[role="alert"]').text()).not.toContain('JOB_TIMEOUT')
  const details = alert.get('button[aria-expanded="false"]')
  await details.trigger('click')
  expect(details.attributes('aria-expanded')).toBe('true')
  expect(alert.text()).toContain('JOB_TIMEOUT')
  const [primary, secondary] = alert.findAll('button')
  await primary.trigger('click')
  await secondary.trigger('click')
  await alert.setProps({ busy: true, code: 'UNSAFE: secret', message: 'Another problem' })
  await primary.trigger('click')
  await secondary.trigger('click')
  expect(alert.emitted('action')).toHaveLength(1)
  expect(alert.emitted('secondary')).toHaveLength(1)
  expect(alert.find('[aria-expanded]').exists()).toBe(false)
  expect(alert.text()).not.toContain('secret')
  alert.unmount()
})

it('keeps help local to the failure, even when two messages have the same text', async () => {
  const detail = 'Could not save.'
  const first = mount(ErrorMessage, { props: { message: { detail, hint: 'Reload the page.' } } })
  const second = mount(ErrorMessage, { props: { message: { detail, hint: 'Choose a project.' } } })
  expect(first.text()).toBe('Could not save. Reload the page.')
  expect(second.text()).toBe('Could not save. Choose a project.')
  expect(first.find('button').exists()).toBe(false)
  await first.setProps({ message: { detail: 'Could not save', hint: 'Check the selected file.' } })
  expect(first.text()).toBe('Could not save. Check the selected file.')
  await first.setProps({ message: { detail, hint: detail } })
  expect(first.text()).toBe(detail)
  await first.setProps({ message: 'Network unavailable.' })
  expect(first.text()).toBe('Network unavailable.')
  expect(first.find('button').exists()).toBe(false)
  first.unmount()
  second.unmount()
})

it('renders the detail and the recovery step as text', async () => {
  const message = { detail: '<b>Error</b>', hint: '<img src=x>' }
  const wrapper = mount(ErrorMessage, { props: { message } })
  expect(wrapper.text()).toContain(message.detail)
  expect(wrapper.text()).not.toContain('Next step')
  expect(wrapper.text()).toContain(message.hint)
  expect(wrapper.find('b, img').exists()).toBe(false)
  wrapper.unmount()
})
