<script setup lang="ts">
import { Document24Regular } from '@vicons/fluent'
import aksungur from '../assets/aircraft/aksungur.webp'
import bkm from '../assets/aircraft/bkm.webp'
import gokbey from '../assets/aircraft/gokbey.webp'
import kaan from '../assets/aircraft/kaan.webp'
import hurkus from '../assets/aircraft/hurkus.webp'
import hurjet from '../assets/aircraft/hurjet.webp'
import stc1 from '../assets/aircraft/stc1.webp'
import stc2 from '../assets/aircraft/stc2.webp'
import ozgur from '../assets/aircraft/ozgur.webp'

defineProps<{ family: string }>()

const aircraft = new Map([
  ['aksungur', aksungur],
  ['bkm', bkm],
  ['gokbey', gokbey],
  ['kaan', kaan],
  ['hurkus', hurkus],
  ['hurjet', hurjet],
  ['stc1', stc1],
  ['stc2', stc2],
  ['ozgur', ozgur]
])
</script>

<template>
  <span class="artwork" aria-hidden="true">
    <img
      v-if="aircraft.has(family)"
      :src="aircraft.get(family)"
      :class="{ 'artwork-photo': family === 'bkm' }"
      alt=""
      decoding="async"
    />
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

.artwork .artwork-photo {
  padding: 0;
  object-fit: cover;
  filter: none;
}

@container (min-width: 651px) {
  .artwork {
    aspect-ratio: 2.1;
  }
}
</style>
