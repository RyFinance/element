import test from 'node:test'
import assert from 'node:assert/strict'
import { copySites, measure, edges, contacts } from '../src/geometry.ts'
const g = {
  cell: [
    [2, 0, 0],
    [0, 2, 0],
    [0, 0, 2],
  ],
  positions: [[0, 0, 0]],
}
test('boundary image replication and filtering', () => {
  const r = copySites(g, ['Al'], 2, [])
  assert.equal(r.length, 27)
  assert.equal(contacts(r).length, 54)
  assert.equal(copySites(g, ['Al'], 2, ['Al']).length, 0)
  assert.equal(edges(g, 1).length, 24)
  assert.equal(measure([r[0], r[1]]).value, 2)
  assert.equal(measure([r[0], r[1], r[4]]).value, 90)
})
test('Cartesian position transforms to fractional coordinates in a skew cell', () => {
  const a = copySites(
    {
      cell: [
        [2, 0, 0],
        [1, 3, 0],
        [0, 0, 4],
      ],
      positions: [[1, 1.5, 1]],
    },
    ['Si'],
    1,
    [],
  )
  assert.deepEqual(a[0].frac.toArray(), [0.25, 0.5, 0.25])
})
