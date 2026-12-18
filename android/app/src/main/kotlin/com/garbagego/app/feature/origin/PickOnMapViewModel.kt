package com.garbagego.app.feature.origin

import androidx.lifecycle.viewModelScope
import com.garbagego.app.core.MviViewModel
import com.garbagego.app.core.Nav
import com.garbagego.app.data.ApiResult
import com.garbagego.app.data.GarbageGoRepository
import com.garbagego.app.data.Origin
import com.garbagego.app.data.SessionStore
import com.garbagego.app.domain.SERVICE_RADIUS_M
import com.garbagego.app.domain.placeText
import kotlin.time.Duration.Companion.milliseconds
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.launch

data class PickState(val center: Origin, val place: PickPlace = PickPlace.Looking)

sealed interface PickPlace {
    data object Looking : PickPlace
    data class Found(val name: String) : PickPlace
    data object OutOfService : PickPlace

    /** 查不到地名，但仍然可以用這個點查詢。 */
    data object Unknown : PickPlace
}

sealed interface PickIntent {
    data class MapMoved(val center: Origin) : PickIntent
    data object Confirm : PickIntent
    data object Back : PickIntent
}

/** 沒選過位置時，地圖從臺中車站開始。 */
private val TAICHUNG_STATION = Origin(24.1369, 120.6869)

class PickOnMapViewModel(
    private val repository: GarbageGoRepository,
    private val session: SessionStore,
) : MviViewModel<PickState, PickIntent, Nav>(PickState(session.origin.value ?: TAICHUNG_STATION)) {

    private val center = MutableStateFlow(state.value.center)

    init {
        viewModelScope.launch {
            center.collectLatest { center ->
                reduce { copy(place = PickPlace.Looking) }
                delay(400.milliseconds) // 等地圖停下來再查
                val place = when (val result = repository.nearby(center, SERVICE_RADIUS_M)) {
                    is ApiResult.Failed -> PickPlace.Unknown
                    is ApiResult.Ok -> result.value.firstOrNull()?.let { PickPlace.Found(it.placeText) } ?: PickPlace.OutOfService
                }
                reduce { copy(place = place) }
            }
        }
    }

    override fun onIntent(intent: PickIntent) {
        when (intent) {
            is PickIntent.MapMoved -> {
                reduce { copy(center = intent.center) }
                center.value = intent.center
            }

            PickIntent.Confirm -> {
                session.setOrigin(state.value.center)
                emit(Nav.Home)
            }

            PickIntent.Back -> emit(Nav.Back)
        }
    }
}
