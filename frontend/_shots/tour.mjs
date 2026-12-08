import { chromium } from '@playwright/test'
const b = await chromium.launch()
const p = await b.newPage({ viewport: { width: 1440, height: 900 } })
const errors = []
p.on('pageerror', e => errors.push('PAGEERROR: ' + e.message))
p.on('console', m => { if (m.type() === 'error') errors.push(m.text()) })
await p.goto('http://localhost:4173/', { waitUntil: 'networkidle', timeout: 60000 })
await p.waitForTimeout(2000)
for (const id of ['S2','S4','S5','S6','S7','S8','S9','S10']) {
  await p.evaluate((sid) => {
    const el = document.getElementById('section-' + sid)
    el?.scrollIntoView({ behavior: 'instant', block: 'start' })
  }, id)
  await p.waitForTimeout(1400)
  await p.screenshot({ path: `_shots/story-${id}.png` })
}
// trust
await p.click('text=Trust')
await p.waitForTimeout(1500)
await p.screenshot({ path: '_shots/trust.png' })
// explorer
await p.click('text=Explorer')
await p.waitForTimeout(3000)
await p.screenshot({ path: '_shots/explorer.png' })
// roadmap
await p.click('text=Roadmap')
await p.waitForTimeout(1000)
await p.screenshot({ path: '_shots/roadmap.png' })
console.log('ERRORS:', errors.slice(0,12).join(' | ') || 'none')
await b.close()
