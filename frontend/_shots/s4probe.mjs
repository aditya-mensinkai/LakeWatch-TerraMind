import { chromium } from '@playwright/test'
const b = await chromium.launch()
const p = await b.newPage({ viewport: { width: 1600, height: 1000 } })
p.on('response', r => { if (/imagery/.test(r.url())) console.log('  resp', r.status(), r.url().split('/data/')[1]) })
await p.goto('http://localhost:4173/', { waitUntil: 'networkidle', timeout: 60000 })
await p.waitForTimeout(1000)
await p.evaluate(() => document.getElementById('section-S4')?.scrollIntoView({ block: 'start' }))
for (const t of [500, 1500, 3000, 5000]) {
  await p.waitForTimeout(t === 500 ? 500 : 1000)
  const s = await p.evaluate(() => {
    const sec = document.getElementById('section-S4')
    const fig = sec.querySelector('figure')
    const img = fig?.querySelector('img')
    return {
      nImgs: sec.querySelectorAll('img').length,
      src: img?.getAttribute('src'),
      currentSrc: img?.currentSrc,
      complete: img?.complete, nw: img?.naturalWidth,
      opacity: img ? getComputedStyle(img).opacity : null,
      rect: img ? (({w,h}) => `${Math.round(w)}x${Math.round(h)}`)(img.getBoundingClientRect()) : null,
      text: (fig?.innerText ?? '').replace(/\n+/g,' | ').slice(0,90),
      invisible: /loading/i.test(img?.closest('figure')?.innerText ?? ''),
    }
  })
  console.log(t, JSON.stringify(s))
}
await b.close()
