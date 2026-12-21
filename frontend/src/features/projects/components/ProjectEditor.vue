<script setup lang="ts">
import { computed, ref } from 'vue'
import type { UploadFileInfo } from 'naive-ui'
import { formatApiError } from '@/shared/api/apiError'
import { formatTurkishDateTime } from '@/shared/utils/time'
import {
  fetchProjectHistory,
  saveProject,
  uploadCertificate,
  type ManagedProject,
  type ProjectChange
} from '../api/projectManagement'
import { fieldNames, moduleOptions, projectForm, projectError } from '../models/management'

const props = defineProps<{ project?: ManagedProject; projects: ManagedProject[] }>()
const emit = defineEmits<{ close: []; saved: [message: string] }>()
const form = ref(projectForm(props.project))
const dirty = computed(
  () => JSON.stringify(form.value) !== JSON.stringify(projectForm(props.project))
)
const saving = ref(false)
const error = ref('')
const history = ref<ProjectChange[]>()
const loadingHistory = ref(false)
const historyError = ref('')
const certificate = ref<File>()
const actions: Record<string, string> = {
  create: 'Oluşturma',
  update: 'Güncelleme',
  import: 'İçe aktarma',
  group: 'Grup değişikliği',
  certificate: 'Sertifika yükleme'
}
const workflows = [
  { value: '', label: 'Standart' },
  { value: 'flight_manuals_dcc', label: 'Uçuş el kitapları' },
  { value: 'gokbey_dcc', label: 'Zorunlu panel imzacıları' },
  { value: 'gokbey_variant_dcc', label: 'Özel değerlendirme panelleri' },
  { value: 'hurkus_dcc', label: 'Standart panel aktarımı' }
]
const artwork = ['bkm', 'gokbey', 'kaan', 'hurkus', 'hurjet', 'ogm', 'stc1', 'ozgur'].map(
  (value) => ({ value, label: value.toUpperCase() })
)
const groups = computed(() => [
  ...new Map(
    props.projects.flatMap((p) => (p.group ? [[p.group.key, p.group] as const] : []))
  ).values()
])
const groupOptions = computed(() =>
  groups.value.map((g) => ({ label: g.label + ' (' + g.key + ')', value: g.key }))
)
const otherMembers = computed(() =>
  props.projects.filter(
    (p) => p.slug !== form.value.slug && p.group && p.group.key === form.value.group?.key
  )
)
const renamingGroup = computed(
  () =>
    otherMembers.value.length > 0 && otherMembers.value[0].group?.label !== form.value.group?.label
)
const restored = computed(
  () =>
    props.project &&
    form.value.enabled &&
    (!props.project.enabled ||
      form.value.capabilities.some((key) => !props.project!.capabilities.includes(key)))
)
function chooseGroup(key: string | null) {
  const label = groups.value.find((g) => g.key === key)?.label
  form.value.group = key ? { key, label: label || '' } : null
}
async function loadHistory(tab: string) {
  if (tab !== 'history' || !props.project || history.value || loadingHistory.value) return
  loadingHistory.value = true
  historyError.value = ''
  try {
    history.value = await fetchProjectHistory(props.project.slug)
  } catch (e) {
    historyError.value = formatApiError(e)
  } finally {
    loadingHistory.value = false
  }
}

async function save() {
  if (saving.value) return
  const value = form.value
  if (!value.name.trim() || !/^[a-z0-9]+(?:[-_][a-z0-9]+)*$/.test(value.slug)) {
    error.value = 'Proje adını ve geçerli bir proje kodunu girin.'
    return
  }
  if (!value.capabilities.length) {
    error.value = 'Proje için en az bir modül seçin.'
    return
  }
  if (value.group && !value.group.label.trim()) {
    error.value = 'Grup adını girin.'
    return
  }
  saving.value = true
  error.value = ''
  try {
    await saveProject(form.value, props.project?.version)
    emit('saved', props.project ? 'Proje güncellendi.' : 'Proje oluşturuldu.')
  } catch (e) {
    error.value = projectError(e)
  } finally {
    saving.value = false
  }
}
function selectPdf(files: UploadFileInfo[]) {
  certificate.value = files[0]?.file ?? undefined
}
async function upload() {
  if (!props.project || !certificate.value || dirty.value || saving.value) return
  saving.value = true
  try {
    await uploadCertificate(props.project, certificate.value)
    emit('saved', 'TC sertifikası yüklendi.')
  } catch (e) {
    error.value = formatApiError(e)
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <n-drawer
    show
    width="min(100vw, 620px)"
    :mask-closable="false"
    :close-on-esc="!saving"
    @update:show="emit('close')"
  >
    <n-drawer-content :title="project ? 'Projeyi düzenle' : 'Yeni proje'" :closable="!saving">
      <n-tabs type="line" @update:value="loadHistory">
        <n-tab-pane name="project" tab="Proje">
          <n-form label-placement="top" :disabled="saving">
            <n-form-item label="Proje adı" required
              ><n-input v-model:value="form.name" :maxlength="255" aria-label="Proje adı"
            /></n-form-item>
            <n-form-item label="Proje kodu" required>
              <n-input
                v-model:value="form.slug"
                :disabled="!!project"
                :maxlength="50"
                aria-label="Proje kodu"
                placeholder="Küçük Latin harfleri, rakam, - veya _"
              />
              <template #feedback>Kayıttan sonra proje kodu değiştirilemez.</template>
            </n-form-item>
            <n-form-item label="Modüller" required>
              <n-select
                v-model:value="form.capabilities"
                multiple
                :options="moduleOptions"
                placeholder="Modül seçin"
              />
            </n-form-item>
            <n-form-item
              ><n-checkbox v-model:checked="form.enabled">Proje etkin</n-checkbox></n-form-item
            >
            <n-alert v-if="restored" type="warning"
              >Yeniden etkinleştirilen modüllerde mevcut rol atamaları geçerli olur.</n-alert
            >
            <n-alert v-if="!form.enabled" type="info"
              >Pasif projelerin belgeleri ve rolleri korunur.</n-alert
            >
            <n-h3>Proje seçici</n-h3>
            <n-form-item label="Grup"
              ><n-select
                :value="form.group?.key ?? null"
                clearable
                tag
                filterable
                placeholder="Grup seçin veya yeni bir grup kodu yazın"
                :options="groupOptions"
                @update:value="chooseGroup"
            /></n-form-item>
            <n-form-item v-if="form.group" label="Grup adı" required
              ><n-input v-model:value="form.group.label"
            /></n-form-item>
            <n-alert v-if="renamingGroup" type="warning"
              >Grup adı diğer {{ otherMembers.length }} proje için de değişir.</n-alert
            >
            <n-form-item label="Kısa etiket"
              ><n-input v-model:value="form.label" :placeholder="form.name || 'Proje adı'"
            /></n-form-item>
            <n-form-item label="Sıra"
              ><n-input-number
                v-model:value="form.order"
                :min="0"
                :precision="0"
                :clearable="false"
            /></n-form-item>
            <n-form-item label="Görsel"
              ><n-select
                v-model:value="form.artwork"
                :options="[{ label: 'Belge simgesi', value: '' }, ...artwork]"
            /></n-form-item>
          </n-form>
        </n-tab-pane>
        <n-tab-pane name="integrations" tab="Entegrasyonlar">
          <n-form :disabled="saving" label-placement="top">
            <n-form-item label="Numarator formatları"
              ><n-dynamic-tags v-model:value="form.numarator_formats"
            /></n-form-item>
            <template v-if="form.capabilities.includes('jira')">
              <n-form-item label="JIRA bileşeni"
                ><n-input v-model:value="form.jira_component"
              /></n-form-item>
              <n-form-item label="Alternatif adlar"
                ><n-dynamic-tags v-model:value="form.aliases" :max="20"
              /></n-form-item>
              <n-form-item label="DCC iş akışı"
                ><n-select v-model:value="form.dcc_controller" :options="workflows"
              /></n-form-item>
              <n-form-item label="DCC etiketi"
                ><n-input v-model:value="form.dcc_label"
              /></n-form-item>
              <n-form-item label="DCC Word şablonu"
                ><n-input
                  v-model:value="form.dcc_template_name"
                  placeholder="Yalnızca .docx dosya adı"
              /></n-form-item>
              <n-form-item label="E-posta şablonu"
                ><n-input v-model:value="form.mail_template_name"
              /></n-form-item>
            </template>
            <n-text v-else depth="3">JIRA ve DCC ayarları için JIRA modülünü seçin.</n-text>
          </n-form>
        </n-tab-pane>
        <n-tab-pane
          v-if="project && project.capabilities.includes('compliance')"
          name="certificate"
          tab="Sertifika"
        >
          <n-space vertical>
            <n-text>{{
              project.has_tc_certificate
                ? 'Kayıtlı TC sertifikası yeni PDF ile değiştirilecek.'
                : 'Henüz TC sertifikası yüklenmemiş.'
            }}</n-text>
            <n-text v-if="dirty">Sertifika yüklemeden önce proje değişikliklerini kaydedin.</n-text>
            <n-upload
              :disabled="dirty || saving"
              accept=".pdf"
              :max="1"
              :default-upload="false"
              @update:file-list="selectPdf"
            >
              <n-button>PDF seç (en fazla 20 MiB)</n-button>
            </n-upload>
            <n-button :disabled="!certificate || dirty" :loading="saving" @click="upload"
              >Sertifikayı yükle</n-button
            >
          </n-space>
        </n-tab-pane>
        <n-tab-pane v-if="project" name="history" tab="Geçmiş">
          <n-spin v-if="loadingHistory" />
          <n-alert v-else-if="historyError" type="error">{{ historyError }}</n-alert>
          <n-empty v-else-if="!history?.length" description="Değişiklik kaydı yok." />
          <n-list v-else>
            <n-list-item v-for="change in history" :key="change.version">
              <strong
                >{{ formatTurkishDateTime(change.created_at) }} ·
                {{ actions[change.action] ?? change.action }} · v{{ change.version }}</strong
              >
              <p>{{ change.fields.map((key) => fieldNames[key] ?? key).join(', ') }}</p>
              <n-text depth="3" style="overflow-wrap: anywhere"
                >Hesap {{ change.actor_id ?? '—' }}
                {{ change.import_id ? ' · ' + change.import_id : '' }}</n-text
              >
            </n-list-item>
          </n-list>
        </n-tab-pane>
      </n-tabs>
      <template #footer>
        <n-space vertical style="width: 100%">
          <n-alert v-if="error" type="error" role="alert">{{ error }}</n-alert>
          <n-flex justify="end">
            <n-button :disabled="saving" @click="emit('close')">Vazgeç</n-button>
            <n-button
              :disabled="!dirty || form.order === null"
              :loading="saving"
              type="primary"
              @click="save"
              >Kaydet</n-button
            >
          </n-flex>
        </n-space>
      </template>
    </n-drawer-content>
  </n-drawer>
</template>
