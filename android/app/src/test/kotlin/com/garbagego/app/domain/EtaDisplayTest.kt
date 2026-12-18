package com.garbagego.app.domain

import com.garbagego.app.at
import com.garbagego.app.data.api.EtaEstimate
import com.garbagego.app.data.api.EtaStatus
import com.garbagego.app.liveEta
import com.garbagego.app.scheduleEta
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class EtaDisplayTest {

    @Test
    fun `live shows the estimated range and when the truck last reported`() {
        val display = liveEta.toDisplay()

        assertEquals("GPS 估計", display.badge)
        assertEquals("垃圾車預估抵達", display.label)
        assertEquals("19:01–19:08", display.time)
        assertEquals("車輛回報 18:48 · 依 GPS 估計", display.source)
        assertTrue(display.isEstimate)
        assertNull(display.notice)
    }

    @Test
    fun `historical names the weekday the estimate is based on`() {
        val display = liveEta.copy(status = EtaStatus.Historical, dataTime = null, method = "historical_avg").toDisplay()

        assertEquals("歷史推估", display.badge)
        assertEquals("19:01–19:08", display.time)
        assertEquals("依過往週一到點紀錄估計", display.source)
        assertTrue(display.isEstimate)
    }

    @Test
    fun `schedule only shows the timetable and never the padded estimate`() {
        val display = scheduleEta.toDisplay()

        assertEquals("僅有表定", display.badge)
        assertEquals("表定清運時段", display.label)
        assertEquals("19:40–19:50", display.time)
        assertFalse(display.isEstimate)
        assertEquals("目前只有班表，無法確認車輛位置或到點時間。", display.notice)
    }

    @Test
    fun `stale without history falls back to the timetable and says when GPS stopped`() {
        val display = scheduleEta.copy(status = EtaStatus.Stale, dataTime = at("18:10")).toDisplay()

        assertEquals("GPS 已過期", display.badge)
        assertEquals("19:40–19:50", display.time)
        assertFalse(display.isEstimate)
        assertEquals("上次車輛回報為 18:10，已逾 15 分鐘。此處只列出班表。", display.notice)
    }

    @Test
    fun `stale with history shows the historical range`() {
        val display = liveEta.copy(status = EtaStatus.Stale, dataTime = at("18:10"), method = "historical_avg").toDisplay()

        assertEquals("GPS 已過期", display.badge)
        assertEquals("19:01–19:08", display.time)
        assertTrue(display.isEstimate)
        assertEquals("上次車輛回報為 18:10，已逾 15 分鐘。此處改用歷史紀錄估計。", display.notice)
    }

    @Test
    fun `maybe passed with a sighting says the truck may come back`() {
        val display = liveEta.copy(status = EtaStatus.MaybePassed, dataTime = null, seenAt = at("18:41")).toDisplay()

        assertEquals("可能已過", display.badge)
        assertEquals("19:01–19:08", display.time)
        assertEquals("18:41 看到車經過，可能還會回來，約 19:04。", display.notice)
    }

    @Test
    fun `maybe passed without an estimate shows the timetable`() {
        val display = EtaEstimate(
            status = EtaStatus.MaybePassed,
            scheduledStart = at("19:00"),
            scheduledEnd = at("19:10"),
        ).toDisplay()

        assertEquals("19:00–19:10", display.time)
        assertFalse(display.isEstimate)
        assertEquals("已超過預估時間，車可能已經過了。", display.notice)
    }

    @Test
    fun `passed and unknown statuses read as already passed`() {
        val passed = EtaEstimate(EtaStatus.Passed, scheduledStart = at("19:00"), scheduledEnd = at("19:10"))

        assertEquals("已經過", passed.toDisplay().badge)
        assertEquals(passed.toDisplay(), passed.copy(status = EtaStatus.Unknown).toDisplay())
    }

    @Test
    fun `no data has no time at all`() {
        val display = EtaEstimate(EtaStatus.NoData).toDisplay()

        assertEquals("今天不收", display.badge)
        assertNull(display.time)
        assertEquals("今天沒有收一般垃圾。", display.notice)
    }

    @Test
    fun `identical start and end collapse to one time`() {
        val display = scheduleEta.copy(scheduledEnd = scheduleEta.scheduledStart).toDisplay()

        assertEquals("19:40", display.time)
    }

    @Test
    fun `times are shown in Taipei even when sent in UTC`() {
        val utc = liveEta.copy(
            etaLow = java.time.OffsetDateTime.parse("2026-11-23T11:01:00Z"),
            etaHigh = java.time.OffsetDateTime.parse("2026-11-23T11:08:00Z"),
        )

        assertEquals("19:01–19:08", utc.toDisplay().time)
    }
}
