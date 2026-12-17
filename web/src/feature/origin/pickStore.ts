import { createLatest, createStore } from '../../core/mvi'
import type { Api } from '../../data/api'
import type { Origin } from '../../data/models'
import { placeText, SERVICE_RADIUS_M } from '../../domain/text'

/** 沒選過位置時，地圖從臺中車站開始。 */
export const TAICHUNG_STATION: Origin = { lat: 24.1369, lon: 120.6869 }

export type PickPlace =
  | { type: 'looking' }
  | { type: 'found'; name: string }
  | { type: 'outOfService' }
  /** 查不到地名，但仍然可以用這個點查詢。 */
  | { type: 'unknown' }

export interface PickState {
  center: Origin
  place: PickPlace
}

export type PickIntent = { type: 'moved'; center: Origin } | { type: 'named'; place: PickPlace }

export const reducePick = (state: PickState, intent: PickIntent): PickState =>
  intent.type === 'moved'
    ? { center: intent.center, place: { type: 'looking' } }
    : { ...state, place: intent.place }

export function createPick(api: Api, start: Origin, settleMs = 400) {
  const latest = createLatest()
  return createStore<PickState, PickIntent>(
    { center: start, place: { type: 'looking' } },
    reducePick,
    async (intent, { send }) => {
      if (intent.type !== 'moved') return
      const signal = latest.next()
      await new Promise((resolve) => setTimeout(resolve, settleMs)) // 等地圖停下來再查
      if (signal.aborted) return
      const result = await api.nearby(intent.center, SERVICE_RADIUS_M, signal)
      if (signal.aborted) return
      const place: PickPlace = !result.ok
        ? { type: 'unknown' }
        : result.value.length
          ? { type: 'found', name: placeText(result.value[0]) }
          : { type: 'outOfService' }
      send({ type: 'named', place })
    },
  )
}
