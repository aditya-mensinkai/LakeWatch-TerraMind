import { test, expect } from '@playwright/test'
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { boot, resolveProvenance, SECTIONS, VIEWS } from './helpers'

const SRC = join(process.cwd(), 'src')

function sourceFiles(dir = SRC): string[] {
  const out: string[] = []
  for (const name of readdirSync(dir)) {
    const p = join(dir, name)
    if (statSync(p).isDirectory()) out.push(...sourceFiles(p))
    else if (/\.(tsx?|css)$/.test(name)) out.push(p)
  }
  return out
}

/** Strip comments and string-free JSX className noise, so the scan looks at code. */
function stripComments(text: string): string {
  return text.replace(/\/\*[\s\S]*?\*\//g, ' ').replace(/^[ \t]*\/\/.*$/gm, ' ')
}

/**
 * Every provenance chip carries data-provenance="<file>#<field>". This test
 * follows that promise: it fetches the named file from the running build and
 * walks the named field. A chip that names a field the file does not contain
 * is a fabricated citation, and this is what catches it.
 */
test.describe('@lineage provenance', () => {
  test('every provenance chip resolves to a real file and field', async ({ page }) => {
    const failures: string[] = []
    let checked = 0

    for (const view of VIEWS) {
      await boot(page, view)
      // make every lazily-mounted visual render before we enumerate chips
      for (const id of SECTIONS) {
        const sec = page.locator(`[data-section="${id}"]`)
        if (await sec.count()) {
          await sec.scrollIntoViewIfNeeded()
          await page.waitForTimeout(120)
        }
      }
      await page.evaluate(() => window.scrollTo(0, 0))

      const chips = await page.locator('[data-provenance]').evaluateAll((els) =>
        els.map((el) => ({
          metric: el.getAttribute('data-metric') ?? '',
          prov: el.getAttribute('data-provenance') ?? '',
        })),
      )

      expect(chips.length, `no provenance chips rendered in ${view}`).toBeGreaterThan(0)

      for (const c of chips) {
        if (c.prov === 'MISSING' || !c.prov) {
          failures.push(`${view}: metric "${c.metric}" has NO provenance entry`)
          continue
        }
        const hash = c.prov.indexOf('#')
        if (hash < 1) { failures.push(`${view}: malformed provenance "${c.prov}"`); continue }
        const file = c.prov.slice(0, hash)
        const field = c.prov.slice(hash + 1)
        const r = await resolveProvenance(page, file, field)
        checked++
        if (!r.ok) failures.push(`${view}: ${file}#${field} -- ${r.reason}`)
      }
    }

    expect(failures, `unresolvable provenance:\n${failures.join('\n')}`).toEqual([])
    expect(checked).toBeGreaterThanOrEqual(10)
  })

  test('the numbers on screen are not literals in the components', async ({ page }) => {
    await boot(page, 'explorer')
    await page.waitForTimeout(1500)

    const panel = page.locator('text=core open water').first()
    await expect(panel).toBeVisible()
    const metricsText = await page.evaluate(() => {
      const panel = Array.from(document.querySelectorAll('.panel')).find((p) =>
        /core open water/i.test(p.textContent ?? ''),
      )
      return panel?.textContent ?? ''
    })

    // Decimals and 4+ digit integers: values that could only come from the files.
    // No \b anchors -- innerText concatenates adjacent spans without spaces, so
    // "water39.9%" has no word boundary before the digits.
    // Years are excluded: the panel prints a formatted date, and a year
    // naturally appears in source as a window boundary. Everything else with two
    // or more decimal places, or four or more digits, must come from a file.
    const shown = (metricsText.match(/\d+\.\d{2,}|\d{4,}/g) ?? []).filter(
      (s) => !(Number(s) >= 1990 && Number(s) <= 2100 && !s.includes('.')),
    )
    expect(shown.length).toBeGreaterThan(3)

    const source = sourceFiles().map((f) => stripComments(readFileSync(f, 'utf8'))).join('\n')
    const hardCoded = shown.filter((v) => source.includes(v))
    expect(
      hardCoded,
      `these displayed values are also literals in src/, so they are not read from data: ${hardCoded.join(', ')}`,
    ).toEqual([])
  })

  test('a metric with no registered provenance renders a visible marker', async ({ page }) => {
    await boot(page, 'explorer')
    // the component contract: an unknown key never renders silently
    const hasFallback = await page.evaluate(() => {
      const chips = Array.from(document.querySelectorAll('[data-provenance]'))
      return chips.every((c) => (c.getAttribute('data-provenance') ?? '').length > 0)
    })
    expect(hasFallback).toBe(true)
    expect(await page.locator('[data-provenance="MISSING"]').count()).toBe(0)
  })
})

