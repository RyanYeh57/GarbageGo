package com.garbagego.app.domain

import com.garbagego.app.data.api.ScheduleSlot
import com.garbagego.app.data.api.Stop
import com.garbagego.app.data.api.StopCandidate
import com.garbagego.app.data.api.WasteKind
import java.time.LocalDate
import java.time.LocalTime
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlin.math.roundToInt

val TAIPEI: ZoneId = ZoneId.of("Asia/Taipei")
private val HOUR_MINUTE = DateTimeFormatter.ofPattern("HH:mm")
private const val WEEKDAYS = "一二三四五六日"

/** [weekday]：1＝星期一 … 7＝星期日。 */
fun weekdayName(weekday: Int): String = WEEKDAYS.getOrNull(weekday - 1)?.toString().orEmpty()

fun clock(time: LocalTime): String = time.format(HOUR_MINUTE)

fun clock(time: OffsetDateTime): String = clock(time.atZoneSameInstant(TAIPEI).toLocalTime())

/** 開始等於結束時只寫一個時刻（班表常見）。 */
fun clockRange(start: String, end: String): String = if (start == end) start else "$start–$end"

fun dateText(date: LocalDate): String =
    "${date.monthValue} 月 ${date.dayOfMonth} 日 週${weekdayName(date.dayOfWeek.value)}"

fun dateTimeText(time: OffsetDateTime): String =
    "${dateText(time.atZoneSameInstant(TAIPEI).toLocalDate())} ${clock(time)}"

/** 和後端 `reason` 同樣的進位方式，兩邊的分鐘數才會一致。 */
fun walkMinutes(durationS: Int): Int = maxOf(1, (durationS / 60.0).roundToInt())

fun distanceText(meters: Int): String =
    if (meters < 1000) "$meters m" else String.format(Locale.US, "%.1f km", meters / 1000.0)

fun slackText(slackS: Int?): String? = when {
    slackS == null -> null
    slackS < 60 -> "現在出發剛好趕上，沒有餘裕。"
    else -> "現在出發，預估有 ${slackS / 60} 分鐘餘裕。"
}

fun areaText(area: String): String = "臺中市$area"

/** 畫面已經另外顯示行政區，所以地址去掉市、區、里，並在數字兩側留空。 */
fun shortAddress(address: String, area: String, village: String): String {
    var text = address.trim()
    for (prefix in listOf("臺中市", "台中市", area, village)) {
        if (prefix.isNotEmpty()) text = text.removePrefix(prefix)
    }
    if (text.isBlank()) return address
    return text.replace(HAN_DIGIT_BORDER, " ").trim()
}

/** 直接寫漢字範圍：Android 8 的正則引擎不支援 `\p{IsHan}`，會一開就閃退，JVM 單元測試測不到。 */
private val HAN_DIGIT_BORDER = Regex("""(?<=[\u4E00-\u9FFF])(?=\d)|(?<=\d)(?=[\u4E00-\u9FFF])""")

val Stop.shortAddress: String get() = shortAddress(address, area, village)

val WasteKind.label: String
    get() = when (this) {
        WasteKind.General -> "一般垃圾"
        WasteKind.Recycle -> "資源回收"
        WasteKind.Unknown -> "其他"
    }

private val ScheduleSlot.range get() = clockRange(clock(start), clock(end))

/** 今天的時段，同一時間的種類合併。 */
fun todaySlotsText(slots: List<ScheduleSlot>): String? = slots
    .groupBy { it.range }
    .map { (range, same) -> "$range · ${same.map { it.kind.label }.distinct().joinToString("、")}" }
    .joinToString("；")
    .ifEmpty { null }

/** 附近清單沒有 ETA，只能寫今天的表定時段；距離是直線，不是步行。 */
fun StopCandidate.todayText(): String {
    val general = todaySlots.filter { it.kind == WasteKind.General }
    val schedule = when {
        general.isNotEmpty() -> "表定 ${general.joinToString("、") { it.range }}"
        todaySlots.isNotEmpty() -> "今天只收資源回收"
        else -> "今天沒有表定清運"
    }
    return "$schedule · 直線 ${distanceText(distanceM)}"
}

/** 「臺中市西區 · 示範里」。 */
val Stop.placeText: String get() = "${areaText(area)} · $village"
