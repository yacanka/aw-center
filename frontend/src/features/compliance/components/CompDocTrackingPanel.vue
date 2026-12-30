<script setup lang="ts">
import { computed, ref } from 'vue'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import { errorText } from '@/shared/api/errorLanguage'
import { useConnectionPrompt } from '@/features/integrations/composables/useConnectionPrompt'
import type { IssueProvider } from '../api/issueLookup'
import { fetchFollowing, setFollowing } from '../api/compdocFollows'
import { useFollowMonitor } from '../composables/useFollowMonitor'
import { useDocumentPanel } from '../composables/useDocumentPanel'
import type { ICompDoc } from '../models/compdocs'

const props = defineProps<{
  show: boolean
  document: ICompDoc
  project: string
  issueProviders: IssueProvider[]
}>()

const t = useInterfaceText()
const monitor = useFollowMonitor()
const warning = computed(() => monitor?.status(props.project, props.issueProviders))
const connect = useConnectionPrompt()
const connecting = ref(false)
async function reconnect(provider: IssueProvider) {
  if (connecting.value || !monitor || !props.show || !props.issueProviders.includes(provider))
    return
  connecting.value = true
  try {
    if (await connect(provider)) await monitor.refresh()
  } finally {
    connecting.value = false
  }
}
const following = ref<boolean | null>(null)
const error = ref<ErrorFeedback>('')
const { busy, reload, run } = useDocumentPanel(props, {
  reset() {
    following.value = null
    error.value = ''
  },
  async load({ project, documentId, isCurrent }) {
    error.value = ''
    const value = await fetchFollowing(project, documentId)
    if (isCurrent()) following.value = value
  },
  onError(cause) {
    error.value = formatApiErrorFeedback(cause)
  }
})

function toggle() {
  if (following.value === null) return
  const next = !following.value
  return run(async ({ project, documentId, isCurrent }) => {
    error.value = ''
    await setFollowing(project, documentId, next)
    void monitor?.refresh()
    if (isCurrent()) following.value = next
  })
}
</script>

<template>
  <section class="workspace-section">
    <n-space vertical>
      <n-alert v-if="error" type="error">
        <ErrorMessage :message="error" />
        <n-button v-if="following === null" size="small" :loading="busy" @click="reload">{{
          t('Retry')
        }}</n-button>
      </n-alert>
      <n-spin :show="busy && following === null && !error">
        <n-card size="small">
          <n-flex align="center" justify="space-between">
            <n-text strong>{{ t('Personal alerts') }}</n-text>
            <n-button
              v-if="following !== null"
              :type="following ? 'default' : 'primary'"
              :loading="busy"
              :disabled="busy"
              @click="toggle"
            >
              {{ following ? t('Unfollow') : t('Follow') }}
            </n-button>
          </n-flex>
          <p>
            {{
              t(
                issueProviders.length
                  ? 'Follow this document to see revision differences and late deliveries in the Action Center.'
                  : 'Follow this document to see late deliveries in the Action Center.'
              )
            }}
          </p>
          <n-text v-if="issueProviders.length" depth="3">{{
            t(
              'AW Center checks the document and cover every 30 minutes while the app is open, using the revision sources available in this project.'
            )
          }}</n-text>
        </n-card>
      </n-spin>
      <n-alert v-if="following && warning?.unavailable" type="warning">
        {{
          t(
            'Some revision checks could not finish. Check your connections or try again from the document table.'
          )
        }}
        <n-button
          v-for="provider in warning.disconnectedProviders"
          :key="provider"
          :disabled="connecting"
          @click="reconnect(provider)"
        >
          {{ errorText('Reconnect', 'Bağlantıyı yenile') }} ·
          {{ provider === 'docproof' ? 'DocProof' : 'Teamcenter' }}
        </n-button>
      </n-alert>
    </n-space>
  </section>
</template>
