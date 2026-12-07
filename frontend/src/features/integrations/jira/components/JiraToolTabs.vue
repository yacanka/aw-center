<script setup lang="ts">
import { onMounted, useId, watch } from 'vue'

const props = defineProps<{
  label: string
  tabs: readonly { name: string; label: string }[]
}>()
const active = defineModel<string>({ required: true })
const id = useId()
let keyboardTarget: string | undefined

onMounted(() => {
  document.getElementById(`${id}-tab-${active.value}`)?.scrollIntoView({
    block: 'nearest',
    inline: 'nearest',
    behavior: 'instant'
  })
})

watch(
  active,
  (name) => {
    if (name === keyboardTarget) document.getElementById(`${id}-tab-${name}`)?.focus()
    keyboardTarget = undefined
  },
  { flush: 'post' }
)

function navigate(event: KeyboardEvent, index: number) {
  let next = index
  const end = props.tabs.length - 1
  switch (event.key) {
    case 'Home':
      next = 0
      break
    case 'End':
      next = end
      break
    case 'ArrowLeft':
      next = index === 0 ? end : index - 1
      break
    case 'ArrowRight':
      next = index === end ? 0 : index + 1
      break
    case 'Enter':
    case ' ':
      break
    default:
      return
  }
  event.preventDefault()
  const { name } = props.tabs[next]
  if (name === active.value) return
  keyboardTarget = name
  active.value = name
}
</script>

<template>
  <n-tabs v-model:value="active" type="line" role="tablist" :aria-label="label">
    <n-tab
      v-for="(tab, index) in tabs"
      :id="`${id}-tab-${tab.name}`"
      :key="tab.name"
      :name="tab.name"
      role="tab"
      :aria-controls="`${id}-panel-${tab.name}`"
      :aria-selected="active === tab.name"
      :tabindex="active === tab.name ? 0 : -1"
      @keydown="navigate($event, index)"
    >
      {{ tab.label }}
    </n-tab>
  </n-tabs>
  <section
    v-for="tab in tabs"
    v-show="active === tab.name"
    :id="`${id}-panel-${tab.name}`"
    :key="tab.name"
    role="tabpanel"
    :aria-labelledby="`${id}-tab-${tab.name}`"
    class="jira-tool-panel"
  >
    <slot v-if="active === tab.name" :name="tab.name" />
  </section>
</template>

<style scoped>
.jira-tool-panel {
  min-width: 0;
  padding-block-start: 16px;
}

:deep([role='tab']:focus-visible) {
  outline: 2px solid currentColor;
  outline-offset: -2px;
}
</style>
