import type { Api, ApiError, Result } from '../data/api'
import type {
  EtaEstimate, RecommendationItem, RecommendationResponse, StopCandidate, StopDetail, WalkRoute,
} from '../data/models'

/** 2026-11-23 是星期一。 */
export const at = (time: string) => `2026-11-23T${time}:00+08:00`

export const ORIGIN = { lat: 24.148, lon: 120.674 }

export const slot = (kind: 'general' | 'recycle', start: string, end: string) => ({
  kind,
  start: `${start}:00`,
  end: `${end}:00`,
})

export const stop = (id: number, overrides: Partial<StopCandidate> = {}): StopCandidate => ({
  id,
  area: '西區',
  village: '示範里',
  address: `臺中市西區示範路${id}號`,
  lat: 24.1481,
  lon: 120.6742,
  geocode_level: 'exact',
  today_slots: [slot('general', '19:00', '19:10'), slot('recycle', '19:00', '19:10')],
  distance_m: 75,
  ...overrides,
})

export const stopDetail = (id: number): StopDetail => {
  const { today_slots: _, distance_m: __, ...base } = stop(id)
  return { ...base, car_licence: 'TEST-0001', weekly: [{ weekday: 1, ...slot('general', '19:00', '19:10') }] }
}

export const NO_ETA: EtaEstimate = {
  status: 'no_data',
  eta: null,
  eta_low: null,
  eta_high: null,
  data_time: null,
  scheduled_start: null,
  scheduled_end: null,
  method: null,
  seen_at: null,
}

export const liveEta: EtaEstimate = {
  ...NO_ETA,
  status: 'live',
  eta: at('19:04'),
  eta_low: at('19:01'),
  eta_high: at('19:08'),
  data_time: at('18:48'),
  scheduled_start: at('19:00'),
  scheduled_end: at('19:10'),
  method: 'delay_shift',
}

export const scheduleEta: EtaEstimate = {
  ...NO_ETA,
  status: 'schedule_only',
  eta: at('19:45'),
  eta_low: at('19:31'),
  eta_high: at('19:59'),
  scheduled_start: at('19:40'),
  scheduled_end: at('19:50'),
  method: 'schedule',
}

export const item = (id: number, overrides: Partial<RecommendationItem> = {}): RecommendationItem => ({
  stop: stop(id),
  walk: { duration_s: 120, distance_m: 75, method: 'valhalla' },
  eta: liveEta,
  slack_s: 600,
  feasible: true,
  risks: [],
  reason: '走路 2 分鐘，車子預計 19:04 到。',
  ...overrides,
})

export const recommendation = (overrides: Partial<RecommendationResponse> = {}): RecommendationResponse => ({
  at: at('18:49'),
  primary: item(1),
  alternatives: [item(3, { eta: scheduleEta, walk: { duration_s: 240, distance_m: 220, method: 'valhalla' } })],
  message: null,
  ...overrides,
})

export const walkRoute: WalkRoute = {
  duration_s: 120,
  distance_m: 75,
  method: 'valhalla',
  coordinates: [[120.674, 24.148], [120.6742, 24.1481]],
}

export const ok = <T>(value: T): Result<T> => ({ ok: true, value })
export const failed = (error: ApiError): Result<never> => ({ ok: false, error })

/** 假後端，記錄呼叫次數；不是真的 API。 */
export function fakeApi(overrides: Partial<Api> = {}) {
  const calls: string[] = []
  const api: Api = {
    health: async () => ok({ status: 'ok', db: 'ok', latest_gps_at: at('18:48') }),
    nearby: async () => ok([stop(1), stop(2), stop(3), stop(9, { distance_m: 900 })]),
    stop: async (id) => ok(stopDetail(id)),
    eta: async () => ok(liveEta),
    walk: async () => ok(walkRoute),
    recommend: async () => ok(recommendation()),
    chat: async () => ok({ reply: '先去示範路 1 號。', tool_results: [], at: at('18:49') }),
    ...overrides,
  }
  for (const key of Object.keys(api) as (keyof Api)[]) {
    const original = api[key] as (...args: any[]) => any
    ;(api as any)[key] = (...args: any[]) => {
      calls.push(key)
      return original(...args)
    }
  }
  return { api, calls }
}

/** 等所有已經排進去的 promise 跑完。 */
export const settle = () => new Promise((resolve) => setTimeout(resolve, 0))
