<script setup lang="ts">
import type { ErrorFeedback } from '@/shared/api/apiError'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { computed, ref } from 'vue'
import { useThemeVars } from 'naive-ui'
import { Certificate24Filled, ChevronRight20Regular, Open20Regular } from '@vicons/fluent'
import type { CertificationCard } from '../models/certificationProjects'
import CertificationArtwork from './CertificationArtwork.vue'
import CertificationCertificatePreview from './CertificationCertificatePreview.vue'

const props = withDefaults(
  defineProps<{
    cards: CertificationCard[]
    routeName: string
    title?: string
    recentProject?: unknown
    newTab?: boolean
    loadArtwork: (project: string, signal: AbortSignal) => Promise<Blob>
    loadCertificate: (project: string, signal: AbortSignal) => Promise<Blob>
    loading?: boolean
    error?: ErrorFeedback | null
    emptyDescription?: string
  }>(),
  { emptyDescription: 'Erişebileceğiniz proje bulunmuyor.' }
)
defineEmits<{ retry: [] }>()

const theme = useThemeVars()
// Pass the theme values explicitly to the grid and the teleported branch list.
const pickerColors = computed(() => ({
  '--picker-surface': theme.value.cardColor,
  '--picker-border': theme.value.borderColor,
  '--picker-divider': theme.value.dividerColor,
  '--picker-accent': theme.value.primaryColor,
  '--picker-text': theme.value.textColor1,
  '--picker-muted': theme.value.textColor3,
  '--picker-info': theme.value.infoColor,
  '--picker-warning': theme.value.warningColor
}))
const openFamily = ref('')
const previewProject = ref<string>()
const recent = computed(() => {
  const projects = props.cards.flatMap((card) => card.members)
  return projects.length > 1
    ? projects.find((item) => item.slug === props.recentProject)
    : undefined
})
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

function linkDescription(certified: boolean | undefined) {
  if (certified) {
    return props.newTab ? 'TC sertifikalı proje. Yeni sekmede açılır.' : 'TC sertifikalı proje'
  }
  return props.newTab ? 'Yeni sekmede açılır.' : undefined
}

function cardDescription(card: CertificationCard) {
  const certified = certifiedCards.value.has(card.key)
  if (!card.grouped) return linkDescription(certified)
  return certified ? 'Görüntülenebilen tüm projeler TC sertifikalı' : undefined
}
</script>

<template>
  <section class="certification" :style="pickerColors">
    <h1>{{ title ?? 'Certification Dashboard' }}</h1>
    <n-spin v-if="loading" />
    <n-alert v-else-if="error" type="error">
      <ErrorMessage :message="error" /> <n-button @click="$emit('retry')">Tekrar dene</n-button>
    </n-alert>
    <n-empty v-else-if="!cards.length" class="empty" :description="emptyDescription" />
    <template v-else>
      <router-link v-if="recent" custom :to="destination(recent.slug)" v-slot="{ href, navigate }">
        <n-button
          tag="a"
          tertiary
          :href="href"
          :target="newTab ? '_blank' : undefined"
          :rel="newTab ? 'noopener' : undefined"
          @click="navigate"
          style="margin-bottom: 12px"
        >
          Son proje · {{ recent.name }}
        </n-button>
      </router-link>
      <div class="project-grid">
        <div
          v-for="card in cards"
          :key="card.key"
          class="project-card-shell"
          :class="{
            'project-card-shell--certified': !card.grouped && certifiedCards.has(card.key)
          }"
        >
          <router-link custom :to="destination(card.members[0].slug)" v-slot="{ href, navigate }">
            <n-button
              :tag="card.grouped ? 'button' : 'a'"
              :href="card.grouped ? undefined : href"
              :target="!card.grouped && newTab ? '_blank' : undefined"
              :rel="!card.grouped && newTab ? 'noopener' : undefined"
              class="project-card"
              text
              block
              :aria-haspopup="card.grouped ? 'dialog' : undefined"
              :aria-description="cardDescription(card)"
              @click="card.grouped ? (openFamily = card.key) : navigate($event)"
            >
              <span class="project-artwork">
                <CertificationArtwork
                  :artwork="card.artwork"
                  :project="card.members[0].slug"
                  :load-artwork="loadArtwork"
                />
              </span>
              <span class="project-card-footer">
                <span class="project-label">{{ card.label }}</span>
                <component
                  :is="!card.grouped && newTab ? Open20Regular : ChevronRight20Regular"
                  class="project-direction-icon"
                  aria-hidden="true"
                />
              </span>
            </n-button>
          </router-link>
          <n-button
            v-if="!card.grouped && certifiedCards.has(card.key)"
            text
            class="certificate-preview-trigger"
            aria-haspopup="dialog"
            title="Tip sertifikasını önizle"
            :aria-label="`Tip sertifikasını önizle: ${card.members[0].name}`"
            @click="previewProject = card.members[0].slug"
          >
            <n-icon :size="26" class="certificate-seal" aria-hidden="true">
              <Certificate24Filled />
            </n-icon>
          </n-button>
        </div>
      </div>
    </template>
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
    <ul class="project-options" :style="pickerColors">
      <router-link
        v-for="item in selected?.members"
        :key="item.slug"
        custom
        :to="destination(item.slug)"
        v-slot="{ href, navigate }"
      >
        <li
          class="project-option-shell"
          :class="{ 'project-option-shell--certified': item.has_tc_certificate }"
        >
          <n-card
            tag="a"
            :href="href"
            :target="newTab ? '_blank' : undefined"
            :rel="newTab ? 'noopener' : undefined"
            :bordered="false"
            size="small"
            :aria-description="linkDescription(item.has_tc_certificate)"
            class="project-option"
            @click="navigate"
          >
            <span class="project-option-name">{{ item.selection?.label ?? item.name }}</span>
            <component
              :is="newTab ? Open20Regular : ChevronRight20Regular"
              class="project-direction-icon"
              aria-hidden="true"
            />
          </n-card>
          <n-button
            v-if="item.has_tc_certificate"
            text
            class="certificate-preview-trigger"
            aria-haspopup="dialog"
            title="Tip sertifikasını önizle"
            :aria-label="`Tip sertifikasını önizle: ${item.name}`"
            @click="previewProject = item.slug"
          >
            <n-icon :size="26" class="certificate-seal" aria-hidden="true">
              <Certificate24Filled />
            </n-icon>
          </n-button>
        </li>
      </router-link>
    </ul>
  </n-modal>
  <CertificationCertificatePreview
    :project="previewProject"
    :load-certificate="loadCertificate"
    @close="previewProject = undefined"
  />
</template>

<style scoped>
.certification {
  container-type: inline-size;
}
h1 {
  margin: 0 0 clamp(14px, 2.2cqw, 24px);
  color: var(--picker-text);
  font-size: clamp(1.375rem, 3cqw, 2rem);
  font-weight: 700;
  letter-spacing: -0.025em;
  line-height: 1.2;
}
.project-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: clamp(10px, 1.8cqw, 20px);
}
.project-card-shell,
.project-option-shell {
  --certificate-trigger-size: 2.75rem;
  position: relative;
  display: grid;
  min-width: 0;
}
.project-card {
  overflow: hidden;
  height: 100%;
  border: 1px solid var(--picker-border);
  border-radius: 12px;
  background: var(--picker-surface);
  text-decoration: none;
  white-space: normal;
}
.project-card :deep(.n-button__content) {
  flex-direction: column;
  align-items: stretch;
  justify-content: start;
  width: 100%;
  height: 100%;
}
.project-card-footer {
  display: flex;
  flex: 1;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  min-height: clamp(44px, 5.5cqw, 58px);
  padding: 8px clamp(9px, 1.5cqw, 16px);
  border-top: 1px solid var(--picker-divider);
  text-align: start;
}
.project-label {
  min-width: 0;
  color: var(--picker-text);
  font-size: clamp(0.875rem, 1.55cqw, 1.125rem);
  font-weight: 650;
  line-height: 1.25;
  overflow-wrap: anywhere;
}
.project-artwork {
  --artwork-surface: color-mix(in srgb, var(--picker-surface) 89%, var(--picker-info));
  --artwork-glow: color-mix(in srgb, var(--picker-surface) 76%, var(--picker-info));
  --artwork-shadow: color-mix(in srgb, var(--picker-text) 25%, transparent);
  display: block;
  color: var(--picker-muted);
}
.project-card-shell--certified .project-artwork {
  --artwork-clearance: calc(var(--certificate-trigger-size) + 8px);
}
.certificate-preview-trigger {
  position: absolute;
  width: var(--certificate-trigger-size);
  height: var(--certificate-trigger-size);
  overflow: hidden;
  border: 1px solid color-mix(in srgb, var(--picker-warning) 74%, var(--picker-text));
  border-radius: 10px;
  background: color-mix(in srgb, var(--picker-surface) 78%, var(--picker-warning));
  box-shadow: 0 2px 6px color-mix(in srgb, var(--picker-text) 12%, transparent);
}
.certificate-preview-trigger:is(:hover, :focus-visible) {
  background: color-mix(in srgb, var(--picker-surface) 65%, var(--picker-warning));
}
.project-card-shell > .certificate-preview-trigger {
  inset-block-start: clamp(6px, 0.9cqw, 10px);
  inset-inline-end: clamp(6px, 0.9cqw, 10px);
}
.certificate-seal {
  color: color-mix(in srgb, var(--picker-warning) 55%, var(--picker-text));
}
.project-options {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.project-options .project-option {
  min-width: 0;
  min-height: 64px;
  border: 1px solid var(--picker-divider);
  border-radius: 10px;
  background: color-mix(in srgb, var(--picker-surface) 95%, var(--picker-text));
  text-decoration: none;
  transition: none;
}
.project-card:is(:hover, :focus-visible),
.project-options .project-option:is(:hover, :focus-visible) {
  border-color: var(--picker-accent);
  background: color-mix(in srgb, var(--picker-surface) 94%, var(--picker-accent));
}
.project-card:focus-visible,
.project-option:focus-visible,
.certificate-preview-trigger:focus-visible {
  outline: 2px solid var(--picker-accent);
  outline-offset: 2px;
}
.project-option :deep(.n-card__content) {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-block: 12px;
}
.project-option-name {
  min-width: 0;
  color: var(--picker-text);
  font-size: 1rem;
  font-weight: 600;
  overflow-wrap: anywhere;
}
.project-direction-icon {
  flex: none;
  width: 1.125rem;
  height: 1.125rem;
  color: var(--picker-muted);
}
.project-card:is(:hover, :focus-visible) .project-direction-icon,
.project-option:is(:hover, :focus-visible) .project-direction-icon {
  color: var(--picker-accent);
}
.project-option-shell--certified .project-direction-icon {
  margin-inline-start: calc(var(--certificate-trigger-size) + 4px);
}
.project-option-shell > .certificate-preview-trigger {
  inset-block-start: 50%;
  inset-inline-end: 2.5rem;
  transform: translateY(-50%);
}
.empty {
  padding: 32px 16px;
}
:global(.project-picker) {
  width: min(30rem, calc(100vw - 32px));
}
@media (prefers-reduced-motion: no-preference) {
  .project-card,
  .project-options .project-option,
  .certificate-preview-trigger {
    transition:
      background-color 160ms ease,
      border-color 160ms ease;
  }
  .certificate-preview-trigger::after {
    --reflection-color: color-mix(in srgb, white 78%, var(--picker-warning));
    position: absolute;
    inset: 0;
    pointer-events: none;
    content: '';
    background: linear-gradient(
      115deg,
      transparent 23%,
      color-mix(in srgb, var(--reflection-color) 32%, transparent) 43%,
      var(--reflection-color) 52%,
      transparent 73%
    );
    opacity: 0;
    animation: certificate-sheen 9s linear 550ms infinite;
  }
  :is(.project-card-shell, .project-option-shell):nth-child(even)
    > .certificate-preview-trigger::after {
    animation-delay: 1850ms;
  }
}
@keyframes certificate-sheen {
  0%,
  2% {
    opacity: 0;
    transform: translateX(-100%);
  }
  7% {
    opacity: 0.75;
    transform: translateX(0);
  }
  12%,
  100% {
    opacity: 0;
    transform: translateX(100%);
  }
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
