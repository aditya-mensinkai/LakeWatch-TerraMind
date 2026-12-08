import { test, expect } from '@playwright/test'
import { boot, gotoView, SECTIONS, VIEWS } from './helpers'

/**
 * HARD RULE 5: fully offline, zero requests leaving localhost.
 *
 * This test records EVERY request made from the first navigation through a full
 * tour of all four views, judge mode, the help overlay and every story section,
 * and fails if a single one has an origin other than the test server. It also
 * asserts that the tour was not vacuous: local data and imagery must have been
 * requested, or "no external requests" would be trivially true.
 */
test.describe('@nonetwork offline', () => {
  test('zero requests leave the origin across the whole app', async ({ page, baseURL }) => {
    const origin = new URL(baseURL!).origin
    const external: string[] = []
    const local: string[] = []
    const schemes = new Set<string>()

    page.on('request', (req) => {
      const url = req.url()
      if (url.startsWith('data:')) { schemes.add('data:'); return }
      if (url.startsWith('blob:')) { schemes.add('blob:'); return }
      schemes.add(new URL(url).protocol)
      if (url.startsWith(origin)) local.push(url)
      else external.push(`${req.method()} ${url}`)
    })

    await boot(page, 'story')
    await page.waitForTimeout(500)

    // every story section, scrolled through so lazy visuals mount
    for (const id of SECTIONS) {
      await page.locator(`[data-section="${id}"]`).scrollIntoViewIfNeeded()
      await page.waitForTimeout(250)
    }

    for (const v of VIEWS) {
      await gotoView(page, v)
      await page.waitForTimeout(700)
    }

    // judge mode and the help overlay
    await page.keyboard.press('j')
    await page.waitForTimeout(400)
    await page.keyboard.press('Escape')
    await page.keyboard.press('?')
    await page.waitForTimeout(300)
    await page.keyboard.press('Escape')

    // a scrub, so imagery for a second date is fetched
    await gotoView(page, 'explorer')
    await page.waitForTimeout(800)
    const slider = page.getByRole('slider', { name: 'Observation date' })
    await slider.focus()
    for (let i = 0; i < 5; i++) await page.keyboard.press('ArrowRight')
    await page.waitForTimeout(1200)

    expect(external, `requests that left ${origin}:\n${external.join('\n')}`).toEqual([])

    // not vacuous: the app really did pull its data off this origin
    expect(local.some((u) => u.endsWith('/data/manifest.json'))).toBe(true)
    expect(local.some((u) => u.includes('/data/imagery/'))).toBe(true)
    expect(local.length).toBeGreaterThan(10)
    expect([...schemes].every((s) => ['http:', 'https:', 'data:', 'blob:'].includes(s))).toBe(true)
  })

  test('the built page declares no external resource', async ({ page }) => {
    await boot(page)
    const offenders = await page.evaluate(() => {
      const urls: string[] = []
      for (const el of Array.from(document.querySelectorAll('[src], [href], link[rel="stylesheet"]'))) {
        const v = el.getAttribute('src') ?? el.getAttribute('href') ?? ''
        if (/^https?:\/\//i.test(v) && !v.startsWith(location.origin)) urls.push(v)
      }
      for (const sheet of Array.from(document.styleSheets)) {
        let rules: CSSRuleList | null = null
        try { rules = sheet.cssRules } catch { /* cross-origin sheet would throw */ continue }
        const text = Array.from(rules ?? []).map((r) => r.cssText).join('\n')
        for (const m of text.matchAll(/url\(["']?(https?:\/\/[^"')]+)/g)) urls.push(m[1] ?? '')
      }
      return urls
    })
    expect(offenders).toEqual([])
  })
})