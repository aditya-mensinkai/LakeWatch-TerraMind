import { useEffect, useMemo, useRef, useState } from 'react'
import { useApp } from '../state/AppState'
import {
  ABSENT_CELL, CHIP_ORDER, ENVELOPE_PX, TOKENS_PER_SIDE, TOKEN_PX,
  mosaicIndex, tokenRect,
} from '../lib/grid'
import { driftAlpha, driftColor, STATE_COLOR } from '../lib/color'
import { decodeMosaic } from '../lib/mosaic'
import { ProvenanceChip } from './ProvenanceChip'
import { Badge } from './Badge'

export type TokenMode = 'pca' | 'drift' | 'state'

const MODE_LABEL: Record<TokenMode, string> = {
  pca: 'Similar surface type means similar colour',
  drift: 'Cosine drift against the baseline bank',
  state: 'Lake state for this observation',
}

/**
 * The token grid over the envelope mosaic.
 *
 * Three colourings, all from real exported values:
 *   pca    -- PCA of the real 768-dim embeddings, mapped to R-G-B
 *   drift  -- the frozen scorer's per-token cosine drift, on a cividis ramp
 *   state  -- the lake-level state for that observation
 *
 * The grid is drawn at exact envelope geometry, so a 16 px cell is 160 m. The
 * absent chip cell is hatched rather than left blank, because a viewer should
 * be able to tell "no chip here" from "no data here".
 */
export function TokenCanvas({
  date, dateIndex, mode = 'pca', opacity = 0.82, height,
  showGrid = true, onHoverToken, className = '', interactive = false,
}: {
  date: string
  dateIndex: number
  mode?: TokenMode
  opacity?: number
  height?: number
  showGrid?: boolean
  onHoverToken?: (t: { chipId: string; tokRow: number; tokCol: number } | null) => void
  className?: string
  interactive?: boolean
}) {
  const app = useApp()
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const [hover, setHover] = useState<{ chipId: string; tokRow: number; tokCol: number } | null>(null)

  const viz = app.bundle?.viz.status === 'ok' ? app.bundle.viz.data : null
  const tok = app.bundle?.tokens.status === 'ok' ? app.bundle.tokens.data : null

  const mosaic = useMemo(() => (viz ? decodeMosaic(viz.mosaic_rgb_b64) : null), [viz])

  /* token index -> envelope rect, for the drift/state modes (22 scoring tokens) */
  const scoringRects = useMemo(() => {
    if (!tok) return []
    return tok.tokens.map((t) => ({
      ...t,
      rect: tokenRect(t.chip_id, t.tok_row, t.tok_col),
    }))
  }, [tok])

  useEffect(() => {
    const c = canvasRef.current
    if (!c) return
    const ctx = c.getContext('2d')
    if (!ctx) return
    const S = ENVELOPE_PX
    c.width = S
    c.height = S
    ctx.clearRect(0, 0, S, S)

    const driftIdx = tok ? tok.dates.indexOf(date) : -1
    const nTok = tok ? tok.encoding.n_tokens : 22

    if (mode === 'pca' && mosaic && viz) {
      const di = viz.mosaic.dates.indexOf(date)
      if (di < 0) return
      ctx.globalAlpha = opacity
      const base = di * 588 * 3
      for (let ci = 0; ci < CHIP_ORDER.length; ci++) {
        const chip = CHIP_ORDER[ci]!
        for (let r = 0; r < TOKENS_PER_SIDE; r++) {
          for (let col = 0; col < TOKENS_PER_SIDE; col++) {
            const mi = mosaicIndex(chip, r, col)
            if (mi === null) continue
            const o = (base + mi * 3)
            const rgb = `${mosaic[o]},${mosaic[o + 1]},${mosaic[o + 2]}`
            const rc = tokenRect(chip, r, col)
            if (!rc) continue
            ctx.fillStyle = `rgb(${rgb})`
            ctx.fillRect(rc.x, rc.y, rc.w, rc.h)
          }
        }
      }
    } else if (mode === 'drift' && tok && driftIdx >= 0) {
      ctx.globalAlpha = 1
      for (let j = 0; j < nTok; j++) {
        const raw = tok.drift_u16[driftIdx * nTok + j]
        if (raw === undefined) continue
        const d = raw === 65535 ? NaN : raw / 10000
        if (!Number.isFinite(d)) continue
        const t = tok.tokens[j]
        if (!t) continue
        const rc = tokenRect(t.chip_id, t.tok_row, t.tok_col)
        if (!rc) continue
        ctx.globalAlpha = Math.min(opacity + 0.18, 1) * driftAlpha(d)
        ctx.fillStyle = driftColor(d)
        ctx.fillRect(rc.x, rc.y, rc.w, rc.h)
      }
      ctx.globalAlpha = 1
    } else if (mode === 'state' && tok) {
      const st = tok.lake_state_by_date[date] ?? 'NO_DATA'
      const colour = STATE_COLOR[st] ?? STATE_COLOR.NO_DATA!
      ctx.globalAlpha = opacity
      ctx.fillStyle = colour
      for (const t of scoringRects) {
        if (!t.rect) continue
        ctx.fillRect(t.rect.x, t.rect.y, t.rect.w, t.rect.h)
      }
      ctx.globalAlpha = 1
    }

    /* absent chip cell: hatched, so "no chip" reads differently from "no data" */
    ctx.globalAlpha = 1
    ctx.save()
    ctx.beginPath()
    ctx.rect(ABSENT_CELL.x, ABSENT_CELL.y, ABSENT_CELL.w, ABSENT_CELL.h)
    ctx.clip()
    ctx.strokeStyle = 'rgba(255,255,255,0.07)'
    ctx.lineWidth = 1
    for (let i = -ABSENT_CELL.h; i < ABSENT_CELL.w; i += 10) {
      ctx.beginPath()
      ctx.moveTo(ABSENT_CELL.x + i, ABSENT_CELL.y)
      ctx.lineTo(ABSENT_CELL.x + i + ABSENT_CELL.h, ABSENT_CELL.y + ABSENT_CELL.h)
      ctx.stroke()
    }
    ctx.restore()

    /* token grid lines */
    if (showGrid) {
      ctx.strokeStyle = 'rgba(255,255,255,0.13)'
      ctx.lineWidth = 0.5
      for (const chip of CHIP_ORDER) {
        const rc = tokenRect(chip, 0, 0)
        if (!rc) continue
        for (let k = 0; k <= TOKENS_PER_SIDE; k++) {
          const px = rc.x + k * TOKEN_PX
          const py = rc.y + k * TOKEN_PX
          ctx.beginPath(); ctx.moveTo(px, rc.y); ctx.lineTo(px, rc.y + 224); ctx.stroke()
          ctx.beginPath(); ctx.moveTo(rc.x, py); ctx.lineTo(rc.x + 224, py); ctx.stroke()
        }
      }
    }

    /* the scoring set, outlined */
    ctx.strokeStyle = 'rgba(53,214,234,0.85)'
    ctx.lineWidth = 1.5
    for (const t of scoringRects) {
      if (!t.rect) continue
      ctx.strokeRect(t.rect.x + 0.75, t.rect.y + 0.75, t.rect.w - 1.5, t.rect.h - 1.5)
    }
  }, [mode, opacity, showGrid, mosaic, tok, viz, date, dateIndex, scoringRects])

  const onMove = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!interactive) return
    const el = e.currentTarget.getBoundingClientRect()
    const scale = ENVELOPE_PX / el.width
    const x = (e.clientX - el.left) * scale
    const y = (e.clientY - el.top) * scale
    for (const chip of CHIP_ORDER) {
      const rc = tokenRect(chip, 0, 0)
      if (!rc) continue
      if (x >= rc.x && x < rc.x + 224 && y >= rc.y && y < rc.y + 224) {
        const found = {
          chipId: chip,
          tokRow: Math.floor((y - rc.y) / TOKEN_PX),
          tokCol: Math.floor((x - rc.x) / TOKEN_PX),
        }
        setHover(found)
        onHoverToken?.(found)
        return
      }
    }
    setHover(null)
    onHoverToken?.(null)
  }

  const driftVal = (() => {
    if (mode !== 'drift' || !tok || !hover) return null
    const di = tok.dates.indexOf(date)
    const j = tok.tokens.findIndex(
      (t) => t.chip_id === hover.chipId && t.tok_row === hover.tokRow && t.tok_col === hover.tokCol,
    )
    if (di < 0 || j < 0) return null
    const raw = tok.drift_u16[di * tok.encoding.n_tokens + j]
    return raw === undefined || raw === 65535 ? null : raw / 10000
  })()

  return (
    <div className={`relative ${className}`} data-token-canvas={mode}>
      <div
        className="relative overflow-hidden rounded-md bg-ink-900 ring-1 ring-inset ring-white/10"
        style={{ aspectRatio: '1 / 1', height }}
        onMouseMove={onMove}
        onMouseLeave={() => { setHover(null); onHoverToken?.(null) }}
      >
        <img
          src={`data/imagery/${date}_true.webp`}
          alt={`Bellandur envelope, true colour, ${date}`}
          className="absolute inset-0 h-full w-full object-cover opacity-70"
          loading="lazy"
          decoding="async"
          onError={(e) => { (e.currentTarget as HTMLImageElement).style.display = 'none' }}
        />
        <canvas ref={canvasRef} className="absolute inset-0 h-full w-full" aria-hidden />
        {hover ? (
          <span
            aria-hidden
            className="pointer-events-none absolute border-2 border-white/80"
            style={{
              left: `${(tokenRect(hover.chipId, hover.tokRow, hover.tokCol)!.x / ENVELOPE_PX) * 100}%`,
              top: `${(tokenRect(hover.chipId, hover.tokRow, hover.tokCol)!.y / ENVELOPE_PX) * 100}%`,
              width: `${(TOKEN_PX / ENVELOPE_PX) * 100}%`,
              height: `${(TOKEN_PX / ENVELOPE_PX) * 100}%`,
            }}
          />
        ) : null}
      </div>

      <div className="mt-2 flex flex-wrap items-center gap-2">
        <Badge kind="real">Real data</Badge>
        <span className="text-2xs text-ink-300">{MODE_LABEL[mode]}</span>
        {mode === 'pca' ? <ProvenanceChip metric="embedding_pca" /> : null}
        {mode === 'drift' ? <ProvenanceChip metric="drift" /> : null}
        {mode === 'state' ? <ProvenanceChip metric="state" /> : null}
      </div>
      {hover ? (
        <div className="value-data mt-1.5 text-2xs text-ink-200">
          token r{hover.tokRow} c{hover.tokCol} &middot; {hover.chipId} &middot; 160 m
          {driftVal !== null ? ` · drift ${driftVal.toFixed(3)}` : ''}
        </div>
      ) : null}
    </div>
  )
}
