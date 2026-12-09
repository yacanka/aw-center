<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useThemeVars, type UploadFileInfo } from 'naive-ui'
import { usePresentationController } from '@/features/tools/composables/presentationController'
import type { PresentationSlide } from '@/features/tools/models/presentation'
import { formatApiError } from '@/shared/api/apiError'

const props = defineProps<{ presentationId: string; title: string }>()
const emit = defineEmits<{ changed: [] }>()
const controller = usePresentationController()
const theme = useThemeVars()
const slides = ref<PresentationSlide[]>([])
const position = ref(0)
const current = computed(() => slides.value[position.value])
const loading = ref(true)
const saving = ref(false)
const error = ref('')
const strip = ref<HTMLElement>()

async function load() {
  loading.value = true
  error.value = ''
  try {
    slides.value = (await controller.loadPresentation(props.presentationId)).slides
  } catch (cause) {
    error.value = formatApiError(cause)
  } finally {
    loading.value = false
  }
}

async function removeSlide(slide: PresentationSlide) {
  if (saving.value) return
  saving.value = true
  try {
    await controller.deleteSlide(slide.id)
    slides.value = slides.value.filter((item) => item.id !== slide.id)
    position.value = Math.max(0, Math.min(position.value, slides.value.length - 1))
    emit('changed')
  } catch (cause) {
    window.$message.error(formatApiError(cause))
  } finally {
    saving.value = false
  }
}

async function updateSlide(slide: PresentationSlide, file?: File | null) {
  if (!file || saving.value) return
  saving.value = true
  const form = new FormData()
  form.append('image', file)
  try {
    const updated = await controller.updateSlide(slide.id, form)
    slides.value = slides.value.map((item) => (item.id === slide.id ? updated : item))
    emit('changed')
  } catch (cause) {
    window.$message.error(formatApiError(cause))
  } finally {
    saving.value = false
  }
}

function move(step: number) {
  position.value = Math.max(0, Math.min(slides.value.length - 1, position.value + step))
}
watch(position, async () => {
  await nextTick()
  strip.value
    ?.querySelector('[aria-current="true"]')
    ?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
})
onMounted(load)
</script>
<template>
  <n-spin v-if="loading" aria-label="Loading slides" />
  <n-alert v-else-if="error" type="error"
    >{{ error }} <n-button text @click="load">Retry</n-button></n-alert
  >
  <n-empty v-else-if="!current" description="This presentation has no slides." />
  <div v-else class="viewer" @keydown.left.prevent="move(-1)" @keydown.right.prevent="move(1)">
    <div class="stage">
      <img
        :src="current.image_url + '?v=' + encodeURIComponent(current.updated_at)"
        :alt="title + ', slide ' + current.index"
      />
    </div>
    <n-flex align="center" justify="space-between">
      <n-flex align="center">
        <n-button :disabled="position === 0" @click="move(-1)">Previous</n-button>
        <n-text aria-live="polite">{{ position + 1 }} of {{ slides.length }}</n-text>
        <n-button :disabled="position + 1 >= slides.length" @click="move(1)">Next</n-button>
      </n-flex>
      <n-flex align="center">
        <n-upload
          style="width: auto"
          accept=".png,.jpg,.jpeg,.gif,.webp"
          :default-upload="false"
          :show-file-list="false"
          :disabled="saving"
          @change="
            ({ file }: { file: UploadFileInfo }) => current && updateSlide(current, file.file)
          "
        >
          <n-button :disabled="saving">Replace image</n-button>
        </n-upload>
        <n-popconfirm
          positive-text="Delete slide"
          negative-text="Cancel"
          @positive-click="removeSlide(current)"
        >
          <template #trigger
            ><n-button quaternary type="error" :disabled="saving">Delete slide</n-button></template
          >
          Delete slide {{ current.index }} from this presentation?
        </n-popconfirm>
      </n-flex>
    </n-flex>
    <nav v-if="slides.length > 1" ref="strip" class="strip" aria-label="Slides">
      <button
        v-for="(slide, index) in slides"
        :key="slide.id"
        type="button"
        :aria-label="'Go to slide ' + slide.index"
        :aria-current="index === position"
        @click="position = index"
      >
        <img
          v-if="slide.thumb_url"
          :src="slide.thumb_url + '?v=' + encodeURIComponent(slide.updated_at)"
          alt=""
          loading="lazy"
        />
        <span>{{ slide.index }}</span>
      </button>
    </nav>
  </div>
</template>
<style scoped>
.viewer {
  display: grid;
  gap: 1rem;
  min-width: 0;
}
.stage {
  display: grid;
  place-items: center;
  background: v-bind('theme.actionColor');
  border-radius: v-bind('theme.borderRadius');
}
.stage img {
  display: block;
  width: 100%;
  height: min(49dvh, 34rem);
  object-fit: contain;
}
.strip {
  display: flex;
  overflow-x: auto;
  gap: 0.5rem;
  padding: 0.25rem;
}
.strip button {
  position: relative;
  flex: none;
  width: 5rem;
  aspect-ratio: 16/9;
  padding: 0;
  overflow: hidden;
  border: 1px solid v-bind('theme.borderColor');
  border-radius: v-bind('theme.borderRadius');
  background: v-bind('theme.actionColor');
  color: v-bind('theme.textColor1');
  cursor: pointer;
}
.strip button[aria-current='true'],
.strip button:focus-visible {
  outline: 2px solid v-bind('theme.primaryColor');
  outline-offset: 1px;
}
.strip img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}
.strip span {
  position: absolute;
  inset-inline-end: 0;
  inset-block-end: 0;
  padding-inline: 0.3rem;
  background: v-bind('theme.cardColor');
  font-variant-numeric: tabular-nums;
}
@media (max-width: 600px) {
  .stage img {
    height: auto;
    max-height: 48dvh;
  }
  .viewer :deep(.n-button) {
    min-height: 44px;
  }
}
</style>
