<script setup lang="ts">
import type { ErrorFeedback } from '@/shared/api/apiError'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import { onMounted, ref } from 'vue'
import { projectError } from '../models/management'
import {
  fetchProjectSettings,
  saveProjectSettings,
  type ProjectSettings
} from '../api/projectManagement'
const emit = defineEmits<{ close: []; saved: [message: string] }>()
const settings = ref<ProjectSettings>()
const busy = ref(false)
const error = ref<ErrorFeedback>('')
onMounted(async () => {
  try {
    settings.value = await fetchProjectSettings()
  } catch (e) {
    error.value = projectError(e)
  }
})
async function save() {
  if (!settings.value || busy.value) return
  busy.value = true
  try {
    await saveProjectSettings(settings.value)
    emit('saved', 'Ortak ayarlar kaydedildi.')
  } catch (e) {
    error.value = projectError(e)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <n-drawer
    show
    :width="'min(100vw, 560px)'"
    :mask-closable="false"
    :close-on-esc="!busy"
    @update:show="emit('close')"
  >
    <n-drawer-content title="Ortak ayarlar" :closable="!busy">
      <n-spin v-if="!settings && !error" />
      <n-form v-if="settings" label-placement="top" :disabled="busy">
        <n-h3>Kapak sayfaları</n-h3>
        <n-p
          >İlk satırdaki Cover Page Number tüm kapakların etiketini belirler. Büyük ve küçük harf
          ayrımı yapılmaz.</n-p
        >
        <n-form-item label="Aranacak metin"
          ><n-input v-model:value="settings.cover_pages.match_text"
        /></n-form-item>
        <n-form-item label="Eşleşen etiket"
          ><n-input v-model:value="settings.cover_pages.match_label"
        /></n-form-item>
        <n-form-item label="Varsayılan etiket"
          ><n-input v-model:value="settings.cover_pages.default_label"
        /></n-form-item>
        <n-h3>Güvenilen ağ klasörleri</n-h3>
        <n-p
          >Yeni indirilen EXE, bu paylaşımlardaki gömülü veritabanı yoluna ilk bağlantıda onay
          istemez. Windows erişim izinleri değişmez.</n-p
        >
        <n-dynamic-input
          v-model:value="settings.dashboard_shares"
          placeholder="\\sunucu\paylaşım"
          :disabled="busy"
        >
          <template #create-button-default>Klasör ekle</template>
        </n-dynamic-input>
      </n-form>
      <n-alert v-if="error" type="error" role="alert"><ErrorMessage :message="error" /></n-alert>
      <template #footer>
        <n-space>
          <n-button :disabled="busy" @click="emit('close')">Vazgeç</n-button>
          <n-button type="primary" :disabled="!settings" :loading="busy" @click="save"
            >Kaydet</n-button
          >
        </n-space>
      </template>
    </n-drawer-content>
  </n-drawer>
</template>
