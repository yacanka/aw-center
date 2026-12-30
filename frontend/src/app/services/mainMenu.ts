import type { RouteLocationNormalizedLoaded } from 'vue-router'
import { h, type Component, type ComputedRef, type InjectionKey } from 'vue'
import { NIcon, type MenuOption } from 'naive-ui'
import {
  ArrowRepeatAll24Regular,
  Book24Regular,
  Code24Regular,
  Cut24Regular,
  Document24Regular,
  Door20Regular,
  Edit24Regular,
  Folder24Regular,
  Settings24Regular,
  Toolbox24Regular,
  FormNew24Regular,
  Glasses24Regular,
  Home24Regular,
  ImageMultiple24Regular,
  LinkSquare24Regular,
  Mail24Regular,
  People24Regular,
  PeopleAudience24Regular,
  ChartMultiple24Regular,
  DocumentCopy24Regular,
  ClipboardTask24Regular,
  Search24Regular,
  Board24Regular,
  DocumentPdf24Regular
} from '@vicons/fluent'
import JiraIcon from '@/app/components/icons/JiraIcon.vue'
import type { ProjectRegistryItem } from '@/features/projects/models/projectRegistry'
import type {
  InterfaceText,
  InterfaceTextKey
} from '@/features/session/composables/useInterfaceText'
import type { IUser } from '@/features/session/models/auth'
import {
  filterNavigationByAccess,
  hasEffectivePermission
} from '@/features/session/services/accessPolicy'

export type ProjectMenuOption = MenuOption & {
  name: string
  hint?: string
  children?: ProjectMenuOption[]
}

export const MAIN_MENU_OPTIONS_KEY: InjectionKey<ComputedRef<ProjectMenuOption[]>> =
  Symbol('mainMenuOptions')

export const HOME_MENU_PATH = '/home'
export const EXPANDED_SIDEBAR_MENU_THEME = { itemHeight: '34px' } as const
export const SIDEBAR_MENU_GEOMETRY = {
  collapsedWidth: 64,
  collapsedIconSize: 22,
  rootIndent: 16,
  indent: 16
} as const

/** Map page and tab routes to the corresponding sidebar entry. */
export function menuKey(route: RouteLocationNormalizedLoaded): string {
  if (
    route.name === 'compdocs' ||
    (route.name === 'compdocsHome' && route.query.view === 'documents')
  )
    return '/compdocs/home?view=documents'
  if (route.name === 'certificationProject') return '/compdocs/home'
  if (route.name !== 'jira') return route.path
  const tab = route.query.jira_tab
  if (tab === 'excelSubtask') return '/jira?jira_tab=subtask'
  if (tab === 'templateLibrary' || (!tab && route.query.document_job))
    return '/jira?jira_tab=documents'
  return typeof tab === 'string' ? '/jira?jira_tab=' + tab : '/jira'
}

/** Reuse the same access-filtered destinations for the sidebar, suggestions and quick commands. */
export function createMainMenuOptions(
  projects: ProjectRegistryItem[],
  user: IUser,
  organizationAvailable = false,
  t: InterfaceText = (key) => key
): ProjectMenuOption[] {
  const certification: ProjectMenuOption[] = []
  if (projects.length) {
    certification.push(
      item(
        'Dashboard',
        '/compdocs/home',
        ChartMultiple24Regular,
        'Monitor certification progress, delays and risks.'
      ),
      item(
        'Compliance Docs',
        '/compdocs/home?view=documents',
        Book24Regular,
        'Open a project register and follow documents for revision and delivery alerts.'
      )
    )
  }
  if (!user.dashboard_only)
    certification.push(
      item(
        'Panels & Contacts',
        '/contacts',
        PeopleAudience24Regular,
        'Find panel members and project responsibilities.'
      )
    )

  const contactAdmin =
    !user.dashboard_only &&
    (organizationAvailable ||
      user.is_superuser ||
      (user.is_staff && hasEffectivePermission(user, 'orgs.manage_project_roles')))
  return filterNavigationByAccess<ProjectMenuOption>(
    [
      item(
        'Home',
        HOME_MENU_PATH,
        Home24Regular,
        'Find tools, ask the assistant or review alerts.'
      ),
      item(
        'My Jobs',
        '/jobs',
        ArrowRepeatAll24Regular,
        'Track background jobs and download results.'
      ),
      section('Certification', certification),
      section('Change Management', [
        item(
          'ECR from Email',
          '/accelerator/outlook',
          Mail24Regular,
          'Read Outlook messages and review ECR attachments from CRB emails.'
        ),
        item(
          'ECR from PDF',
          '/task/ecr',
          DocumentPdf24Regular,
          'Review an ECR PDF before publishing to JIRA.'
        ),
        item(
          'JIRA Tools',
          '/jira',
          JiraIcon,
          'Track issues, create subtasks and prepare documents.',
          [
            item(
              'Track Issues',
              '/jira?jira_tab=watcher',
              Glasses24Regular,
              'Monitor issues and subtasks and send reminders.'
            ),
            item(
              'Create Subtasks',
              '/jira?jira_tab=subtask',
              ClipboardTask24Regular,
              'Create JIRA subtasks from a saved list or Excel.'
            ),
            item(
              'Meeting Minutes',
              '/jira?jira_tab=minutes',
              People24Regular,
              'Review meeting decisions and action items.'
            ),
            item(
              'Generate DCC',
              '/jira?jira_tab=jira',
              Document24Regular,
              'Generate a DCC document from a JIRA issue.'
            )
          ]
        )
      ]),
      section('Engineering', [
        item(
          'Revision Lookup',
          '/teamcenter',
          Search24Regular,
          'Check one or more documents in DocProof and Teamcenter.'
        ),
        item(
          'DOORS Tools',
          '/doors',
          Door20Regular,
          'Match requirements and generate DXL scripts.',
          [
            {
              ...item(
                'DOORS Agent',
                '/doors/agent',
                Glasses24Regular,
                'Coming soon · Module quality checks with AI assistance.'
              ),
              disabled: true
            },
            item(
              'PoC Matching',
              '/doors/poclinker',
              LinkSquare24Regular,
              'Match requirements to PoCs and preview links.'
            ),
            item(
              'Generate DXL',
              '/doors/scripter',
              Code24Regular,
              'Generate a DOORS script from Excel column mappings.'
            )
          ]
        ),
        item(
          'DDF Review',
          '/ddfAssistant',
          FormNew24Regular,
          'Review and assess document comments.'
        )
      ]),
      section('Document Tools', [
        item(
          'Compare Files',
          '/compare',
          DocumentCopy24Regular,
          'Compare two Word, Excel or PDF files.'
        ),
        item('Split PDF', '/pdf/split', Cut24Regular, 'Divide a PDF into smaller files.'),
        ...(projects.length || (user.is_superuser && !user.dashboard_only)
          ? [
              item(
                'Cover Page',
                '/compdocs/coverpagecreator',
                Document24Regular,
                'Create cover pages from an Excel workbook.'
              )
            ]
          : []),
        item(
          'More Tools',
          '/tools',
          Toolbox24Regular,
          'Convert media, draw diagrams and browse slides.',
          [
            item(
              'Convert Media',
              '/media-converter',
              ImageMultiple24Regular,
              'Convert images and videos to another format.'
            ),
            item('Create Diagrams', '/mermaid', Edit24Regular, 'Create diagrams with Mermaid.'),
            item(
              'Slide Gallery',
              '/pptxGallery',
              Board24Regular,
              'Upload and browse PowerPoint presentations.'
            )
          ]
        )
      ]),
      { key: 'utilities', type: 'divider', name: 'utilities' },
      item(
        'My Connections',
        '/integrations',
        LinkSquare24Regular,
        'Open Integration Hub to manage connections and check service status.'
      ),
      item(
        'Administration',
        '/administration',
        Settings24Regular,
        'Open the administrative tools available to you.',
        [
          item(
            'Project Reports',
            '/management-reports',
            ChartMultiple24Regular,
            'Compare weekly performance for one project and download saved reports.'
          ),
          item(
            'JIRA Documents',
            '/jira?jira_tab=documents',
            Document24Regular,
            'Generate documents from JIRA templates or manage the template library.'
          ),
          item(
            'Projects',
            '/projects',
            Folder24Regular,
            'Manage the project catalog and configuration.'
          ),
          item(
            'Users & Roles',
            '/users',
            People24Regular,
            'Manage accounts, roles and permissions.'
          ),
          ...(contactAdmin
            ? [
                item(
                  'Contact admin',
                  '/organization',
                  PeopleAudience24Regular,
                  'Review people, assignments and project access.'
                )
              ]
            : [])
        ]
      ),
      item(
        'Developer Tools',
        '/developer',
        Code24Regular,
        'Open technical integration and test tools.',
        [
          item(
            'Teamcenter',
            '/developer/teamcenter',
            Glasses24Regular,
            'Inspect Teamcenter objects and verify the integration.'
          ),
          item('DOORS', '/developer/doors', Door20Regular, 'Run DOORS automation jobs.'),
          item(
            'Test Data',
            '/developer/test-data',
            Code24Regular,
            'Manage the development test dataset.'
          )
        ]
      )
    ],
    user
  )

  function section(label: InterfaceTextKey, children: ProjectMenuOption[]): ProjectMenuOption {
    return { type: 'group', label: t(label), key: label, name: label, children }
  }

  function item(
    label: InterfaceTextKey,
    key: string,
    icon: Component,
    hint: InterfaceTextKey,
    children?: ProjectMenuOption[]
  ): ProjectMenuOption {
    return {
      label: t(label),
      key,
      name: label,
      hint: t(hint),
      icon: () => h(NIcon, null, { default: () => h(icon) }),
      children
    }
  }
}
