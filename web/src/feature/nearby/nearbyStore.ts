import { createLatest, createStore } from '../../core/mvi'
import type { Api, ApiError } from '../../data/api'
import type { StopCandidate } from '../../data/models'
import { roleOf, stationNumber, type Session, type SessionStore, type StopRole } from '../../data/session'
import { NEARBY_RADIUS_M, SERVICE_RADIUS_M, shortAddress, todayText, walkMinutes } from '../../domain/text'

export interface NearbyState {
  area: string | null
  content: { type: 'loading' } | { type: 'ready' } | { type: 'outOfService' } | { type: 'failed'; error: ApiError }
}

export type NearbyIntent =
  | { type: 'load' }
  | { type: 'loaded'; stops: StopCandidate[] }
  | { type: 'failed'; error: ApiError }

export function reduceNearby(state: NearbyState, intent: NearbyIntent): NearbyState {
  switch (intent.type) {
    case 'load':
      return { ...state, content: { type: 'loading' } }
    case 'loaded':
      return intent.stops.length
        ? { area: intent.stops[0].area, content: { type: 'ready' } }
        : { area: '不在服務範圍', content: { type: 'outOfService' } }
    case 'failed':
      return { ...state, content: { type: 'failed', error: intent.error } }
  }
}

/** 站點清單放在 session：首頁、地圖和詳情都用同一份，站號才會一致。 */
export function createNearby(api: Api, session: SessionStore) {
  const latest = createLatest()
  return createStore<NearbyState, NearbyIntent>(
    { area: null, content: { type: 'loading' } },
    reduceNearby,
    async (intent, { send }) => {
      const { origin } = session.get()
      if (intent.type !== 'load' || !origin) return
      const signal = latest.next()
      const result = await api.nearby(origin, SERVICE_RADIUS_M, signal)
      if (signal.aborted) return
      if (!result.ok) return send({ type: 'failed', error: result.error })
      session.send({
        type: 'nearbyLoaded',
        stops: result.value.filter((stop) => stop.distance_m <= NEARBY_RADIUS_M),
      })
      send({ type: 'loaded', stops: result.value })
    },
  )
}

export interface NearbyRow {
  id: number
  number: string
  title: string
  meta: string
  role: StopRole
}

export function nearbyRows({ nearby, recommendation }: Session): NearbyRow[] {
  return nearby.map((stop) => {
    const role = roleOf(recommendation, stop.id)
    const item = [recommendation?.primary, ...(recommendation?.alternatives ?? [])].find((it) => it?.stop.id === stop.id)
    return {
      id: stop.id,
      number: stationNumber(nearby, stop.id) ?? '',
      title: shortAddress(stop),
      meta: item
        ? `${role === 'primary' ? '推薦' : '備選'} · 步行約 ${walkMinutes(item.walk.duration_s)} 分鐘`
        : todayText(stop),
      role,
    }
  })
}
