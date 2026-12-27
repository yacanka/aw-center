import { defineStore } from 'pinia'
import { apiClient as axios } from '@/shared/api/http'
import { sleep } from '@/shared/utils/general'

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

export const useReleaseNotesStore = defineStore('releaseNotes', {
  state: () => ({
    loading: false as boolean,
    current: null as ReleaseNote | null,
    unseen_ids: [] as Array<number>,
    show: false as boolean,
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

      this.loading = true
      try {
        const read = () =>
          axios.get<{ latest: ReleaseNote; mark_seen_ids: number[] }>(
            'releases/release-notes/unseen'
          )
        const res = await read().catch(async (error) => {
          if (error?.response?.status && error.response.status < 500) throw error
          await sleep(500)
          return read()
        })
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
          await axios.post('releases/release-notes/bulk-seen', {
            ids: this.unseen_ids.slice(offset, offset + RELEASE_SEEN_BATCH_SIZE)
          })
        }
      } catch (err: any) {
        const status = err?.response?.status
        if (status === 204) {
          this.current = null
          this.show = false
          return
        }
        console.error('checkUnseen failed:', err)
      } finally {
        this.loading = false
      }
    },

    async acknowledge() {
      if (!this.current || this.loading) return
      this.loading = true
      try {
        await axios.post(`releases/release-notes/${this.current.id}/ack`)
      } finally {
        this.loading = false
      }

      this.show = false
      this.current = null
      this.unseen_ids = []
      this._checkedThisSession = false
      await this.checkUnseen()
    },

    async closeIfAllowed() {
      if (this.current && !this.current.requires_ack) {
        this.show = false
        await sleep(1000)
        this.current = null
      }
    }
  }
})
