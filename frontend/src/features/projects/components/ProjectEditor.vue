<script setup lang="ts">
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import { errorText } from '@/shared/api/errorLanguage'
import { getApiErrorCode } from '@/shared/api/apiError'
import { computed, ref } from 'vue'
import { NCheckboxGroup, useThemeVars, type UploadFileInfo } from 'naive-ui'
import CertificationTargetsEditor from '@/features/compliance/components/CertificationTargetsEditor.vue'
import { ISSUE_PROVIDER_LABELS } from '@/features/integrations/api/issueLookup'
import ProjectArtworkPicker from './ProjectArtworkPicker.vue'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { formatTurkishDateTime } from '@/shared/utils/time'
import {
  fetchProjectHistory,
  fetchManagedProjects,
  saveProject,
  uploadCertificate,
  type ManagedProject,
  type ProjectChange
} from '../api/projectManagement'
import {
  describeChange,
  fieldNames,
  moduleOptions,
  projectForm,
  projectError
} from '../models/management'

const props = defineProps<{ project?: ManagedProject; projects: ManagedProject[] }>()
const emit = defineEmits<{ close: []; saved: [message: string] }>()
const theme = useThemeVars()
const uploading = ref(false)
const pendingArtwork = ref(false)
const initial = projectForm(props.project)
if (!props.project)
  initial.order = Math.min(
    2147483647,
    props.projects.reduce((max, p) => Math.max(max, p.order), -1) + 1
  )
const form = ref(structuredClone(initial))
const current = ref(props.project)
const conflict = ref(false)
const differences = ref<string[]>([])
async function compareVersions() {
  if (saving.value || !current.value) return
  saving.value = true
  try {
    const latest = (await fetchManagedProjects()).find((item) => item.slug === current.value?.slug)
    if (!latest) {
      error.value = errorText(
        'The project is no longer available. Reopen the catalog.',
        'Bu proje artık kullanılamıyor. Kataloğu yeniden açın.'
      )
      return
    }
    const fresh = projectForm(latest)
    differences.value = []
    for (const key of Object.keys(initial) as Array<keyof typeof initial>) {
      if (JSON.stringify(fresh[key]) === JSON.stringify(initial[key])) continue
      if (JSON.stringify(form.value[key]) === JSON.stringify(initial[key])) {
        Object.assign(form.value, { [key]: structuredClone(fresh[key]) })
      } else if (JSON.stringify(fresh[key]) !== JSON.stringify(form.value[key])) {
        differences.value.push(
          `${fieldNames[key] || key} · ${describeChange(fresh[key])} → ${describeChange(form.value[key])}`
        )
      }
    }
    current.value = latest
    Object.assign(initial, fresh)
    history.value = undefined
    conflict.value = false
    error.value = ''
  } catch (e) {
    error.value = formatApiErrorFeedback(e)
  } finally {
    saving.value = false
  }
}
const manualSlug = ref(false)
function updateName(name: string) {
  form.value.name = name
  if (props.project || manualSlug.value) return
  const slug = name
    .toLowerCase()
    .replace(/ı/g, 'i')
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9]+/g, '-')
    .slice(0, 50)
    .replace(/^-|-$/g, '')
  form.value.slug =
    ['settings', 'home', 'coverpagecreator'].includes(slug) ||
    props.projects.some((project) => project.slug === slug)
      ? ''
      : slug
}
const dirty = computed(
  () =>
    JSON.stringify(form.value) !==
    JSON.stringify(current.value ? projectForm(current.value) : initial)
)
const saving = ref(false)
const error = ref<ErrorFeedback>('')
const history = ref<ProjectChange[]>()
const loadingHistory = ref(false)
const historyError = ref<ErrorFeedback>('')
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
    historyError.value = formatApiErrorFeedback(e)
  } finally {
    loadingHistory.value = false
  }
}

async function save() {
  if (saving.value || uploading.value || pendingArtwork.value || conflict.value) return
  const value = form.value
  if (!value.name.trim() || !/^[a-z0-9]+(?:[-_][a-z0-9]+)*$/.test(value.slug)) {
    error.value = errorText(
      'Enter the project name and a valid project code.',
      'Proje adını ve geçerli bir proje kodunu girin.'
    )
    return
  }
  if (!value.capabilities.length) {
    error.value = errorText(
      'Select at least one module for this project.',
      'Proje için en az bir modül seçin.'
    )
    return
  }
  if (value.group && !value.group.label.trim()) {
    error.value = errorText('Enter a group name.', 'Grup adını girin.')
    return
  }
  saving.value = true
  error.value = ''
  try {
    await saveProject(form.value, current.value?.version)
    emit('saved', props.project ? 'Proje güncellendi.' : 'Proje oluşturuldu.')
  } catch (e) {
    conflict.value = !!current.value && getApiErrorCode(e) === 'PROJECT_CONFLICT'
    error.value = projectError(e)
  } finally {
    saving.value = false
  }
}
function selectPdf(files: UploadFileInfo[]) {
  if (conflict.value || saving.value) return
  const file = files[0]?.file
  error.value = ''
  certificate.value = undefined
  if (!file) return
  if (!/\.pdf$/i.test(file.name) || !file.size || file.size > 20 * 1024 * 1024) {
    error.value = errorText(
      'Choose a non-empty PDF of up to 20 MiB.',
      'En fazla 20 MiB boyutunda, boş olmayan bir PDF seçin.'
    )
    return
  }
  certificate.value = file
}
async function upload() {
  if (!current.value || !certificate.value || dirty.value || saving.value || conflict.value) return
  saving.value = true
  try {
    await uploadCertificate(current.value, certificate.value)
    emit('saved', 'TC sertifikası yüklendi.')
  } catch (e) {
    conflict.value = getApiErrorCode(e) === 'PROJECT_CONFLICT'
    error.value = formatApiErrorFeedback(e)
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <n-drawer
    show
    width="min(100vw, 760px)"
    :mask-closable="false"
    :close-on-esc="!saving && !uploading"
    @update:show="emit('close')"
  >
    <n-drawer-content
      :title="project ? 'Projeyi düzenle' : 'Yeni proje'"
      :closable="!saving && !uploading"
    >
      <n-flex class="project-status" justify="space-between" align="center">
        <div>
          <strong>Proje etkin</strong>
          <div>
            <n-text depth="3">{{
              form.enabled
                ? 'Yetkili kullanıcılar projeye erişebilir.'
                : 'Proje gizli. Belgeler ve roller korunur.'
            }}</n-text>
          </div>
        </div>
        <n-switch v-model:value="form.enabled" aria-label="Proje etkin" :disabled="saving" />
      </n-flex>
      <n-alert v-if="restored" type="warning"
        >Yeniden etkinleştirilen modüllerde mevcut rol atamaları geçerli olur.</n-alert
      >
      <n-tabs type="line" @update:value="loadHistory">
        <n-tab-pane name="project" tab="Proje">
          <n-form label-placement="top" :disabled="saving">
            <div class="field-pair">
              <n-form-item label="Proje adı" required
                ><n-input
                  :value="form.name"
                  @update:value="updateName"
                  :maxlength="255"
                  aria-label="Proje adı"
              /></n-form-item>
              <n-form-item label="Proje kodu" required>
                <n-input
                  v-model:value="form.slug"
                  @update:value="manualSlug = true"
                  :disabled="!!project"
                  :maxlength="50"
                  aria-label="Proje kodu"
                  placeholder="Küçük Latin harfleri, rakam, - veya _"
                />
                <template #feedback>Kayıttan sonra proje kodu değiştirilemez.</template>
              </n-form-item>
            </div>
            <n-form-item label="Modüller" required>
              <n-select
                v-model:value="form.capabilities"
                multiple
                :options="moduleOptions"
                placeholder="Modül seçin"
              />
            </n-form-item>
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
            <ProjectArtworkPicker
              v-model:value="form.artwork"
              :disabled="saving"
              @busy="uploading = $event"
              @pending="pendingArtwork = $event"
            />
          </n-form>
        </n-tab-pane>
        <n-tab-pane name="integrations" tab="Entegrasyonlar">
          <n-form :disabled="saving" label-placement="top">
            <n-card size="small" class="integration" title="DOORS">
              <n-form-item label="Varsayılan modül yolu">
                <n-input
                  v-model:value="form.doors_module_path"
                  :input-props="{ 'aria-label': 'DOORS modül yolu' }"
                  :maxlength="1024"
                  clearable
                  placeholder="/Proje/Klasör/Modül"
                />
                <template #feedback
                  >Uyumluluk dokümanlarını içe ve dışa aktarırken bu yol önerilir. Yazma izinleri
                  ayrıca denetlenir.</template
                >
              </n-form-item>
            </n-card>
            <n-card size="small" class="integration" title="Numaratör">
              <template #header-extra
                ><n-tooltip trigger="hover"
                  ><template #trigger
                    ><n-button circle size="small" aria-label="Numaratör yardımı"
                      >?</n-button
                    ></template
                  >Her kodu ayrı girip Enter ile onaylayın. Örneğin CP veya DOC-01. Boş bırakırsanız
                  projeye özel format kullanılmaz.</n-tooltip
                ></template
              >
              <n-form-item label="Numaratör formatları" :show-feedback="false"
                ><n-dynamic-tags v-model:value="form.numarator_formats" :max="100"
              /></n-form-item>
            </n-card>
            <n-card
              v-if="form.capabilities.includes('compliance')"
              size="small"
              class="integration"
              title="Revizyon kontrolü"
            >
              <n-form-item label="Sağlayıcılar">
                <NCheckboxGroup
                  v-model:value="form.issue_check_providers"
                  aria-label="Revizyon kontrolü sağlayıcıları"
                >
                  <n-space>
                    <n-checkbox
                      v-for="(label, provider) in ISSUE_PROVIDER_LABELS"
                      :key="provider"
                      :value="provider"
                      :label="label"
                    />
                  </n-space>
                </NCheckboxGroup>
              </n-form-item>
            </n-card>
            <n-card
              v-if="form.capabilities.includes('jira')"
              size="small"
              class="integration"
              title="JIRA ve DCC"
            >
              <template #header-extra
                ><n-tooltip
                  ><template #trigger
                    ><n-button circle size="small" aria-label="JIRA ve DCC yardımı"
                      >?</n-button
                    ></template
                  >JIRA’daki bileşen adını aynen kullanın. Örneğin Uçuş Testleri. Alternatif adlar
                  aynı bileşeni tanımlar. Word şablonuna yalnız dosya adını girin.</n-tooltip
                ></template
              >

              <n-form-item label="JIRA bileşeni"
                ><n-input v-model:value="form.jira_component" placeholder="Örn. Uçuş Testleri"
              /></n-form-item>
              <n-form-item label="Alternatif adlar"
                ><n-dynamic-tags v-model:value="form.aliases" :max="20"
              /></n-form-item>
              <div class="field-pair">
                <n-form-item label="DCC iş akışı"
                  ><n-select v-model:value="form.dcc_controller" :options="workflows"
                /></n-form-item>
                <n-form-item label="DCC etiketi"
                  ><n-input v-model:value="form.dcc_label"
                /></n-form-item>
                <n-form-item label="DCC Word şablonu"
                  ><n-input v-model:value="form.dcc_template_name" placeholder="Örn. kontrol.docx"
                /></n-form-item>
                <n-form-item label="E-posta şablonu"
                  ><n-input
                    v-model:value="form.mail_template_name"
                    placeholder="Örn. inceleme_mail"
                /></n-form-item>
              </div>
            </n-card>
          </n-form>
        </n-tab-pane>
        <n-tab-pane
          v-if="current && current.capabilities.includes('compliance')"
          name="certificate"
          tab="Sertifika"
        >
          <n-space vertical>
            <CertificationTargetsEditor
              v-if="current.enabled"
              :key="current.slug"
              :project="current.slug"
            />
            <n-text>{{
              current.has_tc_certificate
                ? 'Kayıtlı TC sertifikası yeni PDF ile değiştirilecek.'
                : 'Henüz TC sertifikası yüklenmemiş.'
            }}</n-text>
            <n-text v-if="dirty">Sertifika yüklemeden önce proje değişikliklerini kaydedin.</n-text>
            <n-upload
              :disabled="dirty || saving || conflict"
              accept=".pdf"
              :max="1"
              :default-upload="false"
              @update:file-list="selectPdf"
            >
              <n-button>PDF seç (en fazla 20 MiB)</n-button>
            </n-upload>
            <n-button
              :disabled="!certificate || dirty || conflict"
              :loading="saving"
              @click="upload"
              >Sertifikayı yükle</n-button
            >
          </n-space>
        </n-tab-pane>
        <n-tab-pane v-if="project" name="history" tab="Geçmiş">
          <n-spin v-if="loadingHistory" />
          <n-alert v-else-if="historyError" type="error"
            ><ErrorMessage :message="historyError"
          /></n-alert>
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
          <RecoveryAlert
            v-if="error"
            :message="error"
            :busy="saving"
            :action-label="
              conflict ? errorText('Refresh differences', 'Farkları yenile') : undefined
            "
            @action="compareVersions"
          />
          <n-alert v-if="differences.length" type="warning">
            {{
              errorText(
                'Review the latest values → your draft before saving.',
                'Kaydetmeden önce güncel değerleri ve taslağınızı karşılaştırın.'
              )
            }}
            <ul>
              <li v-for="change in differences" :key="change">{{ change }}</li>
            </ul>
          </n-alert>
          <n-flex justify="end">
            <n-text v-if="pendingArtwork" type="warning"
              >Proje sekmesinde görseli yükleyin veya seçimden vazgeçin.</n-text
            >
            <n-button :disabled="saving || uploading" @click="emit('close')">Vazgeç</n-button>
            <n-button
              :disabled="!dirty || uploading || pendingArtwork || conflict"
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

<style scoped>
.project-status {
  background: v-bind('theme.actionColor');
  padding: 14px 16px;
  border-radius: v-bind('theme.borderRadius');
  margin-bottom: 12px;
}
.field-pair {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(245px, 100%), 1fr));
  column-gap: 16px;
}
.integration + .integration {
  margin-top: 16px;
}
</style>
