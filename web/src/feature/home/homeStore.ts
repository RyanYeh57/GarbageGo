import { createLatest, createStore } from '../../core/mvi'
import type { Api, ApiError } from '../../data/api'
import type { RecommendationItem } from '../../data/models'
import type { SessionStore } from '../../data/session'
import { NEARBY_RADIUS_M, SERVICE_RADIUS_M } from '../../domain/text'

export type HomeContent =
  | { type: 'loading' }
  | {
      type: 'recommended'
      primary: RecommendationItem
      alternatives: RecommendationItem[]
      /** 500 公尺內有幾站；查不到時是 null。 */
      nearbyCount: number | null
      queriedAt: string
    }
  | { type: 'nothing'; message: string; outOfService: boolean }
  | { type: 'failed'; error: ApiError }

export interface HomeState {
  /** 行政區，例如「西區」；還不知道時是 null。 */
  area: string | null
  refreshing: boolean
  content: HomeContent
  /** 目前內容是用哪個位置和時間查的、什麼時候查的。 */
  loadedFor: string | null
  loadedAt: number
  /** 已經帶使用者去選過一次出發位置，之後不再自動帶過去。 */
  askedForOrigin: boolean
}

export type HomeIntent =
  /** 進到畫面，或分頁回到前景。 */
  | { type: 'shown' }
  | { type: 'refresh' }
  | { type: 'askedForOrigin' }
  | { type: 'loading'; query: string }
  | { type: 'loaded'; query: string; at: number; area: string | null; content: HomeContent }

const INITIAL: HomeState = {
  area: null,
  refreshing: false,
  content: { type: 'loading' },
  loadedFor: null,
  loadedAt: 0,
  askedForOrigin: false,
}

/** 結果放太久就重查，因為「現在出發還有幾分鐘」會過期。 */
const FRESH_MS = 60_000

export function reduceHome(state: HomeState, intent: HomeIntent): HomeState {
  switch (intent.type) {
    case 'askedForOrigin':
      return { ...state, askedForOrigin: true }
    case 'loading': {
      // 同一個位置重查時留著舊內容，只轉圈圈；換了位置或上次失敗就整頁重來。
      const keep = intent.query === state.loadedFor && state.content.type !== 'failed'
      return keep ? { ...state, refreshing: true } : { ...state, refreshing: false, content: { type: 'loading' } }
    }
    case 'loaded':
      return {
        ...state,
        area: intent.area,
        refreshing: false,
        content: intent.content,
        loadedFor: intent.query,
        loadedAt: intent.at,
      }
    case 'shown':
    case 'refresh':
      return state
  }
}

export function createHome(api: Api, session: SessionStore, now: () => number = Date.now) {
  const latest = createLatest()
  let loading: string | null = null

  return createStore<HomeState, HomeIntent>(INITIAL, reduceHome, (intent, { get, send }) => {
    if (intent.type !== 'shown' && intent.type !== 'refresh') return
    const { origin, simulatedAt, recommendation } = session.get()
    if (!origin) return
    const query = JSON.stringify([origin, simulatedAt])
    if (loading === query) return
    const { loadedFor, loadedAt } = get()
    const fresh = loadedFor === query && recommendation !== null && now() - loadedAt < FRESH_MS
    if (intent.type === 'shown' && fresh) return
    void load(query, origin)

    async function load(query: string, from: NonNullable<typeof origin>) {
      const signal = latest.next()
      loading = query
      send({ type: 'loading', query })
      const [nearby, recommendation] = await Promise.all([
        api.nearby(from, SERVICE_RADIUS_M, signal),
        api.recommend(from, signal),
      ])
      if (signal.aborted) return
      loading = null

      const around = nearby.ok ? nearby.value : null
      const close = around?.filter((stop) => stop.distance_m <= NEARBY_RADIUS_M) ?? []
      session.send({ type: 'nearbyLoaded', stops: close })
      session.send({ type: 'recommended', recommendation: recommendation.ok ? recommendation.value : null })

      let content: HomeContent
      if (!recommendation.ok) {
        content = { type: 'failed', error: recommendation.error }
      } else if (recommendation.value.primary) {
        const { primary, alternatives, at } = recommendation.value
        content = { type: 'recommended', primary, alternatives, nearbyCount: around && close.length, queriedAt: at }
      } else if (around?.length === 0) {
        content = {
          type: 'nothing',
          outOfService: true,
          message: '這個位置 2 公里內沒有收運點。目前只提供臺中市的清運資料，請換個出發地點。',
        }
      } else {
        content = {
          type: 'nothing',
          outOfService: false,
          message: recommendation.value.message ?? '附近 500 公尺內，依目前的步行時間與班次，沒有能趕上的收運點。',
        }
      }
      const area =
        around?.[0]?.area ??
        (content.type === 'recommended' ? content.primary.stop.area : around ? '不在服務範圍' : null)
      send({ type: 'loaded', query, at: now(), area, content })
    }
  })
}

export type HomeStore = ReturnType<typeof createHome>
