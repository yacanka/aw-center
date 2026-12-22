<script setup lang="ts">
import { Document24Regular } from '@vicons/fluent'
import { computed, ref, watch } from 'vue'
import { bundledArtwork } from '../models/projectArtwork'

const props = defineProps<{
  artwork?: string
  project: string
  loadArtwork: (project: string, signal: AbortSignal) => Promise<Blob>
}>()
const custom = ref('')
const source = computed(() => bundledArtwork(props.artwork || '') || custom.value)
watch(
  () => [props.artwork, props.project],
  async (_, __, onCleanup) => {
    custom.value = ''
    if (!props.artwork?.startsWith('img-') || bundledArtwork(props.artwork)) return
    const controller = new AbortController()
    let url = ''
    onCleanup(() => {
      controller.abort()
      if (url) URL.revokeObjectURL(url)
    })
    try {
      const blob = await props.loadArtwork(props.project, controller.signal)
      if (!controller.signal.aborted && blob.type === 'image/webp') {
        url = URL.createObjectURL(blob)
        custom.value = url
      }
    } catch {
      // An older offline export may have no matching image. Keep the document icon.
      if (!controller.signal.aborted) custom.value = ''
    }
  },
  { immediate: true }
)
</script>

<template>
  <span class="artwork" aria-hidden="true">
    <img v-if="source" :src="source" @error="custom = ''" alt="" decoding="async" />
    <n-icon v-else size="clamp(1.75rem, 4cqw, 2.75rem)"><Document24Regular /></n-icon>
  </span>
</template>

<style scoped>
.artwork {
  position: relative;
  display: grid;
  place-items: center;
  aspect-ratio: 1.9;
  background: radial-gradient(ellipse at 50% 0%, var(--artwork-glow), var(--artwork-surface) 82%);
}

.artwork img {
  position: absolute;
  inset: 0;
  box-sizing: border-box;
  width: 100%;
  height: 100%;
  padding-block: 4%;
  padding-inline: 6% max(6%, var(--artwork-clearance, 0px));
  object-fit: contain;
  filter: drop-shadow(0 4px 5px var(--artwork-shadow));
}

@container (min-width: 651px) {
  .artwork {
    aspect-ratio: 2.1;
  }
}
</style>
