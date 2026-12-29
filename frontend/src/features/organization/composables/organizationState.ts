import type { IPerson, IPanel, IProject, IResponsible } from '@/features/organization/models/orgs'
import type { PaginationMeta } from '@/shared/services/pagination'

export interface OrganizationState {
  loading: boolean
  project: string
  sharedPeopleDirectory: boolean
  projects: IProject[]
  panels: IPanel[]
  responsibles: IResponsible[]
  responsiblesCount: number
  responsiblesRequestId: number
  people: IPerson[]
  peoplePagination: PaginationMeta
  peopleFetched: boolean
  peopleRequest: Promise<unknown> | null
  peopleRequestId: number
}

/** Create isolated organization state for one route controller. */
export function createOrganizationState(): OrganizationState {
  return {
    loading: false,
    project: '',
    sharedPeopleDirectory: false,
    projects: [],
    panels: [],
    responsibles: [],
    responsiblesCount: 0,
    responsiblesRequestId: 0,
    people: [],
    peoplePagination: { count: 0, next: null, previous: null },
    peopleFetched: false,
    peopleRequest: null,
    peopleRequestId: 0
  }
}
