import { createStore, type Store } from '../core/mvi'
import type { Origin, RecommendationResponse, StopCandidate } from './models'

/**
 * 畫面之間共用的暫時狀態，放在記憶體。
 * 只有出發位置另外存在這個分頁的 sessionStorage：重新整理還在，關掉分頁就清掉（AGENTS.md §9.4，2026-12-19 使用者選定）。
 */
export interface Session {
  origin: Origin | null
  /** 最近一次推薦。附近清單用它補上步行時間，因為 `/stops/nearby` 沒有這個欄位。 */
  recommendation: RecommendationResponse | null
  /** 500 公尺內的站，由近到遠；順序決定站號 01、02、03。 */
  nearby: StopCandidate[]
  /** 開發版的模擬時間，例如 `2026-11-17T18:49:00`（臺北時間）；null 就是用現在時間。 */
  simulatedAt: string | null
}

export type SessionIntent =
  | { type: 'originChosen'; origin: Origin }
  | { type: 'recommended'; recommendation: RecommendationResponse | null }
  | { type: 'nearbyLoaded'; stops: StopCandidate[] }
  | { type: 'simulatedAtChanged'; simulatedAt: string | null }

export type SessionStore = Store<Session, SessionIntent>

const FORGET = { recommendation: null, nearby: [] }

function reduce(state: Session, intent: SessionIntent): Session {
  switch (intent.type) {
    case 'originChosen':
      return { ...state, ...FORGET, origin: intent.origin }
    case 'recommended':
      return { ...state, recommendation: intent.recommendation }
    case 'nearbyLoaded':
      return { ...state, nearby: intent.stops }
    case 'simulatedAtChanged':
      return { ...state, ...FORGET, simulatedAt: intent.simulatedAt }
  }
}

export const createSession = (initial: Partial<Session> = {}): SessionStore =>
  createStore<Session, SessionIntent>({ origin: null, simulatedAt: null, ...FORGET, ...initial }, reduce)

const ORIGIN_KEY = 'garbagego.origin'

/** 只用到的那幾個 Storage 方法，測試可以換成假的。 */
export type OriginStorage = Pick<Storage, 'getItem' | 'setItem'>

/** 這個分頁的 sessionStorage；瀏覽器擋掉（例如隱私模式）就是 null。 */
function tabStorage(): OriginStorage | null {
  try {
    return window.sessionStorage
  } catch {
    return null
  }
}

function readOrigin(storage: OriginStorage | null): Origin | null {
  try {
    const value: unknown = JSON.parse(storage?.getItem(ORIGIN_KEY) ?? 'null')
    const { lat, lon } = (value ?? {}) as Record<string, unknown>
    return typeof lat === 'number' && typeof lon === 'number' && Number.isFinite(lat) && Number.isFinite(lon)
      ? { lat, lon }
      : null
  } catch {
    return null
  }
}

/** App 用的 session：一開始讀回存著的出發位置，之後位置一變就存起來（只存經緯度）。存不了就只放記憶體。 */
export function createRememberedSession(storage: OriginStorage | null = tabStorage()): SessionStore {
  const session = createSession({ origin: readOrigin(storage) })
  let saved = session.get().origin
  session.subscribe(() => {
    const { origin } = session.get()
    if (origin === saved || !origin) return
    saved = origin
    try {
      storage?.setItem(ORIGIN_KEY, JSON.stringify({ lat: origin.lat, lon: origin.lon }))
    } catch {
      // Storage full or blocked: the origin still lives in memory for this page.
    }
  })
  return session
}

export function stationNumber(nearby: StopCandidate[], stopId: number): string | null {
  const index = nearby.findIndex((stop) => stop.id === stopId)
  return index < 0 ? null : String(index + 1).padStart(2, '0')
}

/** 這一站在最近一次推薦裡的角色。 */
export type StopRole = 'primary' | 'alternative' | 'other'

export function roleOf(recommendation: RecommendationResponse | null, stopId: number): StopRole {
  if (recommendation?.primary?.stop.id === stopId) return 'primary'
  return recommendation?.alternatives.some((item) => item.stop.id === stopId) ? 'alternative' : 'other'
}
