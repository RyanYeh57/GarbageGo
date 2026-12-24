import { expect, type Page } from '@playwright/test'
import type { RecommendationResponse, StopCandidate } from '../web/src/data/models'
import { test, start, checkPoint } from './browser'
import { A, B, question, followUp, noService } from './data'

const link = (page: Page, name: string) => page.getByRole('link', { name, exact: true })
const rows = (page: Page) => page.locator('a.stop-row')

async function matchStation(page: Page, stop: StopCandidate, selector: string) {
  const card = page.locator(selector).first()
  await expect(card).toBeVisible()
  await expect(card).toHaveAttribute('href', '/stops/' + stop.id)
  const address = (await card.innerText()).replace(/\s/g, '')
  let name = stop.address.trim()
  for (const prefix of ['臺中市','台中市',stop.area,stop.village])
    if (prefix && name.startsWith(prefix)) name = name.slice(prefix.length)
  expect(address).toContain((name || stop.address).replace(/\s/g, ''))
}

async function noPrimary(page: Page, reason: string) {
  await expect(page.getByText(reason, { exact: true })).toBeVisible()
  await expect(page.locator('.primary-card, .spinner')).toHaveCount(0)
  await expect(link(page, '查看步行路線')).toHaveCount(0)
  await expect(page.getByText(/正在比對|伺服器出錯|暫時查不到收運資訊|建議前往/)).toHaveCount(0)
}

test('R01 Live 推薦與當下回應一致', async ({ page }) => {
  const response = await start(page, '推薦')
  const data: RecommendationResponse = await response.json()
  expect(Array.isArray(data.alternatives)).toBe(true)
  const item = data.primary
  if (item === null) {
    return test.step('有效空結果，核對原因與不可出發狀態', async () => {
      expect(data.alternatives).toEqual([])
      expect(data.message?.trim()).toBeTruthy()
      await noPrimary(page, data.message!)
    })
  }
  await test.step('有推薦，核對主站、步行分鐘及 ETA 來源與時段', async () => {
    await matchStation(page, item.stop, '.primary-card')
    await expect(page.locator('.card-walk .t-num')).toHaveText(String(Math.max(1, Math.round(item.walk.duration_s / 60))))
    const eta = item.eta
    const history = eta.status === 'historical' || (eta.status === 'stale' && eta.method === 'historical_avg')
    const schedule = eta.status === 'schedule_only' || (eta.status === 'stale' && !history)
    const label = schedule ? '表定收運' : history ? '歷史推估抵達' : eta.status === 'maybe_passed' ? '可能再次抵達' : '車輛預估抵達'
    await expect(page.locator('.card-eta')).toContainText(label)
    const times = schedule ? [eta.scheduled_start, eta.scheduled_end] : [eta.eta_low ?? eta.eta, eta.eta_high ?? eta.eta]
    const display = times.map(t => t && new Date(t).toLocaleTimeString('en-GB', { timeZone: 'Asia/Taipei', hour: '2-digit', minute: '2-digit' }))
    expect(display.every(Boolean)).toBeTruthy()
    await expect(page.locator('.card-eta .t-time')).toHaveText([...new Set(display)].join('–'))
  })
})

test('R02 Mock 週日無一般垃圾清運', async ({ page }) => {
  await start(page, '推薦')
  await noPrimary(page, noService)
})

async function walkToA(page: Page, routes: URL[]) {
  await test.step('查看步行路線，核對 A 的 ID、起終點與時間', async () => {
    await link(page, '查看步行路線').click()
    await expect(page).toHaveURL('/stops/901/walk')
    await expect(page.getByRole('heading', { name: A.stop.address })).toBeVisible()
    await expect(page.locator('dt:has-text("步行時間") + dd')).toHaveText('約 2 分鐘')
    expect(routes).toHaveLength(1)
    const q = routes[0].searchParams
    checkPoint(q.get('from_lat'), q.get('from_lon'))
    expect(Number(q.get('to_lat'))).toBe(A.stop.lat)
    expect(Number(q.get('to_lon'))).toBe(A.stop.lon)
  })
}

test('R03 Mock 主站 A、備案 B 與步行路線', async ({ page, calls }) => {
  await start(page, '推薦')
  await matchStation(page, A.stop, '.primary-card')
  await matchStation(page, B.stop, '.stop-row')
  await walkToA(page, calls.routes)
})

test('M01 Live 底圖可見且首站來自附近查詢', async ({ page, calls }) => {
  const response = await start(page, '地圖')
  const stops: StopCandidate[] = await response.json()
  expect(stops.filter(s => s.distance_m <= 500).length, '附近清單為空，待查資料').toBeGreaterThan(0)
  const first = rows(page).first()
  await expect(first).toBeVisible()
  const href = await first.getAttribute('href')
  const stop = stops.find(s => '/stops/' + s.id === href)
  expect(stop).toBeDefined()
  await matchStation(page, stop!, '.stop-row')
  await expect(page.locator('canvas.maplibregl-canvas:visible').first()).toBeVisible()
  await expect.poll(() => calls.tiles, { message: '國土測繪中心底圖圖磚載入' }).toBeGreaterThan(0)
})

test('M02 Mock 選 B 顯示 B 的時段與 ETA 狀態', async ({ page }) => {
  await start(page, '地圖')
  await expect(rows(page)).toHaveCount(2)
  await rows(page).filter({ hasText: B.stop.address }).click()
  await expect(page).toHaveURL('/stops/902')
  await expect(page.getByRole('heading', { name: B.stop.address })).toBeVisible()
  await expect(page.locator('.time-card')).toContainText('僅有表定')
  await expect(page.locator('.time-card')).toContainText('17:35–17:40')
  await expect(page.getByText(A.stop.address)).toHaveCount(0)
})

test('M03 Mock 地圖 503 後手動重試恢復兩站', async ({ page, calls }) => {
  await start(page, '地圖')
  const error = page.getByText(/錯誤 503/)
  await expect(error).toBeVisible()
  const retry = page.getByRole('button', { name: '重新查詢' })
  await expect(retry).toBeEnabled()
  expect(calls.nearby).toBe(1)
  await retry.click()
  await expect(rows(page)).toHaveCount(2)
  await expect(rows(page)).toContainText([A.stop.address, B.stop.address])
  expect(calls.nearby).toBe(2)
  await expect(error).toHaveCount(0)
  await expect(retry).toHaveCount(0)
})

async function ask(page: Page, chats: unknown[]) {
  await start(page, '問清運')
  await test.step('輸入並送出附近清運問題，核對第一輪請求', async () => {
    await link(page, '撰寫問題').click()
    await page.getByRole('textbox').fill(question)
    await page.getByRole('button', { name: '送出問題' }).click()
    await expect.poll(() => chats.length).toBe(1)
    expect(chats[0]).toMatchObject({ message: question })
    await expect(page.locator('.thinking')).toHaveCount(0)
  })
}

test('C01 Mock 回答推薦 A 並查看步行路線', async ({ page, calls }) => {
  await ask(page, calls.chats)
  await expect(page.locator('.reply')).toHaveText(A.reply)
  await walkToA(page, calls.routes)
})

test('C02 Mock 追問保留前文且第二輪推薦 B', async ({ page, calls }) => {
  await ask(page, calls.chats)
  await expect(page.locator('.reply')).toHaveText(A.reply)
  await page.getByRole('textbox', { name: '接著問' }).fill(followUp)
  await page.getByRole('button', { name: '送出', exact: true }).click()
  await expect(page.locator('.question, .reply')).toHaveText([question, A.reply, followUp, B.reply])
  expect(calls.chats[1]).toMatchObject({ message: followUp, history: [{ question, reply: A.reply }] })
  await expect(link(page, '查看步行路線').last()).toHaveAttribute('href', '/stops/902/walk')
})

test('C03 Mock AI 不可用時保留位置改看 A', async ({ page, calls }) => {
  await ask(page, calls.chats)
  await expect(page.getByText('AI 助理暫時不能用')).toBeVisible()
  await link(page, '改看推薦站點').click()
  await expect(page).toHaveURL('/')
  await matchStation(page, A.stop, '.primary-card')
  // 回首頁會沿用快取，主動重查才能確認仍用 P。
  const [response] = await Promise.all([
    page.waitForResponse(r => new URL(r.url()).pathname === '/api/recommendations'),
    page.getByText('重新整理', { exact: true }).click(),
  ])
  const pos = response.request().postDataJSON()
  checkPoint(pos.lat, pos.lon)
  await matchStation(page, A.stop, '.primary-card')
})
