<script setup lang="ts">
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import ErrorMessage from '@/shared/components/ErrorMessage.vue'
import FileDropzone from '@/shared/components/FileDropzone.vue'
import RecoveryAlert from '@/shared/components/RecoveryAlert.vue'
import { errorText } from '@/shared/api/errorLanguage'
import { getApiErrorCode } from '@/shared/api/apiError'
import { computed, onScopeDispose, ref, watch } from 'vue'
import {
  Certificate20Regular,
  DocumentText20Regular,
  Link20Regular,
  NumberSymbol20Regular
} from '@vicons/fluent'
import { useIdempotentAction } from '@/shared/composables/useIdempotentAction'
import { sleep } from '@/shared/utils/general'
import { fetchJob, isActiveJobStatus } from '@/features/jobs/api/jobs'
import { NCheckboxGroup, useThemeVars } from 'naive-ui'
import CertificationTargetsEditor from '@/features/compliance/components/CertificationTargetsEditor.vue'
import ProjectArtworkPicker from './ProjectArtworkPicker.vue'
import ProjectFeatureSection from './ProjectFeatureSection.vue'
import { PROJECT_CAPABILITIES } from '../models/projectRegistry'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { formatTurkishDateTime } from '@/shared/utils/time'
import {
  fetchProjectHistory,
  fetchManagedProjects,
  queueDoorsVerification,
  readDoorsVerification,
  saveProject,
  uploadCertificate,
  uploadCoverTemplate,
  type ManagedProject,
  type ProjectChange
} from '../api/projectManagement'
import {
  describeChange,
  fieldNames,
  featureDescriptions,
  featureOptions,
  projectForm,
  projectError
} from '../models/management'

const t = useInterfaceText()

const props = defineProps<{ project?: ManagedProject; projects: ManagedProject[] }>()
const emit = defineEmits<{ close: []; saved: [message: string] }>()
const theme = useThemeVars()
const uploading = ref(false)
const initial = projectForm(props.project)
if (!props.project)
  initial.order = Math.min(
    2147483647,
    props.projects.reduce((max, p) => Math.max(max, p.order), -1) + 1
  )
const form = ref(structuredClone(initial))
function setFeatures(selected: (string | number)[]) {
  // Preserve catalog order so toggling a feature back does not mark the form dirty.
  form.value.capabilities = PROJECT_CAPABILITIES.filter((key) => selected.includes(key))
}
const expandedSections = ref<string[]>(props.project ? [] : ['certification'])
watch(
  () => form.value.capabilities,
  (selected, previous) => {
    expandedSections.value = selected.filter(
      (key) =>
        ['certification', 'doors', 'numarator', 'jira'].includes(key) &&
        (!previous.includes(key) || expandedSections.value.includes(key))
    )
  }
)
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
          `${fieldNames[key] ? t(fieldNames[key]) : key} · ${describeChange(fresh[key], key, t)} → ${describeChange(form.value[key], key, t)}`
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
const verificationRequest = useIdempotentAction()
const verifying = ref<AbortController>()
const review = ref<{
  jobId: string
  slug: string
  version?: number
  path: string
  database: string
  folder: string
}>()
const pathChanged = computed(
  () => form.value.doors_module_path !== (current.value?.doors_module_path ?? '')
)
const canApprove = computed(
  () =>
    form.value.capabilities.includes('certification') && form.value.capabilities.includes('doors')
)
onScopeDispose(() => verifying.value?.abort())
const error = ref<ErrorFeedback>('')
const history = ref<ProjectChange[]>()
const loadingHistory = ref(false)
const historyError = ref<ErrorFeedback>('')
const certificationSelected = computed(() => form.value.capabilities.includes('certification'))
const activeUpload = ref<'pdf' | 'docx'>()
const certificateDisabled = computed(
  () => dirty.value || conflict.value || saving.value || uploading.value
)
const actions = computed<Record<string, string>>(() => ({
  create: t('Created'),
  update: t('Updated'),
  import: t('Imported'),
  group: t('Group changed'),
  certificate: t('Certificate uploaded'),
  cover_template: t('Cover template uploaded')
}))
const workflows = computed(() => [
  { value: '', label: t('Standard') },
  { value: 'flight_manuals_dcc', label: t('Flight manuals') },
  { value: 'gokbey_dcc', label: t('Required panel signatories') },
  { value: 'gokbey_variant_dcc', label: t('Custom assessment panels') },
  { value: 'hurkus_dcc', label: t('Standard panel transfer') }
])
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

async function verifyModule() {
  const controller = new AbortController()
  const signal = controller.signal
  verifying.value = controller
  const { slug, doors_module_path: path } = form.value
  const version = current.value?.version
  try {
    let job = await verificationRequest.run(JSON.stringify([slug, version, path]), (key) =>
      queueDoorsVerification(slug, version, path, key, signal)
    )
    for (let attempt = 0; attempt < 320 && isActiveJobStatus(job.status); attempt++) {
      await sleep(1500)
      signal.throwIfAborted()
      job = await fetchJob(job.id, signal)
    }
    if (isActiveJobStatus(job.status)) {
      error.value = t('Verification timed out. Check the worker status in Job Center.')
      return
    }
    if (job.status !== 'succeeded') {
      error.value =
        job.error_code === 'DOORS_OPEN_MODULE'
          ? t(
              'Could not open the DOORS module. Check the full path and the worker account’s read permission.'
            )
          : job.message || t('Could not verify the DOORS module.')
      return
    }
    const target = await readDoorsVerification(job, path, signal)
    signal.throwIfAborted()
    review.value = {
      jobId: job.id,
      slug,
      version,
      path,
      database: target.database_id,
      folder: path.slice(0, path.lastIndexOf('/'))
    }
  } catch (failure) {
    if (!signal.aborted) throw failure
  } finally {
    verifying.value = undefined
  }
}

async function save(action: 'save' | 'verify' | 'approve' | 'default' = 'save') {
  if (saving.value || uploading.value || conflict.value) return
  const value = form.value
  if (!value.name.trim() || !/^[a-z0-9]+(?:[-_][a-z0-9]+)*$/.test(value.slug)) {
    error.value = errorText(
      'Enter the project name and a valid project code.',
      'Proje adını ve geçerli bir proje kodunu girin.'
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
    if (
      action === 'verify' ||
      (action === 'save' &&
        value.capabilities.includes('doors') &&
        pathChanged.value &&
        value.doors_module_path)
    ) {
      await verifyModule()
      return
    }
    const checked = review.value
    review.value = undefined
    if (action === 'approve' || action === 'default') {
      if (
        !checked ||
        checked.path !== value.doors_module_path ||
        checked.slug !== value.slug ||
        checked.version !== current.value?.version
      ) {
        error.value = t('Project details changed. Verify the module again.')
        return
      }
    }
    await saveProject(
      value,
      current.value?.version,
      action === 'approve' ? checked?.jobId : undefined
    )
    emit('saved', props.project ? t('Project updated.') : t('Project created.'))
  } catch (e) {
    conflict.value = !!current.value && getApiErrorCode(e) === 'PROJECT_CONFLICT'
    error.value = projectError(e, t)
  } finally {
    saving.value = false
  }
}
async function selectProjectFile(file: File, kind: 'pdf' | 'docx') {
  if (!current.value || !certificationSelected.value || certificateDisabled.value) return
  error.value = ''
  if (!file.name.toLowerCase().endsWith('.' + kind) || !file.size || file.size > 20 * 1024 * 1024) {
    const format = kind.toUpperCase()
    error.value = errorText(
      `Choose a non-empty ${format} of up to 20 MiB.`,
      `En fazla 20 MiB boyutunda, boş olmayan bir ${format} seçin.`
    )
    return
  }
  activeUpload.value = kind
  saving.value = true
  try {
    if (kind === 'pdf') {
      await uploadCertificate(current.value, file)
      emit('saved', t('TC certificate uploaded.'))
    } else {
      await uploadCoverTemplate(current.value, file)
      emit('saved', t('Cover page template uploaded.'))
    }
  } catch (e) {
    conflict.value = getApiErrorCode(e) === 'PROJECT_CONFLICT'
    error.value = formatApiErrorFeedback(e)
  } finally {
    activeUpload.value = undefined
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
      :title="project ? t('Edit project') : t('New project')"
      :closable="!saving && !uploading"
    >
      <n-flex class="project-status" justify="space-between" align="center">
        <div>
          <strong>{{ t('Project active') }}</strong>
          <div>
            <n-text depth="3">{{
              form.enabled
                ? t('Authorized users can access this project.')
                : t('The project is hidden. Documents and roles are retained.')
            }}</n-text>
          </div>
        </div>
        <n-switch
          v-model:value="form.enabled"
          :aria-label="t('Project active')"
          :disabled="saving"
        />
      </n-flex>
      <n-tabs type="line" @update:value="loadHistory">
        <n-tab-pane name="project" :tab="t('Project')" display-directive="show">
          <n-form label-placement="top" :disabled="saving">
            <div class="field-pair">
              <n-form-item :label="t('Project name')" required
                ><n-input
                  :value="form.name"
                  @update:value="updateName"
                  :maxlength="255"
                  :aria-label="t('Project name')"
              /></n-form-item>
              <n-form-item :label="t('Project code')" required>
                <n-input
                  v-model:value="form.slug"
                  @update:value="manualSlug = true"
                  :disabled="!!project"
                  :maxlength="50"
                  :aria-label="t('Project code')"
                  :placeholder="t('Lowercase Latin letters, digits, - or _')"
                />
                <template #feedback>{{
                  t('The project code cannot be changed after saving.')
                }}</template>
              </n-form-item>
            </div>
            <n-h3>{{ t('Project picker') }}</n-h3>
            <n-form-item :label="t('Group')"
              ><n-select
                :value="form.group?.key ?? null"
                clearable
                tag
                filterable
                :placeholder="t('Select a group or enter a new group code')"
                :options="groupOptions"
                @update:value="chooseGroup"
            /></n-form-item>
            <n-form-item v-if="form.group" :label="t('Group name')" required
              ><n-input v-model:value="form.group.label"
            /></n-form-item>
            <n-alert v-if="renamingGroup" type="warning">{{
              t('The group name will also change for {count} other projects.').replace(
                '{count}',
                String(otherMembers.length)
              )
            }}</n-alert>
            <n-form-item :label="t('Short label')"
              ><n-input v-model:value="form.label" :placeholder="form.name || t('Project name')"
            /></n-form-item>
            <ProjectArtworkPicker
              v-model:value="form.artwork"
              :disabled="saving"
              @busy="uploading = $event"
            />
          </n-form>
        </n-tab-pane>
        <n-tab-pane name="features" :tab="t('Project features')">
          <n-form :disabled="saving" label-placement="top">
            <NCheckboxGroup
              :value="form.capabilities"
              @update:value="setFeatures"
              :aria-label="t('Project features')"
              :disabled="saving"
            >
              <div class="field-pair features">
                <div v-for="feature in featureOptions(t)" :key="feature.value">
                  <n-checkbox
                    :value="feature.value"
                    :label="feature.label"
                    :aria-describedby="'feature-' + feature.value"
                  />
                  <div class="feature-description" :id="'feature-' + feature.value">
                    <n-text depth="3">{{ t(featureDescriptions[feature.value]) }}</n-text>
                  </div>
                </div>
              </div>
            </NCheckboxGroup>
            <n-collapse
              v-model:expanded-names="expandedSections"
              arrow-placement="right"
              display-directive="show"
              class="feature-sections"
            >
              <ProjectFeatureSection
                v-if="certificationSelected"
                name="certification"
                :icon="Certificate20Regular"
                :title="t('Certification')"
              >
                <template v-if="current?.capabilities.includes('certification')">
                  <n-flex vertical :size="16">
                    <CertificationTargetsEditor
                      v-if="current.enabled"
                      :key="current.slug"
                      :project="current.slug"
                    />
                    <n-flex vertical :size="8">
                      <n-flex align="center" :size="8">
                        <n-text strong>{{ t('TC certificate') }}</n-text>
                        <n-tag
                          size="small"
                          :bordered="false"
                          :type="current.has_tc_certificate ? 'success' : 'default'"
                        >
                          {{ current.has_tc_certificate ? t('Uploaded') : t('Not uploaded') }}
                        </n-tag>
                      </n-flex>
                      <FileDropzone
                        accept=".pdf"
                        :disabled="certificateDisabled"
                        :busy="activeUpload === 'pdf'"
                        :label="t('Drop a PDF here or click to select')"
                        :hint="
                          dirty
                            ? t('Save your project changes before uploading.')
                            : current.has_tc_certificate
                              ? t('Up to 20 MiB · The new PDF replaces the current certificate.')
                              : t('Up to 20 MiB')
                        "
                        @selected="selectProjectFile($event, 'pdf')"
                      />
                    </n-flex>
                    <n-flex vertical :size="8">
                      <n-flex align="center" :size="8">
                        <n-text strong>{{ t('Cover page template') }}</n-text>
                        <n-text
                          v-if="current.cover_template_name"
                          class="template-name"
                          type="success"
                        >
                          {{ current.cover_template_name }}
                        </n-text>
                        <n-tag v-else size="small" :bordered="false">{{ t('Default') }}</n-tag>
                      </n-flex>
                      <n-text depth="3">
                        {{
                          t(
                            'Compliance Docs uses this template when you right-click to create a cover page.'
                          )
                        }}
                        <template v-if="!form.capabilities.includes('office')">{{
                          t('Enable Office to generate cover pages.')
                        }}</template>
                      </n-text>
                      <FileDropzone
                        accept=".docx"
                        :disabled="certificateDisabled"
                        :busy="activeUpload === 'docx'"
                        :label="t('Drop a DOCX here or click to select')"
                        :hint="
                          dirty
                            ? t('Save your project changes before uploading.')
                            : current.cover_template_name
                              ? t('Up to 20 MiB · The new DOCX replaces the current template.')
                              : t('Up to 20 MiB')
                        "
                        @selected="selectProjectFile($event, 'docx')"
                      />
                    </n-flex>
                  </n-flex>
                </template>
                <n-text v-else depth="3">{{
                  t(
                    'Save the project before setting target dates or uploading a TC certificate or cover template.'
                  )
                }}</n-text>
              </ProjectFeatureSection>
              <ProjectFeatureSection
                v-if="form.capabilities.includes('jira')"
                name="jira"
                :icon="Link20Regular"
                :title="t('JIRA and DCC')"
                :help="
                  t(
                    'Use the exact component name from the JIRA issue. The DCC workflow determines how panel data is transferred to Word.'
                  )
                "
              >
                <n-text strong>{{ t('JIRA mapping') }}</n-text>
                <n-form-item :label="t('JIRA component')" class="jira-component"
                  ><n-input
                    v-model:value="form.jira_component"
                    :placeholder="t('e.g. Flight Tests')"
                /></n-form-item>
                <n-text strong>{{ t('DCC document settings') }}</n-text>
                <div class="field-pair dcc-fields">
                  <n-form-item :label="t('DCC workflow')"
                    ><n-select v-model:value="form.dcc_controller" :options="workflows"
                  /></n-form-item>
                  <n-form-item :label="t('DCC label')"
                    ><n-input v-model:value="form.dcc_label"
                  /></n-form-item>
                  <n-form-item
                    v-if="form.capabilities.includes('office')"
                    :label="t('DCC Word template')"
                    :feedback="t('Filename only, ending in .docx')"
                    ><n-input
                      v-model:value="form.dcc_template_name"
                      :placeholder="t('e.g. review.docx')"
                  /></n-form-item>
                  <n-form-item :label="t('Email template')" :feedback="t('Not used for reminders.')"
                    ><n-input
                      v-model:value="form.mail_template_name"
                      :placeholder="t('e.g. review_email')"
                  /></n-form-item>
                </div>
              </ProjectFeatureSection>
              <ProjectFeatureSection
                v-if="form.capabilities.includes('doors')"
                name="doors"
                :icon="DocumentText20Regular"
                :title="t('DOORS')"
              >
                <n-form-item :label="t('Default module path')" :show-feedback="false">
                  <n-input
                    v-model:value="form.doors_module_path"
                    :input-props="{ 'aria-label': t('DOORS module path') }"
                    :maxlength="1024"
                    clearable
                    :placeholder="t('/Project/Folder/Module')"
                  />
                </n-form-item>
                <n-space vertical style="margin-top: 12px">
                  <n-checkbox
                    v-model:checked="form.doors_module_path_editable"
                    :disabled="saving || !form.doors_module_path"
                  >
                    {{ t('Allow users to change the module path during import and export') }}
                  </n-checkbox>
                  <n-text depth="3">
                    {{
                      t(
                        'The worker reads the module when you save. Approve the destination folder separately to allow exports.'
                      )
                    }}
                  </n-text>
                  <n-alert
                    v-if="current?.doors_export_target"
                    :type="pathChanged ? 'warning' : 'info'"
                    :bordered="false"
                  >
                    <div class="doors-value">
                      {{ t('Approved folder') }} · {{ current.doors_export_target.folder_path }}
                    </div>
                    <div class="doors-value">
                      {{ t('Database ID') }} · {{ current.doors_export_target.database_id }}
                    </div>
                    <div v-if="pathChanged">
                      {{ t('Saving the changed path will revoke this approval.') }}
                    </div>
                  </n-alert>
                  <n-button
                    v-if="current && !pathChanged && form.doors_module_path && canApprove"
                    :disabled="saving || uploading || conflict"
                    @click="save('verify')"
                  >
                    {{ t('Verify module and review target') }}
                  </n-button>
                </n-space>
              </ProjectFeatureSection>
              <ProjectFeatureSection
                v-if="form.capabilities.includes('numarator')"
                name="numarator"
                :icon="NumberSymbol20Regular"
                :title="t('Document numbering')"
                :help="
                  t(
                    'Enter each code separately and press Enter, for example CP or DOC-01. Leave blank to use no project-specific format.'
                  )
                "
              >
                <n-form-item :label="t('Document number formats')" :show-feedback="false"
                  ><n-dynamic-tags v-model:value="form.numarator_formats" :max="100"
                /></n-form-item>
              </ProjectFeatureSection>
            </n-collapse>
          </n-form>
        </n-tab-pane>
        <n-tab-pane v-if="project" name="history" :tab="t('History')">
          <n-spin v-if="loadingHistory" />
          <n-alert v-else-if="historyError" type="error"
            ><ErrorMessage :message="historyError"
          /></n-alert>
          <n-empty v-else-if="!history?.length" :description="t('No changes recorded.')" />
          <n-list v-else>
            <n-list-item v-for="change in history" :key="change.version">
              <strong
                >{{ formatTurkishDateTime(change.created_at) }} ·
                {{ actions[change.action] ?? change.action }} · v{{ change.version }}</strong
              >
              <p>
                {{
                  change.fields
                    .map((key) => (fieldNames[key] ? t(fieldNames[key]) : key))
                    .join(', ')
                }}
              </p>
              <n-text depth="3" style="overflow-wrap: anywhere"
                >{{ t('Account') }} {{ change.actor_id ?? '—' }}
                {{ change.import_id ? ' · ' + change.import_id : '' }}</n-text
              >
            </n-list-item>
          </n-list>
        </n-tab-pane>
      </n-tabs>
      <template #footer>
        <n-space vertical style="width: 100%">
          <n-flex v-if="verifying" align="center" justify="space-between">
            <n-text role="status">{{ t('Verifying DOORS module…') }}</n-text>
            <n-button size="small" @click="verifying.abort()">{{ t('Stop waiting') }}</n-button>
          </n-flex>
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
            <n-button :disabled="saving || uploading" @click="emit('close')">{{
              t('Cancel')
            }}</n-button>
            <n-button
              :disabled="!dirty || uploading || conflict"
              :loading="saving"
              type="primary"
              @click="save()"
              >{{ t('Save') }}</n-button
            >
          </n-flex>
        </n-space>
      </template>
    </n-drawer-content>
  </n-drawer>
  <n-modal
    :show="!!review"
    preset="card"
    :title="t('Approve DOORS target')"
    class="app-modal"
    :mask-closable="false"
    @update:show="review = undefined"
  >
    <n-space v-if="review" vertical size="large">
      <n-text>{{ t('The worker read the module. No data was written to DOORS.') }}</n-text>
      <div
        v-for="[label, value] in [
          [t('Project'), form.name],
          [t('Module'), review.path],
          [t('Database ID'), review.database],
          [t('Target folder'), review.folder]
        ]"
        :key="label"
      >
        <n-text depth="3">{{ label }}</n-text>
        <div class="doors-value">{{ value }}</div>
      </div>
      <n-alert v-if="canApprove" type="warning">
        {{ t('Approval allows this project to export to the target folder and its subfolders.') }}
        {{
          form.doors_module_path_editable
            ? t('Authorized users can select another module within this area.')
            : t('Users can only export to the default module.')
        }}
        {{ t('Existing DOORS permissions still apply.') }}
      </n-alert>
      <n-alert v-else type="info">{{
        t('Select Certification and DOORS to approve an export target.')
      }}</n-alert>
      <n-flex justify="end">
        <n-button @click="review = undefined">{{ t('Cancel') }}</n-button>
        <n-button v-if="pathChanged" @click="save('default')">{{
          t('Save without approving target')
        }}</n-button>
        <n-button v-if="canApprove" type="primary" @click="save('approve')">
          {{ t('Approve target and save') }}
        </n-button>
      </n-flex>
    </n-space>
  </n-modal>
</template>

<style scoped>
.template-name {
  overflow-wrap: anywhere;
  min-width: 0;
}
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
.feature-sections:not(:empty) {
  border-block: 1px solid v-bind('theme.dividerColor');
  padding-block: 12px;
}
.jira-component,
.dcc-fields {
  margin-top: 12px;
}
.jira-component {
  border-bottom: 1px solid v-bind('theme.dividerColor');
  margin-bottom: 16px;
}
.doors-value {
  overflow-wrap: anywhere;
}
.features {
  grid-template-columns: repeat(auto-fit, minmax(min(208px, 100%), 1fr));
  row-gap: 16px;
  margin: 8px 0 20px;
}
.feature-description {
  margin-inline-start: 22px;
}
</style>
