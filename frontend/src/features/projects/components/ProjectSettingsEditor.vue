<script setup lang="ts">
import { getApiErrorCode, type ErrorFeedback } from '@/shared/api/apiError'
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import { errorText } from '@/shared/api/errorLanguage'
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
const conflict = ref(false)
const latest = ref<ProjectSettings>()
async function load() {
  if (busy.value) return
  busy.value = true
  try {
    const data = await fetchProjectSettings()
    if (settings.value) latest.value = data
    else settings.value = data
    error.value = ''
  } catch (e) {
    error.value = projectError(e)
  } finally {
    busy.value = false
  }
}
onMounted(load)
function chooseLatest() {
  if (!latest.value) return
  settings.value = latest.value
  latest.value = undefined
  conflict.value = false
}
async function save() {
  if (!settings.value || busy.value || conflict.value) return
  busy.value = true
  try {
    await saveProjectSettings(settings.value)
    emit('saved', 'Ortak ayarlar kaydedildi.')
  } catch (e) {
    conflict.value = getApiErrorCode(e) === 'PROJECT_CONFLICT'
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
      <RecoveryAlert
        v-if="error"
        :message="error"
        :busy="busy"
        :action-label="
          conflict || !settings ? errorText('Reload settings', 'Ayarları yenile') : undefined
        "
        @action="load"
      />
      <n-alert v-if="latest" type="warning">
        {{
          errorText(
            'The draft above was kept. Current server settings',
            'Yukarıdaki taslağınız korundu. Güncel sunucu ayarları'
          )
        }}
        <p>
          {{ latest.cover_pages.match_text }} · {{ latest.cover_pages.match_label }} ·
          {{ latest.cover_pages.default_label }}
        </p>
        <p>
          {{
            errorText(
              `${latest.dashboard_shares.length} trusted folders`,
              `${latest.dashboard_shares.length} güvenilen klasör`
            )
          }}
        </p>
        <n-button @click="chooseLatest">{{
          errorText('Replace draft with current settings', 'Taslağı güncel ayarlarla değiştir')
        }}</n-button>
      </n-alert>
      <template #footer>
        <n-space>
          <n-button :disabled="busy" @click="emit('close')">Vazgeç</n-button>
          <n-button type="primary" :disabled="!settings || conflict" :loading="busy" @click="save"
            >Kaydet</n-button
          >
        </n-space>
      </template>
    </n-drawer-content>
  </n-drawer>
</template>
