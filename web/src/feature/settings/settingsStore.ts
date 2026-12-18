import { createStore } from '../../core/mvi'
import type { Api, ApiError } from '../../data/api'
import type { SessionStore } from '../../data/session'
import { dateTimeText } from '../../domain/text'

export type ConnectionCheck =
  /** latestGps：資料庫裡最新一筆 GPS 的日期時間。 */
  | { type: 'connected'; latestGps: string | null }
  | { type: 'databaseDown' }
  | { type: 'failed'; error: ApiError }

export interface SettingsState {
  /** 「2026-11-23 18:49」，空白就是用現在時間。 */
  simulatedAt: string
  applying: boolean
  error: string | null
  applied: ConnectionCheck | null
}

export type SettingsIntent =
  | { type: 'simulatedAtChanged'; text: string }
  | { type: 'apply' }
  | { type: 'applied'; check: ConnectionCheck }
  | { type: 'editAgain' }

/** 格式不對時回 null；value 是 null 代表用現在時間。 */
export function parseSimulatedAt(text: string): { value: string | null } | null {
  const trimmed = text.trim()
  if (!trimmed) return { value: null }
  if (!/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/.test(trimmed)) return null
  const value = `${trimmed.replace(' ', 'T')}:00`
  const parsed = new Date(`${value}Z`)
  // 「2026-02-31」這種日期會被自動進位，轉回來不一樣就是不存在的時間。
  return !Number.isNaN(parsed.getTime()) && parsed.toISOString().startsWith(value) ? { value } : null
}

export function reduceSettings(state: SettingsState, intent: SettingsIntent): SettingsState {
  switch (intent.type) {
    case 'simulatedAtChanged':
      return { ...state, simulatedAt: intent.text, error: null }
    case 'apply':
      return parseSimulatedAt(state.simulatedAt)
        ? { ...state, applying: true, error: null }
        : { ...state, error: '模擬時間的格式是 2026-11-23 18:49，留空就用現在時間。' }
    case 'applied':
      return { ...state, applying: false, applied: intent.check }
    case 'editAgain':
      return { ...state, applied: null }
  }
}

export function createSettings(api: Api, session: SessionStore) {
  const current = session.get().simulatedAt?.slice(0, 16).replace('T', ' ') ?? ''
  return createStore<SettingsState, SettingsIntent>(
    { simulatedAt: current, applying: false, error: null, applied: null },
    reduceSettings,
    async (intent, { get, send }) => {
      const simulatedAt = parseSimulatedAt(get().simulatedAt)
      if (intent.type !== 'apply' || !simulatedAt) return
      session.send({ type: 'simulatedAtChanged', simulatedAt: simulatedAt.value })
      const health = await api.health()
      const check: ConnectionCheck = !health.ok
        ? { type: 'failed', error: health.error }
        : health.value.db !== 'ok'
          ? { type: 'databaseDown' }
          : { type: 'connected', latestGps: health.value.latest_gps_at && dateTimeText(health.value.latest_gps_at) }
      send({ type: 'applied', check })
    },
  )
}
