import { computed, ref } from 'vue'
import { matchEcrProject } from '../models/ecr'
import { useLatestRequest } from '@/shared/composables/useLatestRequest'
import { formatApiErrorFeedback, type ErrorFeedback } from '@/shared/api/apiError'
import { useProjectCatalogStore } from '@/features/projects/stores/projectCatalog'
import {
  downloadOutlookPdfAttachment,
  isPdfAttachment
} from '@/features/tools/api/outlookAttachmentFiles'
import type { IAttachment } from '@/features/tools/models/outlook'
import { previewEcrPdf, type EcrSnapshot, type EcrWorkflow } from '../api/ecrWorkflows'
import type { JiraFieldValue } from '../models/jira'
import { useIdempotentAction } from '@/shared/composables/useIdempotentAction'

export interface MailDocument {
  name: string
  file?: File
  error?: ErrorFeedback
  skipped?: boolean
  review?: MailReview
}

export interface MailReview {
  original: EcrSnapshot
  values: EcrSnapshot
  projects: string[]
  projectKey: string
  fields: Record<string, JiraFieldValue>
  creation: ReturnType<typeof useIdempotentAction>
  workflow?: EcrWorkflow
  rejected?: boolean
}

/** Read each capability once. Keep good PDFs when a different attachment needs replacing. */
export function useMailEcrDocuments() {
  const catalog = useProjectCatalogStore()
  const lifetime = useLatestRequest()
  const documents = ref<MailDocument[]>([])
  const reading = ref(false)
  const progress = ref('')
  const options = computed(() =>
    catalog.jiraProjects
      .filter((p) => catalog.hasJiraRole(p.slug, 'publisher'))
      .map((p) => ({ label: p.name, value: p.slug }))
  )
  const reviews = computed(() => documents.value.flatMap((doc) => (doc.review ? [doc.review] : [])))
  const needsFile = computed(
    () => !reviews.value.length || documents.value.some((doc) => !doc.review && !doc.skipped)
  )

  async function parse(doc: MailDocument, file: File) {
    doc.file = file
    doc.name = file.name
    doc.error = ''
    doc.skipped = false
    const { snapshot, project_key } = await previewEcrPdf(file)
    doc.review = {
      original: snapshot,
      values: { ...snapshot },
      projects: matchEcrProject(snapshot.project, options.value),
      projectKey: project_key,
      fields: {},
      creation: useIdempotentAction()
    }
  }

  async function read(attachments: IAttachment[], consumed: (key: string) => void) {
    if (reading.value || documents.value.length) return
    reading.value = true
    const current = lifetime.begin()
    const pdfs = attachments.filter(isPdfAttachment)
    try {
      for (const [index, attachment] of pdfs.entries()) {
        if (!current()) return
        progress.value = `Reading ${index + 1} of ${pdfs.length} · ${attachment.name}`
        const doc: MailDocument = { name: attachment.name }
        try {
          const file = await downloadOutlookPdfAttachment(attachment)
          if (!current()) return
          if (attachment.download_capability) consumed(attachment.download_capability)
          await parse(doc, file)
        } catch (error) {
          doc.error = formatApiErrorFeedback(error)
        }
        if (current()) documents.value.push(doc)
      }
    } finally {
      if (current()) reading.value = false
    }
  }

  async function replace(doc: MailDocument, file: File) {
    if (reading.value || doc.review) return
    reading.value = true
    progress.value = `Reading ${file.name}`
    try {
      await parse(doc, file)
    } catch (error) {
      doc.error = formatApiErrorFeedback(error)
    } finally {
      reading.value = false
    }
  }

  return { documents, reviews, needsFile, options, reading, progress, read, replace }
}
