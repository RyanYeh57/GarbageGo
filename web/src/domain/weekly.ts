import type { WeeklySlot } from '../data/models'
import { groupBy, kindLabel, slotRange, unique, weekdayName } from './text'

export interface WeeklySchedule {
  rows: { days: string; text: string }[]
  footnote: string | null
}

/** 內容相同的星期合併成一列；全週都是同一時段時，時間移到 footnote。 */
export function weeklySchedule(slots: WeeklySlot[]): WeeklySchedule {
  if (!slots.length) return { rows: [], footnote: null }
  const ranges = unique(slots.map(slotRange))
  const describeDay = (day: number) =>
    describe(slots.filter((slot) => slot.weekday === day), ranges.length > 1)
  const rows = groupBy([1, 2, 3, 4, 5, 6, 7], describeDay).map(([text, days]) => ({
    days: days.length === 7 ? '每天' : `週${days.map(weekdayName).join('、')}`,
    text,
  }))
  return { rows, footnote: ranges.length === 1 ? `有收運的日期皆為 ${ranges[0]}。` : null }
}

function describe(slots: WeeklySlot[], withTime: boolean): string {
  if (!slots.length) return '本點無表定清運'
  const sorted = slots.toSorted((a, b) => a.start.localeCompare(b.start) || a.kind.localeCompare(b.kind))
  if (!withTime) return unique(sorted.map((slot) => kindLabel(slot.kind))).join('・')
  return groupBy(sorted, slotRange)
    .map(([range, same]) => `${same.map((slot) => kindLabel(slot.kind)).join('・')} ${range}`)
    .join('\n')
}
