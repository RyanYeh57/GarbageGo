import { createLatest, createStore } from '../../core/mvi'
import type { Api, ApiError } from '../../data/api'
import type { EtaStatus, StopDetail } from '../../data/models'
import type { SessionStore } from '../../data/session'
import { etaDisplay, type EtaDisplay } from '../../domain/eta'
import { currentTime, todaySlotsText, weekdayOf } from '../../domain/text'
import { weeklySchedule, type WeeklySchedule } from '../../domain/weekly'

export type StopState =
  | { type: 'loading' }
  | { type: 'failed'; error: ApiError }
  | {
      type: 'ready'
      stop: StopDetail
      eta: EtaDisplay
      /** 今天的表定時段與種類；今天不收時是 null。 */
      today: string | null
      weekly: WeeklySchedule
      /** 主要按鈕給哪一個：確定來得及才優先帶去步行路線。 */
      mainAction: 'walk' | 'nearby'
      /** 車還可能會來，值得走過去。 */
      canWalk: boolean
    }

export type StopIntent = { type: 'load' } | { type: 'finished'; state: StopState }

const WORTH_WALKING: EtaStatus[] = ['live', 'historical', 'stale', 'schedule_only']

export const reduceStop = (_: StopState, intent: StopIntent): StopState =>
  intent.type === 'load' ? { type: 'loading' } : intent.state

export function createStop(api: Api, session: SessionStore, stopId: number) {
  const latest = createLatest()
  return createStore<StopState, StopIntent>({ type: 'loading' }, reduceStop, async (intent, { send }) => {
    if (intent.type !== 'load') return
    const signal = latest.next()
    const [stop, eta] = await Promise.all([api.stop(stopId, signal), api.eta(stopId, signal)])
    if (signal.aborted) return
    if (!stop.ok) return send({ type: 'finished', state: { type: 'failed', error: stop.error } })
    if (!eta.ok) return send({ type: 'finished', state: { type: 'failed', error: eta.error } })
    const { status } = eta.value
    const weekday = weekdayOf(currentTime(session.get().simulatedAt))
    send({
      type: 'finished',
      state: {
        type: 'ready',
        stop: stop.value,
        eta: etaDisplay(eta.value),
        today:
          status === 'no_data' ? null : todaySlotsText(stop.value.weekly.filter((slot) => slot.weekday === weekday)),
        weekly: weeklySchedule(stop.value.weekly),
        mainAction: status === 'live' || status === 'schedule_only' ? 'walk' : 'nearby',
        canWalk: WORTH_WALKING.includes(status),
      },
    })
  })
}
