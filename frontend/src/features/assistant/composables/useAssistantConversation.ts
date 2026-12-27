import { useConnectionPrompt } from '@/features/integrations/composables/useConnectionPrompt'
import { computed, nextTick, ref, useTemplateRef, watch } from 'vue'
import type { InputInst } from 'naive-ui'
import { useRoute } from 'vue-router'
import { assistantCharacterCount } from '../api/assistant'
import { useAssistantStore } from '../stores/assistant'

/** The drawer and home share a session conversation, but own their input and scroll position. */
export function useAssistantConversation(
  shouldRefocus = () => document.activeElement === document.body
) {
  const store = useAssistantStore()
  const promptConnection = useConnectionPrompt()
  const route = useRoute()
  const input = ref<InputInst | null>(null)
  const conversation = useTemplateRef<HTMLElement>('conversation')
  const draft = ref('')
  const newReply = ref(false)
  const configured = computed(() => store.catalog?.status === 'configured')
  const characterCount = computed(() => assistantCharacterCount(draft.value))
  const tooLong = computed(() => characterCount.value > 4000)
  const canSend = computed(
    () => configured.value && !store.pending && Boolean(draft.value.trim()) && !tooLong.value
  )
  let following = true

  function trackScroll() {
    const el = conversation.value
    if (!el) return
    following = el.scrollHeight - el.clientHeight - el.scrollTop < 32
    if (following) newReply.value = false
  }

  function scrollToLatest() {
    const el = conversation.value
    if (el) el.scrollTop = el.scrollHeight
    following = true
    newReply.value = false
  }

  watch(
    () => [store.messages.length, store.pending],
    async () => {
      await nextTick()
      if (following || !store.messages.length) scrollToLatest()
      else if (!store.pending && store.messages.at(-1)?.role === 'assistant') newReply.value = true
    }
  )

  async function newConversation() {
    store.resetConversation()
    draft.value = ''
    await nextTick()
    input.value?.focus()
  }

  async function submit() {
    if (!canSend.value) return
    const message = draft.value
    draft.value = ''
    scrollToLatest()
    const accepted = await store.send(message, route.path)
    if (!accepted && !draft.value) draft.value = message
    if (store.catalog?.status === 'disconnected') await promptConnection('ai-chat')
    if (shouldRefocus() && following && !store.pending && configured.value) {
      await nextTick()
      input.value?.focus()
    }
  }

  function onKeydown(event: KeyboardEvent) {
    if (event.key !== 'Enter' || event.shiftKey || event.isComposing) return
    event.preventDefault()
    void submit()
  }

  return {
    store,
    input,
    draft,
    newReply,
    configured,
    characterCount,
    tooLong,
    canSend,
    trackScroll,
    scrollToLatest,
    newConversation,
    submit,
    onKeydown
  }
}
