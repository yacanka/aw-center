import MarkdownIt from 'markdown-it'

// Only authorized application cards can navigate. Model output must never load external content.
const markdown = new MarkdownIt({ html: false, linkify: false, breaks: true }).disable([
  'link',
  'image',
  'autolink',
  'reference'
])

export function renderAssistantMarkdown(answer: string): string {
  return markdown.render(answer)
}
