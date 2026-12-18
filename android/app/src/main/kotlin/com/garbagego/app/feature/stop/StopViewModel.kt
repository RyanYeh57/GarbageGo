package com.garbagego.app.feature.stop

import androidx.lifecycle.viewModelScope
import com.garbagego.app.core.MviViewModel
import com.garbagego.app.core.Nav
import com.garbagego.app.core.Route
import com.garbagego.app.core.Tab
import com.garbagego.app.data.ApiError
import com.garbagego.app.data.ApiResult
import com.garbagego.app.data.GarbageGoRepository
import com.garbagego.app.data.SessionStore
import com.garbagego.app.data.SettingsStore
import com.garbagego.app.data.api.EtaStatus
import com.garbagego.app.data.api.ScheduleSlot
import com.garbagego.app.data.api.StopDetail
import com.garbagego.app.domain.EtaDisplay
import com.garbagego.app.domain.TAIPEI
import com.garbagego.app.domain.WeeklySchedule
import com.garbagego.app.domain.toDisplay
import com.garbagego.app.domain.todaySlotsText
import com.garbagego.app.domain.weeklySchedule
import java.time.LocalDate
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch

sealed interface StopContent {
    data object Loading : StopContent
    data class Failed(val error: ApiError) : StopContent
    data class Ready(
        val stop: StopDetail,
        val role: StopRole,
        val eta: EtaDisplay,
        /** 今天的表定時段與種類；今天不收時是 null。 */
        val today: String?,
        val weekly: WeeklySchedule,
        /** 車還可能會來，值得走過去。 */
        val canWalk: Boolean,
    ) : StopContent
}

sealed interface StopIntent {
    data object Retry : StopIntent
    data object Back : StopIntent
    data object OpenDataInfo : StopIntent
    data object OpenWalk : StopIntent
    data object OpenNearby : StopIntent
}

class StopViewModel(
    private val stopId: Long,
    private val repository: GarbageGoRepository,
    private val session: SessionStore,
    private val settings: SettingsStore,
) : MviViewModel<StopContent, StopIntent, Nav>(StopContent.Loading) {

    init {
        load()
    }

    override fun onIntent(intent: StopIntent) {
        when (intent) {
            StopIntent.Retry -> load()
            StopIntent.Back -> emit(Nav.Back)
            StopIntent.OpenDataInfo -> emit(Nav.To(Route.DataInfo))
            StopIntent.OpenWalk -> emit(Nav.To(Route.Walk(stopId)))
            StopIntent.OpenNearby -> emit(Nav.SwitchTab(Tab.Map))
        }
    }

    private fun load() {
        reduce { StopContent.Loading }
        viewModelScope.launch {
            val content = coroutineScope {
                val etaCall = async { repository.eta(stopId) }
                val stop = repository.stop(stopId)
                val eta = etaCall.await()
                when {
                    stop is ApiResult.Failed -> StopContent.Failed(stop.error)
                    eta is ApiResult.Failed -> StopContent.Failed(eta.error)
                    else -> {
                        val detail = (stop as ApiResult.Ok).value
                        val estimate = (eta as ApiResult.Ok).value
                        StopContent.Ready(
                            stop = detail,
                            role = session.recommendation.value.roleOf(stopId),
                            eta = estimate.toDisplay(),
                            today = if (estimate.status == EtaStatus.NoData) null else todayText(detail),
                            weekly = weeklySchedule(detail.weekly),
                            canWalk = estimate.status in WORTH_WALKING,
                        )
                    }
                }
            }
            reduce { content }
        }
    }

    private suspend fun todayText(stop: StopDetail): String? {
        val today = settings.settings.first().simulatedAt?.toLocalDate() ?: LocalDate.now(TAIPEI)
        return todaySlotsText(
            stop.weekly.filter { it.weekday == today.dayOfWeek.value }.map { ScheduleSlot(it.kind, it.start, it.end) },
        )
    }

    private companion object {
        val WORTH_WALKING = setOf(EtaStatus.Live, EtaStatus.Historical, EtaStatus.Stale, EtaStatus.ScheduleOnly)
    }
}
