import { useLayoutEffect, useRef, useState } from 'react'
import { fmt, chemistry, idPart, type Campaign, type Detail, type Phase, type Result } from './api'
type XY = { x: number; y: number; label?: string; kind?: string }
type PlotProps = {
  points: XY[]
  xLabel: string
  yLabel: string
  edges?: number[][]
  active?: number
  pick?: (n: number) => void
  ternary?: string[]
}
function ticks(values: number[]) {
  let min = Math.min(...values),
    max = Math.max(...values)
  if (max === min) {
    min -= 0.5
    max += 0.5
  }
  const pad = (max - min) * 0.1
  const span = max - min + 2 * pad
  const base = 10 ** Math.floor(Math.log10(span / 4))
  const step = [1, 2, 2.5, 5, 10].map((x) => x * base).find((x) => x >= span / 5) ?? base
  const first = Math.ceil((min - pad) / step) * step
  return {
    min: min - pad,
    span,
    ticks: Array.from(
      { length: Math.max(1, Math.floor((max + pad - first) / step) + 1) },
      (_, i) => first + i * step,
    ),
    dec: Math.max(0, Math.ceil(-Math.log10(step)) + 1),
  }
}
export function Plot({ points, xLabel, yLabel, edges = [], active = -1, pick, ternary }: PlotProps) {
  const ref = useRef<HTMLDivElement>(null)
  const [size, setSize] = useState([300, 160])
  const [hover, setHover] = useState(-1)
  useLayoutEffect(() => {
    const div = ref.current!
    const observer = new ResizeObserver(() =>
      setSize([Math.max(div.clientWidth, 240), Math.max(div.clientHeight, 100)]),
    )
    observer.observe(div)
    return () => observer.disconnect()
  }, [])
  const [w, h] = size
  const xs = ticks(points.map((p) => p.x)),
    ys = ticks(points.map((p) => p.y))
  const side = Math.max(1, Math.min(((h - 80) * 2) / Math.sqrt(3), w - 120))
  const x = (v: number) =>
    ternary ? w / 2 + (v - 0.5) * side : 87 + ((w - 108) * (v - xs.min)) / xs.span
  const y = (v: number) =>
    ternary ? h / 2 + (0.433 - v) * side : h - 42 - ((h - 61) * (v - ys.min)) / ys.span
  const hi = points[hover]
  return (
    <div className="plot" ref={ref}>
      {points.length === 0 ? (
        <div className="empty">No values available</div>
      ) : (
        <svg width={w} height={h} aria-label={xLabel + ' · ' + yLabel} onMouseLeave={() => setHover(-1)}>
          {ternary ? (
            <g>
              {[
                [0, 0],
                [1, 0],
                [0.5, Math.sqrt(3) / 2],
              ].map(([a, b], i) => (
                <text key={i} x={x(a)} y={y(b) + (i === 2 ? -17 : 25)} className="vertex">
                  {ternary[i]}
                </text>
              ))}
              {Array.from({ length: 11 }, (_, i) => i / 10).map((i) => (
                <path
                  key={i}
                  className="mesh"
                  d={
                    'M' +
                    x(i / 2) +
                    ',' +
                    y(0.866 * i) +
                    'L' +
                    x(1 - i / 2) +
                    ',' +
                    y(0.866 * i) +
                    'M' +
                    x(i) +
                    ',' +
                    y(0) +
                    'L' +
                    x(i / 2) +
                    ',' +
                    y(0.866 * i) +
                    'M' +
                    x(1 - i) +
                    ',' +
                    y(0) +
                    'L' +
                    x(1 - i / 2) +
                    ',' +
                    y(0.866 * i)
                  }
                />
              ))}
            </g>
          ) : (
            <>
              {xs.ticks.map((v) => (
                <g key={v}>
                  <line className="mesh" x1={x(v)} y1={15} x2={x(v)} y2={h - 42} />
                  <text x={x(v)} y={h - 26}>
                    {fmt(v, xs.dec)}
                  </text>
                </g>
              ))}
              {ys.ticks.map((v) => (
                <g key={v}>
                  <line className="mesh" x1={87} y1={y(v)} x2={w - 18} y2={y(v)} />
                  <text x={79} style={{ textAnchor: 'end' }} y={y(v) + 3}>
                    {fmt(v, ys.dec)}
                  </text>
                </g>
              ))}
              <text x={w / 2 + 40} y={h - 7} className="axis">
                {xLabel}
              </text>
              <text transform={'translate(15 ' + (h / 2 - 8) + ') rotate(-90)'} className="axis">
                {yLabel}
              </text>
            </>
          )}
          {edges.map(
            ([a, b], i) =>
              points[a] &&
              points[b] && (
                <line
                  key={i}
                  x1={x(points[a].x)}
                  y1={y(points[a].y)}
                  x2={x(points[b].x)}
                  y2={y(points[b].y)}
                  strokeWidth="1.65"
                  stroke="var(--a)"
                />
              ),
          )}
          {points.map((p, i) => (
            <g
              key={i}
              transform={'translate(' + x(p.x) + ',' + y(p.y) + ')'}
              onMouseEnter={() => setHover(i)}
              onClick={() => pick?.(i)}
              className={pick ? 'pickable' : ''}
              tabIndex={pick ? 0 : undefined}
              role={pick ? 'button' : undefined}
              aria-label={p.label || 'x ' + p.x + ' y ' + p.y}
              onFocus={() => setHover(i)}
              onBlur={() => setHover(-1)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') pick?.(i)
              }}
            >
              <circle r={10} fill="transparent" />
              {active === i && <circle r={8} fill="none" stroke="white" />}
              <circle
                r={hover === i ? 6 : 4.2}
                fill={p.kind === 'other' ? 'var(--blue)' : 'var(--a)'}
                stroke="#13161a"
                strokeWidth="1.4"
              />
              {p.label && points.length <= 12 && !ternary && (
                <text x={0} y={-10} className="axis">
                  {p.label}
                </text>
              )}
            </g>
          ))}
        </svg>
      )}
      {hi && (
        <div
          className="tip"
          style={{ left: Math.min(w - 155, x(hi.x) + 12), top: Math.max(4, y(hi.y) - 44) }}
        >
          {hi.label}
          <div>
            {xLabel} {fmt(hi.x, 4)}
          </div>
          <div>
            {yLabel} {fmt(hi.y, 5)}
          </div>
        </div>
      )}
    </div>
  )
}
const chain = (pts: XY[]) => pts.slice(1).map((_, i) => [i, i + 1])
export function EnergyChart({
  detail,
  index,
  jump,
  eos = false,
}: {
  detail?: Detail
  index: number
  jump: (n: number) => void
  eos?: boolean
}) {
  const [force, setForce] = useState(false)
  if (eos) {
    const fit = detail?.eos
    if (!fit?.volumes?.length)
      return <div className="empty">Select a calculation with an energy–volume scan.</div>
    const points = fit.volumes.map((x, i) => ({ x, y: fit.energies[i] }))
    return (
      <div className="chart">
        <Plot xLabel="Volume (Å³/cell)" yLabel="Energy (eV/cell)" points={points} edges={chain(points)} />
        <aside>
          <h4>EOS samples</h4>
          <p>{fit.status === 'ok' ? 'Bulk modulus' : 'Fit ' + fit.status}</p>
          {fit.status === 'ok' && (
            <>
              <b>{fmt(fit.bulk_modulus, 1)} GPa</b>
              <p>V₀ {fmt(fit.volume0, 2)} Å³</p>
              <p>RMSE {fmt(fit.rmse, 6)} eV</p>
            </>
          )}
        </aside>
      </div>
    )
  }
  if (!detail?.frames?.length)
    return <div className="empty">Select a result with a recorded trajectory.</div>
  const points = detail.frames.map((f) => ({ x: f.step, y: force ? f.fmax : f.energy }))
  return (
    <div className="chart">
      <Plot
        xLabel="Optimization step"
        yLabel={force ? 'Force (eV/Å)' : 'Energy (eV/cell)'}
        points={points}
        edges={chain(points)}
        active={index}
        pick={jump}
      />
      <aside>
        <h4>Trajectory</h4>
        <button aria-pressed={!force} onClick={() => setForce(false)}>
          Total energy
        </button>
        <button aria-pressed={force} onClick={() => setForce(true)}>
          Max. force
        </button>
      </aside>
    </div>
  )
}
export function Frontier({
  run,
  selected,
  choose,
}: {
  run: Campaign
  selected?: Result
  choose: (r: Result) => void
}) {
  const rows = run.results.filter(
    (r) =>
      r.status === 'converged' &&
      typeof r.density === 'number' &&
      typeof r.conservative_bulk === 'number',
  )
  const points = rows.map((r) => ({
    x: r.density!,
    y: r.conservative_bulk!,
    kind: r.pareto ? 'front' : 'other',
    label: chemistry(r.formula || r.name),
  }))
  const order = rows
    .map((_, i) => i)
    .filter((i) => rows[i].pareto)
    .sort((a, b) => points[a].x - points[b].x)
  if (!points.length)
    return <div className="empty">No converged candidates with accepted EOS values.</div>
  return (
    <div className="chart">
      <Plot
        xLabel="Density (g/cm³)"
        yLabel="Penalized K (GPa)"
        points={points}
        active={rows.findIndex((r) => r.id === selected?.id)}
        pick={(i) => choose(rows[i])}
        edges={order.slice(1).map((j, i) => [order[i], j])}
      />
      <aside>
        <h4>Trade-offs</h4>
        <p className="mint">● Pareto front</p>
        <p style={{ color: 'var(--blue)' }}>● Other</p>
        <small>K − penalty × EOS sensitivity. Select to inspect.</small>
      </aside>
    </div>
  )
}
export function PhaseView({ phases, view }: { phases: Phase[]; view: (id: string) => void }) {
  const [index, setIndex] = useState(0),
    [sel, setSel] = useState(0)
  const d = phases[index] ?? phases[0]
  if (!d)
    return (
      <div className="empty">
        No compatible phase diagram. Relax elemental reference cells and at least one compound with
        matching settings.
      </div>
    )
  const ternary = d.elements.length === 3
  const points = d.points.map((p) => ({
    x: ternary ? p.fractions[1] + p.fractions[2] / 2 : p.fractions[1],
    y: ternary ? (p.fractions[2] * Math.sqrt(3)) / 2 : p.formation_energy,
    label: chemistry(p.formula),
    kind: p.stable ? 'front' : 'other',
  }))
  const p = d.points[sel] ?? d.points[0]
  return (
    <div className="phasework">
      <section className="panel phaseList">
        <h2>Phase diagrams</h2>
        {phases.map((v, i) => (
          <button
            className={'stack ' + (i === index ? 'selected' : '')}
            key={i}
            onClick={() => {
              setIndex(i)
              setSel(0)
            }}
          >
            <b>{v.elements.join(' – ')}</b>
            <span>{v.method}</span>
            <small>
              {v.points.length} phases · {v.elements.length === 3 ? 'Ternary' : 'Binary'}
            </small>
          </button>
        ))}
      </section>
      <section className="phaseplot">
        <h2>
          {d.elements.join(' – ')}
          <span className="grow" />
          <small className="mint">● On restricted hull</small>
          <small style={{ color: 'var(--blue)' }}>● Above hull</small>
        </h2>
        <Plot
          xLabel={ternary ? 'Ternary x' : 'Atomic fraction of ' + d.elements[1]}
          yLabel={ternary ? 'Ternary y' : 'Formation (eV/atom)'}
          points={points}
          edges={d.edges}
          active={sel}
          pick={setSel}
          ternary={ternary ? d.elements : undefined}
        />
        <div className="notice">{d.coverage}</div>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Phase</th>
                <th>Material</th>
                <th>ΔH (eV/atom)</th>
                <th>Δ hull (eV/atom)</th>
              </tr>
            </thead>
            <tbody>
              {d.points.map((v, i) => (
                <tr key={i} className={i === sel ? 'selected' : ''} onClick={() => setSel(i)}>
                  <td>{chemistry(v.formula)}</td>
                  <td>{idPart(v.id)}</td>
                  <td>{fmt(v.formation_energy, 4)}</td>
                  <td>{fmt(v.above_hull, 5)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <aside className="panel phaseDetail">
        <h2>Phase inspector</h2>
        <article>
          <h3>{chemistry(p.formula)}</h3>
          <p>{p.stable ? 'On restricted hull' : 'Above restricted hull'}</p>
          <button onClick={() => view(p.id)}>View material</button>
        </article>
        <h4>Atomic fractions</h4>
        {d.elements.map((e, i) => (
          <div className="pair" key={e}>
            {e}
            <b>{fmt(p.fractions[i], 4)}</b>
          </div>
        ))}
        <h4>Energy · eV/atom</h4>
        <div className="pair">
          Total per atom<b>{fmt(p.energy_per_atom, 5)}</b>
        </div>
        <div className="pair">
          Formation<b>{fmt(p.formation_energy, 5)}</b>
        </div>
        <div className="pair">
          Above hull<b>{fmt(p.above_hull, 5)}</b>
        </div>
        {!!p.products?.length && (
          <>
            <h4>Competing mixture</h4>
            {p.products.map((v, i) => (
              <div className="pair" key={i}>
                {chemistry(v.formula)}
                <b>{fmt(v.atom_fraction, 4)}</b>
              </div>
            ))}
          </>
        )}
        <h4>Calculation</h4>
        <article>{d.method}</article>
      </aside>
    </div>
  )
}
