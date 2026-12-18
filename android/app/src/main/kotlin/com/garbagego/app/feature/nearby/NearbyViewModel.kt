package com.garbagego.app.feature.nearby

import androidx.lifecycle.viewModelScope
import com.garbagego.app.core.MviViewModel
import com.garbagego.app.core.Nav
import com.garbagego.app.core.Route
import com.garbagego.app.core.Tab
import com.garbagego.app.data.ApiError
import com.garbagego.app.data.ApiResult
import com.garbagego.app.data.GarbageGoRepository
import com.garbagego.app.data.Origin
import com.garbagego.app.data.SessionStore
import com.garbagego.app.data.api.StopCandidate
import com.garbagego.app.domain.NEARBY_RADIUS_M
import com.garbagego.app.domain.SERVICE_RADIUS_M
import com.garbagego.app.domain.shortAddress
import com.garbagego.app.domain.todayText
import com.garbagego.app.domain.walkMinutes
import com.garbagego.app.feature.stop.StopRole
import com.garbagego.app.feature.stop.roleOf
import kotlinx.coroutines.launch

data class NearbyState(val area: String? = null, val content: NearbyContent = NearbyContent.Loading)

data class NearbyStop(
    val id: Long,
    val number: String,
    val title: String,
    val meta: String,
    val role: StopRole,
    val position: Origin,
)

sealed interface NearbyContent {
    data object Loading : NearbyContent
    data object NeedsOrigin : NearbyContent
    data object OutOfService : NearbyContent
    data class Failed(val error: ApiError) : NearbyContent
    data class Ready(val origin: Origin, val stops: List<NearbyStop>) : NearbyContent
}

sealed interface NearbyIntent {
    data object Retry : NearbyIntent
    data object ChangeOrigin : NearbyIntent
    data class OpenStop(val stopId: Long) : NearbyIntent
    data class SelectTab(val tab: Tab) : NearbyIntent
}

class NearbyViewModel(
    private val repository: GarbageGoRepository,
    private val session: SessionStore,
) : MviViewModel<NearbyState, NearbyIntent, Nav>(NearbyState()) {

    init {
        load()
    }

    override fun onIntent(intent: NearbyIntent) {
        when (intent) {
            NearbyIntent.Retry -> load()
            NearbyIntent.ChangeOrigin -> emit(Nav.To(Route.Origin))
            is NearbyIntent.OpenStop -> emit(Nav.To(Route.StopDetail(intent.stopId)))
            is NearbyIntent.SelectTab -> emit(Nav.SwitchTab(intent.tab))
        }
    }

    private fun load() {
        val origin = session.origin.value
        if (origin == null) {
            reduce { copy(content = NearbyContent.NeedsOrigin) }
            return
        }
        reduce { copy(content = NearbyContent.Loading) }
        viewModelScope.launch {
            when (val result = repository.nearby(origin, SERVICE_RADIUS_M)) {
                is ApiResult.Failed -> reduce { copy(content = NearbyContent.Failed(result.error)) }
                is ApiResult.Ok -> {
                    val around = result.value
                    val close = around.filter { it.distanceM <= NEARBY_RADIUS_M }
                    session.nearbyIds.value = close.map { it.id }
                    reduce {
                        NearbyState(
                            area = around.firstOrNull()?.area ?: "不在服務範圍",
                            content = if (around.isEmpty()) {
                                NearbyContent.OutOfService
                            } else {
                                NearbyContent.Ready(origin, close.map(::toNearbyStop))
                            },
                        )
                    }
                }
            }
        }
    }

    private fun toNearbyStop(stop: StopCandidate): NearbyStop {
        val recommendation = session.recommendation.value
        val primary = recommendation?.primary?.takeIf { it.stop.id == stop.id }
        val alternative = recommendation?.alternatives?.find { it.stop.id == stop.id }
        return NearbyStop(
            id = stop.id,
            number = session.numberOf(stop.id).orEmpty(),
            title = stop.shortAddress,
            meta = when {
                primary != null -> "推薦 · 步行約 ${walkMinutes(primary.walk.durationS)} 分鐘"
                alternative != null -> "備選 · 步行約 ${walkMinutes(alternative.walk.durationS)} 分鐘"
                else -> stop.todayText()
            },
            role = recommendation.roleOf(stop.id),
            position = Origin(stop.lat, stop.lon),
        )
    }
}
