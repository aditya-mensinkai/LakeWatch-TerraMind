/**
 * Verification probe for the six reported bugs.
 *
 * Read-only: it drives the built app and reports what is actually on screen.
 * Nothing here is a substitute for the Playwright suite -- it exists to look at
 * the rendered geometry, which the suite does not assert on.
 */
import { chromium } from '@playwright/test'

const b = await chromium.launch()
const p = await b.newPage({ viewport: { width: 1600, height: 1000 } })
const errs = []
p.on('console', (m) => { if (m.type() === 'error') errs.push('CONSOLE: ' + m.text()) })
p.on('pageerror', (e) => errs.push('PAGEERROR: ' + e.message))
p.on('requestfailed', (r) => errs.push('REQFAIL: ' + r.url()))
p.on('response', (r) => { if (r.status() >= 400) errs.push(`HTTP ${r.status()} ${r.url()}`) })

await p.goto('http://localhost:4173/', { waitUntil: 'networkidle', timeout: 60000 })
await p.waitForTimeout(1200)

const goto = async (id) => {
  await p.evaluate((i) => document.getElementById('section-' + i)?.scrollIntoView({ block: 'start' }), id)
  await p.waitForTimeout(600)
}

// ---------------------------------------------------------------- 1 + 2: S1
await goto('S1')
await p.waitForTimeout(400)

const orbit = await p.evaluate(() => {
  const svg = document.querySelector('#section-S1 svg')
  const g = svg?.querySelector('.orbit-sat')
  if (!svg || !g) return { err: 'no orbit-sat group', svg: !!svg, g: !!g }
  const local = (x, y) => {
    const a = svg.createSVGPoint(); a.x = x; a.y = y
    const s = a.matrixTransform(g.getScreenCTM())
    const c = svg.createSVGPoint(); c.x = s.x; c.y = s.y
    return c.matrixTransform(svg.getScreenCTM().inverse())
  }
  const o = local(0, 0)
  // residual against the drawn ellipse: 0 means on the orbit, 1 means off it
  const res = Math.pow((o.x - 200) / 142, 2) + Math.pow((o.y - 112) / 52, 2)
  const svgText = [...svg.querySelectorAll('text')].map((t) => t.textContent.trim())
  const badge = document.querySelector('#section-S1 .badge-schematic, #section-S1 [class*="badge"]')
  const params = [...document.querySelectorAll('#section-S1 span')]
    .find((e) => /sun-synchronous/i.test(e.textContent))
  const r = (el) => { const x = el?.getBoundingClientRect(); return x ? { l: x.left, t: x.top, r: x.right, b: x.bottom } : null }
  const A = r(badge), B = r(params)
  const overlap = A && B ? !(A.r <= B.l || B.r <= A.l || A.b <= B.t || B.b <= A.t) : null
  return {
    pos: { x: +o.x.toFixed(1), y: +o.y.toFixed(1) },
    residual: +res.toFixed(3),
    svgText,
    paramsInSvg: svgText.some((t) => /sun-synchronous/i.test(t)),
    badgeVsParamsOverlap: overlap,
    distance: A && B ? +Math.hypot((A.l + A.r) / 2 - (B.l + B.r) / 2, (A.t + A.b) / 2 - (B.t + B.b) / 2).toFixed(0) : null,
  }
})
console.log('--- BUG 1/2: orbit diagram')
console.log('  satellite at viewBox', JSON.stringify(orbit.pos), 'ellipse residual', orbit.residual,
  orbit.residual !== undefined ? (Math.abs(orbit.residual - 1) < 0.06 ? '=> ON the orbit ✓' : '=> NOT on the orbit ✗') : '')

// the satellite must actually be moving AND stay on the orbit
const samples = []
for (let i = 0; i < 5; i++) {
  await p.waitForTimeout(700)
  samples.push(await p.evaluate(() => {
    const svg = document.querySelector('#section-S1 svg')
    const g = svg.querySelector('.orbit-sat')
    const a = svg.createSVGPoint(); a.x = 0; a.y = 0
    const s = a.matrixTransform(g.getScreenCTM())
    const c = svg.createSVGPoint(); c.x = s.x; c.y = s.y
    const o = c.matrixTransform(svg.getScreenCTM().inverse())
    return { x: +o.x.toFixed(1), y: +o.y.toFixed(1), res: +(Math.pow((o.x - 200) / 142, 2) + Math.pow((o.y - 112) / 52, 2)).toFixed(3) }
  }))
}
console.log('  over 3.5 s:', samples.map((s) => `(${s.x},${s.y}) r=${s.res}`).join('  '))
console.log('  moved:', new Set(samples.map((s) => s.x)).size > 1 ? 'yes ✓' : 'NO ✗',
  '| all on orbit:', samples.every((s) => Math.abs(s.res - 1) < 0.06) ? 'yes ✓' : 'NO ✗')
console.log('  mission text still inside the SVG:', orbit.paramsInSvg ? 'YES ✗' : 'no ✓',
  '| badge overlaps params:', orbit.badgeVsParamsOverlap === null ? 'n/a' : orbit.badgeVsParamsOverlap ? 'YES ✗' : `no ✓ (${orbit.distance}px apart)`)

// ------------------------------------------------------------------- 3: S2
await goto('S2')
await p.waitForTimeout(2600)
const qc = await p.evaluate(() => {
  const t = document.querySelector('#section-S2 [data-no-chip]')
  return {
    present: !!t,
    text: (t?.innerText ?? '').replace(/\n+/g, ' | '),
    meters: t?.querySelectorAll('div').length ?? 0,
    boundaryMarked: !!t?.querySelector('[title*="worst accepted"]'),
    callout: /worst accepted pass is [0-9.]+%/i.test(document.querySelector('#section-S2')?.innerText ?? ''),
  }
})
console.log('--- BUG 3: rejected scene tile')
console.log('  tile:', qc.text)
console.log('  obscured meter + boundary marker:', qc.boundaryMarked ? 'yes ✓' : 'NO ✗',
  '| callout quotes the boundary:', qc.callout ? 'yes ✓' : 'NO ✗')

// ------------------------------------------------------------------- 4: S3
await goto('S3')
await p.waitForTimeout(1200)
const bands = await p.evaluate(() => {
  const n = document.querySelector('#section-S3 [data-band-note]')
  return { present: !!n, text: (n?.innerText ?? '').replace(/\n+/g, ' '), chip: !!document.querySelector('#section-S3 [data-metric="bands"]') }
})
console.log('--- BUG 4: bands')
console.log('  visible note:', bands.present ? 'yes ✓' : 'NO ✗', '|', bands.text)
console.log('  provenance chip registered under "bands":', bands.chip ? 'yes ✓' : 'NO ✗')

// ------------------------------------------------------------- 5: S5 + date
await goto('S5')
await p.waitForTimeout(400)
const dateAt = () => p.evaluate(() => document.querySelector('[data-timeline="hero"] [data-testid="timeline-date"]')?.textContent?.trim() ?? '?')
const d0 = await dateAt()
await p.waitForTimeout(3600)
const d1 = await dateAt()
const mb = await p.evaluate(() => {
  const el = document.querySelector('#section-S5 [data-model-block]')
  return { stage: el?.getAttribute('data-stage'), text: (el?.innerText ?? '').replace(/\n+/g, ' | ').slice(0, 200) }
})
console.log('--- BUG 5: 768 numbers reveal')
console.log('  date while sitting on S5:', d0, '->', d1, d0 === d1 ? '=> stable ✓ (it used to tick forever)' : '=> STILL MOVING ✗')
console.log('  data-stage after 4 s on S5:', mb.stage, mb.stage === '3' ? '=> complete ✓' : '=> INCOMPLETE ✗')
console.log('  text:', mb.text)

// ------------------------------------------------------------------- 6: S8
await goto('S8')
await p.waitForTimeout(2600)
const alert = await p.evaluate(() => {
  const card = document.querySelector('#section-S8 [data-alert-card]')
  if (!card) return { err: 'no alert card' }
  const img = card.querySelector('img')
  const dl = card.querySelector('dl')
  return {
    src: img?.getAttribute('src') ?? null,
    naturalWidth: img?.naturalWidth ?? 0,
    complete: img?.complete ?? false,
    metrics: (dl?.innerText ?? '').replace(/\n+/g, ' | '),
    attribution: /Contains modified Copernicus Sentinel data/.test(card.innerText),
  }
})
console.log('--- BUG 6: alert card')
console.log('  quicklook src:', alert.src)
console.log('  image decoded:', alert.naturalWidth > 0 ? `yes ✓ (${alert.naturalWidth}px wide)` : 'NO ✗ (naturalWidth=0)')
console.log('  metrics:', alert.metrics)
console.log('  attribution present:', alert.attribution ? 'yes ✓' : 'NO ✗')

await p.screenshot({ path: '_shots/fix-S8.png' })
await goto('S1'); await p.screenshot({ path: '_shots/fix-S1.png' })
await goto('S2'); await p.waitForTimeout(2200); await p.screenshot({ path: '_shots/fix-S2.png' })
await goto('S3'); await p.screenshot({ path: '_shots/fix-S3.png' })
await goto('S5'); await p.waitForTimeout(3000); await p.screenshot({ path: '_shots/fix-S5.png' })

console.log('\nERRORS:', errs.length ? [...new Set(errs)].slice(0, 12).join('\n  ') : 'none')
await b.close()
