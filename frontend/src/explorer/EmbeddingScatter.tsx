import { useEffect, useMemo, useRef, useState } from 'react'
import { useApp } from '../state/AppState'
import { ProvenanceChip } from '../components/ProvenanceChip'
import { cividis, STATE_COLOR } from '../lib/color'
import { Badge } from '../components/Badge'

type ColourBy = 'date' | 'state' | 'drift' | 'token'

/**
 * The embedding explorer.
 *
 * Points are real PCA coordinates of the real token embeddings, coloured by
 * date, lake state, drift or token. Brushing a region reports which token and
 * which date dominate the selection, and that selection is pushed back to the
 * map -- which is the "and the reverse" half of the requirement.
 *
 * A 3D view is available through three.js; without WebGL the 2D canvas view is
 * the only mode offered, and it says so rather than rendering nothing.
 */
export function EmbeddingScatter({
  onSelectToken, onSelectDate, selectedToken,
}: {
  onSelectToken?: (t: number | null) => void
  onSelectDate?: (d: string) => void
  selectedToken?: number | null
}) {
  const app = useApp()
  const canvas = useRef<HTMLCanvasElement>(null)
  const threeHost = useRef<HTMLDivElement>(null)
  const [colourBy, setColourBy] = useState<ColourBy>('date')
  const [mode, setMode] = useState<'2d' | '3d'>('2d')
  const [hover, setHover] = useState<{ token: number; date: string; drift: number } | null>(null)
  const [brush, setBrush] = useState<{ x0: number; y0: number; x1: number; y1: number } | null>(null)
  const drag = useRef<{ x: number; y: number } | null>(null)

  const viz = app.bundle?.viz.status === 'ok' ? app.bundle.viz.data : null
  const pts = viz?.scatter.points ?? []

  const domain = useMemo(() => {
    if (!pts.length) return null
    const xs = pts.map((p) => p.x), ys = pts.map((p) => p.y)
    const pad = (a: number[]) => {
      const lo = Math.min(...a), hi = Math.max(...a)
      return [lo - (hi - lo) * 0.05, hi + (hi - lo) * 0.05] as const
    }
    return { x: pad(xs), y: pad(ys) }
  }, [pts])

  const dateIndex = useMemo(() => {
    const m = new Map<string, number>()
    const ds = [...new Set(pts.map((p) => p.date))].sort()
    ds.forEach((d, i) => m.set(d, i))
    return { map: m, n: Math.max(1, ds.length - 1) }
  }, [pts])

  const colourOf = (p: (typeof pts)[number]) => {
    switch (colourBy) {
      case 'date': return cividis((dateIndex.map.get(p.date) ?? 0) / dateIndex.n)
      case 'state': return STATE_COLOR[p.state ?? 'NO_DATA'] ?? 'var(--color-ink-400)'
      case 'drift': return cividis(Math.min(1, p.drift / 0.7))
      case 'token': return cividis((p.token_index % 22) / 21)
    }
  }

  /* 2D canvas render */
  useEffect(() => {
    const c = canvas.current
    if (!c || !domain || mode !== '2d') return
    const ctx = c.getContext('2d')
    if (!ctx) return
    const dpr = Math.min(2, window.devicePixelRatio || 1)
    const w = c.clientWidth, h = c.clientHeight
    c.width = w * dpr; c.height = h * dpr
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    ctx.clearRect(0, 0, w, h)
    const px = (v: number) => ((v - domain.x[0]) / (domain.x[1] - domain.x[0])) * w
    const py = (v: number) => h - ((v - domain.y[0]) / (domain.y[1] - domain.y[0])) * h

    for (const p of pts) {
      const sel = selectedToken !== null && selectedToken !== undefined && p.token_index === selectedToken
      ctx.globalAlpha = selectedToken === null || selectedToken === undefined ? 0.65 : sel ? 1 : 0.15
      ctx.fillStyle = colourOf(p)
      ctx.beginPath()
      ctx.arc(px(p.x), py(p.y), sel ? 3.2 : 1.9, 0, Math.PI * 2)
      ctx.fill()
    }
    ctx.globalAlpha = 1

    if (brush) {
      ctx.strokeStyle = 'rgba(255,255,255,0.8)'
      ctx.setLineDash([4, 3])
      ctx.strokeRect(Math.min(brush.x0, brush.x1), Math.min(brush.y0, brush.y1),
        Math.abs(brush.x1 - brush.x0), Math.abs(brush.y1 - brush.y0))
      ctx.setLineDash([])
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pts, domain, colourBy, selectedToken, mode, brush])

  /* 3D via three.js, lazily */
  useEffect(() => {
    if (mode !== '3d' || !threeHost.current || !pts.length || app.webgl === false) return
    let cancelled = false
    let raf = 0
    void (async () => {
      const THREE = await import('three')
      if (cancelled || !threeHost.current) return
      const host = threeHost.current
      const w = host.clientWidth, h = host.clientHeight
      const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true })
      renderer.setSize(w, h)
      renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1))
      host.innerHTML = ''
      host.appendChild(renderer.domElement)
      const scene = new THREE.Scene()
      const camera = new THREE.PerspectiveCamera(50, w / h, 0.01, 100)
      camera.position.set(0, 0, 2.4)

      const geo = new THREE.BufferGeometry()
      const pos = new Float32Array(pts.length * 3)
      const col = new Float32Array(pts.length * 3)
      const c = new THREE.Color()
      pts.forEach((p, i) => {
        pos[i * 3] = p.x; pos[i * 3 + 1] = p.y; pos[i * 3 + 2] = p.z
        const css = colourOf(p)
        try { c.set(css) } catch { c.set('#35d6ea') }
        col[i * 3] = c.r; col[i * 3 + 1] = c.g; col[i * 3 + 2] = c.b
      })
      geo.setAttribute('position', new THREE.BufferAttribute(pos, 3))
      geo.setAttribute('color', new THREE.BufferAttribute(col, 3))
      const mat = new THREE.PointsMaterial({ size: 0.012, vertexColors: true, transparent: true, opacity: 0.9 })
      const cloud = new THREE.Points(geo, mat)
      scene.add(cloud)

      let rot = 0
      const loop = () => {
        rot += app.reduced ? 0 : 0.0025
        cloud.rotation.y = rot
        renderer.render(scene, camera)
        raf = requestAnimationFrame(loop)
      }
      loop()
      return () => { cancelAnimationFrame(raf); renderer.dispose(); host.innerHTML = '' }
    })()
    return () => { cancelled = true; cancelAnimationFrame(raf) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode, pts, colourBy, app.webgl, app.reduced])

  const finishBrush = () => {
    if (!brush || !domain) return
    const c = canvas.current
    if (!c) return
    const w = c.clientWidth, h = c.clientHeight
    const lo = { x: Math.min(brush.x0, brush.x1), y: Math.min(brush.y0, brush.y1) }
    const hi = { x: Math.max(brush.x0, brush.x1), y: Math.max(brush.y0, brush.y1) }
    const toVal = (v: number, axis: 'x' | 'y') =>
      axis === 'x'
        ? domain.x[0] + (v / w) * (domain.x[1] - domain.x[0])
        : domain.y[0] + ((h - v) / h) * (domain.y[1] - domain.y[0])
    const x0 = toVal(lo.x, 'x'), x1 = toVal(hi.x, 'x')
    const y0 = toVal(hi.y, 'y'), y1 = toVal(lo.y, 'y')
    const inside = pts.filter((p) => p.x >= x0 && p.x <= x1 && p.y >= y0 && p.y <= y1)
    if (inside.length) {
      const counts = new Map<number, number>()
      const dates = new Map<string, number>()
      for (const p of inside) {
        counts.set(p.token_index, (counts.get(p.token_index) ?? 0) + 1)
        dates.set(p.date, (dates.get(p.date) ?? 0) + 1)
      }
      const topToken = [...counts.entries()].sort((a, b) => b[1] - a[1])[0]
      const topDate = [...dates.entries()].sort((a, b) => b[1] - a[1])[0]
      if (topToken) onSelectToken?.(topToken[0])
      if (topDate) onSelectDate?.(topDate[0])
    }
    setBrush(null)
  }

  if (!viz || !domain) return <div className="panel p-4"><span className="label-instrument">scatter unavailable</span></div>

  return (
    <div className="panel p-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="label-instrument">embedding explorer</div>
          <div className="text-2xs text-ink-300">
            {viz.scatter.n_points} real token vectors &middot; PCA 3d &middot;{' '}
            {(viz.explained_variance_total * 100).toFixed(0)}% variance
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1">
          <Badge kind="real">Real</Badge>
          <ProvenanceChip metric="embedding_scatter" />
        </div>
      </div>

      <div className="mt-2 flex flex-wrap items-center gap-1">
        <span className="label-instrument mr-1">colour</span>
        {(['date', 'state', 'drift', 'token'] as ColourBy[]).map((cb) => (
          <button key={cb} type="button" onClick={() => setColourBy(cb)} aria-pressed={colourBy === cb}
            className={`chip ${colourBy === cb ? 'border-water-400/60 text-water-200' : ''}`}>{cb}</button>
        ))}
        <span className="mx-1 h-4 w-px bg-white/10" />
        <button type="button" onClick={() => setMode('2d')} aria-pressed={mode === '2d'}
          className={`chip ${mode === '2d' ? 'border-water-400/60 text-water-200' : ''}`}>2D</button>
        <button type="button" onClick={() => setMode('3d')} aria-pressed={mode === '3d'}
          disabled={app.webgl === false}
          title={app.webgl === false ? 'WebGL unavailable' : '3D scatter'}
          className={`chip ${mode === '3d' ? 'border-water-400/60 text-water-200' : ''} ${app.webgl === false ? 'opacity-40' : ''}`}>3D</button>
      </div>

      <div className="relative mt-2 overflow-hidden rounded-md bg-ink-950/60 ring-1 ring-inset ring-white/8" style={{ height: 300 }}>
        {mode === '2d' ? (
          <canvas
            ref={canvas}
            className="h-full w-full touch-none"
            onPointerDown={(e) => { drag.current = { x: e.clientX, y: e.clientY }; const r = (e.target as HTMLElement).getBoundingClientRect(); setBrush({ x0: e.clientX - r.left, y0: e.clientY - r.top, x1: e.clientX - r.left, y1: e.clientY - r.top }) }}
            onPointerMove={(e) => {
              const r = (e.target as HTMLElement).getBoundingClientRect()
              if (drag.current && brush) setBrush({ ...brush, x1: e.clientX - r.left, y1: e.clientY - r.top })
              else {
                // nearest point, for the hover readout
                const mx = (e.clientX - r.left) / r.width, my = (e.clientY - r.top) / r.height
                let best: (typeof pts)[number] | null = null, bd = 0.02
                for (const p of pts) {
                  const px = (p.x - domain.x[0]) / (domain.x[1] - domain.x[0])
                  const py = 1 - (p.y - domain.y[0]) / (domain.y[1] - domain.y[0])
                  const d = Math.hypot(px - mx, py - my)
                  if (d < bd) { bd = d; best = p }
                }
                setHover(best ? { token: best.token_index, date: best.date, drift: best.drift } : null)
              }
            }}
            onPointerUp={() => { drag.current = null; finishBrush() }}
            onPointerLeave={() => { setHover(null); drag.current = null; setBrush(null) }}
            role="img"
            aria-label="PCA scatter of token embeddings; drag to brush a region"
          />
        ) : (
          <div ref={threeHost} className="h-full w-full" />
        )}
      </div>

      <div className="mt-1.5 flex flex-wrap items-center gap-3 text-2xs text-ink-300">
        {hover ? (
          <span className="value-data">token {hover.token} &middot; {hover.date} &middot; drift {hover.drift.toFixed(3)}</span>
        ) : (
          <span>hover a point; drag to brush and select the dominant token and date</span>
        )}
      </div>
    </div>
  )
}