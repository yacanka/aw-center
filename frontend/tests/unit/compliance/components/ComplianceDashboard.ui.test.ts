// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h, type PropType } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type {
  DashboardPanel,
  DashboardRiskPageQuery
} from '@/features/compliance/models/compdocDashboard'
import { dashboardRiskPage, dashboardSummary } from '../../../fixtures/compdocDashboard.fixtures'

const mocks = vi.hoisted(() => ({
  fetch: vi.fn(),
  risks: vi.fn(),
  push: vi.fn(),
  warning: vi.fn()
}))
vi.mock('naive-ui', () => ({
  NTable: { template: '<table><slot /></table>' },
  NEmpty: { name: 'NEmpty', template: '<div />' },
  useMessage: () => ({ warning: mocks.warning }),
  useThemeVars: () => ({
    value: { textColor3: '#888', cardColor: '#fff', errorColor: '#d03050', successColor: '#18a058' }
  })
}))
vi.mock('vue-router', () => ({ useRouter: () => ({ push: mocks.push }) }))
vi.mock('vue-chartjs', () => {
  function chart(name: string) {
    return defineComponent({
      name,
      props: ['data', 'options', 'plugins'],
      render: () => h('canvas')
    })
  }
  return { Doughnut: chart('DoughnutChart'), Line: chart('LineChart'), Bar: chart('BarChart') }
})

import ComplianceDashboard from '@/features/compliance/components/ComplianceDashboard.vue'
import CompDocTimelineDashboard from '@/features/compliance/components/CompDocTimelineDashboard.vue'
import CompDocRiskDashboard from '@/features/compliance/components/CompDocRiskDashboard.vue'
import CompDocPanelDashboard from '@/features/compliance/components/CompDocPanelDashboard.vue'
import CompDocStatusDashboard from '@/features/compliance/components/CompDocStatusDashboard.vue'

const Slot = { template: '<div><slot name="header" /><slot /></div>' }
const Table = defineComponent({
  props: {
    data: { type: Array as PropType<DashboardPanel[]>, required: true },
    rowProps: { type: Function as PropType<(row: DashboardPanel) => object>, required: true }
  },
  setup: (props) => () =>
    h(
      'table',
      props.data.map((row) =>
        h('tr', { ...props.rowProps(row), key: row.id }, [h('td', `${row.panel} ${row.ata}`)])
      )
    )
})
const stubs = {
  NTabs: { props: ['value'], emits: ['update:value'], template: '<div><slot /></div>' },
  NTabPane: true,
  NTab: Slot,
  NSpin: Slot,
  NEmpty: true,
  NGrid: Slot,
  NGi: Slot,
  NStatistic: true,
  NAlert: Slot,
  NFlex: Slot,
  NText: Slot,
  NCard: {
    props: ['title'],
    template: '<div><slot name="header">{{ title }}</slot><slot /></div>'
  },
  NScrollbar: Slot,
  NDataTable: Table,
  NProgress: true,
  NTag: {
    name: 'NTag',
    props: ['color', 'type'],
    emits: ['close'],
    template: '<span><slot /><button @click="$emit(\'close\')">Clear scope</button></span>'
  },
  NButton: { template: '<button><slot /></button>' },
  RouterLink: { props: ['to'], template: '<a href="#"><slot /></a>' },
  NSelect: {
    name: 'NSelect',
    props: ['value', 'options'],
    emits: ['update:value'],
    template: '<select />'
  },
  NPagination: {
    name: 'NPagination',
    props: ['itemCount', 'page'],
    emits: ['update:page'],
    template: '<div />'
  },
  NCollapse: Slot,
  NCollapseItem: Slot
}

describe('compliance dashboard scope', () => {
  const wrappers: ReturnType<typeof mount>[] = []
  beforeEach(() => {
    vi.resetAllMocks()
    localStorage.clear()
    mocks.fetch.mockImplementation(async (project) => dashboardSummary(project))
    mocks.risks.mockImplementation(async (project, query) =>
      dashboardRiskPage(dashboardSummary(project).risk.priorities, query)
    )
  })
  afterEach(() => wrappers.splice(0).forEach((wrapper) => wrapper.unmount()))

  async function dashboard(mode = 'ata') {
    const wrapper = mount(ComplianceDashboard, {
      props: {
        project: 'ozgur',
        themeName: 'light',
        loadDashboard: mocks.fetch,
        loadRisks: mocks.risks
      },
      global: { stubs }
    })
    wrappers.push(wrapper)
    await flushPromises()
    if (wrapper.findComponent(CompDocPanelDashboard).exists())
      wrapper.findComponent(CompDocPanelDashboard).vm.$emit('update:mode', mode)
    await flushPromises()
    return wrapper
  }

  async function switchView(wrapper: ReturnType<typeof mount>, view: 'executive' | 'detailed') {
    wrapper.findComponent(stubs.NTabs).vm.$emit('update:value', view)
    await flushPromises()
  }

  it('shares compact metrics and scope, loading risks and quality only in the executive view', async () => {
    const wrapper = await dashboard()
    expect(wrapper.findAll('.metrics .metric')).toHaveLength(5)
    expect(wrapper.find('.metrics').text()).toContain('Total documents')
    expect(wrapper.find('.risk-card').exists()).toBe(false)
    expect(wrapper.find('.quality-link').exists()).toBe(false)
    expect(mocks.risks).not.toHaveBeenCalled()
    wrapper.findComponent(stubs.NSelect).vm.$emit('update:value', 'panel-1')
    await flushPromises()
    expect(wrapper.findComponent(CompDocTimelineDashboard).props('documentCount')).toBe(1)
    await switchView(wrapper, 'executive')
    expect(wrapper.find('.dashboard-grid').exists()).toBe(false)
    expect(wrapper.find('.panel-breakdown').exists()).toBe(false)
    expect(wrapper.find('.metrics .metric').text()).toContain('1')
    expect(wrapper.find('.risk-card').exists()).toBe(true)
    expect(wrapper.text()).not.toContain('Top 10 risk priorities')
    expect(mocks.risks.mock.lastCall![1]).toMatchObject({ panel_id: 'panel-1' })
    await switchView(wrapper, 'detailed')
    expect(wrapper.findComponent(CompDocTimelineDashboard).props('documentCount')).toBe(1)
  })

  it('filters CAT arcs and underlying links by publication with blank categories and panel scope', async () => {
    const summary = dashboardSummary()
    const scope = summary.panels[0].analytics
    scope.cat_counts = { A: 1, '': 2 }
    scope.publication.issued.cat_counts = { A: 1 }
    scope.publication.not_issued.cat_counts = { '': 2 }
    mocks.fetch.mockResolvedValueOnce(summary)
    const wrapper = await dashboard()
    await wrapper.find('tr').trigger('dblclick')
    for (const [filter, category, count] of [
      ['issued', 'A', 1],
      ['remaining', '', 2]
    ] as const) {
      wrapper.findAllComponents(stubs.NTabs)[1].vm.$emit('update:value', filter)
      await flushPromises()
      const cat = wrapper.findAllComponents({ name: 'DoughnutChart' })[1]
      expect(cat.props('data').datasets[0].data).toEqual([count])
      expect(wrapper.find('.moc-distribution').exists()).toBe(filter === 'remaining')
      cat.props('options').onClick({}, [{ datasetIndex: 0, index: 0 }])
      expect(mocks.push).toHaveBeenLastCalledWith({
        name: 'compdocs',
        params: { project: 'ozgur' },
        query: {
          dashboard_cat: category,
          dashboard_delivery: filter,
          dashboard_panel_id: 'panel-1'
        }
      })
    }
  })

  it('keeps panel scope for cover counts and clears focus on project change', async () => {
    const summary = dashboardSummary()
    summary.cover_page_groups = [{ cover_page_no: 'CP.+1', analytics: summary.panels[0].analytics }]
    summary.panels = [{ ...summary.panels[0], ata: '   ' }]
    mocks.fetch.mockResolvedValueOnce(summary)
    const wrapper = await dashboard('cover')
    const breakdown = wrapper.findComponent(CompDocPanelDashboard)
    expect(breakdown.props('hasAta')).toBe(false)
    expect(breakdown.props('hasCover')).toBe(true)
    await wrapper.find('tr').trigger('dblclick')
    await flushPromises()
    expect(wrapper.findComponent(CompDocTimelineDashboard).props('documentCount')).toBe(3)
    const cat = wrapper.findAllComponents({ name: 'DoughnutChart' })[1]
    cat.props('options').onClick({}, [{ datasetIndex: 0, index: 0 }])
    expect(mocks.push).toHaveBeenLastCalledWith({
      name: 'compdocs',
      params: { project: 'ozgur' },
      query: { dashboard_cat: 'A', dashboard_panel: 'Systems' }
    })
    await switchView(wrapper, 'executive')
    expect(mocks.risks.mock.lastCall![1]).toMatchObject({ page: 1, panel: 'Systems' })
    await switchView(wrapper, 'detailed')
    await wrapper.setProps({ project: 'aesa' })
    await flushPromises()
    const next = wrapper.findComponent(CompDocPanelDashboard)
    expect(next.props('mode')).toBe('cover')
    expect(next.props('hasCover')).toBe(true)
    expect(next.props('selectedPanel')).toBeUndefined()
  })

  it('shows ATA for saved unresolved chapters without blank placeholder rows', async () => {
    const summary = dashboardSummary()
    summary.unassigned_ata_groups = [{ ata: '99-00', analytics: summary.panels[0].analytics }]
    summary.panels = [{ ...summary.panels[0], ata: '' }]
    mocks.fetch.mockResolvedValueOnce(summary)
    const wrapper = await dashboard()
    expect(wrapper.findAll('tr')).toHaveLength(1)
    expect(wrapper.find('tr').text()).toContain('99-00')
    await wrapper.find('tr').trigger('dblclick')
    await flushPromises()
    await switchView(wrapper, 'executive')
    expect(mocks.risks.mock.lastCall![1]).toMatchObject({ panel_id: 'unassigned', ata: '99-00' })
  })

  it('opens the selected chart slice with its project and breakdown scope', async () => {
    const summary = dashboardSummary()
    summary.panels[0].panel_id = '21'
    summary.panels[0].analytics.publication.issued = {
      total: 1,
      cat_counts: { A: 1 },
      status_counts: { constructor: 1 }
    }
    mocks.fetch.mockResolvedValueOnce(summary)
    const wrapper = await dashboard()
    await wrapper.findAll('tr')[0].trigger('dblclick')
    const [status, cat] = wrapper.findAllComponents({ name: 'DoughnutChart' })
    status.props('options').onClick({}, [])
    expect(mocks.push).not.toHaveBeenCalled()
    status.props('options').onClick({}, [{ datasetIndex: 0, index: 0 }])
    expect(mocks.push).toHaveBeenLastCalledWith({
      name: 'compdocs',
      params: { project: 'ozgur' },
      query: {
        dashboard_delivery: 'issued:constructor',
        dashboard_panel_id: '21',
        dashboard_ata: '27'
      }
    })
    status.props('options').onClick({}, [{ datasetIndex: 0, index: 1 }])
    expect(mocks.push).toHaveBeenLastCalledWith({
      name: 'compdocs',
      params: { project: 'ozgur' },
      query: { dashboard_delivery: 'delayed', dashboard_panel_id: '21', dashboard_ata: '27' }
    })
    cat.props('options').onClick({}, [{ datasetIndex: 0, index: 0 }])
    expect(mocks.push).toHaveBeenLastCalledWith({
      name: 'compdocs',
      params: { project: 'ozgur' },
      query: { dashboard_cat: 'A', dashboard_panel_id: '21', dashboard_ata: '27' }
    })
  })

  it('uses the same positive rows for explicit legends and publication chart arcs', async () => {
    const rows = [
      { value: 'custom', label: 'Project review', color: '#888', count: 2, percentage: 100 },
      { value: 'unused', label: 'Unused', color: '#888', count: 0, percentage: 0 }
    ]
    const wrapper = mount(CompDocStatusDashboard, {
      props: { counts: {}, rows, themeName: 'light' },
      global: { stubs }
    })
    wrappers.push(wrapper)
    expect(wrapper.findAll('.status-row').map((row) => row.text())).toEqual(['Project review2100%'])
    await wrapper.setProps({
      groups: [
        { label: 'Issued', total: 2, rows },
        { label: 'Not issued', total: 0, rows: rows.slice(1) }
      ]
    })
    expect(wrapper.findAll('.status-row')).toHaveLength(1)
    expect(wrapper.findComponent({ name: 'DoughnutChart' }).props('data').labels).toEqual([
      'Issued: Project review'
    ])
    expect(wrapper.findAll('.publication-group')[1].text()).toContain('No documents')
    await wrapper.setProps({ groups: [{ label: 'Issued', total: 0, rows: rows.slice(1) }] })
    expect(wrapper.findAll('.status-row')).toHaveLength(0)
    expect(wrapper.findComponent({ name: 'DoughnutChart' }).exists()).toBe(false)
  })

  it('uses shared document status colors in the dashboard doughnut and distribution', async () => {
    const summary = dashboardSummary()
    summary.publication.issued = {
      total: 6,
      cat_counts: { A: 6 },
      status_counts: {
        authority_approved: 1,
        authority_review: 1,
        airworthiness_review: 1,
        to_be_updated: 1,
        'to_be_re-submitted': 1,
        custom_review: 1
      }
    }
    mocks.fetch.mockResolvedValueOnce(summary)
    const wrapper = await dashboard()
    const status = wrapper.findComponent(CompDocStatusDashboard)
    expect(
      status.findComponent({ name: 'DoughnutChart' }).props('data').datasets[0].backgroundColor
    ).toEqual(['#92d050', '#e98960', '#91ead2', '#ffc000', '#ffc000', '#888', '#FFC7CE'])
    expect(
      status.findAll('.status-dot').map(({ element }) => (element as HTMLElement).style.background)
    ).toEqual([
      'rgb(146, 208, 80)',
      'rgb(233, 137, 96)',
      'rgb(145, 234, 210)',
      'rgb(255, 192, 0)',
      'rgb(255, 192, 0)',
      'rgb(136, 136, 136)',
      'rgb(255, 199, 206)'
    ])
  })

  it('hides pending days while keeping burndown, release status and the API data', async () => {
    const wrapper = await dashboard()
    const timeline = wrapper.findComponent(CompDocTimelineDashboard)
    expect(timeline.text()).toContain('Schedule and delivery burndown')
    expect(timeline.find('.metric-card').text()).toContain('Document release status')
    const bars = timeline.findAll('n-progress-stub')
    expect(bars).toHaveLength(3)
    for (const bar of bars) {
      expect(bar.attributes('color')).toBe('#92d050')
      expect(bar.attributes('rail-color')).toBe('#ff0000')
    }
    expect(timeline.text()).not.toContain('Accumulated pending days')
    expect(timeline.findComponent({ name: 'BarChart' }).exists()).toBe(false)
    expect(timeline.props('pendingDays')).toEqual({ authority: 0, ubm: 20, aw: 0 })
  })

  it('shows the time difference on the burndown and updates it when a panel is focused', async () => {
    const summary = dashboardSummary()
    summary.timeline.today = [{ x: '22.07.2026', y: 1 }]
    summary.timeline.actual = summary.timeline.today
    summary.timeline.revised_scheduled = [{ x: '10.07.2026', y: 0 }]
    const panel = summary.panels[0].analytics.timeline
    panel.today = [{ x: '22.07.2026', y: 0 }]
    panel.actual = panel.today
    panel.revised_scheduled = [{ x: '27.07.2026', y: 0 }]
    mocks.fetch.mockResolvedValueOnce(summary)
    const wrapper = await dashboard()
    const timeline = wrapper.findComponent(CompDocTimelineDashboard)
    const chart = timeline.findComponent({ name: 'LineChart' })
    expect(timeline.text()).toContain('12 days late')
    expect(timeline.text()).toContain('10.07.2026')
    expect(chart.props('options').plugins.annotation.annotations.revisedScheduleGap).toMatchObject({
      type: 'line',
      xMin: new Date(2026, 6, 10).getTime(),
      xMax: new Date(2026, 6, 22).getTime(),
      yMin: 1,
      yMax: 1
    })

    await wrapper.findAll('tr')[0].trigger('dblclick')
    expect(timeline.text()).toContain('5 days ahead')
    expect(timeline.text()).toContain('27.07.2026')
    expect(chart.props('options').plugins.annotation.annotations.revisedScheduleGap).toMatchObject({
      xMin: new Date(2026, 6, 22).getTime(),
      xMax: new Date(2026, 6, 27).getTime(),
      yMin: 0,
      yMax: 0
    })
  })

  it('panel focus updates every chart and risk scope, and switching modes clears focus', async () => {
    const summary = dashboardSummary()
    summary.total = 10
    summary.chart_status_counts.delayed = 10
    mocks.fetch.mockResolvedValueOnce(summary)
    const wrapper = await dashboard('panel')
    expect(wrapper.findAll('tr')).toHaveLength(1)
    await wrapper.findAll('tr')[0].trigger('dblclick')
    expect(wrapper.findComponent({ name: 'DoughnutChart' }).props('data').datasets[0].data).toEqual(
      [3]
    )
    expect(wrapper.findComponent({ name: 'LineChart' }).props('data').datasets[1].data[0].y).toBe(3)
    expect(
      Object.values(wrapper.findComponent(CompDocTimelineDashboard).props('pendingDays'))
    ).toEqual([0, 20, 0])
    expect(
      wrapper.findComponent(CompDocTimelineDashboard).props('performance').scheduled.filled
    ).toBe(3)
    await switchView(wrapper, 'executive')
    expect(wrapper.findComponent(CompDocRiskDashboard).props('risk').at_risk_count).toBe(3)
    await switchView(wrapper, 'detailed')
    expect(wrapper.findAll('tr')[0].attributes('aria-selected')).toBe('true')
    expect(mocks.fetch).toHaveBeenCalledTimes(1)
    wrapper.findComponent(CompDocPanelDashboard).vm.$emit('update:mode', 'ata')
    await flushPromises()
    expect(wrapper.findAll('tr')).toHaveLength(2)
    expect(wrapper.findComponent(CompDocTimelineDashboard).props('documentCount')).toBe(10)
    await wrapper.findAll('tr')[0].trigger('dblclick')
    expect(wrapper.findComponent(CompDocTimelineDashboard).props('documentCount')).toBe(1)
  })

  it('groups issued workflow states separately from unissued deadlines and scopes MoC', async () => {
    const summary = dashboardSummary()
    Reflect.set(summary, 'publication', {
      issued: { total: 1, status_counts: { authority_review: 1 } },
      not_issued: { total: 2, status_counts: { expected: 1, missing_target: 1 } }
    })
    Reflect.set(summary, 'unissued_moc_counts', { '1': 1, '': 1 })
    mocks.fetch.mockResolvedValueOnce(summary)
    const wrapper = await dashboard()
    const groups = wrapper.findAll('.publication-group')
    expect(groups).toHaveLength(2)
    expect(groups[0].text()).toContain('Actual')
    expect(groups[0].text()).toContain('Authority Review')
    expect(groups[1].text()).toContain('In design')
    expect(groups[1].text()).toContain('In Design (date missing)')
    const moc = wrapper.find('.moc-distribution')
    expect(moc.text()).toContain('Not issued by MoC')
    expect(moc.text()).toContain('Unspecified')
    expect(moc.findAll('.moc-row').map((row) => row.text())).toEqual([
      'MoC 1150%',
      'Unspecified150%'
    ])
    await wrapper.findAll('tr')[0].trigger('dblclick')
    expect(moc.findAll('.moc-row').map((row) => row.text())).toEqual(['Unspecified1100%'])
  })

  it('shows CAT counts below status and the breakdown below the charts', async () => {
    const summary = dashboardSummary()
    Reflect.set(summary, 'cat_counts', { A: 2, B: 1 })
    Reflect.set(summary.panels[0].analytics, 'cat_counts', { A: 1 })
    mocks.fetch.mockResolvedValueOnce(summary)
    const wrapper = await dashboard()
    const cards = wrapper.find('.dashboard-column').findAll('.dashboard-card')
    expect(cards).toHaveLength(2)
    expect(cards[1].text()).toContain('Document CAT')
    expect(cards[1].findAll('.status-row').map((row) => row.text())).toEqual(['A267%', 'B133%'])
    expect(wrapper.find('.dashboard-grid + .panel-breakdown').exists()).toBe(true)
    await wrapper.findAll('tr')[0].trigger('dblclick')
    expect(
      wrapper.findAllComponents({ name: 'DoughnutChart' })[1].props('data').datasets[0].data
    ).toEqual([1])
    expect(cards[1].text()).toContain('100%')
  })

  it('double-click updates doughnut, burndown, retained pending data, performance and risk together', async () => {
    const wrapper = await dashboard()
    await wrapper.findAll('tr')[0].trigger('dblclick')
    expect(wrapper.findComponent({ name: 'DoughnutChart' }).props('data').datasets[0].data).toEqual(
      [1]
    )
    expect(wrapper.findComponent({ name: 'LineChart' }).props('data').datasets[1].data[0].y).toBe(1)
    expect(
      Object.values(wrapper.findComponent(CompDocTimelineDashboard).props('pendingDays'))
    ).toEqual([0, 3, 0])
    expect(
      wrapper.findComponent(CompDocTimelineDashboard).props('performance').scheduled.filled
    ).toBe(1)
    await switchView(wrapper, 'executive')
    expect(wrapper.findComponent(CompDocRiskDashboard).props('risk').at_risk_count).toBe(1)
    await switchView(wrapper, 'detailed')
    expect(mocks.fetch).toHaveBeenCalledTimes(1)

    await wrapper.findAll('tr')[0].trigger('dblclick')
    expect(wrapper.findComponent({ name: 'DoughnutChart' }).props('data').datasets[0].data).toEqual(
      [3]
    )
    expect(wrapper.findComponent({ name: 'LineChart' }).props('data').datasets[1].data[0].y).toBe(3)
    expect(
      Object.values(wrapper.findComponent(CompDocTimelineDashboard).props('pendingDays'))
    ).toEqual([0, 20, 0])
    await switchView(wrapper, 'executive')
    expect(wrapper.findComponent(CompDocRiskDashboard).props('risk').at_risk_count).toBe(3)
    await switchView(wrapper, 'detailed')
  })

  it('distinguishes equal panel names and supports keyboard selection and clear', async () => {
    const wrapper = await dashboard()
    await wrapper.findAll('tr')[0].trigger('dblclick')
    await wrapper.findAll('tr')[1].trigger('keydown', { key: 'Enter' })
    expect(wrapper.findAll('tr')[1].attributes('aria-selected')).toBe('true')
    expect(wrapper.findComponent(CompDocTimelineDashboard).props('documentCount')).toBe(2)
    wrapper.findComponent(stubs.NSelect).vm.$emit('update:value', null)
    await flushPromises()
    expect(wrapper.findComponent(CompDocTimelineDashboard).props('documentCount')).toBe(3)
  })

  it('includes missing CAT in percentages and handles an empty distribution', async () => {
    const summary = dashboardSummary()
    summary.cat_counts = { '': 1, B: 2 }
    mocks.fetch.mockResolvedValueOnce(summary)
    const wrapper = await dashboard()
    const catCard = () => wrapper.find('.dashboard-column').findAll('.dashboard-card')[1]
    expect(
      catCard()
        .findAll('.status-row')
        .map((row) => row.text())
    ).toEqual(['B267%', 'Unspecified133%'])
    mocks.fetch.mockResolvedValueOnce({ ...summary, project: 'aesa', cat_counts: {} })
    await wrapper.setProps({ project: 'aesa' })
    await flushPromises()
    expect(catCard().findAll('.status-row')).toHaveLength(0)
    expect(catCard().findComponent({ name: 'DoughnutChart' }).exists()).toBe(false)
  })

  it('shows four risk levels, filters very-high priorities and counts zero-score documents as low', async () => {
    const summary = dashboardSummary()
    summary.risk.counts = { very_high: 1, high: 1, medium: 1, low: 2 }
    summary.risk.at_risk_count = 4
    const source = summary.risk.priorities[0]
    const rows = (['very_high', 'high', 'medium', 'low'] as const).map((level, index) => ({
      ...source,
      document_id: `priority-${index}`,
      document_name: `Priority ${index}`,
      company: `Publisher ${index}`,
      level,
      score: [90, 70, 30, 20][index]
    }))
    summary.risk.priorities = rows.slice(0, 1)
    mocks.risks.mockImplementation(async (_, query: DashboardRiskPageQuery) =>
      dashboardRiskPage(rows, query)
    )
    const risk = mount(CompDocRiskDashboard, {
      props: {
        project: 'ozgur',
        risk: summary.risk,
        scope: {},
        loadRisks: mocks.risks,
        levelRoute: (level) => ({ query: { dashboard_risk: level } })
      },
      global: { stubs }
    })
    wrappers.push(risk)
    await flushPromises()
    expect(
      risk
        .findAll('.summary-item')
        .slice(0, 4)
        .map((item) => item.text())
    ).toEqual(['Very high1', 'High1', 'Medium1', 'Low2'])
    expect(risk.text()).not.toContain('No signals')
    expect(risk.text()).toContain('The list includes scores above zero.')
    const headers = risk.findAll('.priority-header')
    expect(headers).toHaveLength(4)
    expect(headers[0].text()).toContain('Publisher 0')
    const colors = headers.map((header) => header.findComponent({ name: 'NTag' }).props('color'))
    expect(new Set(colors.map((color) => color.color)).size).toBe(4)
    const select = risk.findComponent(stubs.NSelect)
    expect(select.props('options').map((option: { value: string }) => option.value)).toEqual([
      'all',
      'very_high',
      'high',
      'medium',
      'low'
    ])
    select.vm.$emit('update:value', 'very_high')
    await flushPromises()
    expect(risk.findAll('.priority-header')).toHaveLength(1)
    expect(risk.find('.priority-header').text()).toContain('Priority 0')
    select.vm.$emit('update:value', 'medium')
    await flushPromises()
    expect(risk.find('.priority-header').text()).toContain('Priority 2')
    summary.risk = {
      ...summary.risk,
      at_risk_count: 0,
      priorities: [],
      counts: { very_high: 0, high: 0, medium: 0, low: 5 }
    }
    await risk.setProps({ risk: summary.risk })
    expect(risk.findAll('.summary-item')[3].text()).toBe('Low5')
    expect(risk.findAll('.priority-header')).toHaveLength(0)
    expect(risk.findComponent({ name: 'NEmpty' }).attributes('description')).toBe(
      'No active risk signals.'
    )
  })

  it('loads later risk pages and resets pagination when the level or panel changes', async () => {
    const summary = dashboardSummary()
    const source = summary.risk.priorities[0]
    const rows = Array.from({ length: 26 }, (_, index) => ({
      ...source,
      document_id: `high-${index + 1}`,
      document_name: `Risk document ${index + 1}`
    }))
    const medium = {
      ...source,
      document_id: 'medium',
      document_name: 'Medium document',
      level: 'medium' as const,
      score: 30
    }
    let resolveLate!: (value: ReturnType<typeof dashboardRiskPage>) => void
    mocks.risks.mockImplementation(async (_, query: DashboardRiskPageQuery) =>
      dashboardRiskPage([...rows, medium], query)
    )
    const wrapper = await dashboard()
    await switchView(wrapper, 'executive')
    const risk = wrapper.findComponent(CompDocRiskDashboard)
    expect(risk.text()).toContain('Showing 1–25 of 27')
    const pager = risk.findComponent(stubs.NPagination)
    pager.vm.$emit('update:page', 2)
    await flushPromises()
    expect(risk.text()).toContain('Showing 26–27 of 27')
    pager.vm.$emit('update:page', 1)
    await flushPromises()
    mocks.risks.mockImplementationOnce(() => new Promise((resolve) => (resolveLate = resolve)))
    pager.vm.$emit('update:page', 2)
    await flushPromises()
    const pendingSignal = mocks.risks.mock.lastCall![2] as AbortSignal
    risk.findComponent(stubs.NSelect).vm.$emit('update:value', 'medium')
    await flushPromises()
    expect(pendingSignal.aborted).toBe(true)
    resolveLate(dashboardRiskPage([...rows, medium], { page: 2 }))
    await flushPromises()
    expect(risk.text()).toContain('Showing 1–1 of 1')
    expect(risk.find('.priority-header').text()).toContain('Medium document')
    expect(mocks.risks.mock.lastCall![1]).toEqual({ page: 1, level: 'medium' })
    wrapper.findComponent(stubs.NSelect).vm.$emit('update:value', 'panel-1')
    await flushPromises()
    expect(mocks.risks.mock.lastCall![1]).toEqual({ page: 1, level: 'medium', panel_id: 'panel-1' })
  })

  it('opens the exact risk document by identifier', async () => {
    const wrapper = await dashboard()
    await switchView(wrapper, 'executive')
    await wrapper
      .findAll('button')
      .find((button) => button.text() === 'Review document')!
      .trigger('click')
    expect(mocks.push).toHaveBeenCalledWith({
      name: 'compdocs',
      params: { project: 'ozgur' },
      query: { document: dashboardSummary().risk.priorities[0].document_id }
    })
  })

  it('clears old project charts and ignores stale responses during quick tab changes', async () => {
    const wrapper = await dashboard()
    await wrapper.findAll('tr')[0].trigger('dblclick')
    let resolveOld!: (value: ReturnType<typeof dashboardSummary>) => void
    mocks.fetch.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveOld = resolve
        })
    )
    await wrapper.setProps({ project: 'aesa' })
    await flushPromises()
    expect(wrapper.findComponent(CompDocTimelineDashboard).exists()).toBe(false)
    await wrapper.setProps({ project: 'ozgur' })
    await flushPromises()
    expect(wrapper.findComponent(CompDocTimelineDashboard).props('documentCount')).toBe(3)
    resolveOld(dashboardSummary('aesa'))
    await flushPromises()
    await switchView(wrapper, 'executive')
    expect(wrapper.findComponent(CompDocRiskDashboard).props('project')).toBe('ozgur')
  })

  it('shows errors and retries without displaying stale analytics', async () => {
    mocks.fetch.mockRejectedValueOnce(new Error('Unavailable'))
    const wrapper = await dashboard()
    expect(wrapper.findComponent(CompDocTimelineDashboard).exists()).toBe(false)
    await wrapper
      .findAll('button')
      .find((button) => button.text() === 'Retry')!
      .trigger('click')
    await flushPromises()
    expect(wrapper.findComponent(CompDocTimelineDashboard).props('documentCount')).toBe(3)
  })
})
