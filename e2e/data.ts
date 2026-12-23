import type { StopCandidate, RecommendationItem, StopDetail, RecommendationResponse } from '../web/src/data/models'

// 取自 web/src/test/fixtures.ts 的 ORIGIN。只使用合成站點。
export const P = { lat: 24.148, lon: 120.674 }
export const question = '附近哪裡可以倒垃圾？'
export const followUp = '還有其他站嗎？'
export const sunday = '2026-12-20T17:00:00+08:00'
const at = '2026-12-22T17:00:00+08:00'
export const noService = '附近 500 公尺內今天沒有收一般垃圾的點。'

function station(id: number, address: string, lat: number, lon: number, minute: number, distance: number) {
  const slot = { kind: 'general' as const, start: session(minute), end: session(minute + 5) }
  function session(m: number) { return '17:' + m + ':00' }
  const base = { id, area: '西區', village: '測試里', address, lat, lon, geocode_level: 'exact' as const }
  const stop: StopCandidate = { ...base, today_slots: [slot], distance_m: distance }
  const detail: StopDetail = { ...base, weekly: [{ weekday: 2, ...slot }], car_licence: 'TEST-' + id }
  const start = at.replace('17:00:00', slot.start)
  const end = at.replace('17:00:00', slot.end)
  const item: RecommendationItem = {
    stop, walk: { method: 'valhalla', duration_s: distance, distance_m: distance },
    eta: {
      status: 'schedule_only', method: 'schedule', scheduled_start: start, scheduled_end: end,
      eta: start, eta_low: start, eta_high: end, data_time: null, seen_at: null,
    },
    slack_s: minute * 60 - distance, feasible: true, risks: ['schedule_only'], reason: '依表定時段估算。',
  }
  return { stop, detail, item, reply: '建議前往' + address + '。' }
}

export const A = station(901, '測試甲路口', 24.1485, 120.6746, 20, 120)
export const B = station(902, '測試乙路口', 24.1492, 120.6751, 35, 240)
export const normal: RecommendationResponse = { at, primary: A.item, alternatives: [B.item], message: null }
export const empty = { at: sunday, primary: null, alternatives: [], message: noService }
export const walk = { ...A.item.walk, coordinates: [[P.lon, P.lat], [A.stop.lon, A.stop.lat]] }
export function answer(site: typeof A) {
  const result = { ...normal, primary: site.item, alternatives: [] }
  return { at, reply: site.reply, tool_results: [{ tool: 'recommend_stops', result }] }
}
