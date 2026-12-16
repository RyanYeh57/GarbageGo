package com.garbagego.app.domain

import com.garbagego.app.data.api.WeeklySlot

data class WeeklyRow(val days: String, val text: String)

data class WeeklySchedule(val rows: List<WeeklyRow>, val footnote: String?)

/** 內容相同的星期合併成一列；全週都是同一時段時，時間移到 footnote。 */
fun weeklySchedule(slots: List<WeeklySlot>): WeeklySchedule {
    if (slots.isEmpty()) return WeeklySchedule(emptyList(), null)
    val ranges = slots.map { it.range }.distinct()
    val byDay = slots.groupBy { it.weekday }
    val rows = (1..7)
        .groupBy { day -> describe(byDay[day].orEmpty(), withTime = ranges.size > 1) }
        .map { (text, days) ->
            WeeklyRow(if (days.size == 7) "每天" else "週" + days.joinToString("、") { weekdayName(it) }, text)
        }
    return WeeklySchedule(rows, ranges.singleOrNull()?.let { "有收運的日期皆為 $it。" })
}

private val WeeklySlot.range get() = clockRange(clock(start), clock(end))

private fun describe(slots: List<WeeklySlot>, withTime: Boolean): String {
    if (slots.isEmpty()) return "本點無表定清運"
    val sorted = slots.sortedWith(compareBy({ it.start }, { it.kind }))
    return if (withTime) {
        sorted.groupBy { it.range }
            .map { (range, same) -> "${same.joinToString("・") { it.kind.label }} $range" }
            .joinToString("\n")
    } else {
        sorted.map { it.kind.label }.distinct().joinToString("・")
    }
}
