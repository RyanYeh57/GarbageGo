import { afterEach, expect, it, vi } from 'vitest'
import { ORIGIN, stop } from '../test/fixtures'
import { createApi } from './api'

const respond = (body: string | object, status = 200) =>
  vi.fn<(url: string, init: RequestInit) => Promise<Response>>(
    async () => new Response(typeof body === 'string' ? body : JSON.stringify(body), { status }),
  )
const useFetch = <T>(fetch: T): T => {
  vi.stubGlobal('fetch', fetch)
  return fetch
}

afterEach(() => vi.useRealTimers())

it('goes through the same-origin proxy and only sends the simulated time when there is one', async () => {
  const fetch = useFetch(respond([stop(1)]))
  expect(await createApi().nearby(ORIGIN, 500)).toEqual({ ok: true, value: [stop(1)] })
  expect(fetch.mock.lastCall![0]).toBe('/api/stops/nearby?lat=24.148&lon=120.674&radius=500')

  await createApi(() => '2026-11-17T18:49:00').nearby(ORIGIN, 500)
  expect(fetch.mock.lastCall![0]).toContain('&at=2026-11-17T18%3A49%3A00')
})

it('posts JSON bodies', async () => {
  const fetch = useFetch(respond({ reply: '好', tool_results: [], at: '2026-11-23T18:49:00+08:00' }))
  await createApi().chat('哪裡丟垃圾？', ORIGIN, [])
  const [url, init] = fetch.mock.lastCall!
  expect(url).toBe('/api/chat')
  expect(init.method).toBe('POST')
  expect(JSON.parse(init.body as string)).toEqual({ message: '哪裡丟垃圾？', ...ORIGIN })
})

it('sends history only when there is some', async () => {
  const fetch = useFetch(respond({ reply: '好', tool_results: [], at: '2026-11-23T18:49:00+08:00' }))
  await createApi().chat('那 19:30 呢', ORIGIN, [{ question: '問', reply: '答' }])
  expect(JSON.parse(fetch.mock.lastCall![1].body as string)).toEqual({
    message: '那 19:30 呢',
    ...ORIGIN,
    history: [{ question: '問', reply: '答' }],
  })
})

it.each([
  [404, { kind: 'notFound' }],
  [429, { kind: 'rateLimited' }],
  [422, { kind: 'server', status: 422 }],
  [503, { kind: 'server', status: 503 }],
  [502, { kind: 'unreachable' }],
  [530, { kind: 'unreachable' }],
])('turns HTTP %i into an error the screens understand', async (status, error) => {
  useFetch(respond({ error: { code: 'x', message: 'x' } }, status))
  expect(await createApi().stop(1)).toEqual({ ok: false, error })
})

it('rejects answers that are not GarbageGo JSON', async () => {
  useFetch(respond('<!doctype html>'))
  expect(await createApi().stop(1)).toEqual({ ok: false, error: { kind: 'badResponse' } })
  useFetch(respond({ hello: 'world' }))
  expect(await createApi().stop(1)).toEqual({ ok: false, error: { kind: 'badResponse' } })
})

it('never retries: a repeated /chat costs money', async () => {
  const fetch = useFetch(vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))
  expect(await createApi().chat('問', ORIGIN, [])).toEqual({ ok: false, error: { kind: 'unreachable' } })
  expect(fetch).toHaveBeenCalledTimes(1)
})

it('gives up when the backend does not answer in time', async () => {
  const aborted = new AbortController()
  vi.spyOn(AbortSignal, 'timeout').mockReturnValue(aborted.signal)
  useFetch(
    (_: string, { signal }: RequestInit) =>
      new Promise((_, reject) => signal!.addEventListener('abort', () => reject(signal!.reason))),
  )
  const result = createApi().recommend(ORIGIN)
  aborted.abort(new DOMException('timed out', 'TimeoutError'))
  expect(await result).toEqual({ ok: false, error: { kind: 'timeout' } })
  expect(AbortSignal.timeout).toHaveBeenCalledWith(20_000)
})
