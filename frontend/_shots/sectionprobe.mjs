import { chromium } from '@playwright/test'
const b = await chromium.launch()
const p = await b.newPage({ viewport: { width: 1600, height: 1000 } })
const errs = []
p.on('console', m => { if (m.type() === 'error') errs.push(m.text()) })
p.on('pageerror', e => errs.push('PAGEERROR: ' + e.message))
p.on('requestfailed', r => errs.push('REQFAIL: ' + r.url() + ' ' + (r.failure()?.errorText ?? '')))
await p.goto('http://localhost:4173/', { waitUntil: 'networkidle', timeout: 60000 })
await p.waitForTimeout(1500)

for (const id of ['S0','S1','S2','S3','S4','S5','S6','S7','S8']) {
  await p.evaluate((i) => document.getElementById('section-' + i)?.scrollIntoView({ block: 'start' }), id)
  await p.waitForTimeout(3200)   // longer than ModelBlock's 2.6s chain
  const info = await p.evaluate((i) => {
    const sec = document.getElementById('section-' + i)
    if (!sec) return { err: 'no section' }
    const vis = sec.querySelector('[data-story-visual]')
    const t = (vis?.innerText ?? '').replace(/\n+/g, ' | ').slice(0, 260)
    const r = vis?.getBoundingClientRect()
    return {
      text: t,
      h: Math.round(r?.height ?? 0),
      svg: vis?.querySelectorAll('svg').length ?? 0,
      canvas: vis?.querySelectorAll('canvas').length ?? 0,
      img: vis?.querySelectorAll('img').length ?? 0,
      loading: /loading…|loading\.\.\./i.test(vis?.innerText ?? ''),
      awaiting: /awaiting/i.test(vis?.innerText ?? ''),
    }
  }, id)
  console.log(`${id}  svg=${info.svg} canvas=${info.canvas} img=${info.img} h=${info.h} loading=${info.loading} awaiting=${info.awaiting}`)
  console.log(`     ${info.text}`)
  await p.screenshot({ path: `_shots/sec-${id}.png` })
}
console.log('\nERRORS:', errs.length ? errs.slice(0, 12).join('\n  ') : 'none')
await b.close()
