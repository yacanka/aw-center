// @vitest-environment jsdom
import { flushPromises } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'

vi.mock('mermaid', () => ({
  default: {
    initialize: vi.fn(),
    render: async () => ({ svg: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 10"/>' })
  }
}))

it('replies to a stale export with the original revision, request and channel', async () => {
  const origin = 'https://aw.example'
  const channel = 'renderer'
  const script = document.createElement('script')
  Object.assign(script.dataset, { channel, parentOrigin: origin })
  document.body.innerHTML = '<div id="viewport"><div id="diagram"></div></div><div id="host"></div>'
  vi.spyOn(document, 'currentScript', 'get').mockReturnValue(script)
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe() {}
    }
  )
  const send = vi.spyOn(window.parent, 'postMessage').mockImplementation(() => {})
  const dispatch = (command: object) =>
    window.dispatchEvent(
      new MessageEvent('message', {
        origin,
        source: window.parent,
        data: { channel, ...command }
      })
    )
  try {
    await import('@/features/mermaid/renderer/entry')
    dispatch({ type: 'render', revision: 4, theme: 'studio', code: 'graph LR' })
    await flushPromises()
    expect(send).toHaveBeenCalledWith(
      expect.objectContaining({ type: 'rendered', revision: 4 }),
      origin,
      []
    )
    send.mockClear()
    dispatch({
      type: 'export',
      revision: 3,
      requestId: 'earlier',
      format: 'svg',
      factor: 1,
      transparent: true
    })
    await flushPromises()
    expect(send).toHaveBeenCalledExactlyOnceWith(
      {
        type: 'export-error',
        revision: 3,
        requestId: 'earlier',
        channel,
        message: 'Önce güncel kodu başarıyla çizin.'
      },
      origin,
      []
    )
  } finally {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
    document.body.replaceChildren()
  }
})
