import { test as base, expect, type Page, type Response } from '@playwright/test'
import { A, B, P, answer, empty, normal, sunday, walk } from './data'

type Calls = { chats: unknown[], routes: URL[], nearby: number, tiles: number }
const target = 'https://garbagego.anjyue.com'
const nearby = '/api/stops/nearby'

export function checkPoint(lat: unknown, lon: unknown) {
  expect(Math.abs(Number(lat) - P.lat)).toBeLessThanOrEqual(0.0001)
  expect(Math.abs(Number(lon) - P.lon)).toBeLessThanOrEqual(0.0001)
}

export const test = base.extend<{ calls: Calls }>({
  calls: [async ({ page, context }, use, info) => {
    const id = info.title.slice(0, 3)
    const live = info.title.includes('Live')
    const calls: Calls = { chats: [], routes: [], nearby: 0, tiles: 0 }
    const errors: string[] = []
    await context.grantPermissions(['geolocation'], { origin: target })
    page.on('response', r => {
      if (r.url().startsWith('https://wmts.nlsc.gov.tw/wmts/EMAP/') && r.ok()
        && r.headers()['content-type']?.startsWith('image/')) calls.tiles++
    })
    if (!live) await page.clock.setFixedTime(new Date(id === 'R02' ? sunday : normal.at))
    await context.route('**/*', async route => {
      const req = route.request()
      const url = new URL(req.url())
      const path = url.pathname
      const key = req.method() + ' ' + path
      if (url.origin === target && key === 'POST /cdn-cgi/rum') return route.abort()
      if (url.hostname === 'wmts.nlsc.gov.tw' && path.startsWith('/wmts/EMAP/')) {
        return live ? route.continue() : route.fulfill({ contentType: 'image/png',
          body: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=', 'base64') })
      }
      if (!path.startsWith('/api/') && !['xhr','fetch'].includes(req.resourceType())) return route.continue()
      const reject = () => { errors.push('未定義的請求 ' + key); return route.abort() }
      if (url.origin !== target) return reject()
      if (key === 'GET ' + nearby || key === 'POST /api/recommendations' || key === 'POST /api/chat') {
        const pos = req.method() === 'POST' ? req.postDataJSON() : Object.fromEntries(url.searchParams)
        if (!(Math.abs(pos.lat - P.lat) <= 0.0001 && Math.abs(pos.lon - P.lon) <= 0.0001))
          errors.push(key + ' 起點與 P 不符')
      }
      if (live) return [ 'GET ' + nearby, 'POST /api/recommendations' ].includes(key) ? route.continue() : reject()
      const json = (body: unknown, status = 200) => route.fulfill({ json: body, status })
      if (key === 'POST /api/recommendations') return json(id === 'R02' ? empty : normal)
      if (key === 'GET ' + nearby) {
        // 首頁也會查附近，M03 只讓地圖第一次載入失敗。
        if (new URL(page.url()).pathname === '/map') {
          calls.nearby++
          if (id === 'M03' && calls.nearby === 1) return json({ error: { code: 'service_unavailable' } }, 503)
        }
        const stops = [A.stop, B.stop]
        return json(id === 'R02' ? stops.map(stop => ({ ...stop, today_slots: [] })) : stops)
      }
      const site = id === 'M02' ? B : ['R03','C01'].includes(id) ? A : null
      if (site && key === 'GET /api/stops/' + site.stop.id) return json(site.detail)
      if (site && key === 'GET /api/stops/' + site.stop.id + '/eta') return json(site.item.eta)
      if (site === A && key === 'GET /api/routes/walk') {
        calls.routes.push(url)
        return json(walk)
      }
      if (key === 'POST /api/chat' && id.startsWith('C')) {
        calls.chats.push(req.postDataJSON())
        if (id === 'C03') return json({ error: { code: 'chat_unavailable' } }, 503)
        return json(answer(calls.chats.length === 1 ? A : B))
      }
      return reject()
    })
    await use(calls)
    expect(errors, '業務請求與起點').toEqual([])
    expect(calls.chats).toHaveLength(id === 'C02' ? 2 : id.startsWith('C') ? 1 : 0)
  }, { auto: true }],
})

export async function start(page: Page, tab: '推薦' | '地圖' | '問清運') {
  return test.step('使用目前位置 P，開啟' + tab + '並核對 HTTP 狀態', async () => {
    await page.goto('/', { waitUntil: 'domcontentloaded' })
    const response = (path: string) => page.waitForResponse(r => new URL(r.url()).pathname === path,
      { timeout: 23000 }).catch(error => { throw new Error(path + ' 等待回應失敗：' + error.message) })
    const [home, around] = await Promise.all([
      response('/api/recommendations'), response(nearby),
      page.getByRole('button', { name: '使用目前位置' }).click(),
    ])
    const check = (r: Response) => expect(r.ok(), new URL(r.url()).pathname + ' HTTP ' + r.status()).toBeTruthy()
    if (tab === '推薦') {
      check(home)
      check(around)
    }
    const link = page.getByRole('navigation').getByRole('link', { name: tab, exact: true })
    if (tab === '地圖') {
      const [map] = await Promise.all([response(nearby), link.click()])
      expect(map.status()).toBe(test.info().title.startsWith('M03') ? 503 : 200)
      return map
    }
    await link.click()
    return home
  })
}
