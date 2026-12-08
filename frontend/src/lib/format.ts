/** Formatting helpers. Every one is pure and total: it never invents a value. */

export const DASH = '—' /* em dash: shown wherever a value genuinely does not exist */

export function pct(v: number | null | undefined, digits = 0): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return DASH
  return `${(v * 100).toFixed(digits)}%`
}

export function num(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return DASH
  return v.toFixed(digits)
}

export function int(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return DASH
  return Math.round(v).toLocaleString('en-GB')
}

export function bytes(v: number): string {
  if (v < 1024) return `${v} B`
  if (v < 1024 * 1024) return `${(v / 1024).toFixed(1)} kB`
  return `${(v / 1024 / 1024).toFixed(1)} MB`
}

export function dateLong(iso: string): string {
  const d = new Date(iso + 'T00:00:00Z')
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleDateString('en-GB', {
    timeZone: 'UTC', day: 'numeric', month: 'long', year: 'numeric',
  })
}

export function dateShort(iso: string): string {
  const d = new Date(iso + 'T00:00:00Z')
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleDateString('en-GB', { timeZone: 'UTC', month: 'short', year: 'numeric' })
}

export function dateCompact(iso: string): string {
  return iso.replaceAll('-', ' ')
}

export function daysBetween(a: string, b: string): number {
  const da = Date.parse(a + 'T00:00:00Z')
  const db = Date.parse(b + 'T00:00:00Z')
  if (Number.isNaN(da) || Number.isNaN(db)) return NaN
  return Math.round((db - da) / 86_400_000)
}

/** "15 days" / "3 months" / "257 days" -- never a false precision. */
export function humanDays(n: number | null | undefined): string {
  if (n === null || n === undefined || !Number.isFinite(n)) return DASH
  const a = Math.abs(n)
  if (a < 45) return `${Math.round(n)} days`
  if (a < 365) return `${(n / 30.44).toFixed(1)} months`
  return `${(n / 365.25).toFixed(1)} years`
}

export function humanState(s: string | null | undefined): string {
  switch (s) {
    case 'OPEN_WATER_DOMINANT': return 'open water dominant'
    case 'MIXED': return 'mixed'
    case 'COVERED': return 'vegetation-like cover'
    case 'UNCERTAIN': return 'uncertain'
    case 'NO_DATA': return 'no data'
    case 'STALE': return 'stale'
    case 'PENDING': return 'pending'
    default: return DASH
  }
}

export function qcLabel(s: string): string {
  switch (s) {
    case 'ACCEPT_BASELINE': return 'accepted (baseline)'
    case 'ACCEPT_ALERT': return 'accepted (alert tier)'
    case 'REJECT': return 'rejected'
    default: return s.toLowerCase().replaceAll('_', ' ')
  }
}

export function clamp(v: number, lo: number, hi: number): number {
  return Math.min(hi, Math.max(lo, v))
}
