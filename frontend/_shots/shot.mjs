import { chromium } from '@playwright/test'
const b = await chromium.launch()
const p = await b.newPage({ viewport: { width: 1440, height: 900 } })
const errors = []
p.on('console', m => { if (m.type() === 'error') errors.push(m.text()) })
p.on('pageerror', e => errors.push('PAGEERROR: ' + e.message))
await p.goto('http://localhost:4173/', { waitUntil: 'networkidle', timeout: 60000 })
await p.waitForTimeout(2500)
await p.screenshot({ path: '_shots/01-hero.png' })
console.log('TITLE:', await p.title())
const body = await p.textContent('body')
console.log('BODY LEN:', body.length)
console.log('ERRORS:', errors.slice(0,10).join(' | ') || 'none')
await b.close()
