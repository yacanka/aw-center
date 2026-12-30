import { expect, it } from 'vitest'
import {
  certificationCards,
  type CertificationProject
} from '@/features/compliance/models/certificationProjects'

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
    ['Gökbey Sivil · TC', false],
    ['BKM', false]
  ])
  expect(cards[0].members.map(({ slug, selection }) => [slug, selection?.label])).toEqual([
    ['gokbey_jandarma', 'TC'],
    ['gokbey_jandarma_mc_tei', 'MC TEI']
  ])
  expect(cards[1].members.map(({ slug }) => slug)).toEqual(['gokbey_sivil'])
})

it('hides unlisted projects and opens single-member groups directly', () => {
  expect(certificationCards([{ slug: 'ozgur', name: 'Özgür' }])).toEqual([])
  expect(certificationCards([project('gokbey_sivil', 6, 'TC', sivil)])[0].grouped).toBe(false)
})

it('uses a stable order and never merges a standalone project with an identically keyed group', () => {
  const cards = certificationCards([
    project('xy', 1, 'Standalone', null),
    project('b', 1, 'B', { key: 'xy', label: 'Group' }),
    project('a', 1, 'A', { key: 'xy', label: 'Group' })
  ])
  expect(cards.map((card) => card.label)).toEqual(['Group', 'Standalone'])
  expect(cards[0].members.map((member) => member.slug)).toEqual(['a', 'b'])
  expect(cards[0].key).not.toBe(cards[1].key)
})

it('uses the first selected artwork in display order with its own project for access', () => {
  const first = project('first', 0, 'First', sivil)
  const second = project('second', 1, 'Second', sivil)
  const third = project('third', 2, 'Third', sivil)
  second.selection!.artwork = 'img-' + 'b'.repeat(28)
  third.selection!.artwork = 'img-' + 'c'.repeat(28)
  const [card] = certificationCards([third, first, second])
  expect(card.artwork).toEqual({ key: second.selection!.artwork, project: 'second' })
  expect(card.members.map((item) => item.slug)).toEqual(['first', 'second', 'third'])
})
