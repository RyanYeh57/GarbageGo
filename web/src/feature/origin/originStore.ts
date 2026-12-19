import { createStore } from '../../core/mvi'
import type { Locator } from '../../data/location'
import type { Origin } from '../../data/models'

export interface OriginState {
  locating: boolean
  message: string | null
}

export type OriginIntent = { type: 'locate' } | { type: 'located' } | { type: 'failed'; message: string }

export const reduceOrigin = (_: OriginState, intent: OriginIntent): OriginState => ({
  locating: intent.type === 'locate',
  message: intent.type === 'failed' ? intent.message : null,
})

const MESSAGES = {
  denied: '瀏覽器沒有允許使用位置。可以到網址列旁的網站設定打開，或直接在地圖上選位置。',
  unavailable: '暫時抓不到位置。請確認裝置的定位已開啟，或在地圖上選位置。',
}

/** 「出發位置」和「定位授權」兩個畫面共用：都是為了拿到出發位置。 */
export const createOrigin = (locator: Locator, onLocated: (origin: Origin) => void) =>
  createStore<OriginState, OriginIntent>({ locating: false, message: null }, reduceOrigin, async (intent, { send }) => {
    if (intent.type !== 'locate') return
    const result = await locator.current()
    if (typeof result === 'string') return send({ type: 'failed', message: MESSAGES[result] })
    send({ type: 'located' })
    onLocated(result)
  })

/** 選好位置後要回去的頁（網址的 `?next=`）；只收站內路徑，其他都回首頁。 */
export function returnPath(search: string): string {
  const next = new URLSearchParams(search).get('next') ?? ''
  return /^\/(?![/\\])/.test(next) ? next : '/'
}

/** 在選位置的幾個畫面之間換頁時，把 `?next=` 帶著走。 */
export const withNext = (path: string, next: string) =>
  next === '/' ? path : `${path}?next=${encodeURIComponent(next)}`
