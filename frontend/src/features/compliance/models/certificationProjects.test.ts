import { expect, it } from 'vitest'
import { certificationCards, type CertificationProject } from './certificationProjects'

const jandarma = { key: 'gokbey_jandarma', label: 'Gökbey Jandarma' }
const sivil = { key: 'gokbey_sivil', label: 'Gökbey Sivil' }

function project(
  slug: string,
  order: number,
  label: string,
  group: { key: string; label: string } | null
): CertificationProject {
  return { slug, name: slug, selection: { order, label, group } }
}

it('orders the groups and branches, keeping distinct TC slugs and a standalone card', () => {
  const cards = certificationCards([
    project('bkm', 10, 'BKM', null),
    project('gokbey_sivil', 6, 'TC', sivil),
    project('gokbey_jandarma_mc_tei', 5, 'MC TEI', jandarma),
    project('gokbey_jandarma', 4, 'TC', jandarma)
  ])
  expect(cards.map((card) => [card.label, card.grouped])).toEqual([
    ['Gökbey Jandarma', true],
    ['Gökbey Sivil', true],
    ['BKM', false]
  ])
  expect(cards[0].members.map(({ slug, selection }) => [slug, selection?.label])).toEqual([
    ['gokbey_jandarma', 'TC'],
    ['gokbey_jandarma_mc_tei', 'MC TEI']
  ])
  expect(cards[1].members.map(({ slug }) => slug)).toEqual(['gokbey_sivil'])
})

it('hides projects outside the selection and groups without accessible members', () => {
  expect(certificationCards([{ slug: 'ozgur', name: 'Özgür' }])).toEqual([])
  expect(certificationCards([project('gokbey_sivil', 6, 'TC', sivil)])[0].grouped).toBe(true)
})
