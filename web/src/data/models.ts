// 欄位以 docs/architecture/api-reference.md 為準。後端之後可能加新的列舉值，所以用到時都要有預設情況。

export interface Origin {
  lat: number
  lon: number
}

export type WasteKind = 'general' | 'recycle'
export type EtaStatus = 'live' | 'historical' | 'schedule_only' | 'stale' | 'passed' | 'maybe_passed' | 'no_data'
export type GeocodeLevel = 'exact' | 'approx_suffix' | 'approx_base_number' | 'approx_nearby_number'
export type Risk = 'gps_stale' | 'historical_only' | 'schedule_only' | 'approx_location' | 'walk_fallback'

/** start、end 是 `HH:mm:ss`（臺北時間）。 */
export interface ScheduleSlot {
  kind: WasteKind
  start: string
  end: string
}

/** weekday：1＝星期一 … 7＝星期日。 */
export interface WeeklySlot extends ScheduleSlot {
  weekday: number
}

export interface Stop {
  id: number
  area: string
  village: string
  address: string
  lat: number
  lon: number
  geocode_level: GeocodeLevel
}

export interface StopCandidate extends Stop {
  today_slots: ScheduleSlot[]
  distance_m: number
}

export interface StopDetail extends Stop {
  car_licence: string
  weekly: WeeklySlot[]
}

/** 時間都是帶時區的 ISO 8601。 */
export interface EtaEstimate {
  status: EtaStatus
  eta: string | null
  eta_low: string | null
  eta_high: string | null
  data_time: string | null
  scheduled_start: string | null
  scheduled_end: string | null
  method: string | null
  seen_at: string | null
}

export interface WalkEstimate {
  duration_s: number
  distance_m: number
  method: 'valhalla' | 'fallback'
}

/** coordinates 是 `[lon, lat]`，經度在前。 */
export interface WalkRoute extends WalkEstimate {
  coordinates: [number, number][]
}

export interface RecommendationItem {
  stop: StopCandidate
  walk: WalkEstimate
  eta: EtaEstimate
  slack_s: number | null
  feasible: boolean
  risks: Risk[]
  reason: string
}

export interface RecommendationResponse {
  at: string
  primary: RecommendationItem | null
  alternatives: RecommendationItem[]
  message: string | null
}

export interface ChatToolResult {
  tool: string
  result?: unknown
  error?: string
}

export interface ChatResponse {
  reply: string
  tool_results: ChatToolResult[]
  at: string
}

/** 送回 `/chat` 的前一輪問答（後端不存對話）。 */
export interface ChatTurn {
  question: string
  reply: string
}

export interface Health {
  status: 'ok'
  db: 'ok' | 'error'
  latest_gps_at: string | null
}
