import { expect, type Page } from '@playwright/test'

/** The ten story sections plus the ask, in order. */
export const SECTIONS = ['S0', 'S1', 'S2', 'S3', 'S4', 'S5', 'S6', 'S7', 'S8', 'S9', 'S10'] as const

export const VIEWS = ['story', 'explorer', 'trust', 'roadmap'] as const

/**
 * Wait until the app has validated every data file and rendered a view.
 * The boot screen is replaced only after all schemas pass, so this also proves
 * the data gate succeeded.
 */
export async function boot(page: Page, view: (typeof VIEWS)[number] = 'story') {
  await page.goto('/')
  await page.locator('[data-app-ready="true"]').waitFor({ state: 'attached' })
  if (view !== 'story') await gotoView(page, view)
  await expect(page.locator('[data-misconception-bar]')).toBeVisible()
}

export async function gotoView(page: Page, view: (typeof VIEWS)[number]) {
  await page.getByRole('navigation', { name: 'Views' }).getByRole('button', {
    name: view.charAt(0).toUpperCase() + view.slice(1),
  }).click()
  await expect(page.locator(`[data-view="${view}"]`)).toBeAttached()
}

/** Collect console errors and page errors for the duration of a test. */
export function watchErrors(page: Page) {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(`pageerror: ${e.message}`))
  page.on('console', (m) => {
    const t = m.text()
    if (m.type() !== 'error') return
    // A missing image is handled in-app and rendered as a panel; it is not a crash.
    if (/Failed to load resource/.test(t) && /imagery/.test(t)) return
    errors.push(`console: ${t}`)
  })
  return errors
}

/** Every visible string on the page, with the elements that carry it. */
export async function visibleText(page: Page): Promise<string> {
  return page.evaluate(() => document.body.innerText)
}

/** Returns the first element containing `word` that is not inside the misconception bar. */
export async function findOutsideBar(page: Page, word: string): Promise<string[]> {
  return page.evaluate((w) => {
    const re = new RegExp(w, 'i')
    const hits: string[] = []
    const walk = (root: Element) => {
      for (const el of Array.from(root.querySelectorAll('*'))) {
        if (el.closest('[data-misconception-bar]')) continue
        if (el.closest('[data-negated]')) continue
        // only leaf-ish nodes, so one sentence is reported once
        if (el.children.length > 0) continue
        const t = (el.textContent ?? '').trim()
        if (t && re.test(t)) hits.push(t)
      }
    }
    walk(document.body)
    return hits
  }, word)
}

/** Resolve `file#path` against the exported file, honouring `name[]` segments. */
export async function resolveProvenance(
  page: Page,
  file: string,
  path: string,
): Promise<{ ok: boolean; reason?: string }> {
  return page.evaluate(
    async ({ file, path }) => {
      const res = await fetch(`data/${file}`, { cache: 'no-store' })
      if (!res.ok) return { ok: false, reason: `${file}: HTTP ${res.status}` }
      const doc = await res.json()

      /** A path segment may be `name[]`, meaning "an array of objects". */
      const walk = (node: unknown, segs: string[], trail: string): { ok: boolean; reason?: string } => {
        if (segs.length === 0) return { ok: true }
        const [head, ...rest] = segs
        if (head === undefined) return { ok: true }
        if (node === null || typeof node !== 'object') {
          return { ok: false, reason: `${trail} is not an object` }
        }
        const m = /^([A-Za-z0-9_]+)(\[\])?$/.exec(head)
        if (!m) return { ok: false, reason: `bad segment "${head}" in ${trail}` }
        const key = m[1] as string
        const isArr = Boolean(m[2])
        if (!(key in (node as Record<string, unknown>))) {
          return { ok: false, reason: `${trail}.${key} missing` }
        }
        const value = (node as Record<string, unknown>)[key]
        if (!isArr) return walk(value, rest, `${trail}.${key}`)
        if (!Array.isArray(value)) return { ok: false, reason: `${trail}.${key} is not an array` }
        if (value.length === 0) return { ok: false, reason: `${trail}.${key} is empty` }
        // at least one element must carry the rest of the path
        let lastReason = ''
        for (const el of value) {
          const r = walk(el, rest, `${trail}.${key}[]`)
          if (r.ok) return r
          lastReason = r.reason ?? lastReason
        }
        return { ok: false, reason: lastReason }
      }

      for (const single of path.split(',').map((s) => s.trim()).filter(Boolean)) {
        const segs = single.replace(/^\./, '').split('.')
        const r = walk(doc, segs, file.replace(/\.(json|geojson)$/, ''))
        if (!r.ok) return r
      }
      return { ok: true }
    },
    { file, path },
  )
}