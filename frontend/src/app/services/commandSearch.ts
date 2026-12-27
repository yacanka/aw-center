export interface CommandSource {
  key?: string | number
  label?: unknown
  name?: string
  type?: string
  disabled?: boolean
  children?: CommandSource[]
}

export interface NavigationCommand {
  path: string
  label: string
  category: string
  searchText: string
}

const MAX_QUERY_LENGTH = 80
const MAX_RESULTS = 25

const COMMAND_ALIASES: Record<string, string> = {
  '/management-reports': 'yonetim ust rapor haftalik executive weekly portfolio pdf',
  '/compdocs/home?view=documents': 'uyumluluk belge dokuman takip documents register',
  '/task/ecr': 'ecr change review pdf degisiklik',
  '/jira?jira_tab=watcher': 'jira watcher takip hatirlatma reminder',
  '/jira?jira_tab=subtask': 'jira subtask excel alt gorev olustur',
  '/jira?jira_tab=minutes': 'jira toplanti tutanak tutanag minutes',
  '/jira?jira_tab=jira': 'jira dcc creator',
  '/jira?jira_tab=documents': 'jira templates library belge sablon',
  '/compdocs/home':
    'uyumluluk belge dashboard panel risk oncelik takvim teslimat durum akis bekleyen gun',
  '/integrations':
    'integration hub baglanti kopru servis durum health jira doors teamcenter docproof',
  '/jobs': 'islem kuyruk gorev gecmis retry tekrar iptal artifact workflow otomasyon akis',
  '/accelerator/outlook': 'mail eposta msg ecr task gorev',
  '/jira': 'ecr change degisiklik dcc watcher session issue task documents template belge sablon',
  '/doors/poclinker': 'gereksinim requirement link baglanti poc',
  '/doors/agent': 'gereksinim requirement nesne object',
  '/doors/scripter': 'dxl script kod generator',
  '/teamcenter': 'docproof teamcenter revizyon plm urun product lifecycle dokuman issue revision',
  '/developer/teamcenter': 'plm developer integration agent test',
  '/compare': 'excel word pdf xlsx docx karsilastir fark spreadsheet belge dokuman',
  '/pdf/split': 'bol ayir parca dokuman',
  '/media-converter': 'video resim donustur convert image',
  '/mermaid': 'mermaid diyagram diagram sema şema akis akış flowchart sequence gantt',
  '/ddfAssistant': 'ddf asistan excel jira',
  '/pptxGallery': 'powerpoint sunum slayt galeri',
  '/projects': 'projeler proje katalog',
  '/contacts': 'rehber kisi panel proje sorumlu eposta iletisim',
  '/organization': 'organizasyon kisi panel proje atama yetki izin',
  '/users': 'kullanici uye davet invitation yetki rol grup',
  '/settings': 'ayar tercih sifre password tema'
}

// Extra action words for free-form prompts. Keys never create navigation targets.
const PROMPT_TERMS: Record<string, string> = {
  '/compare': 'kiyasla degisiklik difference changes comparison',
  '/pdf/split': 'parcala ayirma divide separate',
  '/jira': 'toplanti tutanak tutanag alt gorev subtask meeting minutes',
  '/jobs': 'sonuc tamamlan indir download output result process history',
  '/integrations': 'baglan connection connect',
  '/accelerator/outlook': 'ekleri ileti attachment email',
  '/media-converter': 'cevir resmi fotograf photo conversion',
  '/compdocs/home?view=documents': 'uyumluluk belge dokuman takip documents register',
  '/compdocs/home': 'sertifika geciken revizyon certification',
  '/compdocs/coverpagecreator': 'kapak sayfa',
  '/pptxGallery': 'presentation slides',
  '/settings': 'parola language dil settings'
}

/** Convert nested menu options into safe, navigable leaf commands. */
export function buildNavigationCommands(options: CommandSource[]): NavigationCommand[] {
  return options.flatMap((option) => commandFromOption(option, []))
}

/** Rank navigation commands using normalized labels, categories, paths, and aliases. */
export function searchNavigationCommands(
  commands: NavigationCommand[],
  query: string,
  limit = 10
): NavigationCommand[] {
  const normalizedQuery = normalizeSearchText(query).slice(0, MAX_QUERY_LENGTH)
  const boundedLimit = Math.max(0, Math.min(limit, MAX_RESULTS))
  if (!normalizedQuery) return commands.slice(0, boundedLimit)
  return commands
    .map((command) => ({ command, score: commandScore(command, normalizedQuery) }))
    .filter((candidate) => candidate.score > 0)
    .sort(compareCandidates)
    .slice(0, boundedLimit)
    .map((candidate) => candidate.command)
}

/** Rank only the supplied authorized tools. Unknown words in a sentence don't veto matches. */
export function suggestApplications(
  commands: NavigationCommand[],
  draft: string
): NavigationCommand[] {
  const query = normalizeSearchText(draft.slice(0, 4000))
  const words = query.split(' ')
  const terms = [...new Set(words.filter((word) => word.length >= 3 && word.length <= 40))]
  const last = words.at(-1)
  if (last && last.length <= 2 && !terms.length) terms.push(last)
  if (!terms.length) return []
  const tools = commands.filter((command) => command.path !== '/home')
  const exact = tools.filter((tool) => normalizeSearchText(tool.label) === query)
  if (exact.length === 1) return exact
  const recentTerms = terms.slice(-24)
  const candidates = tools
    .map((command) => ({ command, score: promptScore(command, recentTerms) }))
    .filter(({ score }) => score > 0)
    .sort(compareCandidates)
  if (!candidates.length && terms.length === 1 && terms[0].length >= 5) {
    return searchNavigationCommands(tools, terms[0], 3)
  }
  // Keep close alternatives for ambiguous prompts, but drop incidental word matches.
  const minimumScore = (candidates[0]?.score ?? 0) * 0.65
  return candidates
    .filter(({ score }) => score >= minimumScore)
    .slice(0, 3)
    .map(({ command }) => command)
}

function promptScore(command: NavigationCommand, terms: string[]): number {
  const label = normalizeSearchText(command.label).split(' ')
  const tokens = (command.searchText + ' ' + (PROMPT_TERMS[command.path] || '')).split(' ')
  return terms.reduce((total, term) => {
    if (label.includes(term)) return total + 8
    if (tokens.includes(term)) return total + 6
    // Match an unfinished word or an inflected form such as "belgelerimi".
    const partial = tokens.some(
      (token) => token.length >= 3 && (token.startsWith(term) || term.startsWith(token))
    )
    return partial ? total + 5 : total
  }, 0)
}

/** Put valid recent commands first without duplicating or inventing routes. */
export function prioritizeRecentCommands(
  commands: NavigationCommand[],
  recentPaths: string[]
): NavigationCommand[] {
  const recentOrder = new Map(recentPaths.map((path, index) => [path, index]))
  return commands
    .map((command, index) => ({ command, index }))
    .sort((left, right) => compareRecent(left, right, recentOrder))
    .map(({ command }) => command)
}

/** Select recent then default authorized commands for the application home. */
export function selectQuickAccessCommands(
  commands: NavigationCommand[],
  recentPaths: string[],
  limit = 6
): NavigationCommand[] {
  const candidates = commands.filter((command) => command.path !== '/home')
  const commandsByPath = new Map(candidates.map((command) => [command.path, command]))
  const recent = recentPaths.flatMap((path) => {
    const command = commandsByPath.get(path)
    return command ? [command] : []
  })
  const recentPathsSet = new Set(recent.map((command) => command.path))
  const defaults = candidates.filter((command) => !recentPathsSet.has(command.path))
  return [...recent, ...defaults].slice(0, Math.max(0, Math.min(limit, MAX_RESULTS)))
}

/** Add a route to bounded most-recent-first command history. */
export function mergeRecentCommand(recentPaths: string[], path: string, limit = 6): string[] {
  return [path, ...recentPaths.filter((recentPath) => recentPath !== path)].slice(0, limit)
}

/** Normalize user-entered text for accent and punctuation independent matching. */
export function normalizeSearchText(value: string): string {
  return value
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLocaleLowerCase('tr-TR')
    .replace(/ı/g, 'i')
    .replace(/[^a-z0-9]+/g, ' ')
    .trim()
}

function commandFromOption(option: CommandSource, parents: string[]): NavigationCommand[] {
  if (option.type === 'divider' || option.disabled) return []
  const label = typeof option.label === 'string' ? option.label : ''
  if (option.children?.length) {
    const categories = label && option.type !== 'group' ? [...parents, label] : parents
    return option.children.flatMap((child) => commandFromOption(child, categories))
  }
  if (!label || typeof option.key !== 'string' || !option.key.startsWith('/')) return []
  return [createCommand(option.key, label, parents.join(' › '), option.name)]
}

function createCommand(
  path: string,
  label: string,
  category: string,
  name = ''
): NavigationCommand {
  const searchable = [label, category, path, name, COMMAND_ALIASES[path] || ''].join(' ')
  return { path, label, category, searchText: normalizeSearchText(searchable) }
}

function commandScore(command: NavigationCommand, query: string): number {
  const label = normalizeSearchText(command.label)
  if (label === query) return 500
  if (label.startsWith(query)) return 400
  if (command.searchText.includes(query)) return 300
  if (queryTokensMatch(command.searchText, query)) return 200
  return fuzzyScore(command.searchText, query)
}

function queryTokensMatch(searchText: string, query: string): boolean {
  return query.split(' ').every((token) => searchText.includes(token))
}

function fuzzyScore(searchText: string, query: string): number {
  if (query.length < 4) return 0
  const threshold = Math.max(1, Math.floor(query.length / 4))
  const distances = searchText.split(' ').map((word) => editDistance(word, query))
  const distance = Math.min(...distances)
  return distance <= threshold ? 100 - distance : 0
}

function editDistance(left: string, right: string): number {
  let previous = Array.from({ length: right.length + 1 }, (_, index) => index)
  for (let leftIndex = 1; leftIndex <= left.length; leftIndex += 1) {
    const current = [leftIndex]
    for (let rightIndex = 1; rightIndex <= right.length; rightIndex += 1) {
      const substitution =
        previous[rightIndex - 1] + Number(left[leftIndex - 1] !== right[rightIndex - 1])
      current[rightIndex] = Math.min(
        previous[rightIndex] + 1,
        current[rightIndex - 1] + 1,
        substitution
      )
    }
    previous = current
  }
  return previous[right.length]
}

function compareCandidates(
  left: { command: NavigationCommand; score: number },
  right: { command: NavigationCommand; score: number }
): number {
  return right.score - left.score || left.command.label.localeCompare(right.command.label)
}

function compareRecent(
  left: { command: NavigationCommand; index: number },
  right: { command: NavigationCommand; index: number },
  recentOrder: Map<string, number>
): number {
  const leftOrder = recentOrder.get(left.command.path) ?? Number.MAX_SAFE_INTEGER
  const rightOrder = recentOrder.get(right.command.path) ?? Number.MAX_SAFE_INTEGER
  return leftOrder - rightOrder || left.index - right.index
}
