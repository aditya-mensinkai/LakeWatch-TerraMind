import { test, expect } from '@playwright/test'
import { mkdirSync, writeFileSync, readdirSync, readFileSync } from 'node:fs'
import { gzipSync } from 'node:zlib'
import { join } from 'node:path'
import { boot, gotoView } from './helpers'

/**
 * Task 8: measured performance, not adjectives.
 *
 * Caveat stated up front and repeated in the report: this runs in headless
 * chromium with SwiftShader (CPU rasterisation), so every frame number here is
 * a FLOOR. A real GPU does better; nothing here can do better than it says.
 */
const OUT_DIR = join(process.cwd(), '_perf')

type Measurement = { label: string; p50: number; p95: number; worst: number; fps: number; frames: number }

const pct = (xs: number[], p: number) => {
  const s = [...xs].sort((a, b) => a - b)
  return s[Math.min(s.length - 1, Math.floor((p / 100) * s.length))] ?? 0
}

function summarise(label: string, deltas: number[]): Measurement {
  const mean = deltas.reduce((a, b) => a + b, 0) / Math.max(1, deltas.length)
  return {
    label,
    p50: +pct(deltas, 50).toFixed(2),
    p95: +pct(deltas, 95).toFixed(2),
    worst: +Math.max(...deltas, 0).toFixed(2),
    fps: +(1000 / mean).toFixed(1),
    frames: deltas.length,
  }
}

/** Sample requestAnimationFrame deltas for `ms` milliseconds inside the page. */
async function sampleFrames(page: import('@playwright/test').Page, ms: number): Promise<number[]> {
  return page.evaluate(
    (duration) =>
      new Promise<number[]>((resolve) => {
        const deltas: number[] = []
        let last = performance.now()
        const start = last
        const tick = (t: number) => {
          deltas.push(t - last)
          last = t
          if (t - start < duration) requestAnimationFrame(tick)
          else resolve(deltas)
        }
        requestAnimationFrame(tick)
      }),
    ms,
  )
}

test.describe('@perf', () => {
  test('paint, load and frame timing', async ({ page }) => {
    await page.addInitScript(() => {
      const w = window as unknown as { __lwPerf: Record<string, number> }
      w.__lwPerf = {}
      new PerformanceObserver((list) => {
        for (const e of list.getEntries()) {
          if (e.name === 'first-contentful-paint') w.__lwPerf.fcp = e.startTime
        }
      }).observe({ type: 'paint', buffered: true })
      new PerformanceObserver((list) => {
        const entries = list.getEntries()
        const last = entries[entries.length - 1]
        if (last) w.__lwPerf.lcp = last.startTime
      }).observe({ type: 'largest-contentful-paint', buffered: true })
    })

    const t0 = Date.now()
    await boot(page, 'story')
    const interactive = Date.now() - t0

    await page.waitForTimeout(2500)
    const nav = await page.evaluate(() => {
      const n = performance.getEntriesByType('navigation')[0] as PerformanceNavigationTiming
      const w = window as unknown as { __lwPerf: Record<string, number> }
      return {
        fcp: w.__lwPerf.fcp ?? -1,
        lcp: w.__lwPerf.lcp ?? -1,
        domContentLoaded: n.domContentLoadedEventEnd,
        load: n.loadEventEnd,
        transferBytes: performance
          .getEntriesByType('resource')
          .reduce((a, r) => a + ((r as PerformanceResourceTiming).transferSize || 0), 0),
        resources: performance.getEntriesByType('resource').length,
      }
    })

    // frame timing, story: the two heaviest sections (time-lapse + drift)
    await page.locator('[data-section="S0"]').scrollIntoViewIfNeeded()
    await page.waitForTimeout(600)
    const storyFrames = await sampleFrames(page, 3000)

    await gotoView(page, 'explorer')
    await page.waitForTimeout(2500)
    const slider = page.getByRole('slider', { name: 'Observation date' })
    await slider.focus()
    const scrubPromise = sampleFrames(page, 3000)
    for (let i = 0; i < 20; i++) await page.keyboard.press('ArrowRight')
    const scrubFrames = await scrubPromise

    // idle map, to separate our work from the raster compositor
    await page.waitForTimeout(1500)
    const idleFrames = await sampleFrames(page, 2000)

    const measurements = [
      { ...summarise('story scroll (S0 time-lapse)', storyFrames), pass: false },
      { ...summarise('explorer scrub (20 steps)', scrubFrames), pass: false },
      { ...summarise('explorer idle (map static)', idleFrames), pass: false },
    ].map((m) => ({ ...m, pass: m.p95 < 34 }))

    // bundle sizes from the build the server is serving
    const distDir = join(process.cwd(), 'dist-test', 'assets')
    const assets = readdirSync(distDir).map((name) => {
      const p = join(distDir, name)
      const buf = readFileSync(p)
      return { name, raw: buf.length, gzip: gzipSync(buf).length }
    })
    const totalRaw = assets.reduce((a, x) => a + x.raw, 0)
    const totalGzip = assets.reduce((a, x) => a + x.gzip, 0)
    const entry = assets.find((a) => /^index-.*\.js$/.test(a.name))

    const out = {
      measured_utc: new Date().toISOString(),
      environment:
        'headless chromium (Playwright) with SwiftShader software WebGL on this machine. NOT a phone, NOT a GPU. Frame timings are a floor.',
      viewport: page.viewportSize(),
      paint: {
        fcp_ms: Math.round(nav.fcp ?? -1),
        lcp_ms: Math.round(nav.lcp ?? -1),
        dom_content_loaded_ms: Math.round(nav.domContentLoaded),
        load_ms: Math.round(nav.load),
        time_to_usable_app_ms: interactive,
        resources: nav.resources,
        transferred_mb: +(nav.transferBytes / 1e6).toFixed(2),
      },
      frames: measurements,
      assets: {
        files: assets.length,
        total_raw_kb: Math.round(totalRaw / 1024),
        total_gzip_kb: Math.round(totalGzip / 1024),
        entry_raw_kb: entry ? Math.round(entry.raw / 1024) : null,
        entry_gzip_kb: entry ? Math.round(entry.gzip / 1024) : null,
        largest: [...assets].sort((a, b) => b.raw - a.raw).slice(0, 5).map((a) => ({
          name: a.name, raw_kb: Math.round(a.raw / 1024), gzip_kb: Math.round(a.gzip / 1024),
        })),
      },
    }

    mkdirSync(OUT_DIR, { recursive: true })
    writeFileSync(join(OUT_DIR, 'perf-measured.json'), JSON.stringify(out, null, 2))
    console.log(JSON.stringify(out, null, 2))

    // budgets
    expect(out.paint.lcp_ms, 'largest contentful paint should be under 3 s').toBeLessThan(3000)
    expect(out.paint.time_to_usable_app_ms, 'app should be usable within 5 s of navigation').toBeLessThan(5000)
    expect(out.assets.total_gzip_kb, 'total JS+CSS gzip budget').toBeLessThan(1100)
    expect(out.assets.entry_gzip_kb, 'entry chunk should stay small so first paint is not blocked').toBeLessThan(320)
  })
})