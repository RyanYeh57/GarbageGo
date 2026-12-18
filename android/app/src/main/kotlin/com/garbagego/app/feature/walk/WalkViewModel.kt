package com.garbagego.app.feature.walk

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
import com.garbagego.app.data.api.StopDetail
import com.garbagego.app.data.api.WalkMethod
import com.garbagego.app.domain.EtaDisplay
import com.garbagego.app.domain.distanceText
import com.garbagego.app.domain.toDisplay
import com.garbagego.app.domain.walkMinutes
import com.garbagego.app.feature.stop.StopRole
import com.garbagego.app.feature.stop.roleOf
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch

sealed interface WalkContent {
    data object Loading : WalkContent
    data object NeedsOrigin : WalkContent
    data class Failed(val error: ApiError) : WalkContent
    data class Ready(
        val stop: StopDetail,
        val number: String?,
        val role: StopRole,
        val eta: EtaDisplay,
        val origin: Origin,
        val minutes: Int,
        val distance: String,
        /** 沿街路線；只有直線粗估時是 null，不畫線。 */
        val path: List<Origin>?,
    ) : WalkContent
}

sealed interface WalkIntent {
    data object Retry : WalkIntent
    data object Back : WalkIntent
    data object OpenStop : WalkIntent
    data object OpenNearby : WalkIntent
    data object ChooseOrigin : WalkIntent
}

class WalkViewModel(
    private val stopId: Long,
    private val repository: GarbageGoRepository,
    private val session: SessionStore,
) : MviViewModel<WalkContent, WalkIntent, Nav>(WalkContent.Loading) {

    init {
        load()
    }

    override fun onIntent(intent: WalkIntent) {
        when (intent) {
            WalkIntent.Retry -> load()
            WalkIntent.Back -> emit(Nav.Back)
            WalkIntent.OpenStop -> emit(Nav.To(Route.StopDetail(stopId)))
            WalkIntent.OpenNearby -> emit(Nav.SwitchTab(Tab.Map))
            WalkIntent.ChooseOrigin -> emit(Nav.To(Route.Origin))
        }
    }

    private fun load() {
        val origin = session.origin.value
        if (origin == null) {
            reduce { WalkContent.NeedsOrigin }
            return
        }
        reduce { WalkContent.Loading }
        viewModelScope.launch {
            val content = load(origin)
            reduce { content }
        }
    }

    private suspend fun load(origin: Origin): WalkContent = coroutineScope {
        val etaCall = async { repository.eta(stopId) }
        val stop = when (val result = repository.stop(stopId)) {
            is ApiResult.Failed -> return@coroutineScope WalkContent.Failed(result.error)
            is ApiResult.Ok -> result.value
        }
        val walk = when (val result = repository.walk(origin, stop)) {
            is ApiResult.Failed -> return@coroutineScope WalkContent.Failed(result.error)
            is ApiResult.Ok -> result.value
        }
        val eta = when (val result = etaCall.await()) {
            is ApiResult.Failed -> return@coroutineScope WalkContent.Failed(result.error)
            is ApiResult.Ok -> result.value
        }
        WalkContent.Ready(
            stop = stop,
            number = session.numberOf(stopId),
            role = session.recommendation.value.roleOf(stopId),
            eta = eta.toDisplay(),
            origin = origin,
            minutes = walkMinutes(walk.durationS),
            distance = distanceText(walk.distanceM),
            path = if (walk.method == WalkMethod.Valhalla) {
                walk.coordinates.map { (lon, lat) -> Origin(lat, lon) }
            } else {
                null
            },
        )
    }
}
