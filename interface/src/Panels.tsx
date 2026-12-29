import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Box,
  Boxes,
  ChevronDown,
  ChevronRight,
  ChevronsUpDown,
  Database,
  Download,
  FileInput,
  Filter,
  FlaskConical,
  Layers3,
  Plus,
  Search,
  SlidersHorizontal,
  Star,
  Upload,
  X,
} from 'lucide-react'
import {
  fmt,
  chemistry,
  idPart,
  readable,
  time,
  type Material,
  type Campaign,
  type Result,
  type Detail,
} from './api'
import { Badge, Json, Values } from './Experiments'
import { species } from './geometry'

export function Library({
  materials,
  m,
  select,
  generate,
  upload,
  runs,
}: {
  materials: Material[]
  m?: Material
  select: (id: string) => void
  generate: () => void
  upload: (f: File) => void
  runs: Campaign[]
}) {
  const [query, setQuery] = useState(''),
    [filters, setFilters] = useState(false),
    [closed, setClosed] = useState<string[]>([])
  const [elements, setElements] = useState<string[]>([]),
    [density, setDensity] = useState(''),
    [property, setProperty] = useState('')
  const ref = useRef<HTMLInputElement>(null)
  const results = useMemo(
    () => new Map(runs.flatMap((c) => c.results).map((r) => [r.relaxed_id, r])),
    [runs],
  )
  const library = materials.filter((v) => {
    if (!elements.every((s) => v.symbols.includes(s)) || (density && v.density > +density)) return false
    const r = results.get(v.id)
    if (
      (property === 'eos' && !r?.bulk_modulus) ||
      (property === 'front' && !r?.pareto) ||
      (property === 'phase' && r?.phase?.status !== 'restricted') ||
      (property === 'hull' && !r?.phase?.stable)
    )
      return false
    const terms = [
      v.formula,
      v.name,
      v.id,
      v.source_id,
      v.source,
      v.space_group,
      v.space_group_number,
      v.crystal_system,
      v.kind,
      v.symbols.join(' '),
    ]
      .join(' ')
      .toLowerCase()
    return query
      .toLowerCase()
      .trim()
      .split(/\s+/)
      .every((k) => terms.includes(k))
  })
  useEffect(() => {
    document.querySelector('.tree .selected')?.scrollIntoView({ block: 'nearest' })
  }, [m?.id])
  return (
    <aside className="panel library">
      <h2>
        <Database />
        Materials <span className="count">{library.length}</span>
        <span className="grow" />
        <button className="icon" title="Generate from prototype" onClick={generate}>
          <Plus />
        </button>
      </h2>
      <div className="find">
        <label>
          <Search />
          <input
            id="search"
            placeholder="Formula, ID, symmetry…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          {query ? (
            <button className="icon" title="Clear search" onClick={() => setQuery('')}>
              <X />
            </button>
          ) : (
            <kbd>/</kbd>
          )}
        </label>
        <button
          className="icon"
          title="Filter library"
          aria-pressed={!!(filters || density || property || elements.length)}
          onClick={() => setFilters(!filters)}
        >
          <SlidersHorizontal />
        </button>
      </div>
      {filters && (
        <div className="filter">
          <span>Contains all selected elements</span>
          <div className="elements">
            {Object.entries(species).map(([s, p]) => (
              <button
                key={s}
                aria-pressed={elements.includes(s)}
                onClick={() =>
                  setElements(elements.includes(s) ? elements.filter((x) => x !== s) : [...elements, s])
                }
              >
                <small>{p.number}</small>
                {s}
              </button>
            ))}
          </div>
          <label>
            Max ρ (g/cm³)
            <input
              type="number"
              value={density}
              min="0"
              step=".1"
              onChange={(e) => setDensity(e.target.value)}
            />
          </label>
          <select
            aria-label="Property filter"
            value={property}
            onChange={(e) => setProperty(e.target.value)}
          >
            <option value="">Any property</option>
            <option value="eos">Accepted EOS</option>
            <option value="front">On Pareto front</option>
            <option value="phase">Phase comparison</option>
            <option value="hull">On restricted hull</option>
          </select>
          <button
            onClick={() => {
              setProperty('')
              setDensity('')
              setElements([])
            }}
          >
            Clear filters
          </button>
        </div>
      )}
      <div className="scroll tree">
        {['relaxed', 'reference', 'imported', 'generated'].map((key, i) => {
          const list = library.filter((v) => v.kind === key)
          const open = !closed.includes(key)
          return list.length ? (
            <div key={key}>
              <button
                className="group"
                aria-expanded={open}
                onClick={() => setClosed(open ? [...closed, key] : closed.filter((k) => k !== key))}
              >
                {open ? <ChevronDown /> : <ChevronRight />}
                {['Relaxed structures', 'Reference library', 'Imports', 'Generated'][i]}{' '}
                <small>{list.length}</small>
              </button>
              {open &&
                list.map((v) => (
                  <button
                    key={v.id}
                    title={v.name + ' · ' + v.id}
                    className={'material ' + (v.id === m?.id ? 'selected' : '')}
                    onClick={() => select(v.id)}
                  >
                    <Box />
                    <span>
                      <b>{chemistry(v.formula)}</b>
                      <small>{v.name.replace(/ · relaxed$/, '')}</small>
                    </span>
                    <span className="sg">{v.space_group}</span>
                  </button>
                ))}
            </div>
          ) : null
        })}
        {!library.length && <div className="empty">No materials match.</div>}
      </div>
      <div className="import">
        <input
          hidden
          ref={ref}
          type="file"
          onChange={(e) => {
            const f = e.target.files?.[0]
            if (f) upload(f)
            e.target.value = ''
          }}
        />
        <button onClick={() => ref.current?.click()}>
          <Upload />
          Import
        </button>
        <button onClick={generate}>
          <Boxes />
          Generate
        </button>
      </div>
    </aside>
  )
}
export function Inspector({
  m,
  result,
  detail,
  select,
  relax,
  save,
  other,
}: {
  m: Material
  result?: Result
  detail?: Detail
  select: (id: string) => void
  relax: () => void
  save: () => void
  other?: Material
}) {
  const [tab, setTab] = useState('Overview')
  const r = result
  return (
    <aside className="panel inspector">
      <h2>
        <SlidersHorizontal />
        Inspector
        <div className="grow" />
        <button className="icon" title="Export selected structure" onClick={save}>
          <Download />
        </button>
      </h2>
      <div className="tabs">
        {['Overview', 'Sites', 'Provenance'].map((k) => (
          <button key={k} aria-pressed={k === tab} onClick={() => setTab(k)}>
            {k}
          </button>
        ))}
      </div>
      <div className="scroll">
        {tab === 'Overview' ? (
          <>
            <div className="identity">
              <div>
                <h3>{chemistry(m.formula)}</h3>
                <Badge status={r?.status ?? m.kind} />
              </div>
              <p>{m.name}</p>
              <small>
                {r?.validation ? 'Validation · ' + r.validation : m.kind + ' · ' + idPart(m.id)}
              </small>
            </div>
            {r?.reason && <div className="notice">{r.reason}</div>}
            <h4>Crystal structure</h4>
            <div className="pair">
              Crystal system<b className="capital">{m.crystal_system}</b>
            </div>
            <div className="pair">
              Space group
              <b>
                {m.space_group} <small>#{m.space_group_number}</small>
              </b>
            </div>
            <div className="pair">
              Cell volume<b>{fmt(m.volume, 2)} Å³</b>
            </div>
            <div className="pair">
              Sites per cell<b>{m.symbols.length}</b>
            </div>
            <div className="lattice">
              {[...(m.lengths ?? m.cell.map((v) => Math.hypot(...v))), ...(m.angles ?? [])].map(
                (v, i) => (
                  <span key={i}>
                    <i>{'abcαβγ'[i]}</i>
                    {fmt(v, i < 3 ? 3 : 2)}
                    {i < 3 ? ' Å' : '°'}
                  </span>
                ),
              )}
            </div>
            <h4>Properties</h4>
            <div className="pair">
              Density<b>{fmt(m.density)} g/cm³</b>
            </div>
            {r && (
              <>
                <div className="pair">
                  Energy per atom<b>{fmt(r.energy_per_atom, 4)} eV</b>
                </div>
                <div className="pair">
                  Max. force<b>{fmt(r.fmax, 4)} eV/Å</b>
                </div>
                <div className="pair">
                  Bulk modulus<b>{fmt(r.bulk_modulus, 1)} GPa</b>
                </div>
                <div className="pair">
                  EOS sensitivity<b>{fmt(r.uncertainty, 2)} GPa</b>
                </div>
                <article className="note">Computational estimate · uncalibrated</article>
                {detail?.followups?.map((check, i) => (
                  <div key={i}>
                    <h4>Follow-up · {check.method}</h4>
                    {check.bulk != null ? (
                      <>
                        <div className="pair">
                          Bulk modulus<b>{fmt(check.bulk, 1)} GPa</b>
                        </div>
                        <div className="pair">
                          Relative difference<b>{fmt(check.bulk_difference_pct, 1)}%</b>
                        </div>
                        <article>Separate model · shared training data</article>
                      </>
                    ) : (
                      <article>{check.summary}</article>
                    )}
                  </div>
                ))}
                {r.verification_status &&
                  (!detail?.followups?.length || r.verification_status !== 'unavailable') && (
                    <>
                      <h4>Independent check</h4>
                      <div className="pair">
                        Alternative potential<b>{r.verification_status}</b>
                      </div>
                      {r.independent_bulk != null && (
                        <>
                          <div className="pair">
                            Bulk modulus<b>{fmt(r.independent_bulk, 1)} GPa</b>
                          </div>
                          <div className="pair">
                            Difference<b>{fmt(r.disagreement, 1)} GPa</b>
                          </div>
                          <article>
                            {r.corroborated
                              ? 'Within comparison thresholds'
                              : 'Outside comparison thresholds'}
                          </article>
                        </>
                      )}
                    </>
                  )}
                {r.phase && (
                  <>
                    <h4>Restricted phase comparison</h4>
                    {r.phase.status === 'restricted' ? (
                      <>
                        <div className="pair">
                          Formation<b>{fmt(r.phase.formation_energy, 4)} eV/atom</b>
                        </div>
                        <div className="pair">
                          Above hull<b>{fmt(r.phase.above_hull, 4)} eV/atom</b>
                        </div>
                        <article>{readable(r.phase.coverage)}</article>
                      </>
                    ) : (
                      <article>{readable(r.phase.reason)}</article>
                    )}
                  </>
                )}
                {!!detail?.warnings?.length && (
                  <div className="notice">{detail.warnings.join(' · ')}</div>
                )}
                {detail?.elastic && (
                  <details>
                    <summary>Elastic response</summary>
                    <Json value={detail.elastic} />
                  </details>
                )}
              </>
            )}
            {m.reference && Object.keys(m.reference).length > 0 && (
              <>
                <h4>Reference data</h4>
                <Values data={m.reference} />
              </>
            )}
            {other && (
              <>
                <h4>Comparison · {chemistry(other.formula)}</h4>
                <div className="pair">
                  Density<b>{fmt(other.density)} g/cm³</b>
                </div>
                <div className="pair">
                  Space group<b>{other.space_group}</b>
                </div>
              </>
            )}
          </>
        ) : tab === 'Sites' ? (
          <>
            <h4>Fractional coordinates</h4>
            <table>
              <thead>
                <tr>
                  <th>Site</th>
                  <th>x</th>
                  <th>y</th>
                  <th>z</th>
                </tr>
              </thead>
              <tbody>
                {m.fractional.map((p, i) => (
                  <tr key={i}>
                    <td>
                      {m.symbols[i]} {i + 1}
                    </td>
                    {p.map((x, j) => (
                      <td key={j}>{fmt(x, 4)}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
            <h4>Site symmetry</h4>
            <table>
              <thead>
                <tr>
                  <th>Site</th>
                  <th>Wyckoff</th>
                  <th>Orbit rep.</th>
                </tr>
              </thead>
              <tbody>
                {m.symbols.map((s, i) => (
                  <tr key={i}>
                    <td>
                      {s} {i + 1}
                    </td>
                    <td>{m.wyckoffs?.[i] ?? '—'}</td>
                    <td>{m.equivalent_atoms ? m.equivalent_atoms[i] + 1 : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <article>
              Symmetry tolerance {m.symmetry_tolerance} Å. Coordinates and orbits describe the saved cell.
            </article>
            <h4>Lattice vectors · Å</h4>
            <table>
              <tbody>
                {m.cell.map((p, i) => (
                  <tr key={i}>
                    <td>{'abc'[i]}</td>
                    {p.map((n, j) => (
                      <td key={j}>{fmt(n, 4)}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        ) : (
          <>
            <h4>Structure record</h4>
            <Values
              data={{
                identifier: m.id,
                kind: m.kind,
                source: m.source,
                source_id: m.source_id,
                version: m.version,
                created: time(m.created),
              }}
            />
            {m.parent_id && (
              <article>
                <button onClick={() => select(m.parent_id!)}>
                  View parent <ChevronRight />
                </button>
              </article>
            )}
            {r && (
              <>
                <h4>Local cross-match</h4>
                <article>
                  {r.novelty ?? 'No assessment recorded.'} Local matches alone cannot establish novelty.
                  {r.matches?.map((id) => (
                    <button key={id} onClick={() => select(id)}>
                      {idPart(id)} <ChevronRight />
                    </button>
                  ))}
                </article>
                <h4>Computation</h4>
                <Values data={{ result: r.id, level: r.validation, elapsed_seconds: r.elapsed }} />
                <details>
                  <summary>Calculator</summary>
                  <Json value={detail?.calculator} />
                </details>
                <details>
                  <summary>Full calculation</summary>
                  <Json value={detail} />
                </details>
              </>
            )}
            <details>
              <summary>Full structure</summary>
              <Json value={m} />
            </details>
          </>
        )}
      </div>
      <div className="import">
        <button onClick={relax}>
          <FlaskConical />
          Relax structure
        </button>
        <button onClick={save}>
          <Download />
          Export
        </button>
      </div>
    </aside>
  )
}
export function Results({
  run,
  choose,
  selected,
  extended = false,
}: {
  run: Campaign
  choose: (r: Result) => void
  selected?: Result
  extended?: boolean
}) {
  const [sort, setSort] = useState<{ k: keyof Result; dir: number }>()
  const rows = sort
    ? [...run.results].sort(
        (a, b) =>
          sort.dir *
          (typeof a[sort.k] === 'number' && typeof b[sort.k] === 'number'
            ? Number(a[sort.k]) - Number(b[sort.k])
            : String(a[sort.k] ?? '').localeCompare(String(b[sort.k] ?? ''), undefined, {
                numeric: true,
              })),
      )
    : run.results
  const headers: [keyof Result, string][] = [
    ['name', 'Candidate'],
    ['status', 'Status'],
    ['density', 'ρ · g/cm³'],
    ['bulk_modulus', 'K · GPa'],
    ['energy_per_atom', 'eV/atom'],
    ['pareto', 'Front'],
    ['meets', 'Screen'],
  ]
  if (extended) headers.push(['validation', 'Level'], ['step', 'Steps'], ['elapsed', 'Seconds'])
  if (!rows.length) return <div className="empty">No results yet · {run.status}</div>
  return (
    <div className="scroll">
      <table className="results">
        <thead>
          <tr>
            {headers.map(([k, label]) => (
              <th key={k}>
                <button onClick={() => setSort({ k, dir: k === sort?.k ? -sort.dir : 1 })}>
                  {label}
                  {k === sort?.k ? (sort.dir > 0 ? ' ↑' : ' ↓') : null}
                </button>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr
              key={r.id}
              className={r.id === selected?.id ? 'selected' : ''}
              title={r.reason || r.name}
              onClick={() => choose(r)}
              tabIndex={0}
              onKeyDown={(e) => {
                if (e.key === 'Enter') choose(r)
              }}
            >
              <td>{r.name}</td>
              <td>
                <Badge status={r.status} />
              </td>
              <td>{fmt(r.density)}</td>
              <td>{fmt(r.bulk_modulus, 1)}</td>
              <td>{fmt(r.energy_per_atom, 4)}</td>
              <td>{r.pareto ? <span className="mint">◆</span> : '—'}</td>
              <td title={r.application?.reasons.join(' · ') ?? 'Bulk modulus and density only'}>
                {r.application ? (r.application.status === 'control' ? 'Control' : r.application.status === 'hold' ? 'Hold' : 'Review') : r.meets ? 'Bulk hit' : r.score != null ? 'Miss' : '—'}
              </td>
              {extended && (
                <>
                  <td>{r.validation}</td>
                  <td>{r.step ?? '—'}</td>
                  <td>{fmt(r.elapsed, 2)}</td>
                </>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
