import { defineStore } from 'pinia'
import { apiClient as axios } from '@/shared/api/http'
import { sleep } from '@/shared/utils/general'
import { errorText } from '@/shared/api/errorLanguage'
import { readWithRetry } from '@/shared/api/readWithRetry'

export type ReleaseNoteItem = {
  id: number
  heading: string
  body_md: string
  item_type: 'feature' | 'fix' | 'breaking' | 'info' | 'security'
  order: number
}

export type ReleaseNote = {
  id: number
  version: string
  title: string
  requires_ack: boolean
  published_at?: string
  items: ReleaseNoteItem[]
}

const RELEASE_SEEN_BATCH_SIZE = 1000

function readPending() {
  return readWithRetry((signal) =>
    axios.get<{ latest: ReleaseNote; mark_seen_ids: number[] }>('releases/release-notes/unseen', {
      signal
    })
  )
}

export const useReleaseNotesStore = defineStore('releaseNotes', {
  state: () => ({
    loading: false as boolean,
    current: null as ReleaseNote | null,
    unseen_ids: [] as Array<number>,
    show: false as boolean,
    problem: '' as string,
    _scope: Symbol('release notes session'),
    _checkedThisSession: false as boolean // UI guard
  }),

  actions: {
    async history(page: number, version: string, type: string | null) {
      const response = await axios.get<{ count: number; results: ReleaseNote[] }>(
        'releases/release-notes/history',
        { params: { page, version, type } }
      )
      return response.data
    },
    async checkUnseen() {
      if (this._checkedThisSession || this.loading) return
      const scope = this._scope
      this.loading = true
      this.problem = ''
      try {
        const res = await readPending()
        if (scope !== this._scope) return
        this._checkedThisSession = true

        if (!res.data) {
          this.current = null
          this.unseen_ids = []
          this.show = false
          return
        }

        this.current = res.data.latest
        this.unseen_ids = res.data.mark_seen_ids
        this.show = res.data.latest.requires_ack

        for (let offset = 0; offset < this.unseen_ids.length; offset += RELEASE_SEEN_BATCH_SIZE) {
          if (scope !== this._scope) return
          await axios.post('releases/release-notes/bulk-seen', {
            ids: this.unseen_ids.slice(offset, offset + RELEASE_SEEN_BATCH_SIZE)
          })
        }
      } catch (err) {
        if (scope !== this._scope || (err instanceof Error && err.name === 'AbortError')) return
        this._checkedThisSession = false
        this.problem = errorText(
          'Could not check the latest release notes. Check your connection.',
          'Sürüm notları kontrol edilemedi. Bağlantınızı kontrol edin.'
        )
      } finally {
        if (scope === this._scope) this.loading = false
      }
    },

    async acknowledge() {
      if (!this.current || this.loading) return
      const id = this.current.id
      const scope = this._scope
      this.loading = true
      this.problem = ''
      try {
        await axios.post(`releases/release-notes/${id}/ack`)
      } catch (error) {
        if (scope !== this._scope || this.current?.id !== id) return
        // A response can be lost after the server recorded acknowledgement.
        // Read the pending note without resending the acknowledgement.
        try {
          const response = await readPending()
          if (scope !== this._scope || this.current?.id !== id) return
          if (
            response.status === 204 ||
            (response.data?.latest && response.data.latest.id !== id)
          ) {
            this.show = false
            this.current = null
            this.unseen_ids = []
            this._checkedThisSession = response.status === 204
          }
        } catch {
          // Leave the pending note in place when the status cannot be confirmed.
        }
        if (scope === this._scope && this.current?.id === id) {
          this.problem = errorText(
            'We could not confirm your acknowledgement. Check your connection and try again.',
            'Onayınız doğrulanamadı. Bağlantınızı kontrol edip tekrar deneyin.'
          )
          throw error
        }
      } finally {
        if (scope === this._scope) this.loading = false
      }

      if (scope !== this._scope || (this.current && this.current.id !== id)) return
      if (!this.current && this._checkedThisSession) return
      this.show = false
      this.current = null
      this.unseen_ids = []
      this._checkedThisSession = false
      await this.checkUnseen()
    },

    async closeIfAllowed() {
      if (this.current && !this.current.requires_ack) {
        const closing = this.current
        this.show = false
        await sleep(1000)
        if (this.current === closing && !this.show) this.current = null
      }
    }
  }
})
