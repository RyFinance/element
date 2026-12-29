import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import * as T from 'three'
import {
  Box,
  Boxes,
  Eye,
  Focus,
  Maximize,
  Minimize,
  Scan,
  SplitSquareHorizontal,
  Orbit,
  PanelTopClose,
  RotateCcw,
  X,
  StepBack,
  StepForward,
  Play,
  Pause,
  ZoomIn,
  ZoomOut,
} from 'lucide-react'
import { contacts, copySites, edges, measure, species, type Site } from './geometry'
import { fmt, chemistry, type Material, type Detail, type Geometry } from './api'
const V = T.Vector3
const start = () => ({
  q: new T.Quaternion().setFromEuler(new T.Euler(-0.96, 0.57, 0.39)),
  zoom: 1.02,
  x: 0,
  y: 0,
})
type Pose = ReturnType<typeof start>
type Options = {
  n: number
  fill: boolean
  cell: boolean
  sym: boolean
  overlay: boolean
  perspective: boolean
  hidden: string[]
}
const palette = ['#54e9cc', '#ef8563', '#73b4fa', '#efcf77', '#b098ff', '#ed88b3', '#d2e492']
function model(
  g: Geometry,
  m: Material,
  opt: Options,
  sites: Site[],
  picked: Site[],
  initial?: Geometry,
) {
  const group = new T.Group()
  const center = g.cell.reduce((c, v) => c.add(new V(...v)), new V()).multiplyScalar(opt.n * 0.5)
  const classes = [...new Set(m.equivalent_atoms)]
  function addSpheres(list: Site[], ghost = false) {
    const mesh = new T.InstancedMesh(
      new T.SphereGeometry(1, 32, 24),
      ghost
        ? new T.MeshBasicMaterial({
            color: '#c9e9ff',
            wireframe: true,
            transparent: true,
            opacity: 0.12,
            depthWrite: false,
          })
        : new T.MeshPhongMaterial({ specular: 0x565962, shininess: 38 }),
      list.length,
    )
    list.forEach((s, i) => {
      const r = opt.fill ? s.radius : 0.215 + 0.205 * s.radius
      mesh.setMatrixAt(i, new T.Matrix4().makeScale(r, r, r).setPosition(s.point.clone().sub(center)))
      const index = classes.indexOf(m.equivalent_atoms?.[s.index] ?? -1)
      const color = opt.sym && index >= 0 ? palette[index % palette.length] : species[s.species]?.color
      mesh.setColorAt(i, new T.Color(picked.includes(s) && !ghost ? '#ffcf54' : (color ?? '#e3e3e3')))
    })
    group.add(mesh)
    return mesh
  }
  const atoms = addSpheres(sites)
  if (initial && opt.overlay) addSpheres(copySites(initial, m.symbols, opt.n, opt.hidden), true)
  function segments(lines: T.Vector3[], color: string, opacity: number, xray = false) {
    const geometry = new T.BufferGeometry().setFromPoints(lines.map((p) => p.clone().sub(center)))
    const mesh = new T.LineSegments(
      geometry,
      new T.LineBasicMaterial({ color, transparent: true, opacity, depthTest: !xray }),
    )
    mesh.renderOrder = xray ? 4 : 0
    group.add(mesh)
  }
  if (opt.cell) segments(edges(g, opt.n), '#b3ceea', 0.39)
  if (picked.length >= 2)
    segments(
      picked.slice(1).flatMap((s, i) => [picked[i].point, s.point]),
      '#ffd96e',
      1,
      true,
    )
  if (!opt.fill) {
    const pairs = contacts(sites)
    const links = new T.InstancedMesh(
      new T.CylinderGeometry(0.071, 0.071, 1, 12),
      new T.MeshPhongMaterial({ color: 0x9baabb, shininess: 16 }),
      pairs.length,
    )
    pairs.forEach(([i, j, d], k) => {
      const a = sites[i].point,
        b = sites[j].point
      const dir = b.clone().sub(a).normalize()
      links.setMatrixAt(
        k,
        new T.Matrix4().compose(
          a.clone().lerp(b, 0.5).sub(center),
          new T.Quaternion().setFromUnitVectors(new V(0, 1, 0), dir),
          new V(1, d, 1),
        ),
      )
    })
    group.add(links)
  }
  return {
    group,
    atoms,
    dispose: () =>
      group.children.forEach((node) => {
        if (node instanceof T.Mesh || node instanceof T.LineSegments) {
          node.geometry.dispose()
          node.material.dispose()
        }
        if (node instanceof T.InstancedMesh) node.dispose()
      }),
  }
}
function Scene({
  m,
  g,
  opt,
  pose,
  onPose,
  initial,
}: {
  m: Material
  g: Geometry
  opt: Options
  pose: Pose
  onPose: (p: Pose) => void
  initial?: Geometry
}) {
  const host = useRef<HTMLDivElement>(null)
  const renderer = useRef<T.WebGLRenderer | null>(null)
  const [error, setError] = useState(false)
  const [size, setSize] = useState({ width: 1, height: 1 })
  const [keys, setKeys] = useState<string[]>([])
  const sites = useMemo(() => copySites(g, m.symbols, opt.n, opt.hidden), [g, m, opt.n, opt.hidden])
  const picks = useMemo(
    () => keys.map((k) => sites.find((s) => s.key === k)).filter((v): v is Site => !!v),
    [sites, keys],
  )
  const measured = measure(picks),
    last = picks.at(-1)
  const scene = useMemo(() => {
    const s = new T.Scene()
    s.add(new T.HemisphereLight(0xeef6ff, 0xa8b9d7, 1.04))
    const sun = new T.DirectionalLight(0xfffaf4, 2.42)
    sun.position.set(-5, 8, 6)
    s.add(sun)
    const rim = new T.DirectionalLight(0xd4f2ff, 1.5)
    rim.position.set(5, 3, -4)
    s.add(rim)
    return s
  }, [])
  useLayoutEffect(() => {
    const div = host.current!
    let r: T.WebGLRenderer
    try {
      r = new T.WebGLRenderer({ antialias: true, alpha: true })
    } catch {
      setError(true)
      return
    }
    renderer.current = r
    r.setPixelRatio(Math.min(window.devicePixelRatio, 2))
    div.appendChild(r.domElement)
    const observer = new ResizeObserver(() => {
      const width = Math.max(1, div.clientWidth),
        height = Math.max(1, div.clientHeight)
      r.setSize(width, height)
      setSize({ width, height })
    })
    observer.observe(div)
    return () => {
      observer.disconnect()
      r.dispose()
      r.forceContextLoss()
      r.domElement.remove()
      renderer.current = null
    }
  }, [])
  const obj = useMemo(() => model(g, m, opt, sites, picks, initial), [g, m, opt, sites, picks, initial])
  useLayoutEffect(() => {
    scene.add(obj.group)
    return () => {
      scene.remove(obj.group)
      obj.dispose()
    }
  }, [scene, obj])
  const { width: w, height: h } = size
  const camera = useMemo(() => {
    const pts = edges(m, opt.n).map((p) => p.applyQuaternion(start().q))
    const extent = new T.Box3().setFromPoints(pts).getSize(new V())
    const extra = opt.fill ? 2.8 : 0.95
    const span = Math.max(((extent.x + extra) * h) / w, extent.y + extra) * 1.22
    const aspect = w / h
    const camera = opt.perspective
      ? new T.PerspectiveCamera(28, aspect, 0.01, 2000)
      : new T.OrthographicCamera(
          (-span * aspect) / 2,
          (span * aspect) / 2,
          span / 2,
          -span / 2,
          0.01,
          2000,
        )
    camera.position.set(
      -pose.x * span,
      pose.y * span,
      opt.perspective ? span / (2 * Math.tan((14 * Math.PI) / 180)) : 500,
    )
    camera.zoom = pose.zoom
    camera.updateProjectionMatrix()
    return camera
  }, [m, opt, h, w, pose])
  useLayoutEffect(() => {
    obj.group.quaternion.copy(pose.q)
    renderer.current?.render(scene, camera)
  }, [obj, scene, pose, camera, size])
  useEffect(() => {
    const div = host.current!
    function wheel(e: WheelEvent) {
      e.preventDefault()
      onPose({ ...pose, zoom: T.MathUtils.clamp(pose.zoom * Math.exp(-e.deltaY * 0.002), 0.15, 9) })
    }
    div.addEventListener('wheel', wheel, { passive: false })
    return () => div.removeEventListener('wheel', wheel)
  }, [pose, onPose])
  const drag = useRef<{ x: number; y: number; p: Pose; pan: boolean } | null>(null)
  function pick(e: React.PointerEvent) {
    if (!drag.current) return
    const { x, y } = drag.current
    drag.current = null
    if (Math.hypot(x - e.clientX, y - e.clientY) > 4) return
    const box = host.current!.getBoundingClientRect(),
      ray = new T.Raycaster()
    ray.setFromCamera(
      new T.Vector2(((e.clientX - box.left) * 2) / w - 1, 1 - ((e.clientY - box.top) * 2) / h),
      camera,
    )
    const i = ray.intersectObject(obj.atoms, false)[0]?.instanceId
    if (i === undefined) {
      setKeys([])
      return
    }
    const k = sites[i].key
    setKeys(keys.includes(k) ? keys.filter((s) => s !== k) : keys.length === 3 ? [k] : [...keys, k])
  }
  const dims = g.cell.map((p) => new V(...p).normalize().applyQuaternion(pose.q))
  return (
    <section className="scene">
      <div
        className="canvas"
        ref={host}
        role="img"
        aria-label={
          m.formula +
          ' crystal. Drag to rotate, shift-drag to pan, scroll to zoom and select atoms to measure.'
        }
        onContextMenu={(e) => e.preventDefault()}
        onPointerDown={(e) => {
          e.currentTarget.setPointerCapture(e.pointerId)
          drag.current = { x: e.clientX, y: e.clientY, p: pose, pan: e.shiftKey || e.button === 2 }
        }}
        onPointerMove={(e) => {
          if (!drag.current) return
          const { p, x, y, pan } = drag.current,
            dx = e.clientX - x,
            dy = e.clientY - y
          onPose(
            pan
              ? { ...p, x: p.x + dx / (h * p.zoom), y: p.y + dy / (h * p.zoom) }
              : {
                  ...p,
                  q: new T.Quaternion()
                    .setFromEuler(new T.Euler(dy * 0.009, dx * 0.009, 0))
                    .multiply(p.q),
                },
          )
        }}
        onPointerUp={pick}
        onPointerCancel={() => {
          drag.current = null
        }}
      />
      {error && (
        <div className="empty">
          WebGL 2 unavailable. Enable hardware acceleration or open in a compatible browser.
        </div>
      )}
      <div className="caption">
        <b>{chemistry(m.formula)}</b>
        <span>{m.name}</span>
        <small>
          {m.symbols.length} atoms / cell · {sites.length} visible images
        </small>
      </div>
      <svg
        className="tripod"
        width="90"
        height="90"
        viewBox="-45 -45 90 90"
        aria-label="Lattice directions"
      >
        {dims.map(({ x, y }, i) => (
          <g key={i} fill={['#fc867a', '#77dfad', '#75b7ff'][i]}>
            <path
              d={'M0,0L' + x * 27 + ',' + -y * 27}
              stroke={['#fc867a', '#77dfad', '#75b7ff'][i]}
              strokeWidth="1.6"
            />
            <circle cx={x * 27} cy={-y * 27} r={2.4} />
            <text x={x * 37} y={-y * 37 + 4} textAnchor="middle">
              {'abc'[i]}
            </text>
          </g>
        ))}
        <circle r="2.5" fill="white" />
      </svg>
      {last && (
        <aside className="measurement">
          <button className="icon" title="Clear selection" onClick={() => setKeys([])}>
            <X />
          </button>
          <b>{picks.map((s) => s.species + ' ' + (s.index + 1)).join(' → ')}</b>
          <div>
            Å &nbsp;
            {last.point
              .toArray()
              .map((n) => fmt(n))
              .join('  ')}
          </div>
          <div>
            frac &nbsp;
            {last.frac
              .toArray()
              .map((n) => fmt(n))
              .join('  ')}
          </div>
          {measured ? (
            <strong>
              {fmt(measured.value)} {measured.unit}
            </strong>
          ) : (
            <small>Pick a second site to measure.</small>
          )}
          {picks.length === 2 && <small>Pick a third site for angle.</small>}
        </aside>
      )}
    </section>
  )
}
export function Viewport({
  m,
  other,
  detail,
  index,
  jump,
  compare,
  focus,
  onFocus,
}: {
  m: Material
  other?: Material
  detail?: Detail
  index: number
  jump: (index: number) => void
  compare: () => void
  focus: boolean
  onFocus: () => void
}) {
  const [pose, setPose] = useState(start)
  const [opt, setOpt] = useState<Options>({
    n: m.symbols.length > 9 ? 1 : 2,
    fill: false,
    cell: true,
    sym: false,
    overlay: false,
    hidden: [],
    perspective: false,
  })
  const [play, setPlay] = useState(false)
  const frames = detail?.frames ?? [],
    f = frames[index],
    end = frames.length - 1
  const update = (o: Partial<Options>) => setOpt({ ...opt, ...o })
  useEffect(() => {
    if (!play) return
    if (index >= end) {
      setPlay(false)
      return
    }
    const t = setTimeout(() => jump(index + 1), 280)
    return () => clearTimeout(t)
  }, [index, end, play])
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest('input,button,select,textarea,dialog')) return
      if (e.key === 'r') setPose(start())
      if (e.key === ' ' && end > 0) {
        e.preventDefault()
        if (index === end) jump(0)
        setPlay(!play)
      }
      if (e.key === 'ArrowLeft' && index > 0) jump(index - 1)
      if (e.key === 'ArrowRight' && index < end) jump(index + 1)
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [end, index, play, jump])
  const symbols = [...new Set([...m.symbols, ...(other?.symbols || [])])]
  return (
    <div className="viewport">
      <div className="tools">
        <select
          aria-label="Representation"
          value={+opt.fill}
          onChange={(e) => update({ fill: !!+e.target.value })}
        >
          <option value="0">Ball & stick</option>
          <option value="1">Space filling</option>
        </select>
        <select
          title="Periodic replication"
          aria-label="Periodic replication"
          value={opt.n}
          onChange={(e) => update({ n: +e.target.value })}
        >
          {[1, 2, 3].map((i) => (
            <option key={i} value={i}>
              {i} × {i} × {i}
            </option>
          ))}
        </select>
        <i />
        <button
          className="icon"
          title="Show cell boundaries"
          aria-pressed={opt.cell}
          onClick={() => update({ cell: !opt.cell })}
        >
          <Box />
        </button>
        <button
          className="icon"
          title="Switch perspective projection"
          aria-pressed={opt.perspective}
          onClick={() => update({ perspective: !opt.perspective })}
        >
          <Eye />
        </button>
        <button
          className="icon"
          title="Color equivalent sites by symmetry of the selected material"
          disabled={!m.equivalent_atoms?.length}
          aria-pressed={opt.sym}
          onClick={() => update({ sym: !opt.sym })}
        >
          <Orbit />
        </button>
        {end > 0 && (
          <button
            className="icon"
            title="Overlay initial geometry"
            aria-pressed={opt.overlay}
            onClick={() => update({ overlay: !opt.overlay })}
          >
            <Boxes />
          </button>
        )}
        <div className="grow" />
        <button title="Compare structures" aria-pressed={!!other} onClick={compare}>
          <SplitSquareHorizontal />
          <span className="wide">Compare</span>
        </button>
        <button title="Reset view (R)" className="icon" onClick={() => setPose(start())}>
          <Focus />
        </button>
        <button className="icon" title="Toggle focus mode (F)" onClick={onFocus}>
          {focus ? <Minimize /> : <Maximize />}
        </button>
      </div>
      <div className="scenes">
        <Scene m={m} g={f ?? m} initial={frames[0]} pose={pose} onPose={setPose} opt={opt} />
        {other && <Scene key={other.id} m={other} g={other} pose={pose} onPose={setPose} opt={opt} />}
        <div className="legend">
          {opt.sym ? <span>Symmetry groups</span> : null}
          {symbols.map((s) => (
            <button
              title={'Toggle ' + s}
              key={s}
              className={opt.hidden.includes(s) ? 'muted' : ''}
              onClick={() =>
                update({
                  hidden: opt.hidden.includes(s) ? opt.hidden.filter((x) => x !== s) : [...opt.hidden, s],
                })
              }
            >
              {!opt.sym && <u style={{ background: species[s]?.color }} />}
              {s}
            </button>
          ))}
        </div>
        <div className="zoom">
          <button
            className="icon"
            title="Zoom in"
            onClick={() => setPose({ ...pose, zoom: Math.min(pose.zoom * 1.2, 9) })}
          >
            <ZoomIn />
          </button>
          <button
            className="icon"
            title="Zoom out"
            onClick={() => setPose({ ...pose, zoom: Math.max(pose.zoom / 1.2, 0.15) })}
          >
            <ZoomOut />
          </button>
        </div>
      </div>
      {other && (
        <div className="delta">
          Right − left · Δρ {fmt(other.density - m.density)} g/cm³ · ΔV/atom{' '}
          {fmt(other.volume / other.symbols.length - m.volume / m.symbols.length)} Å³ · Views fit
          separately
        </div>
      )}
      {f ? (
        <div className="timeline">
          <button
            className="icon"
            title="Previous frame"
            disabled={index < 1}
            onClick={() => jump(index - 1)}
          >
            <StepBack />
          </button>
          <button
            className="icon"
            title={play ? 'Pause playback' : 'Play trajectory'}
            disabled={!end}
            onClick={() => {
              if (index === end) jump(0)
              setPlay(!play)
            }}
          >
            {play ? <Pause /> : <Play />}
          </button>
          <button
            className="icon"
            title="Next frame"
            disabled={index >= end}
            onClick={() => jump(index + 1)}
          >
            <StepForward />
          </button>
          <span>
            Step {f.step} / {frames[end].step}
          </span>
          <input
            aria-label="Relaxation step"
            type="range"
            min={0}
            max={end}
            value={index}
            onChange={(e) => {
              setPlay(false)
              jump(+e.target.value)
            }}
          />
          <span title="Total energy">{fmt(f.energy, 4)} eV</span>
          <span title="Maximum force">Fₘₐₓ {fmt(f.fmax)} eV/Å</span>
        </div>
      ) : (
        <div className="hint">
          Drag to rotate <em /> Scroll to zoom <em /> Shift + drag to pan <em /> Pick up to three sites to
          measure
        </div>
      )}
    </div>
  )
}
