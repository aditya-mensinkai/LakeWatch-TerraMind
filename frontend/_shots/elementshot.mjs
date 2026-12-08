import { chromium } from '@playwright/test'
const b = await chromium.launch()
const p = await b.newPage({ viewport: { width: 1600, height: 1100 } })
await p.goto('http://localhost:4173/', { waitUntil: 'networkidle', timeout: 60000 })
await p.waitForTimeout(1200)
const want = { S1: ['svg[role="img"]', 'el-orbit.png'], S2: ['[data-no-chip]', 'el-rejected.png'],
               S3: ['[data-band-note]', 'el-bands.png'], S5: ['[data-model-block]', 'el-model.png'],
               S6: ['[data-story-visual]', 'el-drift.png'], S8: ['[data-alert-card]', 'el-alert.png'] }
// walk the story in order, as a reader does: a jump would outrun the lazy mounts
for (const id of ['S0','S1','S2','S3','S4','S5','S6','S7','S8','S9']) {
  await p.evaluate((i) => document.getElementById('section-' + i)?.scrollIntoView({ block: 'start' }), id)
  await p.waitForTimeout(3000)
  const w = want[id]
  if (!w) continue
  const el = p.locator(`#section-${id} ${w[0]}`).first()
  if (await el.count() === 0) { console.log('  MISSING', id, w[0]); continue }
  await el.scrollIntoViewIfNeeded()
  await p.waitForTimeout(1200)
  await el.screenshot({ path: `_shots/${w[1]}` })
  console.log('  wrote', w[1])
}
await b.close()
