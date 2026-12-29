import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Activity,
  Archive,
  Box,
  ChartNoAxesCombined,
  ChevronRight,
  CircleHelp,
  Cpu,
  Download,
  FlaskConical,
  HardDrive,
  LayoutPanelLeft,
  Network,
  PanelBottom,
  PanelLeft,
  PanelRight,
  Plus,
  RefreshCw,
  Save,
  Terminal,
  Triangle,
  X,
} from 'lucide-react'
import '@fontsource/ibm-plex-sans/latin-400.css'
import '@fontsource/ibm-plex-sans/latin-500.css'
import '@fontsource/ibm-plex-sans/latin-600.css'
import '@fontsource/ibm-plex-mono/latin-400.css'
import './style.css'
import {
  api,
  chemistry,
  fmt,
  idPart,
  time,
  type Campaign,
  type Config,
  type Detail,
  type Material,
  type Phase,
  type Policy,
  type Reports,
  type Result,
  type System,
} from './api'
import {
  Badge,
  Console,
  ExperimentForm,
  Generator,
  Json,
  Laboratory,
  Modal,
  RunActions,
  Values,
} from './Experiments'
import { Library, Inspector, Results } from './Panels'
import { EnergyChart, Frontier, PhaseView } from './Charts'
import { Viewport } from './Viewport'
// The AppKit toolbar supplies navigation only inside the Mac application.
const desktop = (window as Window & {
  webkit?: { messageHandlers?: { workspace?: { postMessage: (state: object) => void } } }
}).webkit?.messageHandlers?.workspace
const pages = ['Structures', 'Discovery', 'Stability', 'Laboratory']
const sections = ['Results', 'Relaxation', 'Energy–volume', 'Pareto front', 'Console']
const defaults = {
  left: 241,
  right: 298,
  bottom: 236,
  browser: true,
  inspector: true,
  table: true,
  compact: false,
  swap: false,
}
type Layout = typeof defaults
function stored<T>(name: string, fallback: T): T {
  try {
    return JSON.parse(localStorage.getItem('element:' + name) || 'null') ?? fallback
  } catch {
    return fallback
  }
}
function persist(key: string, value: unknown) {
  localStorage.setItem('element:' + key, JSON.stringify(value))
}
function App() {
  const [page, setPage] = useState(0),
    [dock, setDock] = useState(0),
    [dialog, setDialog] = useState('')
  const [layout, setLayout] = useState(() => stored('layout', defaults))
  const [layouts, setLayouts] = useState<Record<string, Layout>>(() => stored('layouts', {}))
  const [layoutName, setLayoutName] = useState(''),
    [focus, setFocus] = useState(false)
  const [materials, setMaterials] = useState<Material[]>([]),
    [runs, setRuns] = useState<Campaign[]>([])
  const [system, setSystem] = useState<System>(),
    [policies, setPolicies] = useState<Policy[]>([]),
    [reports, setReports] = useState<Reports>()
  const [phases, setPhases] = useState<Phase[]>([]),
    [prototypes, setPrototypes] = useState<string[]>([])
  const [mid, setMid] = useState(''),
    [rid, setRid] = useState(''),
    [cid, setCid] = useState(''),
    [compare, setCompare] = useState('')
  const [detail, setDetail] = useState<Detail>(),
    [frame, setFrame] = useState<number | null>(null)
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [offline, setOffline] = useState('')
  const [info, setInfo] = useState(''),
    [ready, setReady] = useState(false)
  const [logTab, setLogTab] = useState('Candidates')
  const latest = useRef(0),
    first = useRef(true)
  const active = runs.find((c) => c.id === cid) ?? runs[0]
  const result = active?.results.find((r) => r.id === rid)
  const matMap = useMemo(() => new Map(materials.map((m) => [m.id, m])), [materials])
  const material = matMap.get(result?.relaxed_id || result?.material_id || mid) ?? matMap.get(mid)
  const other = matMap.get(compare)
  const payload = detail && result && detail.id === result.id ? detail : undefined
  const index = Math.max(0, Math.min(frame ?? Infinity, (payload?.frames?.length ?? 0) - 1))
  function choose(r: Result, run = active) {
    setCid(run.id)
    setRid(r.id)
    setMid(r.relaxed_id || r.material_id || '')
    setFrame(null)
    setCompare('')
    setPage(0)
    if (!r.relaxed_id && !r.material_id) setError(r.reason || 'No valid structure recorded.')
  }
  function select(id: string) {
    const run = [active, ...runs].find((c) => c?.results.some((r) => r.relaxed_id === id))
    const hit = run?.results.find((r) => r.relaxed_id === id)
    if (hit) choose(hit, run)
    else {
      setMid(id)
      setRid('')
      setFrame(null)
      setPage(0)
      setCompare('')
    }
  }
  function initial(c: Campaign) {
    const eligible = c.results.filter((r) => r.status === 'converged')
    return (
      eligible.find((r) => r.application?.status === 'review') ??
      eligible.find((r) => r.application?.status === 'control') ??
      eligible.filter((r) => r.pareto && r.meets).sort((a, b) => (b.score ?? 0) - (a.score ?? 0))[0] ??
      eligible.find((r) => r.pareto && r.formula?.includes('O')) ??
      eligible.find((r) => r.pareto) ??
      eligible.find((r) => r.formula?.includes('O')) ??
      eligible[0] ??
      c.results.find((r) => r.material_id)
    )
  }
  function changeCampaign(c: Campaign) {
    setCid(c.id)
    setRid('')
    setFrame(null)
    if (page === 0) {
      const r = initial(c)
      if (r) choose(r, c)
    }
  }
  const reload = useCallback(async () => {
    const token = ++latest.current
    try {
      const [cs, ms, sys] = await Promise.all([
        api<Campaign[]>('campaigns'),
        api<Material[]>('materials'),
        api<System>('system'),
      ])
      if (latest.current !== token) return
      setRuns(cs)
      setMaterials(ms)
      setSystem(sys)
      setReady(true)
      setOffline('')
      if (first.current) {
        const c =
          cs.find(
            (c) =>
              !c.reproduction_of &&
              c.config.policy === 'adaptive' &&
              c.status === 'completed' &&
              c.results.some((r) => r.pareto),
          ) ??
          cs.find((c) => c.results.some((r) => r.pareto)) ??
          cs[0]
        const r = c && initial(c)
        setCid(c?.id || '')
        setRid(r?.id || '')
        setMid(
          r?.relaxed_id ||
            r?.material_id ||
            ms.find((v) => v.name.includes('MgO'))?.id ||
            ms[0]?.id ||
            '',
        )
        first.current = false
      }
    } catch (e) {
      setOffline(String(e))
    }
  }, [])
  useEffect(() => {
    reload()
    api<string[]>('prototypes')
      .then(setPrototypes)
      .catch((e) => setError(String(e)))
  }, [reload])
  const running = runs.some((c) => ['running', 'queued'].includes(c.status))
  useEffect(() => {
    const timer = window.setInterval(
      () => {
        if (document.visibilityState !== 'hidden') reload()
      },
      running ? 2500 : 15000,
    )
    return () => clearInterval(timer)
  }, [running, reload])
  const stamp = runs.map((r) => r.updated).join()
  useEffect(() => {
    if (!ready) return
    if (page === 2)
      api<Phase[]>('phases')
        .then(setPhases)
        .catch((e) => setError(String(e)))
    if (page === 3 || dialog === 'campaign')
      api<Policy[]>('policies')
        .then(setPolicies)
        .catch((e) => setError(String(e)))
    if (page === 3)
      api<Reports>('benchmarks')
        .then(setReports)
        .catch((e) => setError(String(e)))
  }, [page, ready, stamp, dialog])
  useEffect(() => {
    if (!result) {
      setDetail(undefined)
      return
    }
    let skip = false
    api<Detail>('results/' + result.id)
      .then((d) => {
        if (!skip) setDetail(d)
      })
      .catch((e) => setError(String(e)))
    return () => {
      skip = true
    }
  }, [result?.id, result?.status, result?.step])
  useEffect(() => persist('layout', layout), [layout])
  useEffect(() => {
    if (info) {
      const t = setTimeout(() => setInfo(''), 3800)
      return () => clearTimeout(t)
    }
  }, [info])
  useEffect(() => {
    function shortcut(e: KeyboardEvent) {
      if (
        e.metaKey ||
        e.ctrlKey ||
        e.altKey ||
        dialog ||
        (e.target as HTMLElement).closest('input,textarea,select')
      )
        return
      if (e.key === '/') {
        e.preventDefault()
        setFocus(false)
        setPage(0)
        setLayout((l) => ({ ...l, browser: true }))
        requestAnimationFrame(() => document.getElementById('search')?.focus())
      }
      if (e.key === 'f') setFocus((s) => !s)
      if (e.key === 'Escape') {
        setFocus(false)
        setError('')
      }
      if (e.key === 'n') setDialog('campaign')
      if (e.key === '?') setDialog('help')
      if ('1234'.includes(e.key)) setPage(+e.key - 1)
    }
    window.addEventListener('keydown', shortcut)
    return () => window.removeEventListener('keydown', shortcut)
  }, [dialog])
  async function action(task: () => Promise<void>) {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      await task()
      await reload()
      setDialog('')
    } catch (e) {
      setError(String(e))
      await reload()
    } finally {
      setBusy(false)
    }
  }
  function upload(file: File) {
    action(async () => {
      const data = new FormData()
      data.set('file', file)
      const list = await api<Material[]>('materials', data)
      if (list.length) select(list[0].id)
      setInfo(list.length + ' structures indexed')
    })
  }
  const fileInput = useRef<HTMLInputElement>(null)
  useEffect(() => {
    if (!desktop) return
    const enabled = ready && !dialog && !busy
    function command(event: Event) {
      if (!enabled) return
      const name = (event as CustomEvent<string>).detail
      if (pages.includes(name)) setPage(pages.indexOf(name))
      if (name === 'import') fileInput.current?.click()
      if (name === 'export' && material) setDialog(name)
      if (['layout', 'campaign', 'help', 'generate'].includes(name)) setDialog(name)
      if (name === 'search') {
        setFocus(false)
        setPage(0)
        setLayout((l) => ({ ...l, browser: true }))
        requestAnimationFrame(() => document.getElementById('search')?.focus())
      }
    }
    window.addEventListener('element-command', command)
    desktop.postMessage({ page, enabled, canExport: enabled && !!material })
    return () => window.removeEventListener('element-command', command)
  }, [page, ready, dialog, busy, material?.id])
  function submit(config: Config, launch: boolean) {
    action(async () => {
      const c = await api<Campaign>('campaigns', config)
      setCid(c.id)
      setRid('')
      setPage(1)
      setLogTab('Candidates')
      if (launch) await api('campaigns/' + c.id + '/run', {})
      setInfo(launch ? 'Campaign queued' : 'Draft saved')
    })
  }
  function act(name: string) {
    action(async () => {
      const next = await api<Campaign>('campaigns/' + active.id + '/' + name, {})
      if (name === 'reproduce') {
        setCid(next.id)
        setRid('')
        setInfo('Reproduction draft created')
      }
    })
  }
  function resize(key: 'left' | 'right' | 'bottom', event: React.PointerEvent) {
    event.preventDefault()
    const size = layout[key],
      x = event.clientX,
      y = event.clientY
    const onMove = (e: PointerEvent) => {
      const v =
        key === 'bottom'
          ? y - e.clientY
          : (e.clientX - x) * (key === 'left' ? 1 : -1) * (layout.swap ? -1 : 1)
      const val = Math.max(
        key === 'bottom' ? 140 : 195,
        Math.min(size + v, key === 'bottom' ? innerHeight * 0.53 : innerWidth * 0.36),
      )
      setLayout((l) => ({ ...l, [key]: val }))
    }
    const finish = () => {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', finish)
    }
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', finish)
  }
  const browser = layout.browser && !focus,
    inspect = layout.inspector && !focus,
    table = layout.table && !focus
  const errorBox = error && (
    <div className="problem" role="alert">
      <span>{error}</span>
      <button className="icon" title="Dismiss" onClick={() => setError('')}>
        <X />
      </button>
    </div>
  )
  const modal = (title: string, child: React.ReactNode, large = false) => (
    <Modal
      title={title}
      close={() => {
        setError('')
        setDialog('')
      }}
      large={large}
    >
      {errorBox}
      {child}
    </Modal>
  )
  const nav = [Box, Network, Triangle, Activity]
  return (
    <div className={'app ' + (layout.compact ? 'compact' : '')}>
      {desktop ? (
        <input
          type="file"
          hidden
          ref={fileInput}
          onChange={(event) => {
            const file = event.target.files?.[0]
            if (file) upload(file)
            event.target.value = ''
          }}
        />
      ) : (
        <header>
          <div className="brand">
            <img src="/element.svg" width="26" />
            Element
          </div>
          <nav>
            {pages.map((p, i) => {
              const Icon = nav[i]
              return (
                <button
                  key={p}
                  aria-pressed={page === i}
                  onClick={() => setPage(i)}
                  title={p + ' (' + (i + 1) + ')'}
                >
                  <Icon />
                  {p}
                </button>
              )
            })}
          </nav>
          <div className="grow" />
          <button className="primary" title="New campaign (N)" onClick={() => setDialog('campaign')}>
            <Plus />
            New campaign
          </button>
          <i />
          <button className="icon" title="Workspace layout" onClick={() => setDialog('layout')}>
            <LayoutPanelLeft />
          </button>
          <button
            className="icon"
            title="Shortcuts and viewing notes (?)"
            onClick={() => setDialog('help')}
          >
            <CircleHelp />
          </button>
        </header>
      )}
      {offline && (
        <div className="problem">
          Service unavailable · {offline}
          <button onClick={reload}>Retry</button>
        </div>
      )}
      {!dialog && errorBox}
      {info && (
        <div role="status" className="toast">
          {info}
        </div>
      )}
      {!ready ? (
        <div className="empty">Opening local registry…</div>
      ) : page === 0 ? (
        <main
          className={'workspace ' + (layout.swap ? 'swap' : '')}
          style={
            {
              '--left': layout.left + 'px',
              '--right': layout.right + 'px',
              '--bottom': layout.bottom + 'px',
            } as React.CSSProperties
          }
        >
          {browser && (
            <>
              <Library
                materials={materials}
                m={material}
                runs={runs}
                select={select}
                generate={() => setDialog('generate')}
                upload={upload}
              />
              <div className="split" onPointerDown={(e) => resize('left', e)} />
            </>
          )}
          <section className="center">
            {material ? (
              <Viewport
                key={material.id}
                m={material}
                detail={payload}
                index={index}
                jump={setFrame}
                other={other}
                compare={() => (other ? setCompare('') : setDialog('compare'))}
                focus={focus}
                onFocus={() => setFocus(!focus)}
              />
            ) : (
              <div className="empty">{result?.reason || 'Select a material in the library.'}</div>
            )}
            {table && (
              <>
                <div className="split horizontal" onPointerDown={(e) => resize('bottom', e)} />
                <section className="panel bottom">
                  <div className="tabs">
                    {sections.map((t, i) => (
                      <button key={t} aria-pressed={dock === i} onClick={() => setDock(i)}>
                        {i === 4 && <Terminal />}
                        {t}
                      </button>
                    ))}
                    <span className="grow" />
                    <button
                      className="icon"
                      title="Hide results panel"
                      onClick={() => setLayout({ ...layout, table: false })}
                    >
                      <PanelBottom />
                    </button>
                  </div>
                  {active ? (
                    <>
                      <div className="context">
                        <select
                          aria-label="Active campaign"
                          value={active.id}
                          onChange={(e) => changeCampaign(runs.find((r) => r.id === e.target.value)!)}
                        >
                          {runs.map((c) => (
                            <option key={c.id} value={c.id}>
                              {c.config.name} · {c.config.policy} · {c.id.slice(0, 5)}
                            </option>
                          ))}
                        </select>
                        <Badge status={active.status} />
                        <span className="grow" />
                        <button title="Inspect run" onClick={() => setPage(1)}>
                          Campaign
                          <ChevronRight />
                        </button>
                      </div>
                      {dock === 0 ? (
                        <Results run={active} selected={result} choose={(r) => choose(r)} />
                      ) : dock < 3 ? (
                        <EnergyChart detail={payload} index={index} jump={setFrame} eos={dock === 2} />
                      ) : dock === 3 ? (
                        <Frontier run={active} selected={result} choose={(r) => choose(r)} />
                      ) : (
                        <Console run={active} />
                      )}
                    </>
                  ) : (
                    <div className="empty">
                      No campaigns yet{' '}
                      <button onClick={() => setDialog('campaign')}>
                        <Plus />
                        New campaign
                      </button>
                    </div>
                  )}
                </section>
              </>
            )}
          </section>
          {inspect && material && (
            <>
              <div className="split" onPointerDown={(e) => resize('right', e)} />
              <Inspector
                m={material}
                other={other}
                result={result}
                detail={payload}
                select={select}
                relax={() => setDialog('relax')}
                save={() => setDialog('export')}
              />
            </>
          )}
        </main>
      ) : page === 1 ? (
        <main className="discovery">
          <aside className="panel">
            <h2>
              <Network />
              Campaigns <span className="count">{runs.length}</span>
            </h2>
            <div className="scroll">
              {runs.map((c) => (
                <button
                  key={c.id}
                  className={'stack ' + (active === c ? 'selected' : '')}
                  onClick={() => changeCampaign(c)}
                >
                  <b>{c.config.name}</b>
                  <small>{time(c.created)}</small>
                  <span>
                    <Badge status={c.status} /> · {c.config.policy}
                  </span>
                </button>
              ))}
            </div>
          </aside>
          {!active ? (
            <div className="empty">
              <button onClick={() => setDialog('campaign')}>Create a research campaign</button>
            </div>
          ) : (
            <>
              <section className="run">
                <article>
                  <div className="actions">
                    <h3>{active.config.name}</h3>
                    <Badge status={active.status} />
                  </div>
                  <p>{active.config.question}</p>
                  <RunActions run={active} act={act} busy={busy} />
                </article>
                <div className="progress">
                  <progress max={active.config.budget} value={Number(active.summary.attempted) || 0} />
                  {Number(active.summary.attempted) || 0} / {active.config.budget} attempted
                </div>
                <div className="tabs">
                  {['Candidates', 'Pareto front', 'Console', 'Configuration', 'Full record'].map((t) => (
                    <button key={t} aria-pressed={logTab === t} onClick={() => setLogTab(t)}>
                      {t}
                    </button>
                  ))}
                </div>
                {logTab === 'Candidates' ? (
                  <Results run={active} choose={(r) => choose(r)} extended />
                ) : logTab === 'Pareto front' ? (
                  <Frontier run={active} choose={(r) => choose(r)} />
                ) : logTab === 'Console' ? (
                  <Console run={active} />
                ) : (
                  <Json value={logTab === 'Full record' ? active : active.config} />
                )}
              </section>
              <aside className="panel scroll">
                <h2>Experiment</h2>
                <article>{active.config.hypothesis}</article>
                <Values
                  data={{
                    policy: active.config.policy,
                    seed: active.config.seed,
                    stage: active.config.stage,
                    elements: active.config.elements.join(' · '),
                    calculator: active.config.settings.calculator,
                    elapsed: fmt(active.seconds, 1) + ' s',
                    peak_RSS: active.peak_rss ? fmt(active.peak_rss / 1e9, 2) + ' GB' : '—',
                  }}
                />
                <h4>Targets</h4>
                <div className="pair">
                  Density ≤<b>{active.config.density_max} g/cm³</b>
                </div>
                <div className="pair">
                  Penalized K ≥<b>{active.config.bulk_min} GPa</b>
                </div>
                <h4>Evaluation</h4>
                <Values data={active.summary} />
              </aside>
            </>
          )}
        </main>
      ) : page === 2 ? (
        <PhaseView phases={phases} view={select} />
      ) : (
        <Laboratory
          runs={runs}
          policies={policies}
          system={system}
          reports={reports}
          view={(id) => {
            setCid(id)
            setPage(1)
            setRid('')
          }}
          rollback={(id) =>
            action(async () => {
              await api('policies/' + id + '/rollback', {})
              setPolicies(await api('policies'))
              setInfo('Previous policy restored as a new snapshot')
            })
          }
        />
      )}
      <footer className="statusbar">
        <span className={offline ? 'red' : 'mint'}>
          <u />
          {offline ? 'Disconnected' : 'Local session'}
        </span>
        {system && (
          <>
            <span>
              <Cpu /> CPU {fmt(system.cpu_percent, 0)}%
            </span>
            <span>
              <HardDrive />
              {fmt(system.available_gb, 1)} GB free RAM
            </span>
            <span>{system.workers.length} workers</span>
          </>
        )}
        <div className="grow" />
        {result && page === 0 && (
          <span className="contextnote">
            {active.config.settings.calculator} · {active.config.settings.device} ·{' '}
            {active.config.settings.optimizer}
          </span>
        )}
        <button className="icon" title="Refresh registry" onClick={reload}>
          <RefreshCw />
        </button>
        {page === 0 &&
          [PanelLeft, PanelBottom, PanelRight].map((Icon, i) => {
            const p = (['browser', 'table', 'inspector'] as const)[i]
            return (
              <button
                key={i}
                title={'Toggle ' + p}
                className="icon"
                aria-pressed={!focus && layout[p]}
                onClick={() => {
                  setFocus(false)
                  setLayout({ ...layout, [p]: !layout[p] })
                }}
              >
                <Icon />
              </button>
            )
          })}
      </footer>
      {(dialog === 'campaign' || dialog === 'relax') &&
        modal(
          dialog === 'campaign' ? 'New research campaign' : 'Relax selected structure',
          <ExperimentForm
            material={dialog === 'relax' ? material : undefined}
            prototypes={prototypes}
            policies={policies}
            system={system}
            submit={submit}
            busy={busy}
          />,
          true,
        )}
      {dialog === 'generate' &&
        modal(
          'Generate structure',
          <Generator
            prototypes={prototypes}
            busy={busy}
            submit={(d) =>
              action(async () => {
                const v = await api<Material>('generate', d)
                select(v.id)
                setInfo('Generated ' + v.name)
              })
            }
          />,
        )}
      {dialog === 'compare' &&
        modal(
          'Compare with selected structure',
          <div className="scroll">
            {materials
              .filter((v) => v.id !== material?.id)
              .map((v) => (
                <button
                  key={v.id}
                  className="stack"
                  onClick={() => {
                    setCompare(v.id)
                    setDialog('')
                  }}
                >
                  {chemistry(v.formula)} · {v.name}
                  <small>
                    {v.kind} · {idPart(v.id)}
                  </small>
                </button>
              ))}
          </div>,
        )}
      {dialog === 'export' &&
        material &&
        modal(
          'Export ' + material.name,
          <article>
            <p>Saved cell · {material.id}</p>
            <div className="actions">
              {['cif', 'poscar', 'extxyz', 'json', 'csv', 'parquet', 'traj', 'element', 'xyz'].map(
                (f) => (
                  <a
                    key={f}
                    className="btn"
                    href={'/api/materials/' + material.id + '/export?format=' + f}
                    download
                  >
                    <Download />
                    {f.toUpperCase()}
                  </a>
                ),
              )}
            </div>
            <p>XYZ includes a lattice-bearing extended comment for periodic round trips.</p>
            {active && result && (
              <a className="btn" href={'/api/campaigns/' + active.id + '/export'} download>
                <Archive />
                Campaign package
              </a>
            )}
          </article>,
        )}
      {dialog === 'layout' &&
        modal(
          'Workspace layout',
          <article>
            {(['browser', 'inspector', 'table', 'compact', 'swap'] as const).map((k, i) => (
              <label className="check" key={k}>
                <input
                  type="checkbox"
                  checked={layout[k]}
                  onChange={() => setLayout({ ...layout, [k]: !layout[k] })}
                />
                {
                  [
                    'Materials panel',
                    'Inspector',
                    'Results panel',
                    'Compact tables',
                    'Swap left and right docks',
                  ][i]
                }
              </label>
            ))}
            <p>Drag the panel dividers to resize. Presets are stored in this browser.</p>
            <div className="actions">
              <input
                value={layoutName}
                onChange={(e) => setLayoutName(e.target.value)}
                placeholder="Layout name"
              />
              <button
                disabled={!layoutName.trim()}
                onClick={() => {
                  const all = { ...layouts, [layoutName]: layout }
                  setLayouts(all)
                  persist('layouts', all)
                  setLayoutName('')
                }}
              >
                <Save />
                Save
              </button>
            </div>
            <p className="actions">
              <button onClick={() => setLayout(defaults)}>Default</button>
              {Object.entries(layouts).map(([k, v]) => (
                <button key={k} onClick={() => setLayout(v)}>
                  {k}
                </button>
              ))}
            </p>
          </article>,
        )}
      {dialog === 'help' &&
        modal(
          'Workstation controls',
          <article>
            <Values
              data={{
                '1–4': 'Switch workspace',
                '/': 'Find material',
                N: 'New campaign',
                F: 'Focus viewport',
                R: 'Reset camera',
                Space: 'Play or pause',
                '← →': 'Step through frames',
                '?': 'Help',
              }}
            />
            <p>
              Drag to rotate, scroll to zoom or shift-drag to pan. Pick two visible images for distance or
              three for an angle at the middle site. Pick empty space to clear.
            </p>
            <p>
              Rods mark short contacts. Sphere radii and colors are visualization aids. Edge images are
              periodic copies. The symmetry tool colors equivalent sites of the saved cell.
            </p>
            <p>
              Inspector values refer to the saved structure and its recorded results. The timeline shows
              the selected step. EOS sensitivity is numerical, with uncalibrated predictive uncertainty.
            </p>
          </article>,
        )}
    </div>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
