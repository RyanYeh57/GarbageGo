import { describe, expect, it } from 'vitest'
import type { ChatTurn } from '../data/models'
import { createRememberedSession, createSession } from '../data/session'
import {
  at, failed, fakeApi, item, liveEta, NO_ETA, ok, ORIGIN, recommendation, settle, stop, walkRoute,
} from '../test/fixtures'
import { createChat, MAX_QUESTION_LENGTH, MAX_REPLY_LENGTH, reduceChat } from './chat/chatStore'
import { createHome } from './home/homeStore'
import { createNearby, nearbyRows } from './nearby/nearbyStore'
import { createOrigin, returnPath } from './origin/originStore'
import { createPick } from './origin/pickStore'
import { createSettings, parseSimulatedAt } from './settings/settingsStore'
import { createStop } from './stop/stopStore'
import { createWalk } from './walk/walkStore'

const count = (calls: string[], name: string) => calls.filter((call) => call === name).length

describe('home', () => {
  it('asks nothing until there is an origin', async () => {
    const { api, calls } = fakeApi()
    createHome(api, createSession()).send({ type: 'shown' })
    await settle()
    expect(calls).toEqual([])
  })

  it('loads the recommendation and keeps the 500 m list for station numbers', async () => {
    const { api } = fakeApi()
    const session = createSession({ origin: ORIGIN })
    const home = createHome(api, session)
    home.send({ type: 'shown' })
    expect(home.get().content.type).toBe('loading')
    await settle()
    expect(home.get()).toMatchObject({ area: '西區', content: { type: 'recommended', nearbyCount: 3 } })
    expect(session.get().nearby.map((it) => it.id)).toEqual([1, 2, 3])
  })

  it('coming back within a minute reuses the result, later it asks again and keeps the old content', async () => {
    let now = 1_000_000
    const { api, calls } = fakeApi()
    const home = createHome(api, createSession({ origin: ORIGIN }), () => now)
    home.send({ type: 'shown' })
    await settle()
    now += 59_000
    home.send({ type: 'shown' })
    expect(count(calls, 'recommend')).toBe(1)
    now += 2_000
    home.send({ type: 'shown' })
    expect(home.get()).toMatchObject({ refreshing: true, content: { type: 'recommended' } })
    await settle()
    expect(count(calls, 'recommend')).toBe(2)
  })

  it('a slow answer for the old origin does not replace the new one', async () => {
    const answers: ((value: any) => void)[] = []
    const { api } = fakeApi({ recommend: () => new Promise((resolve) => answers.push(resolve)) })
    const session = createSession({ origin: ORIGIN })
    const home = createHome(api, session)
    home.send({ type: 'shown' })
    session.send({ type: 'originChosen', origin: { lat: 24.2, lon: 120.7 } })
    home.send({ type: 'shown' })
    answers[1](ok(recommendation({ primary: item(2) })))
    answers[0](ok(recommendation({ primary: item(1) })))
    await settle()
    expect(home.get().content).toMatchObject({ primary: { stop: { id: 2 } } })
  })

  it('tells "nothing to catch" from "outside Taichung"', async () => {
    const empty = { recommend: async () => ok(recommendation({ primary: null, alternatives: [], message: '沒有' })) }
    const inside = createHome(fakeApi(empty).api, createSession({ origin: ORIGIN }))
    inside.send({ type: 'shown' })
    const outside = createHome(
      fakeApi({ ...empty, nearby: async () => ok([]) }).api,
      createSession({ origin: ORIGIN }),
    )
    outside.send({ type: 'shown' })
    await settle()
    expect(inside.get()).toMatchObject({ area: '西區', content: { outOfService: false, message: '沒有' } })
    expect(outside.get()).toMatchObject({ area: '不在服務範圍', content: { outOfService: true } })
  })

  it('a failure shows the error, and a retry starts from a clean page', async () => {
    const { api } = fakeApi({ recommend: async () => failed({ kind: 'unreachable' }) })
    const home = createHome(api, createSession({ origin: ORIGIN }))
    home.send({ type: 'shown' })
    await settle()
    expect(home.get().content).toEqual({ type: 'failed', error: { kind: 'unreachable' } })
    home.send({ type: 'refresh' })
    expect(home.get()).toMatchObject({ refreshing: false, content: { type: 'loading' } })
  })
})

describe('nearby', () => {
  it('numbers stops by distance and adds walking time only for recommended ones', async () => {
    const session = createSession({ origin: ORIGIN, recommendation: recommendation() })
    const nearby = createNearby(fakeApi().api, session)
    nearby.send({ type: 'load' })
    await settle()
    expect(nearby.get()).toEqual({ area: '西區', content: { type: 'ready' } })
    expect(nearbyRows(session.get()).map(({ number, role, meta }) => [number, role, meta])).toEqual([
      ['01', 'primary', '推薦 · 步行約 2 分鐘'],
      ['02', 'other', '表定 19:00–19:10 · 直線 75 m'],
      ['03', 'alternative', '備選 · 步行約 4 分鐘'],
    ])
  })

  it('no stop within 2 km is out of service', async () => {
    const nearby = createNearby(fakeApi({ nearby: async () => ok([]) }).api, createSession({ origin: ORIGIN }))
    nearby.send({ type: 'load' })
    await settle()
    expect(nearby.get().content).toEqual({ type: 'outOfService' })
  })
})

describe('stop', () => {
  const load = async (overrides: Parameters<typeof fakeApi>[0], simulatedAt: string | null = '2026-11-23T18:49:00') => {
    const store = createStop(fakeApi(overrides).api, createSession({ simulatedAt }), 1)
    store.send({ type: 'load' })
    await settle()
    return store.get()
  }

  it('offers the walk first only when the truck is expected', async () => {
    expect(await load({})).toMatchObject({ mainAction: 'walk', today: '19:00–19:10 · 一般垃圾' })
    const eta = (status: string) => ({ eta: async () => ok({ ...liveEta, status: status as never }) })
    expect(await load(eta('historical'))).toMatchObject({ mainAction: 'nearby', canWalk: true })
    expect(await load(eta('passed'))).toMatchObject({ mainAction: 'nearby', canWalk: false })
    expect(await load(eta('brand_new'))).toMatchObject({ mainAction: 'nearby', canWalk: false })
  })

  it('does not list a timetable for today when nothing is collected', async () => {
    expect(await load({ eta: async () => ok(NO_ETA) })).toMatchObject({ today: null })
    expect(await load({}, '2026-11-24T18:49:00')).toMatchObject({ today: null })
  })

  it('reports a stop that no longer exists', async () => {
    expect(await load({ stop: async () => failed({ kind: 'notFound' }) })).toEqual({
      type: 'failed',
      error: { kind: 'notFound' },
    })
  })
})

describe('walk', () => {
  const load = async (overrides: Parameters<typeof fakeApi>[0]) => {
    const store = createWalk(fakeApi(overrides).api, createSession({ origin: ORIGIN }), 1)
    store.send({ type: 'load' })
    await settle()
    return store.get()
  }

  it('turns [lon, lat] into map points', async () => {
    expect(await load({})).toMatchObject({ minutes: 2, distance: '75 m', path: [ORIGIN, { lat: 24.1481, lon: 120.6742 }] })
  })

  it('a straight-line estimate draws no path', async () => {
    expect(await load({ walk: async () => ok({ ...walkRoute, method: 'fallback' }) })).toMatchObject({ path: null })
  })
})

describe('chat', () => {
  const ask = async (overrides: Parameters<typeof fakeApi>[0]) => {
    const chat = createChat(fakeApi(overrides).api, createSession({ origin: ORIGIN }))
    chat.send({ type: 'ask', question: ' 現在去哪？ ' })
    expect(chat.get()).toEqual({ draft: '', turns: [{ question: '現在去哪？', answer: { type: 'thinking' } }] })
    await settle()
    return chat.get().turns.at(-1)!.answer
  }

  /** 記下每次送給 /chat 的問題與 history。 */
  const recording = (reply: (question: string) => Promise<any> = async () => ok({ reply: '答', tool_results: [], at: at('18:50') })) => {
    const sent: { question: string; history: ChatTurn[] }[] = []
    const chat = createChat(
      fakeApi({
        chat: async (question, _origin, history) => {
          sent.push({ question, history })
          return reply(question)
        },
      }).api,
      createSession({ origin: ORIGIN }),
    )
    const askAndWait = async (question: string) => {
      chat.send({ type: 'ask', question })
      await settle()
    }
    return { chat, sent, askAndWait }
  }

  it('builds the headline and basis from what the AI looked up', async () => {
    const tool_results = [
      { tool: 'nearby_stops', error: 'tool_failed' },
      { tool: 'recommend_stops', result: recommendation() },
    ]
    expect(await ask({ chat: async () => ok({ reply: '好', tool_results, at: at('18:50') }) })).toEqual({
      type: 'ready',
      title: '先去示範路 1 號',
      reply: '好',
      basis: '附近收運點、步行估計、預估到點時間',
      time: '11 月 23 日 週一 18:50',
      stopId: 1,
    })
  })

  it('an answer without any lookup has no basis', async () => {
    expect(await ask({})).toMatchObject({ basis: null, title: null, stopId: null })
  })

  it('keeps the error so the page can offer the recommendation instead', async () => {
    expect(await ask({ chat: async () => failed({ kind: 'server', status: 503 }) })).toEqual({
      type: 'failed',
      error: { kind: 'server', status: 503 },
    })
  })

  it('closing drops an answer that is still on its way', async () => {
    const chat = createChat(fakeApi().api, createSession({ origin: ORIGIN }))
    chat.send({ type: 'ask', question: '問' })
    chat.send({ type: 'closed' })
    await settle()
    expect(chat.get()).toEqual({ draft: '', turns: [] })
  })

  it('sends earlier answered turns as history', async () => {
    const { chat, sent, askAndWait } = recording()
    await askAndWait('A')
    await askAndWait('B')
    expect(sent).toEqual([
      { question: 'A', history: [] },
      { question: 'B', history: [{ question: 'A', reply: '答' }] },
    ])
    expect(chat.get().turns).toHaveLength(2)
  })

  it('leaves failed turns out of the history', async () => {
    const { chat, sent, askAndWait } = recording(async (question) =>
      question === 'A' ? failed({ kind: 'server', status: 503 }) : ok({ reply: '答', tool_results: [], at: at('18:50') }),
    )
    await askAndWait('A')
    await askAndWait('B')
    expect(sent[1].history).toEqual([])
    expect(chat.get().turns[0].answer.type).toBe('failed')
  })

  it('sends at most the last 5 turns', async () => {
    const { chat, sent, askAndWait } = recording()
    for (const question of ['1', '2', '3', '4', '5', '6', '7']) await askAndWait(question)
    expect(sent[6].history.map((it) => it.question)).toEqual(['2', '3', '4', '5', '6'])
    expect(chat.get().turns).toHaveLength(7)
  })

  it('cuts very long replies so the next question is not rejected', async () => {
    const { sent, askAndWait } = recording(async () => ok({ reply: '長'.repeat(4500), tool_results: [], at: at('18:50') }))
    await askAndWait('A')
    await askAndWait('B')
    expect(sent[1].history[0].reply).toHaveLength(MAX_REPLY_LENGTH)
  })

  it('asking again while thinking replaces the unanswered turn', async () => {
    const { chat, sent } = recording()
    chat.send({ type: 'ask', question: 'A' })
    chat.send({ type: 'ask', question: 'B' })
    await settle()
    expect(chat.get().turns.map((it) => it.question)).toEqual(['B'])
    expect(chat.get().turns[0].answer.type).toBe('ready')
    expect(sent.at(-1)).toEqual({ question: 'B', history: [] })
  })

  it('ignores blank questions and cuts long drafts', async () => {
    const { api, calls } = fakeApi()
    const chat = createChat(api, createSession({ origin: ORIGIN }))
    chat.send({ type: 'ask', question: '  ' })
    expect(calls).toEqual([])
    expect(reduceChat(chat.get(), { type: 'draftChanged', text: '問'.repeat(600) }).draft).toHaveLength(MAX_QUESTION_LENGTH)
  })
})

describe('origin', () => {
  it('passes the position on, or explains why there is none', async () => {
    const located: unknown[] = []
    const origin = (result: any) =>
      createOrigin({ hasPermission: async () => true, current: async () => result }, (it) => located.push(it))
    origin(ORIGIN).send({ type: 'locate' })
    const denied = origin('denied')
    denied.send({ type: 'locate' })
    expect(denied.get().locating).toBe(true)
    await settle()
    expect(located).toEqual([ORIGIN])
    expect(denied.get()).toMatchObject({ locating: false, message: expect.stringContaining('沒有允許') })
  })

  it('only looks up the place where the map stopped', async () => {
    const { api, calls } = fakeApi()
    const pick = createPick(api, ORIGIN, 0)
    pick.send({ type: 'moved', center: ORIGIN })
    pick.send({ type: 'moved', center: { lat: 24.15, lon: 120.68 } })
    await settle()
    await settle()
    expect(calls).toEqual(['nearby'])
    expect(pick.get()).toEqual({
      center: { lat: 24.15, lon: 120.68 },
      place: { type: 'found', name: '臺中市西區 · 示範里' },
    })
  })
})

describe('settings', () => {
  it('accepts only real dates in one format', () => {
    expect(parseSimulatedAt('2026-11-17 18:49')).toEqual({ value: '2026-11-17T18:49:00' })
    expect(parseSimulatedAt(' ')).toEqual({ value: null })
    expect(parseSimulatedAt('2026-02-31 18:49')).toBeNull()
    expect(parseSimulatedAt('明天')).toBeNull()
  })

  it('applies the simulated time, forgets old results and checks the backend', async () => {
    const session = createSession({ origin: ORIGIN, recommendation: recommendation(), nearby: [stop(1)] })
    const settings = createSettings(fakeApi().api, session)
    settings.send({ type: 'simulatedAtChanged', text: '2026-11-17 18:49' })
    settings.send({ type: 'apply' })
    await settle()
    expect(session.get()).toEqual({
      origin: ORIGIN,
      recommendation: null,
      nearby: [],
      simulatedAt: '2026-11-17T18:49:00',
    })
    expect(settings.get().applied).toEqual({ type: 'connected', latestGps: '11 月 23 日 週一 18:48' })
  })
})


describe('remembered session', () => {
  /** A Storage stand-in, so tests never touch the real sessionStorage. */
  function memoryStorage(items: Record<string, string> = {}) {
    return {
      items,
      getItem: (key: string) => items[key] ?? null,
      setItem: (key: string, value: string) => void (items[key] = value),
      removeItem: (key: string) => void delete items[key],
    }
  }

  it('keeps the origin across a reload of the same tab', () => {
    const storage = memoryStorage()
    createRememberedSession(storage).send({ type: 'originChosen', origin: ORIGIN })
    expect(createRememberedSession(storage).get().origin).toEqual(ORIGIN)
  })

  it('stores only the coordinates', () => {
    const storage = memoryStorage()
    const session = createRememberedSession(storage)
    session.send({ type: 'originChosen', origin: { ...ORIGIN, extra: 'x' } as typeof ORIGIN })
    session.send({ type: 'recommended', recommendation: recommendation() })
    expect(Object.values(storage.items)).toEqual([JSON.stringify({ lat: ORIGIN.lat, lon: ORIGIN.lon })])
  })

  it.each(['nope', '{"lat":"24","lon":120}', '{"lat":24}', 'null', '{"lat":null,"lon":null}'])(
    'ignores a broken stored origin: %s',
    (value) => {
      const storage = memoryStorage()
      createRememberedSession(storage).send({ type: 'originChosen', origin: ORIGIN })
      const key = Object.keys(storage.items)[0]
      storage.items[key] = value
      expect(createRememberedSession(storage).get().origin).toBeNull()
    },
  )

  it('still works when the browser blocks storage', () => {
    const blocked = {
      getItem: () => { throw new Error('blocked') },
      setItem: () => { throw new Error('blocked') },
      removeItem: () => { throw new Error('blocked') },
    }
    const session = createRememberedSession(blocked)
    expect(session.get().origin).toBeNull()
    session.send({ type: 'originChosen', origin: ORIGIN })
    expect(session.get().origin).toEqual(ORIGIN)
  })

  it('works with no storage at all', () => {
    expect(createRememberedSession(null).get().origin).toBeNull()
  })
})

describe('return path after choosing an origin', () => {
  it.each([
    ['?next=%2Fchat', '/chat'],
    ['', '/'],
    ['?next=', '/'],
    ['?next=%2F%2Fevil.example', '/'],
    ['?next=https%3A%2F%2Fevil.example', '/'],
    ['?next=%2F%5Cevil.example', '/'],
  ])('%s goes to %s', (search, path) => {
    expect(returnPath(search)).toBe(path)
  })
})
