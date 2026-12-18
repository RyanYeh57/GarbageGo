package com.garbagego.app.data

import com.garbagego.app.data.api.RecommendationResponse
import kotlinx.coroutines.flow.MutableStateFlow

data class Origin(val lat: Double, val lon: Double)

/**
 * 畫面之間共用的暫時狀態。只放記憶體：出發位置不寫檔、不寫 log（AGENTS.md §9.4）。
 */
class SessionStore {
    val origin = MutableStateFlow<Origin?>(null)

    /** 最近一次推薦。附近清單用它補上步行時間，因為 `/stops/nearby` 沒有這個欄位。 */
    val recommendation = MutableStateFlow<RecommendationResponse?>(null)

    /** 附近清單的順序，決定站號 01、02、03。 */
    val nearbyIds = MutableStateFlow<List<Long>>(emptyList())

    fun numberOf(stopId: Long): String? = nearbyIds.value.stationNumber(stopId)

    fun setOrigin(origin: Origin) {
        recommendation.value = null
        nearbyIds.value = emptyList()
        this.origin.value = origin
    }
}

fun List<Long>.stationNumber(stopId: Long): String? =
    indexOf(stopId).takeIf { it >= 0 }?.let { (it + 1).toString().padStart(2, '0') }
