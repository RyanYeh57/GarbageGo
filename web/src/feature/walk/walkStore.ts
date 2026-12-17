import { createLatest, createStore } from '../../core/mvi'
import type { Api, ApiError } from '../../data/api'
import type { Origin, StopDetail } from '../../data/models'
import type { SessionStore } from '../../data/session'
import { etaDisplay, type EtaDisplay } from '../../domain/eta'
import { distanceText, walkMinutes } from '../../domain/text'

export type WalkState =
  | { type: 'loading' }
  | { type: 'failed'; error: ApiError }
  | {
      type: 'ready'
      stop: StopDetail
      eta: EtaDisplay
      minutes: number
      distance: string
      /** 沿街路線；只有直線粗估時是 null，不畫線。 */
      path: Origin[] | null
    }

export type WalkIntent = { type: 'load' } | { type: 'finished'; state: WalkState }

export const reduceWalk = (_: WalkState, intent: WalkIntent): WalkState =>
  intent.type === 'load' ? { type: 'loading' } : intent.state

export function createWalk(api: Api, session: SessionStore, stopId: number) {
  const latest = createLatest()

  async function load(origin: Origin, signal: AbortSignal): Promise<WalkState> {
    const etaCall = api.eta(stopId, signal)
    const stop = await api.stop(stopId, signal)
    if (!stop.ok) return { type: 'failed', error: stop.error }
    const walk = await api.walk(origin, stop.value, signal)
    if (!walk.ok) return { type: 'failed', error: walk.error }
    const eta = await etaCall
    if (!eta.ok) return { type: 'failed', error: eta.error }
    return {
      type: 'ready',
      stop: stop.value,
      eta: etaDisplay(eta.value),
      minutes: walkMinutes(walk.value.duration_s),
      distance: distanceText(walk.value.distance_m),
      path: walk.value.method === 'valhalla' ? walk.value.coordinates.map(([lon, lat]) => ({ lat, lon })) : null,
    }
  }

  return createStore<WalkState, WalkIntent>({ type: 'loading' }, reduceWalk, async (intent, { send }) => {
    const { origin } = session.get()
    if (intent.type !== 'load' || !origin) return
    const signal = latest.next()
    const state = await load(origin, signal)
    if (!signal.aborted) send({ type: 'finished', state })
  })
}
