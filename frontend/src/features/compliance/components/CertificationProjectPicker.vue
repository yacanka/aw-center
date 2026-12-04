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
defineEmits<{ retry: [] }>()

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
    <n-spin v-if="loading" />
    <n-alert v-else-if="error" type="error">
      {{ error }} <n-button @click="$emit('retry')">Tekrar dene</n-button>
    </n-alert>
    <n-empty v-else-if="!cards.length" class="empty" :description="emptyDescription" />
    <div v-else class="project-grid">
      <div
        v-for="card in cards"
        :key="card.key"
        class="project-card-shell"
        :class="{
          'project-card-shell--certified': card.members.length === 1 && certifiedCards.has(card.key)
        }"
      >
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
          <span class="project-card-footer">
            <span class="project-label">{{ card.label }}</span>
            <ChevronRight20Regular class="project-chevron" aria-hidden="true" />
          </span>
        </n-button>
        <n-button
          v-if="card.members.length === 1 && certifiedCards.has(card.key)"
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
            :aria-description="item.has_tc_certificate ? 'TC sertifikalı proje' : undefined"
            class="project-option"
            @click="navigate"
          >
            <span class="project-option-name">{{ item.name }}</span>
            <ChevronRight20Regular class="project-chevron" aria-hidden="true" />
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
  container-type: inline-size;
}
h1 {
  margin: 0 0 clamp(14px, 2.2cqw, 24px);
  color: v-bind('theme.textColor1');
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
  border: 1px solid v-bind('theme.borderColor');
  border-radius: 12px;
  background: v-bind('theme.cardColor');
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
  border-top: 1px solid v-bind('theme.dividerColor');
  text-align: start;
}
.project-label {
  min-width: 0;
  color: v-bind('theme.textColor1');
  font-size: clamp(0.875rem, 1.55cqw, 1.125rem);
  font-weight: 650;
  line-height: 1.25;
  overflow-wrap: anywhere;
}
.project-artwork {
  --artwork-surface: color-mix(in srgb, v-bind('theme.cardColor') 89%, v-bind('theme.infoColor'));
  --artwork-glow: color-mix(in srgb, v-bind('theme.cardColor') 76%, v-bind('theme.infoColor'));
  --artwork-shadow: color-mix(in srgb, v-bind('theme.textColor1') 25%, transparent);
  display: block;
  color: v-bind('theme.textColor3');
}
.project-card-shell--certified .project-artwork {
  --artwork-clearance: calc(var(--certificate-trigger-size) + 8px);
}
.certificate-preview-trigger {
  position: absolute;
  width: var(--certificate-trigger-size);
  height: var(--certificate-trigger-size);
  border: 1px solid color-mix(in srgb, v-bind('theme.warningColor') 74%, v-bind('theme.textColor1'));
  border-radius: 10px;
  background: color-mix(in srgb, v-bind('theme.cardColor') 78%, v-bind('theme.warningColor'));
  box-shadow: 0 2px 6px color-mix(in srgb, v-bind('theme.textColor1') 12%, transparent);
}
.certificate-preview-trigger:is(:hover, :focus-visible) {
  background: color-mix(in srgb, v-bind('theme.cardColor') 65%, v-bind('theme.warningColor'));
}
.project-card-shell > .certificate-preview-trigger {
  inset-block-start: clamp(6px, 0.9cqw, 10px);
  inset-inline-end: clamp(6px, 0.9cqw, 10px);
}
.certificate-seal {
  color: color-mix(in srgb, v-bind('theme.warningColor') 55%, v-bind('theme.textColor1'));
}
.project-options {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 12rem), 1fr));
  gap: 10px;
}
.project-option {
  min-width: 0;
  min-height: 62px;
  border: 1px solid v-bind('theme.borderColor');
  border-radius: 10px;
  background: v-bind('theme.cardColor');
  text-decoration: none;
  transition: none;
}
.project-card:is(:hover, :focus-visible),
.project-option:is(:hover, :focus-visible) {
  border-color: v-bind('theme.primaryColor');
  background: color-mix(in srgb, v-bind('theme.cardColor') 94%, v-bind('theme.primaryColor'));
}
.project-card:focus-visible,
.project-option:focus-visible,
.certificate-preview-trigger:focus-visible {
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
.project-chevron {
  flex: none;
  width: 1.125rem;
  height: 1.125rem;
  color: v-bind('theme.textColor3');
}
.project-card:is(:hover, :focus-visible) .project-chevron,
.project-option:is(:hover, :focus-visible) .project-chevron {
  color: v-bind('theme.primaryColor');
}
.project-option-shell--certified .project-chevron {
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
  width: min(36rem, calc(100vw - 32px));
}
@media (prefers-reduced-motion: no-preference) {
  .project-card,
  .certificate-preview-trigger {
    transition:
      background-color 160ms ease,
      border-color 160ms ease;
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
