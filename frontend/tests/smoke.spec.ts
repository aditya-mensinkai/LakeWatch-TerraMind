import { test, expect, type Page } from '@playwright/test'
import { boot, gotoView, watchErrors, SECTIONS, VIEWS } from './helpers'

/**
 * Task 9a: every screen loads, every stage renders, nothing crashes.
 *
 * These are the tests that would have caught the two defects found while
 * building: a MapLibre worker that 404'd in the built bundle, and a camera fit
 * that recursed until the renderer crashed. Both were invisible in source.
 */
test.describe('@smoke', () => {
  test('boots on story with no console errors and a 10-stage spine', async ({ page }) => {
    const errors = watchErrors(page)
    await boot(page, 'story')
    await expect(page.getByRole('heading', { level: 2 }).first()).toBeVisible()

    const spine = page.getByRole('list', { name: 'Pipeline stages' })
    await expect(spine).toBeVisible()
    await expect(spine.getByRole('listitem')).toHaveCount(10)

    // attribution is on screen from the first frame
    await expect(page.getByText(/Contains modified Copernicus Sentinel data/).first()).toBeVisible()
    expect(errors).toEqual([])
  })

  test('every story section renders its own visual and heading', async ({ page }) => {
    const errors = watchErrors(page)
    await boot(page, 'story')

    for (const id of SECTIONS) {
      const sec = page.locator(`[data-section="${id}"]`)
      await expect(sec).toHaveCount(1)
      await sec.scrollIntoViewIfNeeded()
      await expect(sec.getByRole('heading', { level: 2 })).toBeVisible()
      // the visual column must actually have content after mount: a real box,
      // not an empty LazyMount placeholder. S7/S8/S10 are DOM diagrams rather
      // than SVG, so this checks geometry, and the sections that must carry a
      // drawn visual are checked separately below.
      const visual = sec.locator('[data-story-visual]')
      await expect(visual).toBeVisible({ timeout: 15_000 })
      const box = await visual.boundingBox()
      expect(box?.height ?? 0, `section ${id} visual column is empty`).toBeGreaterThan(180)
      await expect(page.locator('[data-errorboundary]')).toHaveCount(0)
    }

    // the sections whose visual is a drawn element must have drawn one
    for (const id of ['S0', 'S1', 'S2', 'S3', 'S4', 'S5', 'S6']) {
      const sec = page.locator(`[data-section="${id}"]`)
      await expect(sec.locator('svg, canvas, img').first(), `section ${id} has no drawn visual`).toBeVisible()
    }
    expect(errors, errors.join('\n')).toEqual([])
  })

  test('explorer: map, scrubber, layers, overlays, charts, alerts', async ({ page }) => {
    const errors = watchErrors(page)
    await boot(page, 'explorer')

    // the map drew a real raster: a WebGL canvas of a non-zero size
    const canvas = page.locator('.maplibregl-canvas')
    await expect(canvas).toBeVisible({ timeout: 20_000 })
    const size = await canvas.evaluate((c) => ({ w: (c as HTMLCanvasElement).width, h: (c as HTMLCanvasElement).height }))
    expect(size.w).toBeGreaterThan(200)
    expect(size.h).toBeGreaterThan(200)

    // the map is square and the imagery fills it (the envelope is 4.48 km square)
    expect(Math.abs(size.w - size.h)).toBeLessThan(4)

    // layers and overlays toggle and report state
    for (const label of ['False colour', 'Index mask', 'True colour']) {
      const b = page.getByRole('button', { name: label, exact: true })
      await b.click()
      await expect(b).toHaveAttribute('aria-pressed', 'true')
    }
    const driftBtn = page.getByRole('button', { name: 'Drift heatmap' })
    await driftBtn.click()
    await expect(driftBtn).toHaveAttribute('aria-pressed', 'true')
    // the drift legend appears only when the drift overlay is on
    await expect(page.getByText('cosine drift').first()).toBeVisible()

    // the state overlay legend states its own coverage. The export records a
    // lake state for the held-out dates only, so the overlay must not let the
    // remaining dates pass for "state uncertain".
    await driftBtn.click()
    await expect(driftBtn).toHaveAttribute('aria-pressed', 'false')
    const stateBtn = page.getByRole('button', { name: 'State', exact: true })
    await stateBtn.click()
    await expect(stateBtn).toHaveAttribute('aria-pressed', 'true')
    const stateLegend = page.locator('.panel', { hasText: /not the same as an uncertain one/i }).first()
    await expect(stateLegend).toBeVisible()
    await expect(stateLegend).toContainText(/\d+ of \d+ dates/)
    await expect(stateLegend).toContainText(/frozen thresholds/i)
    // and the state legend yields to the drift legend when both are requested,
    // because they paint the same fill layer
    await driftBtn.click()
    await expect(page.getByText('cosine drift').first()).toBeVisible()
    await driftBtn.click()
    await stateBtn.click()
    await expect(stateBtn).toHaveAttribute('aria-pressed', 'false')

    // metrics panel shows the six headline numbers
    const metrics = page.locator('.panel', { hasText: 'core open water' }).first()
    await expect(metrics).toContainText('%')
    await expect(metrics).toContainText('embedding drift')

    // the time series chart rendered real points
    const chart = page.locator('[data-chart="timeseries"]')
    await expect(chart).toBeAttached()
    const marks = await chart.locator('circle, path, line, rect, text').count()
    expect(marks).toBeGreaterThan(20)
    // the series itself is drawn as real vertices, one per observation
    const pathLengths = await chart.locator('path').evaluateAll((els) =>
      els.map((e) => ((e.getAttribute('d') ?? '').match(/[ML]/g) ?? []).length),
    )
    expect(Math.max(...pathLengths, 0), 'the series path has no vertices').toBeGreaterThan(150)

    // clicking a token outside the scoring set explains itself instead of
    // doing nothing (the map covers all 588 tokens; 22 are scored)
    const box = await canvas.boundingBox()
    expect(box).not.toBeNull()
    await page.mouse.move(box!.x + box!.width * 0.3, box!.y + box!.height * 0.7)
    await page.mouse.click(box!.x + box!.width * 0.3, box!.y + box!.height * 0.7)
    await expect(page.getByText(/cell r\d+ c\d+/i)).toBeVisible({ timeout: 10_000 })
    await expect(page.getByText(/not scored/i)).toBeVisible()

    // and clicking a REAL scoring token — found by projecting its actual
    // polygon through the live map — produces its drift history
    const pt = await page.evaluate(async () => {
      const m = (window as unknown as { __lwMap: any }).__lwMap
      const reg = await (await fetch('data/registry.geojson')).json()
      const tokJson = await (await fetch('data/tokens.json')).json()
      const first = tokJson.tokens[0]
      const f = reg.features.find(
        (x: any) =>
          x.properties.layer === 'token' &&
          x.properties.chip_id === first.chip_id &&
          x.properties.tok_row === first.tok_row &&
          x.properties.tok_col === first.tok_col,
      )
      const ring = f.geometry.coordinates[0] as [number, number][]
      const cx = ring.reduce((a, p) => a + p[0], 0) / ring.length
      const cy = ring.reduce((a, p) => a + p[1], 0) / ring.length
      const p = m.project([cx, cy])
      const c = m.getContainer().getBoundingClientRect()
      return { x: c.x + p.x, y: c.y + p.y, tokIndex: first.tok_index }
    })
    await page.mouse.click(pt.x, pt.y)
    await expect(page.getByText(/^token \d+$/)).toHaveText(`token ${pt.tokIndex}`, { timeout: 10_000 })
    await expect(page.getByText(/drift history/i).first()).toBeVisible()
    // (the explorer opens on 2019-02-18, a date inside the baseline bank; the
    // first and last observations have no bank, so this check runs before the
    // scrub below rather than after it)
    await expect(page.getByText(/nearest baseline scenes/i).first()).toBeVisible()

    // scrubber: keyboard jumps to the last observation, and the panel follows
    const dateLabel = page.getByTestId('timeline-date')
    const before = await dateLabel.innerText()
    const slider = page.getByRole('slider', { name: 'Observation date' })
    await slider.focus()
    await page.keyboard.press('End')
    await expect(dateLabel).not.toHaveText(before)
    await expect(page.locator('.panel', { hasText: 'observation' }).first()).toContainText(
      await dateLabel.innerText(),
    )

    // the alerts list includes rows that did NOT fire
    const alerts = page.locator('[data-alerts-list]')
    await expect(alerts).toBeAttached()
    await expect(alerts).toContainText(/not raised|suppressed|no data/i)

    expect(errors, errors.join('\n')).toEqual([])
  })

  test('trust panel recomputes SHA-256 and matches the manifest', async ({ page }) => {
    await boot(page, 'trust')

    const verify = page.getByRole('button', { name: /verify|recompute/i }).first()
    await verify.click()
    const result = page.locator('[data-verify-result]')
    await expect(result).toHaveAttribute('data-verify-result', 'all-match', { timeout: 60_000 })
    await expect(result).toContainText(/match/i)
  })

  /* A build that ships the numbers without the imagery is a supported way to
     ship this app (the single-file build is exactly that). In such a build the
     verifier must not report the missing images as integrity failures: a file
     that is not here has not disagreed with the manifest. Blocking the .webp
     files reproduces that build in place. */
  test('verification reports absent imagery as absent, not as a mismatch', async ({ page }) => {
    await page.route('**/data/imagery/*.webp', (r) => r.abort())
    await boot(page, 'trust')

    await page.getByRole('button', { name: /verify|recompute/i }).first().click()
    const result = page.locator('[data-verify-result]')
    // still a pass: nothing that was readable disagreed with the manifest
    await expect(result).toHaveAttribute('data-verify-result', 'all-match', { timeout: 60_000 })
    await expect(result).toContainText(/not present in this build/i)
    await expect(result).toContainText(/reported as absent, not as a mismatch/i)
    await expect(result).not.toContainText(/DO NOT match/i)
    // and the per-file rows say which is which
    await expect(result.getByText('absent', { exact: true }).first()).toBeVisible()
    await expect(result.getByText('match', { exact: true }).first()).toBeVisible()
  })

  test('roadmap shows verdicts from the phase reports', async ({ page }) => {
    await boot(page, 'roadmap')
    await expect(page.getByRole('heading', { name: /What would make this useful/i })).toBeVisible()
    await expect(page.locator('main')).toContainText('NOT READY')
    await expect(page.locator('main')).toContainText('419')
    await expect(page.locator('[data-provenance="labels.json#n_sampled, double_label_n, n_human_labels_produced"]')).toBeAttached()
  })

  test('judge mode runs five beats, advances, and closes', async ({ page }) => {
    await boot(page, 'story')
    await page.keyboard.press('j')
    const bar = page.locator('[data-judge-mode]')
    await expect(bar).toBeVisible()
    await expect(bar).toContainText('1/5')

    await bar.getByRole('button', { name: 'skip' }).click()
    await expect(bar).toContainText('2/5')
    await bar.getByRole('button', { name: 'prev' }).click()
    await expect(bar).toContainText('1/5')

    await page.keyboard.press('Escape')
    await expect(bar).toHaveCount(0)
  })

  test('help overlay lists the presenter keys', async ({ page }) => {
    await boot(page, 'story')
    await page.getByRole('button', { name: 'Keyboard help' }).click()
    const dialog = page.getByRole('dialog')
    await expect(dialog).toBeVisible()
    await expect(dialog).toContainText('Judge mode: a three-minute guided run')
    await expect(dialog).toContainText('Fullscreen')
    await expect(dialog).toContainText('Story, Explorer, Trust, Roadmap')
    await page.keyboard.press('Escape')
    await expect(dialog).toHaveCount(0)
  })

  test('number keys switch views', async ({ page }) => {
    await boot(page, 'story')
    for (const [key, view] of [['2', 'explorer'], ['3', 'trust'], ['4', 'roadmap'], ['1', 'story']] as const) {
      await page.keyboard.press(key)
      await expect(page.locator(`[data-view="${view}"]`)).toBeAttached()
      await page.waitForTimeout(200)
    }
  })
})

/**
 * Task 7: the three judge viewports. Each is asserted for horizontal overflow
 * (the common mobile failure) and captured to `_shots/layout-*.png`.
 */
test.describe('@smoke layouts', () => {
  const VIEWPORTS = [
    { name: '1920x1080', width: 1920, height: 1080 },
    { name: '1366x768', width: 1366, height: 768 },
    { name: '390x844', width: 390, height: 844 },
  ]

  for (const vp of VIEWPORTS) {
    test(`layout ${vp.name} has no horizontal overflow`, async ({ page }) => {
      await page.setViewportSize({ width: vp.width, height: vp.height })
      await boot(page, 'story')
      for (const view of VIEWS) {
        await gotoView(page, view)
        await page.waitForTimeout(400)
        const overflow = await page.evaluate(() => ({
          scroll: document.documentElement.scrollWidth,
          client: document.documentElement.clientWidth,
        }))
        expect(
          overflow.scroll,
          `${view} at ${vp.name} overflows horizontally (${overflow.scroll} > ${overflow.client})`,
        ).toBeLessThanOrEqual(overflow.client + 1)
        await page.screenshot({ path: `_shots/layout-${vp.name}-${view}.png` })
      }
    })
  }
})

/** Task 8: reduced motion is honoured, and can be forced from the UI. */
test.describe('@smoke motion', () => {
  test.use({ reducedMotion: 'reduce' })

  test('prefers-reduced-motion sets data-motion=reduced', async ({ page }: { page: Page }) => {
    await boot(page, 'story')
    await expect(page.locator('[data-app-ready="true"]')).toHaveAttribute('data-motion', 'reduced')
  })
})