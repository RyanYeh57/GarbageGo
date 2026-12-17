import { createStore, type Store } from '../core/mvi'
import type { Origin, RecommendationResponse, StopCandidate } from './models'

/** 畫面之間共用的暫時狀態。只放記憶體：出發位置不寫進瀏覽器儲存空間，重新整理就沒了（AGENTS.md §9.4）。 */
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
