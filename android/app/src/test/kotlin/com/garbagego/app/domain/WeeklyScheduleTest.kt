package com.garbagego.app.domain

import com.garbagego.app.data.api.WasteKind.General
import com.garbagego.app.data.api.WasteKind.Recycle
import com.garbagego.app.data.api.WeeklySlot
import java.time.LocalTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class WeeklyScheduleTest {

    private fun slots(days: List<Int>, kind: com.garbagego.app.data.api.WasteKind, start: String = "19:00", end: String = "19:10") =
        days.map { WeeklySlot(it, kind, LocalTime.parse(start), LocalTime.parse(end)) }

    @Test
    fun `one time all week groups days by waste kind and moves the time to a footnote`() {
        val schedule = weeklySchedule(slots(listOf(1, 2, 4, 5, 6), General) + slots(listOf(1, 5), Recycle))

        assertEquals(
            listOf(
                WeeklyRow("週一、五", "一般垃圾・資源回收"),
                WeeklyRow("週二、四、六", "一般垃圾"),
                WeeklyRow("週三、日", "本點無表定清運"),
            ),
            schedule.rows,
        )
        assertEquals("有收運的日期皆為 19:00–19:10。", schedule.footnote)
    }

    @Test
    fun `different times are written on each row`() {
        val schedule = weeklySchedule(
            slots(listOf(1), General) + slots(listOf(1), Recycle, "20:00", "20:00") + slots(listOf(2, 3, 4, 5, 6, 7), General),
        )

        assertEquals(
            listOf(
                WeeklyRow("週一", "一般垃圾 19:00–19:10\n資源回收 20:00"),
                WeeklyRow("週二、三、四、五、六、日", "一般垃圾 19:00–19:10"),
            ),
            schedule.rows,
        )
        assertNull(schedule.footnote)
    }

    @Test
    fun `no slots at all`() {
        assertEquals(emptyList<WeeklyRow>(), weeklySchedule(emptyList()).rows)
    }
}
