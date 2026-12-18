import type { ScheduleSlot, Stop, StopCandidate } from '../data/models'

/** 推薦與附近清單的範圍，和後端 `/recommendations` 的預設一致。 */
export const NEARBY_RADIUS_M = 500
/** 用最近的收運點判斷行政區；API 上限 2 公里，這個範圍內都沒有就當作不在服務範圍。 */
export const SERVICE_RADIUS_M = 2000
/** `/stops/nearby` 一次最多回 50 個。滿了就代表後面可能還有，不能說「附近有 50 個」。 */
const NEARBY_LIMIT = 50

export const nearbyCountText = (count: number, unit: string) =>
  `${count >= NEARBY_LIMIT ? '最近' : '附近'} ${count} ${unit}`

export const nearbyRangeText = (count: number) =>
  count >= NEARBY_LIMIT ? '只列出最近的站' : `搜尋範圍 ${NEARBY_RADIUS_M} 公尺`

const WEEKDAYS = '一二三四五六日'

/** weekday：1＝星期一 … 7＝星期日。 */
export const weekdayName = (weekday: number) => WEEKDAYS[weekday - 1] ?? ''

/** 臺灣固定 UTC+8、沒有日光節約時間：平移後用 UTC 的欄位，就不受使用者電腦的時區影響。 */
function taipei(time: string | Date) {
  const shifted = new Date(new Date(time).getTime() + 8 * 3600_000)
  return {
    month: shifted.getUTCMonth() + 1,
    day: shifted.getUTCDate(),
    weekday: shifted.getUTCDay() || 7,
    clock: shifted.toISOString().slice(11, 16),
  }
}

/** 現在時間；開發版有設定模擬時間時用模擬時間。 */
export const currentTime = (simulatedAt: string | null) => (simulatedAt ? new Date(`${simulatedAt}+08:00`) : new Date())

export const weekdayOf = (time: string | Date) => taipei(time).weekday

export const clock = (time: string | Date) => taipei(time).clock

/** 開始等於結束時只寫一個時刻（班表常見）。 */
export const clockRange = (start: string, end: string) => (start === end ? start : `${start}–${end}`)

export function dateText(time: string | Date): string {
  const { month, day, weekday } = taipei(time)
  return `${month} 月 ${day} 日 週${weekdayName(weekday)}`
}

export const dateTimeText = (time: string | Date) => `${dateText(time)} ${clock(time)}`

/** 和後端 `reason` 同樣的進位方式，兩邊的分鐘數才會一致。 */
export const walkMinutes = (seconds: number) => Math.max(1, Math.round(seconds / 60))

export const distanceText = (meters: number) => (meters < 1000 ? `${meters} m` : `${(meters / 1000).toFixed(1)} km`)

export function slackText(seconds: number | null): string | null {
  if (seconds == null) return null
  if (seconds < 60) return '現在出發剛好趕上，沒有餘裕。'
  return `現在出發，預估有 ${Math.floor(seconds / 60)} 分鐘餘裕。`
}

export const areaText = (area: string) => `臺中市${area}`

/** 「臺中市西區 · 示範里」。 */
export const placeText = (stop: Stop) => `${areaText(stop.area)} · ${stop.village}`

/** 畫面已經另外顯示行政區，所以地址去掉市、區、里，並在數字兩側留空。 */
export function shortAddress({ address, area, village }: Pick<Stop, 'address' | 'area' | 'village'>): string {
  let text = address.trim()
  for (const prefix of ['臺中市', '台中市', area, village]) {
    if (prefix && text.startsWith(prefix)) text = text.slice(prefix.length)
  }
  if (!text.trim()) return address
  return text.replace(/(?<=\p{Script=Han})(?=\d)|(?<=\d)(?=\p{Script=Han})/gu, ' ').trim()
}

const KIND_LABELS: Record<string, string> = { general: '一般垃圾', recycle: '資源回收' }

export const kindLabel = (kind: string) => KIND_LABELS[kind] ?? '其他'

export const slotRange = (slot: ScheduleSlot) => clockRange(slot.start.slice(0, 5), slot.end.slice(0, 5))

export const unique = <T>(values: T[]) => [...new Set(values)]

/** 依 key 分組，保留第一次出現的順序。 */
export function groupBy<T, K>(values: T[], key: (value: T) => K): [K, T[]][] {
  const groups = new Map<K, T[]>()
  for (const value of values) {
    const group = groups.get(key(value))
    if (group) group.push(value)
    else groups.set(key(value), [value])
  }
  return [...groups]
}

/** 今天的時段，同一時間的種類合併；今天不收時是 null。 */
export function todaySlotsText(slots: ScheduleSlot[]): string | null {
  return (
    groupBy(slots, slotRange)
      .map(([range, same]) => `${range} · ${unique(same.map((slot) => kindLabel(slot.kind))).join('、')}`)
      .join('；') || null
  )
}

/** 附近清單沒有 ETA，只能寫今天的表定時段；距離是直線，不是步行。 */
export function todayText(stop: StopCandidate): string {
  const general = stop.today_slots.filter((slot) => slot.kind === 'general')
  const schedule = general.length
    ? `表定 ${general.map(slotRange).join('、')}`
    : stop.today_slots.length
      ? '今天只收資源回收'
      : '今天沒有表定清運'
  return `${schedule} · 直線 ${distanceText(stop.distance_m)}`
}
