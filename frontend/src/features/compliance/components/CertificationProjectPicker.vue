<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useThemeVars } from 'naive-ui'
import { Certificate24Filled, ChevronRight20Regular } from '@vicons/fluent'
import type { CertificationCard } from '../models/certificationProjects'
import CertificationArtwork from './CertificationArtwork.vue'
import CertificationCertificatePreview from './CertificationCertificatePreview.vue'

const props = withDefaults(
  defineProps<{
    cards: CertificationCard[]
    routeName: string
    loadCertificate: (project: string, signal: AbortSignal) => Promise<Blob>
    loading?: boolean
    error?: string | null
    emptyDescription?: string
  }>(),
  { emptyDescription: 'Erişebileceğiniz proje bulunmuyor.' }
)
defineEmits<{ refresh: [] }>()

const router = useRouter()
const theme = useThemeVars()
const openFamily = ref('')
const previewProject = ref<string>()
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
    <n-flex v-if="!error" justify="end" class="picker-actions">
      <n-button
        class="picker-refresh"
        :loading="loading"
        :disabled="loading"
        @click="$emit('refresh')"
      >
        Yenile
      </n-button>
    </n-flex>
    <n-spin v-if="loading" />
    <n-alert v-else-if="error" type="error">
      {{ error }} <n-button @click="$emit('refresh')">Tekrar dene</n-button>
    </n-alert>
    <n-empty v-else-if="!cards.length" class="empty" :description="emptyDescription" />
    <div v-else class="project-grid">
      <div v-for="card in cards" :key="card.key" class="project-card-shell">
        <n-button
          class="project-card"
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
          </span>
          <span class="project-label">{{ card.label }}</span>
        </n-button>
        <n-button
          v-if="card.members.length === 1 && certifiedCards.has(card.key)"
          text
          class="certificate-preview-trigger"
          aria-haspopup="dialog"
          :aria-label="`Tip sertifikasını önizle: ${card.members[0].name}`"
          @click="previewProject = card.members[0].slug"
        >
          <span class="certificate-seal" aria-hidden="true">
            <Certificate24Filled />
          </span>
        </n-button>
      </div>
    </div>
  </section>
  <n-modal
    :show="!!selected"
    :close-on-esc="!previewProject"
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
    <div class="project-options">
      <router-link
        v-for="item in selected?.members"
        :key="item.slug"
        custom
        :to="destination(item.slug)"
        v-slot="{ href, navigate }"
      >
        <div
          class="project-option-shell"
          :class="{ 'project-option-shell--certified': item.has_tc_certificate }"
        >
          <n-card
            tag="a"
            :href="href"
            size="small"
            hoverable
            :aria-description="item.has_tc_certificate ? 'TC sertifikalı proje' : undefined"
            class="project-option"
            @click="navigate"
          >
            <span class="project-option-name">{{ item.name }}</span>
            <ChevronRight20Regular class="project-option-chevron" aria-hidden="true" />
          </n-card>
          <n-button
            v-if="item.has_tc_certificate"
            text
            class="certificate-preview-trigger"
            aria-haspopup="dialog"
            :aria-label="`Tip sertifikasını önizle: ${item.name}`"
            @click="previewProject = item.slug"
          >
            <span class="certificate-seal" aria-hidden="true">
              <Certificate24Filled />
            </span>
          </n-button>
        </div>
      </router-link>
    </div>
  </n-modal>
  <CertificationCertificatePreview
    :project="previewProject"
    :load-certificate="loadCertificate"
    @close="previewProject = undefined"
  />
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
.picker-actions {
  margin-block-end: 12px;
}
.picker-refresh {
  background: v-bind('theme.cardColor');
  color: v-bind('theme.textColor1');
}
@media (max-width: 640px) {
  .picker-refresh {
    min-height: 44px;
  }
}
.project-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: clamp(14px, 2.7cqw, 36px);
}
.project-card-shell,
.project-option-shell {
  --certificate-trigger-size: max(44px, 2.75rem);
  position: relative;
  min-width: 0;
}
.project-card-shell {
  align-self: start;
}
.project-card {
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
  display: block;
  width: 100%;
}
.certificate-preview-trigger {
  position: absolute;
  width: var(--certificate-trigger-size);
  height: var(--certificate-trigger-size);
  border-radius: 50%;
}
.certificate-preview-trigger:focus-visible {
  outline: 2px solid v-bind('theme.primaryColor');
  outline-offset: 2px;
}
.project-card-shell > .certificate-preview-trigger {
  inset-block-start: clamp(2px, 0.75cqw, 8px);
  inset-inline-end: 8%;
}
.certificate-seal {
  position: relative;
  display: inline-grid;
  flex: none;
  place-items: center;
  box-sizing: border-box;
  width: 1em;
  height: 1em;
  overflow: hidden;
  border: 1px solid v-bind('theme.warningColor');
  border-radius: 50%;
  background: color-mix(in srgb, v-bind('theme.cardColor') 84%, v-bind('theme.warningColor'));
  color: color-mix(in srgb, v-bind('theme.warningColor') 76%, v-bind('theme.textColor1'));
  font-size: 1.875rem;
}
.project-card-shell .certificate-seal {
  font-size: clamp(1.65rem, 4.2cqw, 2.75rem);
}
.certificate-seal > svg {
  width: 0.62em;
  height: 0.62em;
}
@media (prefers-reduced-motion: no-preference) {
  .certificate-seal::after {
    --seal-highlight: light-dark(v-bind('theme.baseColor'), v-bind('theme.textColor1'));
    position: absolute;
    inset: 0;
    content: '';
    background: linear-gradient(
      110deg,
      transparent 28%,
      color-mix(in srgb, var(--seal-highlight) 42%, transparent) 50%,
      transparent 72%
    );
    animation: certificate-seal-sweep 5s ease-in-out infinite;
  }
  @keyframes certificate-seal-sweep {
    0%,
    84% {
      transform: translateX(-100%);
    }
    100% {
      transform: translateX(100%);
    }
  }
}
.project-options {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 12rem), 1fr));
  gap: 12px;
}
.project-option-shell {
  display: grid;
}
.project-option {
  min-width: 0;
  min-height: 72px;
  text-decoration: none;
}
.project-option:focus-visible {
  outline: 2px solid v-bind('theme.primaryColor');
  outline-offset: 2px;
}
.project-option :deep(.n-card__content) {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.project-option-name {
  min-width: 0;
  color: v-bind('theme.textColor1');
  font-weight: 600;
  overflow-wrap: anywhere;
}
.project-option:is(:hover, :focus-visible) .project-option-name {
  text-decoration: underline;
}
.project-option-chevron {
  flex: none;
  width: 1.25rem;
  height: 1.25rem;
  color: v-bind('theme.textColor3');
}
.project-option-shell--certified .project-option-chevron {
  margin-inline-start: var(--certificate-trigger-size);
}
.project-option-shell > .certificate-preview-trigger {
  inset-block-start: 50%;
  inset-inline-end: 2.5rem;
  transform: translateY(-50%);
}
.empty {
  background: v-bind('theme.cardColor');
  padding: 24px;
}
:global(.project-picker) {
  width: min(36rem, calc(100vw - 32px));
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
