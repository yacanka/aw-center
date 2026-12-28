<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { hasCompliancePermission } from '@/features/projects/models/projectRegistry'
import { useProjectCatalogStore } from '@/features/projects/stores/projectCatalog'
import { errorText } from '@/shared/api/errorLanguage'

const props = defineProps<{ project: string; panelId: number; chapter?: boolean }>()
const router = useRouter()
const catalog = useProjectCatalogStore()
const canRead = computed(() =>
  hasCompliancePermission(
    catalog.projects.find((project) => project.slug === props.project),
    'read'
  )
)
const target = computed(
  () =>
    router.resolve({
      name: 'compdocs',
      params: { project: props.project },
      query: { related_panel: String(props.panelId) }
    }).href
)
</script>

<template>
  <n-alert type="warning" role="alert">
    {{
      chapter
        ? errorText(
            'This ATA chapter is still in use. Keep it until its assignments are updated.',
            'Bu ATA bölümü kullanımda. Atamalar güncellenene kadar bölümü koruyun.'
          )
        : errorText(
            'This panel is still linked to a document or an open number request.',
            'Bu panel bir belgeye veya açık numara talebine bağlı.'
          )
    }}
    <n-button v-if="canRead" tag="a" :href="target" target="_blank" rel="noopener noreferrer">
      {{ errorText('Review linked documents', 'Bağlı belgeleri incele') }}
    </n-button>
    <p v-else>
      {{
        errorText(
          'Ask the project manager to review the linked records.',
          'Proje yöneticisinden bağlı kayıtları incelemesini isteyin.'
        )
      }}
    </p>
  </n-alert>
</template>
