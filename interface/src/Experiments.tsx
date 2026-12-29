import { useEffect, useRef, useState } from 'react'
import {
  Archive,
  ArrowRight,
  ChevronRight,
  Copy,
  Download,
  FlaskConical,
  Pause,
  Play,
  Plus,
  Repeat2,
  RotateCcw,
  Square,
  X,
} from 'lucide-react'
import {
  api,
  chemistry,
  fmt,
  idPart,
  readable,
  time,
  type Campaign,
  type Config,
  type Data,
  type Material,
  type Policy,
  type Reports,
  type System,
} from './api'
import { species } from './geometry'

export function Badge({ status }: { status: string }) {
  return (
    <span className={'badge ' + status}>
      <u />
      {status}
    </span>
  )
}
export function Values({ data }: { data?: Data }) {
  return data ? (
    <>
      {Object.entries(data).map(([k, v]) => (
        <div className="pair" key={k}>
          <span>{k.replaceAll('_', ' ')}</span>
          <b>{readable(v)}</b>
        </div>
      ))}
    </>
  ) : null
}
export function Json({ value }: { value: unknown }) {
  return <pre>{JSON.stringify(value, null, 2)}</pre>
}
export function Modal({
  title,
  close,
  children,
  large = false,
}: {
  title: string
  close: () => void
  children: React.ReactNode
  large?: boolean
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])
  return (
    <dialog
      ref={ref}
      className={large ? 'large' : ''}
      onCancel={close}
      onClick={(e) => {
        if (e.target === ref.current) close()
      }}
    >
      <div>
        <h2>
          {title}
          <span className="grow" />
          <button className="icon" title="Close" onClick={close}>
            <X />
          </button>
        </h2>
        {children}
      </div>
    </dialog>
  )
}
function Field({
  label,
  name,
  value,
  min,
  max,
  step = 1,
}: {
  label: string
  name: string
  value?: number | null
  min?: number
  max?: number
  step?: number | 'any'
}) {
  return (
    <label>
      {label}
      <input
        type="number"
        name={name}
        min={min}
        max={max}
        step={step}
        required={value != null}
        defaultValue={value ?? ''}
      />
    </label>
  )
}
function Check({
  name,
  children,
  checked,
}: {
  name: string
  children: React.ReactNode
  checked?: boolean
}) {
  return (
    <label className="check">
      <input type="checkbox" name={name} defaultChecked={checked} />
      {children}
    </label>
  )
}
export function ExperimentForm({
  material,
  prototypes,
  policies,
  system,
  submit,
  busy,
}: {
  material?: Material
  prototypes: string[]
  policies: Policy[]
  system?: System
  submit: (config: Config, launch: boolean) => void
  busy: boolean
}) {
  const [elements, setElements] = useState(
    material ? [...new Set(material.symbols)] : ['Al', 'Mg', 'Si', 'O'],
  )
  const [calc, setCalc] = useState('chgnet'),
    [stage, setStage] = useState('exploratory')
  const [mode, setMode] = useState<'form' | 'json'>('form')
  const [json, setJson] = useState('')
  const single = !!material
  function parse(form: HTMLFormElement): Config {
    const fd = new FormData(form),
      str = (k: string) => String(fd.get(k) ?? ''),
      num = (k: string) => Number(str(k))
    return {
      name: str('name'),
      question: str('question'),
      hypothesis: str('hypothesis'),
      elements,
      exclude: str('exclude')
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean),
      policy: str('policy') || 'enumerate',
      seed: num('seed'),
      budget: single ? 1 : num('budget'),
      max_atoms: material?.symbols.length ?? num('max_atoms'),
      minutes: num('minutes'),
      memory_gb: num('memory_gb'),
      density_max: single ? 20 : num('density_max'),
      bulk_min: num('bulk_min'),
      density_weight: num('density_weight'),
      uncertainty_penalty: num('uncertainty_penalty'),
      verify: fd.has('verify'),
      priority: num('priority'),
      prototypes: fd.getAll('prototype').map(String),
      stop_after_hits: num('stop') || null,
      stage,
      learn_from: str('learn_from') || null,
      reuse_cache: fd.has('reuse_cache'),
      material_ids: material ? [material.id] : [],
      settings: {
        calculator: calc,
        device: str('device') || 'cpu',
        steps: num('steps'),
        fmax: num('fmax'),
        stress_tol: num('stress_tol'),
        variable_cell: fd.has('variable_cell'),
        optimizer: str('optimizer'),
        fixed: str('fixed')
          .trim()
          .split(/[, ]+/)
          .filter(Boolean)
          .map((i) => Number(i) - 1),
        eos: fd.has('eos'),
        elastic: fd.has('elastic'),
        relax_ions: fd.has('relax_ions'),
      },
    }
  }
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        const action = (e.nativeEvent as SubmitEvent).submitter?.getAttribute('value')
        const config = parse(e.currentTarget)
        if (action === 'inspect') {
          setJson(JSON.stringify(config, null, 2))
          setMode('json')
          return
        }
        submit(config, action === 'launch')
      }}
    >
      <div className="fields" hidden={mode === 'json'}>
        <label className="full">
          Experiment name
          <input
            required
            maxLength={120}
            name="name"
            defaultValue={material ? 'Relax ' + material.name : 'Lightweight ceramics'}
          />
        </label>
        {!single && (
          <>
            <label>
              Research question
              <textarea
                name="question"
                maxLength={1000}
                defaultValue="Which small ordered cells combine low density and high incompressibility?"
              />
            </label>
            <label>
              Hypothesis
              <textarea
                name="hypothesis"
                maxLength={1000}
                defaultValue="Network and ionic solids can meet both density and bulk modulus bounds."
              />
            </label>
            <h4 className="full">Search space</h4>
            <div>
              <span>Permitted elements</span>
              <div className="elements">
                {Object.entries(species).map(([s, p]) => (
                  <button
                    type="button"
                    key={s}
                    aria-pressed={elements.includes(s)}
                    onClick={() => {
                      setCalc('chgnet')
                      setElements(
                        elements.includes(s) ? elements.filter((x) => x !== s) : [...elements, s],
                      )
                    }}
                  >
                    <small>{p.number}</small>
                    {s}
                  </button>
                ))}
              </div>
            </div>
            <label>
              Exclude formulas or names
              <input name="exclude" placeholder="Comma-separated" />
            </label>
            <details className="full">
              <summary>Limit prototypes · all compatible by default</summary>
              <div className="fields">
                {prototypes.map((p) => (
                  <label key={p} className="check">
                    <input name="prototype" type="checkbox" value={p} />
                    {p}
                  </label>
                ))}
              </div>
            </details>
            <Field
              label="Maximum density (g/cm³)"
              name="density_max"
              value={3.7}
              min={0.001}
              max={20}
              step="any"
            />
            <Field
              label="Minimum penalized K (GPa)"
              name="bulk_min"
              value={85}
              min={0}
              max={1000}
              step="any"
            />
            <Field
              label="Density weight (remaining weight for K)"
              name="density_weight"
              value={0.45}
              min={0}
              max={1}
              step="any"
            />
            <Field
              label="EOS sensitivity penalty"
              name="uncertainty_penalty"
              value={0.5}
              min={0}
              max={10}
              step="any"
            />
            <label>
              Policy
              <select name="policy">
                <option value="adaptive">Adaptive · Gaussian process</option>
                <option value="enumerate">Enumeration</option>
                <option value="evolution">Evolution</option>
                <option value="random">Random</option>
              </select>
            </label>
            <label>
              Stage
              <select value={stage} onChange={(e) => setStage(e.target.value)}>
                <option value="exploratory">Exploratory</option>
                <option value="confirmatory">Confirmatory</option>
              </select>
            </label>
            {stage === 'exploratory' && policies.length > 0 && (
              <label className="full">
                Policy memory
                <select name="learn_from">
                  <option value="">Cold start</option>
                  {policies
                    .filter((p) => p.config?.stage === 'exploratory')
                    .map((p) => (
                      <option key={p.id} value={p.id}>
                        {time(p.created)} · {p.policy} · {p.id}
                      </option>
                    ))}
                </select>
              </label>
            )}
            <h4 className="full">Budget & stopping</h4>
            <Field label="Candidate budget" name="budget" value={6} min={1} max={100} />
            <Field label="Maximum atoms per cell" name="max_atoms" value={12} min={1} max={64} />
            <Field label="Stop after hits (optional)" name="stop" min={1} max={100} />
            <Field label="Random seed" name="seed" value={42} min={0} max={4294967295} />
          </>
        )}
        {single && (
          <>
            <input type="hidden" name="question" value={'Relax ' + material.name} />
            <input
              type="hidden"
              name="hypothesis"
              value="The local structure relaxes within the force and stress thresholds."
            />
          </>
        )}
        <Field label="Time budget (min)" name="minutes" value={30} min={0.01} max={10080} step="any" />
        <Field label="Memory budget (GB)" name="memory_gb" value={6} min={0.25} max={64} step="any" />
        <Field label="Queue priority" name="priority" value={0} min={-100} max={100} />
        <Check name="reuse_cache" checked>
          Reuse compatible calculations
        </Check>
        <h4 className="full">Atomic simulation</h4>
        <label>
          Calculator
          <select value={calc} onChange={(e) => setCalc(e.target.value)}>
            <option value="chgnet">CHGNet</option>
            {elements.includes('Al') && (!single || elements.length === 1) && (
              <option value="emt">EMT · pure Al</option>
            )}
            {elements.includes('Si') && (!single || elements.length === 1) && (
              <option value="tersoff">Tersoff · pure Si</option>
            )}
          </select>
        </label>
        <label>
          Device
          <select key={calc} name="device">
            <option value="cpu">CPU</option>
            {calc === 'chgnet' && system?.mps && <option value="mps">MPS · experimental</option>}
          </select>
        </label>
        <label>
          Optimizer
          <select name="optimizer">
            <option>BFGS</option>
            <option>FIRE</option>
          </select>
        </label>
        <Field label="Maximum steps" name="steps" value={80} min={1} max={1000} />
        <Field
          label="Maximum force (eV/Å)"
          name="fmax"
          value={0.03}
          min={0.000001}
          max={0.25}
          step="any"
        />
        <Field
          label="Stress tolerance (GPa)"
          name="stress_tol"
          value={0.2}
          min={0.000001}
          max={2}
          step="any"
        />
        {material && (
          <label className="full">
            Fixed sites, numbered from 1
            <input name="fixed" pattern="[0-9, ]*" placeholder="Comma-separated, blank for none" />
          </label>
        )}
        <Check name="variable_cell" checked>
          Optimize cell
        </Check>
        <Check name="eos" checked>
          Equation of state
        </Check>
        <Check name="relax_ions" checked>
          Relax internal sites for EOS
        </Check>
        <Check name="elastic">Clamped-ion elasticity</Check>
        <Check name="verify" checked={!single}>
          Independent potential when eligible
        </Check>
        <small className="full">
          Ranking requires an accepted EOS. Model errors are uncalibrated. Alternative potentials operate
          only on their listed elements.
        </small>
      </div>
      {mode === 'json' && <Json value={JSON.parse(json)} />}
      <footer>
        {mode === 'form' ? (
          <button value="inspect">Inspect JSON</button>
        ) : (
          <button type="button" onClick={() => setMode('form')}>
            Edit settings
          </button>
        )}
        <div className="grow" />
        <button value="draft" disabled={busy}>
          Save draft
        </button>
        <button value="launch" className="primary" disabled={busy}>
          <Play />
          Queue {single ? 'relaxation' : 'campaign'}
        </button>
      </footer>
    </form>
  )
}
export function Generator({
  prototypes,
  submit,
  busy,
}: {
  prototypes: string[]
  submit: (d: Data) => void
  busy: boolean
}) {
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        const d = new FormData(e.currentTarget)
        submit({
          prototype: d.get('prototype'),
          seed: Number(d.get('seed')),
          strength: Number(d.get('strength')),
        })
      }}
    >
      <div className="fields">
        <label className="full">
          Crystalline prototype
          <select name="prototype">
            {prototypes.map((p) => (
              <option key={p}>{p}</option>
            ))}
          </select>
        </label>
        <Field label="Seed" name="seed" value={42} min={0} max={4294967295} />
        <Field label="Mutation strength" name="strength" value={0.4} min={0} max={2} step="any" />
        <small className="full">
          Create a geometry in the local library. Relax it separately to assess the structure.
        </small>
      </div>
      <footer>
        <button disabled={busy || !prototypes.length} className="primary">
          Generate structure
        </button>
      </footer>
    </form>
  )
}
export function RunActions({
  run,
  act,
  busy,
}: {
  run: Campaign
  act: (action: string) => void
  busy: boolean
}) {
  const state = run.status
  return (
    <div className="actions">
      {state === 'draft' && (
        <button className="primary" disabled={busy} onClick={() => act('run')}>
          <Play />
          Run
        </button>
      )}
      {(state === 'running' || state === 'queued') && (
        <button disabled={busy} onClick={() => act('pause')}>
          <Pause />
          Pause
        </button>
      )}
      {state === 'paused' && (
        <button disabled={busy} onClick={() => act('resume')}>
          <Play />
          Resume
        </button>
      )}
      {['draft', 'queued', 'running', 'paused'].includes(state) && (
        <button
          disabled={busy}
          onClick={() => {
            if (confirm('Cancel this campaign and retain its recorded data?')) act('cancel')
          }}
        >
          <Square />
          Cancel
        </button>
      )}
      <button title="Reproduce in a new draft" disabled={busy} onClick={() => act('reproduce')}>
        <Copy />
        Reproduce
      </button>
      <a className="btn" href={'/api/campaigns/' + run.id + '/export'} download>
        <Archive />
        Report
      </a>
    </div>
  )
}
export function Console({ run }: { run: Campaign }) {
  return (
    <div className="scroll console">
      {[...run.events].reverse().map((v, i) => (
        <div key={i}>
          <time>{time(v.time)}</time>
          {v.message}
        </div>
      ))}
      {!run.events.length && <div>No events recorded.</div>}
    </div>
  )
}
export function Laboratory({
  runs,
  system,
  policies,
  rollback,
  reports,
  view,
}: {
  runs: Campaign[]
  system?: System
  policies: Policy[]
  rollback: (id: string) => void
  reports?: Reports
  view: (id: string) => void
}) {
  const [pid, setPid] = useState('')
  const policy = policies.find((p) => p.id === pid) || policies[0]
  return (
    <div className="lab">
      <section className="panel">
        <h2>Compute host</h2>
        <article>{system?.platform}</article>
        <div className="pair">
          Processor load<b>{fmt(system?.cpu_percent, 1)}%</b>
        </div>
        <div className="pair">
          Available memory<b>{fmt(system?.available_gb, 1)} GB</b>
        </div>
        <div className="pair">
          MPS runtime<b>{system?.mps ? 'Detected' : 'Unavailable'}</b>
        </div>
        <h4>Workers</h4>
        {system?.workers?.length ? (
          system.workers.map((d, i) => <Values key={i} data={d} />)
        ) : (
          <article>No active worker reported.</article>
        )}
        <h4>Benchmark reports</h4>
        {reports?.reports?.length ? (
          reports.reports.map((r) => (
            <a className="stack" key={r.name} href={r.url} target="_blank" rel="noreferrer">
              {r.name}
              <ArrowRight />
            </a>
          ))
        ) : (
          <article>No local reports available.</article>
        )}
      </section>
      <section className="panel">
        <h2>
          Experiment history<span className="count">{runs.length}</span>
        </h2>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Experiment</th>
                <th>Policy</th>
                <th>Seed</th>
                <th>Budget</th>
                <th>Converged</th>
                <th>Hits</th>
                <th>Front</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((c) => (
                <tr key={c.id} onClick={() => view(c.id)}>
                  <td>
                    {c.config.name}
                    <small>{time(c.created)}</small>
                  </td>
                  <td>{c.config.policy}</td>
                  <td>{c.config.seed}</td>
                  <td>{c.config.budget}</td>
                  <td>{readable(c.summary?.converged)}</td>
                  <td>{readable(c.summary?.hits)}</td>
                  <td>{readable(c.summary?.front)}</td>
                  <td>
                    <Badge status={c.status} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <h2>
          Policy history<span className="count">{policies.length}</span>
        </h2>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Snapshot</th>
                <th>Policy</th>
                <th>Decision</th>
                <th>Previous</th>
                <th>Updated</th>
              </tr>
            </thead>
            <tbody>
              {policies.map((p) => (
                <tr className={policy === p ? 'selected' : ''} key={p.id} onClick={() => setPid(p.id)}>
                  <td>{idPart(p.id)}</td>
                  <td>{p.policy}</td>
                  <td>{p.decision}</td>
                  <td>{idPart(p.previous_id)}</td>
                  <td>{time(p.created)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <aside className="panel">
        <h2>Policy snapshot</h2>
        {policy ? (
          <>
            <article>
              <b>{policy.id}</b>
              <p>{policy.decision}</p>
              {policy.previous_id && (
                <button
                  onClick={() => {
                    if (confirm('Create a snapshot restoring the previous policy?')) rollback(policy.id)
                  }}
                >
                  <RotateCcw />
                  Restore previous version
                </button>
              )}
            </article>
            <h4>Evaluation</h4>
            <Values data={policy.metrics} />
            <details>
              <summary>All update data</summary>
              <Json value={policy} />
            </details>
          </>
        ) : (
          <article>No policy updates yet.</article>
        )}
      </aside>
    </div>
  )
}
