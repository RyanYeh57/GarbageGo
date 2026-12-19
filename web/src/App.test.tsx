import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { beforeEach, expect, it, vi } from 'vitest'
import { App } from './App'
import { AppContext, createContainer } from './appContext'
import type { Api } from './data/api'
import { createSession } from './data/session'
import { failed, fakeApi, ok, ORIGIN, recommendation, walkRoute } from './test/fixtures'
import { StageProvider, type MapScene } from './ui/stage'

const scenes: MapScene[] = []
vi.mock('./ui/map/MapCanvas', () => ({
  default: ({ scene }: { scene: MapScene }) => {
    scenes.push(scene)
    return <div data-testid="map" />
  },
}))

beforeEach(() => void (scenes.length = 0))

function open(path: string, { api = {}, origin = ORIGIN as typeof ORIGIN | null, located = ORIGIN as any } = {}) {
  const fake = fakeApi(api as Partial<Api>)
  const app = createContainer({
    api: fake.api,
    session: createSession({ origin }),
    locator: { hasPermission: async () => false, current: async () => located },
  })
  render(
    <AppContext value={app}>
      <MemoryRouter initialEntries={[path]}>
        <StageProvider>
          <App />
        </StageProvider>
      </MemoryRouter>
    </AppContext>,
  )
  return { ...fake, app, user: userEvent.setup() }
}

it('first visit: choose the current position, then see the recommendation', async () => {
  const { user } = open('/', { origin: null })
  expect(await screen.findByText('你從哪裡出發？')).toBeTruthy()
  await user.click(screen.getByRole('button', { name: '使用目前位置' }))
  await user.click(await screen.findByRole('button', { name: '允許使用位置' }))
  expect(await screen.findByText('現在去哪倒垃圾？')).toBeTruthy()
  expect(screen.getByText('示範路 1 號')).toBeTruthy()
  expect(screen.getByText('19:01–19:08')).toBeTruthy()
  expect(screen.getByText('表定 19:40–19:50 · 僅供參考')).toBeTruthy()
})

it('opening 問清運 without a position asks for one first, then comes back to chat', async () => {
  const { user } = open('/chat', { origin: null })
  expect(await screen.findByText('你從哪裡出發？')).toBeTruthy()
  expect(screen.getByText('位置只存在這個瀏覽器分頁，關掉分頁就清除，不會存到伺服器。')).toBeTruthy()
  await user.click(screen.getByRole('button', { name: '使用目前位置' }))
  await user.click(await screen.findByRole('button', { name: '允許使用位置' }))
  expect(await screen.findByText('想問什麼清運問題？')).toBeTruthy()
})

it('picking the position on the map also comes back to chat', async () => {
  const { user } = open('/chat', { origin: null })
  await user.click(await screen.findByRole('link', { name: '在地圖上選位置' }))
  await user.click(await screen.findByRole('button', { name: '從這裡查詢' }))
  expect(await screen.findByText('想問什麼清運問題？')).toBeTruthy()
})

it('going to a stop and back does not ask for a new recommendation', async () => {
  const { user, calls } = open('/')
  await user.click(await screen.findByText('示範路 1 號'))
  expect(await screen.findByText('每週收運時段')).toBeTruthy()
  await user.click(screen.getByRole('button', { name: '返回' }))
  expect(await screen.findByText('現在去哪倒垃圾？')).toBeTruthy()
  expect(calls.filter((call) => call === 'recommend')).toHaveLength(1)
})

it('the nearby map labels only the recommended and alternative stops', async () => {
  const { app } = open('/map')
  act(() => app.session.send({ type: 'recommended', recommendation: recommendation() }))
  await screen.findByTestId('map')
  await waitFor(() =>
    expect(scenes.at(-1)!.markers.map(({ id, kind }) => [id, kind])).toEqual([[2, 'dot'], [3, 'outlined'], [1, 'filled']]),
  )
})

it('a straight-line walking estimate shows no map', async () => {
  open('/stops/1/walk', { api: { walk: async () => ok({ ...walkRoute, method: 'fallback' }) } })
  expect(await screen.findByText('步行路線暫時無法取得')).toBeTruthy()
  expect(screen.queryByTestId('map')).toBeNull()
})

it('opening a walking link without an origin asks for one first', async () => {
  const { calls } = open('/stops/1/walk', { origin: null })
  expect(await screen.findByText('先選出發位置')).toBeTruthy()
  expect(calls).toEqual([])
})

it('a failed query can be retried', async () => {
  let down = true
  const { user } = open('/', {
    api: { recommend: async () => (down ? failed({ kind: 'unreachable' }) : ok(recommendation())) },
  })
  expect(await screen.findByText('暫時查不到收運資訊')).toBeTruthy()
  down = false
  await user.click(screen.getByRole('button', { name: '重新查詢' }))
  expect(await screen.findByText('現在去哪倒垃圾？')).toBeTruthy()
})

it('Enter sends the question, but not while choosing Zhuyin characters', async () => {
  const { user, calls } = open('/chat/new')
  const field = screen.getByLabelText('你的問題')
  await user.type(field, '現在去哪？')
  fireEvent.keyDown(field, { key: 'Enter', isComposing: true })
  fireEvent.keyDown(field, { key: 'Enter', keyCode: 229 })
  expect(calls).not.toContain('chat')
  await user.keyboard('{Enter}')
  expect(await screen.findByText('這則回答沒有查詢站點資料，請以班表和推薦結果為準。')).toBeTruthy()
  expect(calls.filter((call) => call === 'chat')).toHaveLength(1)
})

it('the answer page keeps earlier turns so you can follow up', async () => {
  const { user, calls } = open('/chat')
  await user.click(screen.getByRole('button', { name: '現在出門，去哪一站比較來得及？' }))
  await screen.findByText('先去示範路 1 號。')
  // Follow-ups are typed right on the answer page, like a chat app.
  await user.type(screen.getByRole('textbox', { name: '接著問' }), '那 19:30 呢{Enter}')
  expect(await screen.findByText('那 19:30 呢')).toBeTruthy()
  expect(screen.queryByRole('heading', { name: '撰寫問題' })).toBeNull()
  expect(screen.getByText('現在出門，去哪一站比較來得及？')).toBeTruthy()
  await waitFor(() => expect(screen.getAllByText('先去示範路 1 號。')).toHaveLength(2))
  expect(calls.filter((call) => call === 'chat')).toHaveLength(2)
  expect((screen.getByRole('textbox', { name: '接著問' }) as HTMLTextAreaElement).value).toBe('')
})

it('an answer that picks a stop links straight to its walking route', async () => {
  const tool_results = [{ tool: 'recommend_stops', result: recommendation() }]
  const { user } = open('/chat', { api: { chat: async () => ok({ reply: '好', tool_results, at: '2026-11-23T18:50:00+08:00' }) } })
  await user.click(screen.getByRole('button', { name: '現在出門，去哪一站比較來得及？' }))
  await user.click(await screen.findByRole('link', { name: '查看步行路線' }))
  expect(await screen.findByRole('heading', { name: '步行路線' })).toBeTruthy()
})

it('an answer without a picked stop has no walking link', async () => {
  const { user } = open('/chat')
  await user.click(screen.getByRole('button', { name: '現在出門，去哪一站比較來得及？' }))
  await screen.findByText('先去示範路 1 號。')
  expect(screen.queryByRole('link', { name: '查看步行路線' })).toBeNull()
})

it('you can type the next question while the AI is thinking, but not send it yet', async () => {
  const { user } = open('/chat', { api: { chat: () => new Promise(() => {}) } })
  await user.click(screen.getByRole('button', { name: '現在出門，去哪一站比較來得及？' }))
  await screen.findByText('思考中…')
  await user.type(screen.getByRole('textbox', { name: '接著問' }), '那 19:30 呢{Enter}')
  expect((screen.getByRole('button', { name: '送出' }) as HTMLButtonElement).disabled).toBe(true)
  expect(screen.queryByText('那 19:30 呢', { selector: '.question' })).toBeNull()
  expect(screen.getByText('思考中…')).toBeTruthy()
})

it('leaving the answer page works in browsers whose scrollIntoView returns a promise', async () => {
  // Newer Chrome returns a Promise; React must not get it back as an effect cleanup.
  const proto = Element.prototype as { scrollIntoView?: unknown }
  proto.scrollIntoView = () => Promise.resolve()
  try {
    const { user } = open('/chat')
    await user.click(screen.getByRole('button', { name: '現在出門，去哪一站比較來得及？' }))
    await screen.findByText('先去示範路 1 號。')
    await user.click(screen.getByRole('link', { name: '問清運' }))
    expect(await screen.findByText('想問什麼清運問題？')).toBeTruthy()
  } finally {
    delete proto.scrollIntoView
  }
})

it('when the AI is unavailable, offers the recommendation instead', async () => {
  const { user } = open('/chat', { api: { chat: async () => failed({ kind: 'server', status: 503 }) } })
  await user.click(screen.getByRole('button', { name: '附近今天哪些站收資源回收？' }))
  expect(await screen.findByText('AI 助理暫時不能用')).toBeTruthy()
  expect(screen.getByRole('link', { name: '改看推薦站點' }).getAttribute('href')).toBe('/')
})

it('unknown addresses get a way back', () => {
  open('/nope')
  expect(screen.getByText('找不到這一頁')).toBeTruthy()
})
