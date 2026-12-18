package com.garbagego.app.feature.stop

import com.garbagego.app.data.api.RecommendationResponse

/** 這一站在最近一次推薦裡的角色。 */
enum class StopRole { Primary, Alternative, Other }

fun RecommendationResponse?.roleOf(stopId: Long): StopRole = when {
    this?.primary?.stop?.id == stopId -> StopRole.Primary
    this?.alternatives?.any { it.stop.id == stopId } == true -> StopRole.Alternative
    else -> StopRole.Other
}
