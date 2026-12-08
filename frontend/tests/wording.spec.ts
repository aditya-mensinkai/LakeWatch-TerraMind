import { test, expect } from '@playwright/test'
import { boot, gotoView, SECTIONS, VIEWS, findOutsideBar } from './helpers'

/** Split a blob of text into sentences, keeping the punctuation. */
function sentences(text: string): string[] {
  return text
    .replace(/\s+/g, ' ')
    .split(/(?<=[.!?])\s+(?=[A-Z“"(])/)
    .map((s) => s.trim())
    .filter(Boolean)
}

/**
 * Per-section innerText of every story section, plus every other view, so the
 * scan is not limited to whatever fits on screen.
 */
async function allCopy(page: import('@playwright/test').Page): Promise<string> {
  const parts: string[] = []
  for (const v of VIEWS) {
    await gotoView(page, v)
    await page.waitForTimeout(300)
    if (v === 'story') {
      for (const id of SECTIONS) {
        const sec = page.locator(`[data-section="${id}"]`)
        parts.push(await sec.innerText())
      }
    } else {
      parts.push(await page.locator('main').innerText())
    }
  }
  await page.keyboard.press('j')
  await page.waitForTimeout(250)
  parts.push(await page.locator('body').innerText())
  await page.keyboard.press('Escape')
  await page.keyboard.press('?')
  await page.waitForTimeout(250)
  parts.push(await page.locator('body').innerText())
  await page.keyboard.press('Escape')
  return parts.join('\n')
}

/**
 * HARD RULE: no causal claims, no species claims, no accuracy claims.
 *
 * These are the four sentences that would get the demo thrown out of a
 * scientific review if they slipped in, so they are asserted, not trusted.
 */
test.describe('@wording honesty', () => {
  test('no species claim: "hyacinth" only appears negated', async ({ page }) => {
    await boot(page, 'story')
    const hits = await findOutsideBar(page, 'hyacinth')
    expect(hits, `"hyacinth" appears unnegated:\n${hits.join('\n')}`).toEqual([])

    // and it IS mentioned, in the negating line, so the viewer is told why
    const bar = await page.locator('[data-misconception-bar]').innerText()
    expect(bar.toLowerCase()).toContain('hyacinth')
    expect(bar.toLowerCase()).toContain('is not claimed')
  })

  test('no causal claim anywhere', async ({ page }) => {
    await boot(page, 'story')
    const causal = /\b(sewage|effluent|untreated|pollut\w*|encroach\w*|dumping|industrial waste|illegal)\b/i
    for (const word of ['sewage', 'effluent', 'untreated', 'pollut', 'encroach', 'dumping', 'illegal']) {
      const hits = await findOutsideBar(page, word)
      expect(hits, `causal term "${word}" appears:\n${hits.join('\n')}`).toEqual([])
    }
    // belt and braces over the aggregated copy
    await boot(page, 'story')
    const copy = await allCopy(page)
    const found = sentences(copy).filter((s) => causal.test(s))
    expect(found, `causal sentences:\n${found.join('\n')}`).toEqual([])
  })

  test('no accuracy, precision, recall or lead-time number is ever stated', async ({ page }) => {
    await boot(page, 'story')
    const copy = await allCopy(page)

    // (a) the words never take a number
    const quantified = sentences(copy).filter((s) =>
      /\b(accuracy|precision|recall|lead time|lead-time)\b/i.test(s) &&
      /\d/.test(s) &&
      !/\b(unknown|not|never|no ground truth|no labels|no label|unmeasured)\b/i.test(s),
    )
    expect(quantified, `quantified performance claims:\n${quantified.join('\n')}`).toEqual([])

    // (b) the words are present somewhere, with UNKNOWN beside them
    expect(copy).toMatch(/accuracy[^.]{0,120}UNKNOWN/i)
  })

  test('"early warning" never appears without a cadence caveat', async ({ page }) => {
    await boot(page, 'story')
    const copy = await allCopy(page)
    const hits = sentences(copy).filter((s) => /early[-\s]?warning/i.test(s))
    expect(hits.length).toBeGreaterThan(0) // the phrase is addressed, not dodged
    const naked = hits.filter(
      (s) => !/\b(not|no|does not|cannot|isn't|is not|unknown|cadence|one clear look|23 days|791|34 scenes|not operational)\b/i.test(s),
    )
    expect(naked, `"early warning" without a cadence caveat:\n${naked.join('\n')}`).toEqual([])
  })

  test('attribution is on every view and names Sentinel, Copernicus and TerraMind', async ({ page }) => {
    for (const v of VIEWS) {
      await boot(page, v)
      const text = await page.locator('body').innerText()
      expect(text, `${v} lacks Sentinel attribution`).toContain('Contains modified Copernicus Sentinel data')
      expect(text, `${v} lacks the TerraMind credit`).toContain('IBM-ESA TerraMind')
    }
  })

  test('no proprietary imagery or tile provider is named or loaded', async ({ page }) => {
    for (const v of VIEWS) {
      await boot(page, v)
      const text = await page.locator('body').innerText()
      const banned = /(esri|google maps|bing maps|maxar|digitalglobe|mapbox|planet labs|sentinel hub)/i
      const negated = /\b(not|none|no |never|excluded|unresolved|were used internally)\b/i
      // The trust panel discloses, on purpose, that proprietary imagery was used
      // internally while designing the labelling task. Naming is allowed only
      // where the sentence also says it does not appear in this application.
      const naked = sentences(text).filter((s) => banned.test(s) && !negated.test(s))
      expect(naked, `${v} names a proprietary provider without disclosing that it is unused:\n${naked.join('\n')}`).toEqual([])
    }
    const hosts = await page.evaluate(() =>
      Array.from(document.querySelectorAll('[src]')).map((e) => e.getAttribute('src') ?? ''),
    )
    expect(hosts.filter((h) => /^https?:/i.test(h))).toEqual([])
  })

  test('schematic visuals are tagged SCHEMATIC', async ({ page }) => {
    await boot(page, 'story')
    for (const id of ['S1', 'S5']) {
      const sec = page.locator(`[data-section="${id}"]`)
      await sec.scrollIntoViewIfNeeded()
      await page.waitForTimeout(400)
      const badges = await sec.locator('[data-badge="schematic"]').count()
      expect(badges, `section ${id} has no SCHEMATIC badge`).toBeGreaterThan(0)
    }
  })

  test('sample alerts are labelled as an illustrative replay', async ({ page }) => {
    await boot(page, 'explorer')
    await page.waitForTimeout(500)
    const text = await page.locator('main').innerText()
    expect(text.toLowerCase()).toContain('illustrative replay')
    expect(text.toLowerCase()).toContain('not validation')
  })
})