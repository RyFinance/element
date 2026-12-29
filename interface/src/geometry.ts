import { Matrix3, Vector3 as V, MathUtils } from 'three'
import type { Geometry } from './api.ts'

export const species: Record<string, { number: number; color: string; radius: number }> = {
  B: { number: 5, color: '#f4ac87', radius: 0.84 },
  C: { number: 6, color: '#88929d', radius: 0.76 },
  N: { number: 7, color: '#9880ff', radius: 0.71 },
  Mg: { number: 12, color: '#6ddabb', radius: 1.41 },
  Al: { number: 13, color: '#b6c4eb', radius: 1.21 },
  Si: { number: 14, color: '#65b4ff', radius: 1.11 },
  O: { number: 8, color: '#ff7364', radius: 0.66 },
}
export type Site = { point: V; frac: V; key: string; index: number; species: string; radius: number }
export function copySites(g: Geometry, symbols: string[], copies: number, hidden: string[]): Site[] {
  const cell = new Matrix3().fromArray(g.cell.flat()),
    inverse = cell.clone().invert()
  const result: Site[] = []
  g.positions.forEach((pos, index) => {
    const label = symbols[index]
    if (hidden.includes(label)) return
    const raw = new V().fromArray(pos).applyMatrix3(inverse)
    // Keep an extra image at the far boundary when a site lies on a cell face.
    const f = raw.toArray().map((n) => (Math.abs(n - Math.round(n)) < 1e-6 ? 0 : n - Math.floor(n)))
    for (let i = 0; i < copies + (f[0] === 0 ? 1 : 0); i++)
      for (let j = 0; j < copies + (f[1] === 0 ? 1 : 0); j++)
        for (let k = 0; k < copies + (f[2] === 0 ? 1 : 0); k++) {
          const frac = new V(i + f[0], j + f[1], k + f[2])
          result.push({
            point: frac.clone().applyMatrix3(cell),
            frac,
            index,
            species: label,
            key: [index, i, j, k].join('/'),
            radius: species[label]?.radius ?? 1,
          })
        }
  })
  return result
}
export function contacts(sites: Site[]) {
  // Display nearest contacts only. These guides do not assign chemical bonds.
  const nearest = sites.map(() => Infinity),
    pairs: [number, number, number][] = []
  for (let i = 0; i < sites.length; i++)
    for (let j = 0; j < i; j++) {
      const a = sites[i],
        b = sites[j],
        d = a.point.distanceTo(b.point)
      if (d > 1.22 * (a.radius + b.radius) || d < 1e-6) continue
      nearest[i] = Math.min(d, nearest[i])
      nearest[j] = Math.min(d, nearest[j])
      pairs.push([i, j, d])
    }
  return pairs.filter(([i, j, d]) => d <= Math.max(nearest[i], nearest[j]) * 1.17)
}
export function measure(sites: Site[]) {
  const [a, b, c] = sites.map((s) => s.point)
  if (!b) return null
  if (!c) return { value: a.distanceTo(b), unit: 'Å' }
  return { value: MathUtils.radToDeg(a.clone().sub(b).angleTo(c.clone().sub(b))), unit: '°' }
}
export function edges(g: Geometry, n: number) {
  const matrix = new Matrix3().fromArray(g.cell.flat())
  const lines: V[] = []
  for (let i = 0; i < 3; i++)
    for (let a = 0; a <= n; a++)
      for (let b = 0; b <= n; b++) {
        const start = new V().setComponent((i + 1) % 3, a).setComponent((i + 2) % 3, b)
        lines.push(start.clone().applyMatrix3(matrix), start.setComponent(i, n).applyMatrix3(matrix))
      }
  return lines
}
