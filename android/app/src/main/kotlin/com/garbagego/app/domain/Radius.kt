package com.garbagego.app.domain

/** 推薦與附近清單的範圍，和後端 `/recommendations` 的預設一致。 */
const val NEARBY_RADIUS_M = 500

/** 用最近的收運點判斷行政區；API 上限 2 公里，這個範圍內都沒有就當作不在服務範圍。 */
const val SERVICE_RADIUS_M = 2000

/** `/stops/nearby` 一次最多回 50 個（api-reference.md §2.2）。滿了就代表後面可能還有，不能說「附近有 50 個」。 */
private const val NEARBY_LIMIT = 50

fun nearbyCountText(count: Int, unit: String): String =
    "${if (count >= NEARBY_LIMIT) "最近" else "附近"} $count $unit"

fun nearbyRangeText(count: Int): String =
    if (count >= NEARBY_LIMIT) "只列出最近的站" else "搜尋範圍 $NEARBY_RADIUS_M 公尺"
