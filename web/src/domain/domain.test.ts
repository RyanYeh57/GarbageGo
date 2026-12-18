import { describe, expect, it } from 'vitest'
import type { WasteKind } from '../data/models'
import { at, liveEta, NO_ETA, scheduleEta, slot, stop } from '../test/fixtures'
import { etaDisplay, etaRowText } from './eta'
import {
  clock, currentTime, dateText, distanceText, nearbyCountText, nearbyRangeText, shortAddress, slackText, todaySlotsText,
  todayText, walkMinutes,
} from './text'
import { weeklySchedule } from './weekly'

describe('etaDisplay', () => {
  it('live shows the estimated range and when the truck last reported', () => {
    expect(etaDisplay(liveEta)).toMatchObject({
      badge: 'GPS 估計',
      label: '垃圾車預估抵達',
      time: '19:01–19:08',
      source: '車輛回報 18:48 · 依 GPS 估計',
      isEstimate: true,
      notice: null,
    })
  })

  it('historical names the weekday the estimate is based on', () => {
    const display = etaDisplay({ ...liveEta, status: 'historical', data_time: null, method: 'historical_avg' })
    expect(display).toMatchObject({ badge: '歷史推估', source: '依過往週一到點紀錄估計', isEstimate: true })
  })

  it('schedule only shows the timetable and never the padded estimate', () => {
    expect(etaDisplay(scheduleEta)).toMatchObject({
      badge: '僅有表定',
      label: '表定清運時段',
      time: '19:40–19:50',
      isEstimate: false,
      notice: '目前只有班表，無法確認車輛位置或到點時間。',
    })
  })

  it('stale without history falls back to the timetable and says when GPS stopped', () => {
    expect(etaDisplay({ ...scheduleEta, status: 'stale', data_time: at('18:10') })).toMatchObject({
      badge: 'GPS 已過期',
      time: '19:40–19:50',
      isEstimate: false,
      notice: '上次車輛回報為 18:10，已逾 15 分鐘。此處只列出班表。',
    })
  })

  it('stale with history shows the historical range', () => {
    const stale = { ...liveEta, status: 'stale', data_time: at('18:10'), method: 'historical_avg' } as const
    expect(etaDisplay(stale)).toMatchObject({
      time: '19:01–19:08',
      isEstimate: true,
      notice: '上次車輛回報為 18:10，已逾 15 分鐘。此處改用歷史紀錄估計。',
    })
  })

  it('maybe passed with a sighting says the truck may come back', () => {
    const display = etaDisplay({ ...liveEta, status: 'maybe_passed', seen_at: at('18:41') })
    expect(display).toMatchObject({ badge: '可能已過', notice: '18:41 看到車經過，可能還會回來，約 19:04。' })
  })

  it('maybe passed without an estimate shows the timetable', () => {
    const eta = { ...scheduleEta, status: 'maybe_passed', eta: null } as const
    expect(etaDisplay(eta)).toMatchObject({
      time: '19:40–19:50',
      isEstimate: false,
      notice: '已超過預估時間，車可能已經過了。',
    })
  })

  it('a status added later reads as already passed', () => {
    const passed = etaDisplay({ ...scheduleEta, status: 'passed' })
    expect(passed.badge).toBe('已經過')
    expect(etaDisplay({ ...scheduleEta, status: 'brand_new' as never })).toEqual(passed)
  })

  it('no data has no time at all', () => {
    expect(etaDisplay(NO_ETA)).toMatchObject({ badge: '今天不收', time: null, notice: '今天沒有收一般垃圾。' })
  })

  it('identical start and end collapse to one time', () => {
    expect(etaDisplay({ ...scheduleEta, scheduled_end: scheduleEta.scheduled_start }).time).toBe('19:40')
  })

  it('list rows always say whether the time is a timetable or an estimate', () => {
    expect(etaRowText(etaDisplay(liveEta))).toBe('預估 19:01–19:08 · 依 GPS')
    expect(etaRowText(etaDisplay(scheduleEta))).toBe('表定 19:40–19:50 · 僅供參考')
    expect(etaRowText(etaDisplay({ ...liveEta, status: 'historical' }))).toBe('推估 19:01–19:08 · 依歷史紀錄')
    expect(etaRowText(etaDisplay(NO_ETA))).toBe('今天不收')
  })
})

describe('text', () => {
  it('shows Taipei time whatever offset the API or the computer uses', () => {
    expect(clock('2026-11-23T11:01:00Z')).toBe('19:01')
    expect(clock('2026-11-23T19:01:00+08:00')).toBe('19:01')
    expect(dateText('2026-11-22T16:30:00Z')).toBe('11 月 23 日 週一')
    expect(dateText(at('00:00').replace('23T', '29T'))).toBe('11 月 29 日 週日')
  })

  it('simulated time has no offset and means Taipei time', () => {
    expect(clock(currentTime('2026-11-17T18:49:00'))).toBe('18:49')
  })

  it('address drops city, area and village and spaces the numbers', () => {
    const short = (address: string, area: string, village: string) => shortAddress({ address, area, village })
    expect(short('臺中市西區示範路1號', '西區', '示範里')).toBe('示範路 1 號')
    expect(short('中華路一段143號', '中區', '光復里')).toBe('中華路一段 143 號')
    expect(short('台中市中區光復里中華路與民生路口', '中區', '光復里')).toBe('中華路與民生路口')
    expect(short('西區', '西區', '示範里')).toBe('西區')
  })

  it('walk minutes round like the backend and never show zero', () => {
    expect([10, 120, 386].map(walkMinutes)).toEqual([1, 2, 6])
  })

  it('distance switches to kilometres', () => {
    expect([75, 1234].map(distanceText)).toEqual(['75 m', '1.2 km'])
  })

  it('slack is only mentioned when there is some', () => {
    expect(slackText(600)).toBe('現在出發，預估有 10 分鐘餘裕。')
    expect(slackText(20)).toBe('現在出發剛好趕上，沒有餘裕。')
    expect(slackText(null)).toBeNull()
  })

  it("a stop without an estimate shows today's general timetable and straight distance", () => {
    expect(todayText(stop(1))).toBe('表定 19:00–19:10 · 直線 75 m')
    expect(todayText(stop(1, { today_slots: [slot('recycle', '19:00', '19:10')] }))).toBe('今天只收資源回收 · 直線 75 m')
    expect(todayText(stop(1, { today_slots: [] }))).toBe('今天沒有表定清運 · 直線 75 m')
  })

  it("today's slots with the same time are merged", () => {
    expect(todaySlotsText(stop(1).today_slots)).toBe('19:00–19:10 · 一般垃圾、資源回收')
    expect(todaySlotsText([slot('general', '19:00', '19:10'), slot('recycle', '20:00', '20:00')])).toBe(
      '19:00–19:10 · 一般垃圾；20:00 · 資源回收',
    )
    expect(todaySlotsText([])).toBeNull()
  })

  it('a list cut off by the API limit does not claim to be everything', () => {
    expect([nearbyCountText(49, '站'), nearbyRangeText(49)]).toEqual(['附近 49 站', '搜尋範圍 500 公尺'])
    expect([nearbyCountText(50, '站'), nearbyRangeText(50)]).toEqual(['最近 50 站', '只列出最近的站'])
  })
})

describe('weeklySchedule', () => {
  const slots = (days: number[], kind: WasteKind, start = '19:00', end = '19:10') =>
    days.map((weekday) => ({ weekday, ...slot(kind, start, end) }))

  it('one time all week groups days by waste kind and moves the time to a footnote', () => {
    expect(weeklySchedule([...slots([1, 2, 4, 5, 6], 'general'), ...slots([1, 5], 'recycle')])).toEqual({
      rows: [
        { days: '週一、五', text: '一般垃圾・資源回收' },
        { days: '週二、四、六', text: '一般垃圾' },
        { days: '週三、日', text: '本點無表定清運' },
      ],
      footnote: '有收運的日期皆為 19:00–19:10。',
    })
  })

  it('different times are written on each row', () => {
    expect(
      weeklySchedule([
        ...slots([1], 'general'),
        ...slots([1], 'recycle', '20:00', '20:00'),
        ...slots([2, 3, 4, 5, 6, 7], 'general'),
      ]),
    ).toEqual({
      rows: [
        { days: '週一', text: '一般垃圾 19:00–19:10\n資源回收 20:00' },
        { days: '週二、三、四、五、六、日', text: '一般垃圾 19:00–19:10' },
      ],
      footnote: null,
    })
  })

  it('no slots at all', () => {
    expect(weeklySchedule([]).rows).toEqual([])
  })
})
