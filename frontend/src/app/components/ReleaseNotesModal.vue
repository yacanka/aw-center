<template>
  <RecoveryAlert
    v-if="store.problem && !store.show"
    :message="store.problem"
    :action-label="t('Retry')"
    :busy="store.loading"
    @action="store.checkUnseen()"
  />
  <n-modal
    v-model:show="store.show"
    preset="card"
    :title="store.current ? `AW Center (v${store.current.version}) Release Notes` : 'Update'"
    :closable="store.current ? !store.current.requires_ack : true"
    :mask-closable="store.current ? !store.current.requires_ack : true"
    :close-on-esc="store.current ? !store.current.requires_ack : true"
    class="app-modal app-modal--large"
    @close="store.closeIfAllowed"
  >
    <n-carousel
      v-if="store.current"
      direction="horizontal"
      dot-type="line"
      dot-placement="bottom"
      draggable
      autoplay
      style="margin-bottom: -24px"
    >
      <n-carousel-item v-for="item in store.current.items">
        <n-h2>
          {{ item.heading }}
          <n-tag
            size="tiny"
            style="margin-left: 8px'; justify-content: center;"
            :type="tagType(item.item_type)"
          >
            {{ item.item_type }}
          </n-tag>
        </n-h2>
        <n-divider style="margin: -16px 0 0 0" />
        <div
          class="release-body"
          style="margin-bottom: 60px"
          v-html="md.render(item.body_md)"
        ></div>
      </n-carousel-item>
    </n-carousel>

    <RecoveryAlert v-if="store.problem" :message="store.problem" />
    <div style="display: flex; justify-content: flex-end; gap: 8px; margin-top: 8px">
      <n-button
        v-if="store.current?.requires_ack"
        type="primary"
        :loading="store.loading"
        @click="onAck"
      >
        {{
          store.problem
            ? errorText('Retry acknowledgement', 'Onayı tekrar gönder')
            : errorText("I've read", 'Okudum')
        }}
      </n-button>
    </div>
  </n-modal>
</template>

<script setup lang="ts">
import { h, watch } from 'vue'
import { NButton } from 'naive-ui'
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import { errorText } from '@/shared/api/errorLanguage'
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import { useReleaseNotesStore } from '@/app/stores/releaseNotes'
import MarkdownIt from 'markdown-it'

const store = useReleaseNotesStore()

const t = useInterfaceText()
watch(
  () => store.current,
  (note, _, cleanup) => {
    if (!note || note.requires_ack || store.show) return
    const notice = window.$notification.info({
      title: 'AW Center v' + note.version,
      content: note.title,
      duration: 8000,
      action: () =>
        h(
          NButton,
          {
            text: true,
            type: 'primary',
            onClick: () => {
              if (store.current?.id === note.id) store.show = true
              notice.destroy()
            }
          },
          () => t('View details')
        )
    })
    cleanup(() => notice.destroy())
  },
  { immediate: true }
)

const md = new MarkdownIt({
  html: false,
  linkify: true,
  breaks: true
})

function tagType(noteType: string) {
  if (noteType === 'breaking') return 'error'
  if (noteType === 'feature') return 'success'
  if (noteType === 'fix') return 'warning'
  return 'default'
}

async function onAck() {
  try {
    await store.acknowledge()
  } catch (error) {
    if (!store.problem) throw error
  }
}
</script>

<style scoped>
.release-body :deep(h1),
.release-body :deep(h2),
.release-body :deep(h3) {
  margin: 8px 0;
}

.release-body :deep(p) {
  margin: 6px 0;
  line-height: 1.5;
}

.release-body :deep(ul) {
  padding-left: 18px;
}
</style>
