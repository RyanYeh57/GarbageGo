import type { EtaEstimate } from '../data/models'
import { clock, clockRange, weekdayName, weekdayOf } from './text'

export type EtaTone = 'live' | 'history' | 'caution' | 'gone'

/**
 * ETA 在畫面上怎麼寫（docs/specs/2026-12-17-web-app-design.md §4，和 Android 版相同）。
 *
 * isEstimate 為 true 時 time 是推估抵達的範圍；false 時是表定時段，文字一定要寫「表定」。
 */
export interface EtaDisplay {
  tone: EtaTone
  badge: string
  label: string
  shortLabel: string
  time: string | null
  isEstimate: boolean
  /** 這個時間是怎麼來的。 */
  source: string | null
  /** 車輛 GPS 的狀況，一行。 */
  gps: string | null
  /** 需要提醒使用者的限制。 */
  notice: string | null
}

type Wording = Pick<EtaDisplay, 'tone' | 'badge' | 'gps' | 'notice'>

const range = (start: string | null, end: string | null) =>
  start ? clockRange(clock(start), clock(end ?? start)) : null

const estimate = (eta: EtaEstimate, rest: Omit<EtaDisplay, 'time' | 'isEstimate'>): EtaDisplay => ({
  ...rest,
  time: range(eta.eta_low ?? eta.eta, eta.eta_high ?? eta.eta),
  isEstimate: true,
})

const history = (eta: EtaEstimate, wording: Wording) =>
  estimate(eta, {
    ...wording,
    label: '歷史推估抵達',
    shortLabel: '歷史推估抵達',
    source: `依過往${eta.eta ? `週${weekdayName(weekdayOf(eta.eta))}` : ''}到點紀錄估計`,
  })

const timetable = (eta: EtaEstimate, wording: Wording): EtaDisplay => ({
  ...wording,
  label: '表定清運時段',
  shortLabel: '表定收運',
  time: range(eta.scheduled_start, eta.scheduled_end),
  isEstimate: false,
  source: null,
})

export function etaDisplay(eta: EtaEstimate): EtaDisplay {
  const reported = eta.data_time && clock(eta.data_time)
  switch (eta.status) {
    case 'live':
      return estimate(eta, {
        tone: 'live',
        badge: 'GPS 估計',
        label: '垃圾車預估抵達',
        shortLabel: '車輛預估抵達',
        source: reported ? `車輛回報 ${reported} · 依 GPS 估計` : '依 GPS 估計',
        gps: reported && `GPS 回報 ${reported}`,
        notice: null,
      })
    case 'historical':
      return history(eta, {
        tone: 'history',
        badge: '歷史推估',
        gps: '目前沒有新 GPS，依歷史紀錄推估。',
        notice: '這一站目前沒有新 GPS。若決定出門，請預留步行時間。',
      })
    case 'stale': {
      const lastSeen = reported ? `上次車輛回報為 ${reported}，已逾 15 分鐘。` : '車輛 GPS 已逾 15 分鐘沒有更新。'
      const wording = {
        tone: 'caution',
        badge: 'GPS 已過期',
        gps: reported ? `GPS 停在 ${reported}，已過期。` : '車輛 GPS 已過期。',
      } as const
      return eta.method === 'historical_avg'
        ? history(eta, { ...wording, notice: `${lastSeen}此處改用歷史紀錄估計。` })
        : timetable(eta, { ...wording, notice: `${lastSeen}此處只列出班表。` })
    }
    case 'schedule_only':
      return timetable(eta, {
        tone: 'caution',
        badge: '僅有表定',
        gps: '無車輛 GPS，抵達時間待確認。',
        notice: '目前只有班表，無法確認車輛位置或到點時間。',
      })
    case 'maybe_passed': {
      const seen = eta.seen_at && `${clock(eta.seen_at)} 看到車經過`
      const wording = { tone: 'caution', badge: '可能已過', gps: null } as const
      if (eta.eta) {
        return estimate(eta, {
          ...wording,
          label: '可能再次抵達',
          shortLabel: '可能再次抵達',
          source: null,
          notice: `${seen || '車可能已經過了'}，可能還會回來，約 ${clock(eta.eta)}。`,
        })
      }
      return timetable(eta, {
        ...wording,
        notice: seen ? `${seen}，可能已經收完了。` : '已超過預估時間，車可能已經過了。',
      })
    }
    case 'no_data':
      return {
        ...timetable(eta, { tone: 'gone', badge: '今天不收', gps: null, notice: '今天沒有收一般垃圾。' }),
        time: null,
      }
    // 不認得的狀態當成已過：寧可不推薦，也不要叫人白跑（app-integration.md §4.4）。
    case 'passed':
    default:
      return timetable(eta, {
        tone: 'gone',
        badge: '已經過',
        gps: null,
        notice: '車已經過了這一站，可以看看附近其他站。',
      })
  }
}

/** 清單列上的一行。 */
export function etaRowText({ time, tone, badge, isEstimate }: EtaDisplay): string {
  if (!time) return badge
  if (tone === 'live') return `預估 ${time} · 依 GPS`
  if (isEstimate) return `推估 ${time} · ${tone === 'history' ? '依歷史紀錄' : badge}`
  return `表定 ${time} · ${badge === '僅有表定' ? '僅供參考' : badge}`
}
