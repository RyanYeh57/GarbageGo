package com.garbagego.app.domain

import com.garbagego.app.data.api.EtaEstimate
import com.garbagego.app.data.api.EtaStatus
import java.time.OffsetDateTime

enum class EtaTone { Live, History, Caution, Gone }

/**
 * ETA 在畫面上怎麼寫。
 *
 * [isEstimate] 為 true 時 [time] 是推估抵達的範圍；false 時是表定時段，文字一定要寫「表定」。
 */
data class EtaDisplay(
    val tone: EtaTone,
    val badge: String,
    val label: String,
    val shortLabel: String,
    val time: String?,
    val isEstimate: Boolean,
    /** 這個時間是怎麼來的。 */
    val source: String?,
    /** 車輛 GPS 的狀況，一行。 */
    val gps: String?,
    /** 需要提醒使用者的限制。 */
    val notice: String?,
)

fun EtaEstimate.toDisplay(): EtaDisplay = when (status) {
    EtaStatus.Live -> estimate(
        tone = EtaTone.Live,
        badge = "GPS 估計",
        label = "垃圾車預估抵達",
        shortLabel = "車輛預估抵達",
        source = listOfNotNull(dataTime?.let { "車輛回報 ${clock(it)}" }, "依 GPS 估計").joinToString(" · "),
        gps = dataTime?.let { "GPS 回報 ${clock(it)}" },
        notice = null,
    )

    EtaStatus.Historical -> history(
        tone = EtaTone.History,
        badge = "歷史推估",
        gps = "目前沒有新 GPS，依歷史紀錄推估。",
        notice = "這一站目前沒有新 GPS。若決定出門，請預留步行時間。",
    )

    EtaStatus.Stale -> {
        val lastSeen = dataTime?.let { "上次車輛回報為 ${clock(it)}，已逾 15 分鐘。" } ?: "車輛 GPS 已逾 15 分鐘沒有更新。"
        val gps = dataTime?.let { "GPS 停在 ${clock(it)}，已過期。" } ?: "車輛 GPS 已過期。"
        if (method == "historical_avg") {
            history(EtaTone.Caution, "GPS 已過期", gps, "${lastSeen}此處改用歷史紀錄估計。")
        } else {
            timetable(EtaTone.Caution, "GPS 已過期", gps, "${lastSeen}此處只列出班表。")
        }
    }

    EtaStatus.ScheduleOnly -> timetable(
        tone = EtaTone.Caution,
        badge = "僅有表定",
        gps = "無車輛 GPS，抵達時間待確認。",
        notice = "目前只有班表，無法確認車輛位置或到點時間。",
    )

    EtaStatus.MaybePassed -> {
        val seen = seenAt?.let { "${clock(it)} 看到車經過" }
        if (eta != null) {
            val notice = "${seen ?: "車可能已經過了"}，可能還會回來，約 ${clock(eta)}。"
            estimate(EtaTone.Caution, "可能已過", "可能再次抵達", "可能再次抵達", null, null, notice)
        } else {
            val notice = seen?.let { "$it，可能已經收完了。" } ?: "已超過預估時間，車可能已經過了。"
            timetable(EtaTone.Caution, "可能已過", null, notice)
        }
    }

    EtaStatus.NoData -> timetable(EtaTone.Gone, "今天不收", null, "今天沒有收一般垃圾。").copy(time = null)

    // 不認得的狀態當成已過：寧可不推薦，也不要叫人白跑（app-integration.md §4.4）。
    EtaStatus.Passed, EtaStatus.Unknown ->
        timetable(EtaTone.Gone, "已經過", null, "車已經過了這一站，可以看看附近其他站。")
}

/** 清單列上的一行。 */
fun EtaDisplay.rowText(): String = when {
    time == null -> badge
    tone == EtaTone.Live -> "預估 $time · 依 GPS"
    isEstimate && tone == EtaTone.History -> "推估 $time · 依歷史紀錄"
    isEstimate -> "推估 $time · $badge"
    badge == "僅有表定" -> "表定 $time · 僅供參考"
    else -> "表定 $time · $badge"
}

private fun EtaEstimate.history(tone: EtaTone, badge: String, gps: String, notice: String) = estimate(
    tone = tone,
    badge = badge,
    label = "歷史推估抵達",
    shortLabel = "歷史推估抵達",
    source = "依過往${eta?.let { "週${weekdayName(it.atZoneSameInstant(TAIPEI).dayOfWeek.value)}" }.orEmpty()}到點紀錄估計",
    gps = gps,
    notice = notice,
)

private fun EtaEstimate.estimate(
    tone: EtaTone,
    badge: String,
    label: String,
    shortLabel: String,
    source: String?,
    gps: String?,
    notice: String?,
) = EtaDisplay(tone, badge, label, shortLabel, range(etaLow ?: eta, etaHigh ?: eta), true, source, gps, notice)

private fun EtaEstimate.timetable(tone: EtaTone, badge: String, gps: String?, notice: String?) = EtaDisplay(
    tone = tone,
    badge = badge,
    label = "表定清運時段",
    shortLabel = "表定收運",
    time = range(scheduledStart, scheduledEnd),
    isEstimate = false,
    source = null,
    gps = gps,
    notice = notice,
)

private fun range(start: OffsetDateTime?, end: OffsetDateTime?): String? {
    if (start == null) return null
    return clockRange(clock(start), clock(end ?: start))
}
