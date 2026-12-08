import { chromium } from '@playwright/test'
import { pathToFileURL } from 'node:url'
import { resolve } from 'node:path'

const b = await chromium.launch({ args: ['--use-gl=swiftshader','--enable-unsafe-swiftshader'] })
const p = await b.newPage({ viewport: { width: 1600, height: 1000 } })
const errs = []
p.on('pageerror', (e) => errs.push('PAGEERROR ' + e.message.slice(0, 160)))
p.on('console', (m) => { if (m.type() === 'error') errs.push('CONSOLE ' + m.text().slice(0, 160)) })
const reqs = []
p.on('request', (r) => reqs.push(r.url().slice(0, 60)))

const url = pathToFileURL(resolve('dist-single/index.html')).href
await p.goto(url)
await p.locator('[data-app-ready="true"]').waitFor({ timeout: 30000 })
await p.waitForTimeout(2500)
const info = await p.evaluate(() => ({
  view: document.querySelector('[data-app-ready]')?.getAttribute('data-view'),
  title: document.querySelector('h2')?.textContent?.slice(0, 60),
  attribution: document.body.innerText.includes('Contains modified Copernicus Sentinel data'),
  summary: document.body.innerText.match(/\d+ observations[^\n]*/)?.[0] ?? null,
}))
console.log('FILE://', JSON.stringify(info, null, 1))
console.log('requests:', reqs.filter((u) => !u.startsWith('file:')).slice(0, 5), 'total', reqs.length)
console.log('errors:', errs.slice(0, 5))

// explorer: imagery is unreachable from file://, which must be stated, not blanked
await p.getByRole('navigation', { name: 'Views' }).getByRole('button', { name: 'Explorer' }).click()
await p.waitForTimeout(3000)
const ex = await p.evaluate(() => document.body.innerText)
console.log('explorer states imagery:', /imagery/i.test(ex), '| says not reachable:', /not reachable|cannot be reached|not reachable from/i.test(ex))
await p.screenshot({ path: '_shots/file-explorer.png' })
await p.getByRole('navigation', { name: 'Views' }).getByRole('button', { name: 'Story' }).click()
await p.waitForTimeout(1500)
await p.screenshot({ path: '_shots/file-story.png' })
await b.close()