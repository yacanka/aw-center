<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useThemeVars } from 'naive-ui'
import { Certificate24Filled } from '@vicons/fluent'
import type { CertificationCard } from '../models/certificationProjects'
import CertificationArtwork from './CertificationArtwork.vue'

const props = withDefaults(
  defineProps<{
    cards: CertificationCard[]
    routeName: string
    loading?: boolean
    error?: string | null
    emptyDescription?: string
  }>(),
  { emptyDescription: 'Erişebileceğiniz proje bulunmuyor.' }
)
defineEmits<{ retry: [] }>()

const router = useRouter()
const theme = useThemeVars()
const openFamily = ref('')
const selected = computed(() => props.cards.find((card) => card.key === openFamily.value))
const certifiedCards = computed(
  () =>
    new Set(
      props.cards
        .filter((card) => card.members.every((item) => item.has_tc_certificate === true))
        .map((card) => card.key)
    )
)
const destination = (project: string) => ({ name: props.routeName, params: { project } })

function choose(card: CertificationCard) {
  if (card.members.length === 1) {
    void router.push(destination(card.members[0].slug))
  } else {
    openFamily.value = card.key
  }
}
</script>

<template>
  <section class="certification">
    <h1>Certification Dashboard</h1>
    <n-spin v-if="loading" />
    <n-alert v-else-if="error" type="error">
      {{ error }} <n-button @click="$emit('retry')">Tekrar dene</n-button>
    </n-alert>
    <n-empty v-else-if="!cards.length" class="empty" :description="emptyDescription">
      <template #extra><slot name="empty-actions" /></template>
    </n-empty>
    <div v-else class="project-grid">
      <n-button
        v-for="card in cards"
        :key="card.key"
        class="project-card"
        :class="{ 'project-card--certified': certifiedCards.has(card.key) }"
        text
        block
        :aria-haspopup="card.members.length > 1 ? 'dialog' : undefined"
        :aria-description="
          certifiedCards.has(card.key)
            ? card.members.length === 1
              ? 'TC sertifikalı proje'
              : 'Tüm projeler TC sertifikalı'
            : undefined
        "
        @click="choose(card)"
      >
        <span class="project-artwork">
          <CertificationArtwork :family="card.key" />
          <span v-if="certifiedCards.has(card.key)" class="certificate-seal" aria-hidden="true">
            <Certificate24Filled />
            TC Sertifikası
          </span>
        </span>
        <span class="project-label">{{ card.label }}</span>
      </n-button>
    </div>
  </section>
  <n-modal
    :show="!!selected"
    preset="card"
    :title="selected?.label"
    :aria-label="selected?.label"
    class="project-picker"
    @update:show="
      (show: boolean) => {
        if (!show) openFamily = ''
      }
    "
  >
    <n-flex vertical>
      <router-link
        v-for="item in selected?.members"
        :key="item.slug"
        custom
        :to="destination(item.slug)"
        v-slot="{ href, navigate }"
      >
        <n-button
          tag="a"
          :href="href"
          :type="item.has_tc_certificate ? 'warning' : 'default'"
          :secondary="item.has_tc_certificate === true"
          :aria-description="item.has_tc_certificate ? 'TC sertifikalı proje' : undefined"
          class="project-option"
          @click="navigate"
        >
          <span class="project-option-name">{{ item.name }}</span>
          <span v-if="item.has_tc_certificate" class="project-option-seal" aria-hidden="true">
            <Certificate24Filled />
            TC Sertifikası
          </span>
        </n-button>
      </router-link>
    </n-flex>
  </n-modal>
</template>

<style scoped>
.certification {
  padding: clamp(12px, 3.5vw, 48px);
  border-radius: v-bind('theme.borderRadius');
  container-type: inline-size;
  --board-surface: color-mix(
    in srgb,
    light-dark(v-bind('theme.invertedColor'), v-bind('theme.cardColor')) 85%,
    v-bind('theme.infoColor')
  );
  --board-text: light-dark(v-bind('theme.baseColor'), v-bind('theme.textColorBase'));
  --board-shadow: color-mix(in srgb, var(--board-surface) 50%, transparent);
  --frame-border: color-mix(in srgb, var(--board-text) 76%, var(--board-surface));
  background:
    linear-gradient(180deg, var(--board-shadow), var(--board-surface)),
    center top / cover url('../assets/mountain-sky.webp') var(--board-surface);
}
h1,
.project-label {
  color: var(--board-text);
  background: var(--board-surface);
}
h1 {
  margin: 0 0 clamp(18px, 3.3cqw, 46px);
  padding: 0.55em 0.7em;
  border: 2px solid currentColor;
  border-radius: 0.5em;
  text-align: center;
  text-transform: uppercase;
  font-size: clamp(1.25rem, 3.5cqw, 2.75rem);
  line-height: 1.15;
}
.project-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: clamp(14px, 2.7cqw, 36px);
}
.project-card {
  align-self: start;
  border-radius: 12px;
  white-space: normal;
}
.project-card :deep(.n-button__content) {
  flex-direction: column;
  width: 100%;
  gap: clamp(6px, 1.2cqw, 12px);
}
.project-card:focus-visible {
  outline: 3px solid var(--board-text);
  outline-offset: 2px;
  box-shadow: 0 0 0 2px var(--board-surface);
}
.project-label {
  max-width: 100%;
  padding: 0.28em 0.65em;
  border-radius: 0.3em;
  font-size: clamp(0.875rem, 1.65cqw, 1.375rem);
  font-weight: 700;
  line-height: 1.2;
  overflow-wrap: anywhere;
}
.project-card:is(:hover, :focus-visible) {
  --frame-border: var(--board-text);
}
.project-card:is(:hover, :focus-visible) .project-label {
  text-decoration: underline;
}
.project-artwork {
  position: relative;
  display: block;
  width: 100%;
}
.project-card--certified,
.project-card--certified:is(:hover, :focus-visible) {
  --frame-border: v-bind('theme.warningColor');
}
.certificate-seal {
  position: absolute;
  inset-block-start: 8%;
  inset-inline-end: 8%;
  display: inline-flex;
  align-items: center;
  column-gap: 0.35em;
  padding: 0.35em 0.65em;
  overflow: hidden;
  border: 1px solid v-bind('theme.warningColor');
  border-radius: 999px;
  background: linear-gradient(
    140deg,
    color-mix(in srgb, v-bind('theme.cardColor') 86%, v-bind('theme.warningColor')),
    v-bind('theme.cardColor') 70%
  );
  box-shadow:
    inset 0 0 0 1px v-bind('theme.cardColor'),
    0 4px 12px color-mix(in srgb, v-bind('theme.warningColor') 35%, var(--board-shadow));
  color: v-bind('theme.textColor1');
  font-size: clamp(0.625rem, 1.2cqw, 0.875rem);
  font-weight: 700;
  line-height: 1.2;
  white-space: nowrap;
}
.certificate-seal > svg,
.project-option-seal > svg {
  flex: none;
  width: 1.3em;
  height: 1.3em;
  color: v-bind('theme.warningColor');
}
.certificate-seal::after {
  position: absolute;
  inset: 0;
  content: '';
  background: linear-gradient(
    110deg,
    transparent 25%,
    color-mix(in srgb, v-bind('theme.warningColor') 22%, transparent) 50%,
    transparent 75%
  );
  transform: translateX(-100%);
}
@media (prefers-reduced-motion: no-preference) {
  .project-card--certified:is(:hover, :focus-visible) .certificate-seal::after {
    transform: translateX(100%);
    transition: transform 650ms ease-out;
  }
}
.project-option {
  height: auto;
  min-height: 44px;
  padding-block: 0.45em;
}
.project-option :deep(.n-button__content) {
  flex-wrap: wrap;
  gap: 0.35em 0.75em;
  white-space: normal;
}
.project-option-name {
  overflow-wrap: anywhere;
}
.project-option-seal {
  display: inline-flex;
  align-items: center;
  gap: 0.3em;
  color: v-bind('theme.textColor2');
  font-size: v-bind('theme.fontSizeSmall');
}
.empty {
  background: v-bind('theme.cardColor');
  padding: 24px;
}
:global(.project-picker) {
  width: min(26rem, calc(100vw - 32px));
}
@container (max-width: 650px) {
  .project-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@container (max-width: 270px) {
  .project-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
