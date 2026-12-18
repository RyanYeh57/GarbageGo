package com.garbagego.app.domain

import com.garbagego.app.data.api.WasteKind
import com.garbagego.app.slot
import com.garbagego.app.stop
import java.time.LocalDate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class TextFormatTest {

    @Test
    fun `address drops city, area and village and spaces the numbers`() {
        assertEquals("示範路 1 號", shortAddress("臺中市西區示範路1號", "西區", "示範里"))
        assertEquals("中華路一段 143 號", shortAddress("中華路一段143號", "中區", "光復里"))
        assertEquals("中華路與民生路口", shortAddress("台中市中區光復里中華路與民生路口", "中區", "光復里"))
    }

    @Test
    fun `address that is only the area is kept`() {
        assertEquals("西區", shortAddress("西區", "西區", "示範里"))
    }

    @Test
    fun `walk minutes round like the backend and never show zero`() {
        assertEquals(1, walkMinutes(10))
        assertEquals(2, walkMinutes(120))
        assertEquals(6, walkMinutes(386))
    }

    @Test
    fun `distance switches to kilometres`() {
        assertEquals("75 m", distanceText(75))
        assertEquals("1.2 km", distanceText(1234))
    }

    @Test
    fun `date header`() {
        assertEquals("11 月 23 日 週一", dateText(LocalDate.of(2026, 11, 23)))
    }

    @Test
    fun `slack is only mentioned when there is some`() {
        assertEquals("現在出發，預估有 10 分鐘餘裕。", slackText(600))
        assertEquals("現在出發剛好趕上，沒有餘裕。", slackText(20))
        assertNull(slackText(null))
    }

    @Test
    fun `stop without an estimate shows today's general timetable and straight distance`() {
        assertEquals("表定 19:00–19:10 · 直線 75 m", stop(1).todayText())
        assertEquals(
            "今天只收資源回收 · 直線 75 m",
            stop(1).copy(todaySlots = listOf(slot(WasteKind.Recycle, "19:00", "19:10"))).todayText(),
        )
        assertEquals("今天沒有表定清運 · 直線 75 m", stop(1).copy(todaySlots = emptyList()).todayText())
    }

    @Test
    fun `today's slots with the same time are merged`() {
        assertEquals("19:00–19:10 · 一般垃圾、資源回收", todaySlotsText(stop(1).todaySlots))
        assertEquals(
            "19:00–19:10 · 一般垃圾；20:00 · 資源回收",
            todaySlotsText(listOf(slot(WasteKind.General, "19:00", "19:10"), slot(WasteKind.Recycle, "20:00", "20:00"))),
        )
        assertNull(todaySlotsText(emptyList()))
    }
}
