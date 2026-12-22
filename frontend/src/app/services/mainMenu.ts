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
  PeopleAudience24Regular
} from '@vicons/fluent'
import { Pdf } from '@/app/stores/iconStore'
import JiraIcon from '@/app/components/icons/JiraIcon.vue'
import type { ProjectRegistryItem } from '@/features/projects/models/projectRegistry'
import type { IUser } from '@/features/session/models/auth'
import { filterNavigationByAccess } from '@/features/session/services/accessPolicy'

export type ProjectMenuOption = MenuOption & {
  name: string
  children?: ProjectMenuOption[]
}

export const MAIN_MENU_OPTIONS_KEY: InjectionKey<ComputedRef<ProjectMenuOption[]>> =
  Symbol('mainMenuOptions')

/** Build the application menu from the authorized project registry. */
export function createMainMenuOptions(
  projects: ProjectRegistryItem[],
  user: IUser,
  organizationAvailable = false
): ProjectMenuOption[] {
  const options = [
    ...primaryOptions(),
    { key: 'divider1', type: 'divider', name: 'mainDivider' },
    ...workflowOptions(projects, organizationAvailable),
    ...administrationOptions()
  ]
  return filterNavigationByAccess(options, user)
}

function primaryOptions(): ProjectMenuOption[] {
  return [
    menuItem('AW Center', '/home', 'aw center', Home24Regular),
    menuItem('Integration Hub', '/integrations', 'integrations', LinkSquare24Regular),
    menuItem('Job Center', '/jobs', 'jobs', ArrowRepeatAll24Regular),
    menuItem('Management Reports', '/management-reports', 'managementReports', Document24Regular)
  ]
}

function workflowOptions(
  projects: ProjectRegistryItem[],
  organizationAvailable: boolean
): ProjectMenuOption[] {
  const options: ProjectMenuOption[] = []
  if (projects.length) {
    options.push(
      menuItem('Certification Dashboard', '/compdocs/home', 'compdocsHome', Book24Regular)
    )
  }
  options.push(
    menuItem('Outlook', '/accelerator/outlook', 'outlook', Mail24Regular),
    menuItem('JIRA', '/jira', 'jira', JiraIcon),
    doorsGroup(),
    menuItem('Teamcenter', '/teamcenter', 'teamcenter', Glasses24Regular),
    groupItem('Office', '/office', 'office', Folder24Regular, [
      menuItem('Compare', '/compare', 'compare', ArrowRepeatAll24Regular),
      groupItem('PDF', '/pdf', 'pdf', Pdf, [menuItem('Split', '/pdf/split', 'split', Cut24Regular)])
    ]),
    groupItem('Tools', '/tools', 'tools', Toolbox24Regular, [
      menuItem('Media Converter', '/media-converter', 'mediaConverter', ImageMultiple24Regular),
      menuItem('Mermaid Atölyesi', '/mermaid', 'mermaid', FormNew24Regular),
      menuItem('PowerPoint Gallery', '/pptxGallery', 'pptxgallery', ImageMultiple24Regular),
      menuItem('DDF Assistant', '/ddfAssistant', 'ddf', FormNew24Regular)
    ])
  )
  if (organizationAvailable) {
    options.push(menuItem('Organization', '/organization', 'organization', PeopleAudience24Regular))
  }
  return options
}

function administrationOptions(): ProjectMenuOption[] {
  return [
    groupItem('Administration', '/administration', 'administration', Settings24Regular, [
      menuItem('Projects', '/projects', 'projects', Book24Regular),
      menuItem('Users', '/users', 'users', People24Regular)
    ]),
    developerGroup()
  ]
}

function doorsGroup(): ProjectMenuOption {
  return groupItem('DOORS', '/doors', 'doors', Door20Regular, [
    menuItem('PoC Linker', '/doors/poclinker', 'pocLinker', LinkSquare24Regular),
    menuItem('Agent', '/doors/agent', 'agent', Glasses24Regular),
    menuItem('DXL Generator', '/doors/scripter', 'scripter', Edit24Regular)
  ])
}

function developerGroup(): ProjectMenuOption {
  return groupItem('Developer', '/developer', 'developer', Code24Regular, [
    menuItem('Teamcenter', '/developer/teamcenter', 'teamcenterAgent', Glasses24Regular),
    menuItem('DOORS', '/developer/doors', 'developerDoors', Door20Regular),
    menuItem('Test Data', '/developer/test-data', 'developerTestData', Code24Regular)
  ])
}

function groupItem(
  label: string,
  key: string,
  name: string,
  icon: Component,
  children: ProjectMenuOption[]
): ProjectMenuOption {
  return { label, key, name, icon: renderIcon(icon), children }
}

function menuItem(label: string, key: string, name: string, icon: Component): ProjectMenuOption {
  return { label, key, name, icon: renderIcon(icon) }
}

function renderIcon(iconAsset: Component) {
  return () => h(NIcon, null, { default: () => h(iconAsset) })
}
